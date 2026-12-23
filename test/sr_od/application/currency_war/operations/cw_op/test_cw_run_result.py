"""运行结果 data 整形函数(run_result_data_of)契约测试。

锁的设计约定(出处 = 迭代 2026-12-11-cw-receipt-next-screen design §2.3/§2.10;
被测单一源 = operations/cw_op/cw_run_result.py):
- data 是后果声明 WorldDecl 时,交回四个键的字典:predicted_next_screen = 声明
  next_screen 原值(模型推算的动作后稳态落点,不是读屏,不加工);trigger、slots
  原样(slots 元组转列表);pending_overlays = 对局状态登记簿 screen_changes.pending
  现值,每项 {kind, screen_name, slot},按登记先后;
- 键集恰为四个(整份字典相等断言):旧键 next_screen 不许再出现;
- 开件拍登记、选卡拍消费的登记簿两拍契约如实透出(开件上报登记的弹窗进
  pending_overlays,选卡上报消费后消失)——登记与消费都跑真实上报函数,不打桩;
- 不是 WorldDecl 的 data(None/标量/列表/字典)原样交回,不往字典里找嵌套的声明;
- 取不到对局状态(无局 ctx)pending_overlays 是 None,不拿空表冒充。
"""

import types

from sr_od.application.currency_war.kernel.cw_action_report.open_bookcard import (
    report_action_open_bookcard_param,
)
from sr_od.application.currency_war.kernel.cw_action_report.zero_writes import (
    report_action_open_box_param,
    report_action_open_tome_param,
    report_action_pick_box_card_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionOpenBookcardParam,
    CwActionOpenBoxParam,
    CwActionOpenTomeParam,
    CwActionPickBoxCardParam,
)
from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl
from sr_od.application.currency_war.operations.cw_op.cw_run_result import (
    run_result_data_of,
)

_OBS = ChannelSig(family='obs', actor='test')
_LOGIC = ChannelSig(family='logic_action', actor='test')
_PREP = '货币战争-备战'


def _gs_with_ctx(bench_slots: list) -> tuple[types.SimpleNamespace, object]:
    """挂假局 + 种备战栏(照 test_cw_open_box_action.py 的 _attach_match_gs 写法:
    SimpleNamespace 当对局会话,game_state_of 建状态),回传 (ctx, gs)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    ctx = types.SimpleNamespace(cw_match=match)
    gs = game_state_of(match.session)
    gs.observe(gs.bench, BenchView(slots=bench_slots), sig=_OBS)
    return ctx, gs


def test_open_box_receipt_carries_pending_then_pick_consumes() -> None:
    """开箱后回执带登记簿里的弹窗(键集恰为四个);选卡后那一条消失。"""
    ctx, gs = _gs_with_ctx(
        [BenchSlot()] * 2 + [BenchSlot(kind='supply_box')] + [BenchSlot()] * 6)

    out = report_action_open_box_param(gs, CwActionOpenBoxParam(slot=3), _LOGIC)
    receipt = run_result_data_of(ctx, out.world_decl)
    assert receipt == {
        'predicted_next_screen': _PREP,
        'trigger': 'open_box',
        'slots': [3],
        'pending_overlays': [{'kind': 'box_card',
                              'screen_name': '货币战争-备战-武装箱选择', 'slot': 3}]}

    out = report_action_pick_box_card_param(gs, CwActionPickBoxCardParam(slot=1), _LOGIC)
    receipt = run_result_data_of(ctx, out.world_decl)
    assert receipt['trigger'] == 'pick_box_card'
    assert receipt['pending_overlays'] == []


def test_open_tome_and_bookcard_receipts_list_pending_in_order() -> None:
    """开秘密典籍、开书册卡同构;多处登记按先后列出(种槽带 kind:书册卡上报有
    kind 门,槽 kind 不对会拒单假红)。"""
    ctx, gs = _gs_with_ctx(
        [BenchSlot(kind='tome'), BenchSlot(kind='bookcard')] + [BenchSlot()] * 7)

    out = report_action_open_tome_param(gs, CwActionOpenTomeParam(slot=1), _LOGIC)
    receipt = run_result_data_of(ctx, out.world_decl)
    assert receipt['pending_overlays'] == [
        {'kind': 'star_tome', 'screen_name': '货币战争-星徽秘典弹窗', 'slot': 1}]

    out = report_action_open_bookcard_param(gs, CwActionOpenBookcardParam(slot=2), _LOGIC)
    receipt = run_result_data_of(ctx, out.world_decl)
    assert receipt['trigger'] == ''
    assert receipt['pending_overlays'] == [
        {'kind': 'star_tome', 'screen_name': '货币战争-星徽秘典弹窗', 'slot': 1},
        {'kind': 'expert_invite', 'screen_name': '货币战争-备战-专家邀请函', 'slot': None}]


def test_non_decl_data_passes_through_unchanged() -> None:
    """不是声明的数据原样交回(同一个对象),不往字典里找嵌套的声明。"""
    ctx = types.SimpleNamespace()
    for raw in (None, 3.5, ['x'], {'prev': {'chosen_aura': 'a'}}, {'run_id': 'r1'}):
        assert run_result_data_of(ctx, raw) is raw


def test_missing_game_state_pending_is_none_not_empty_list() -> None:
    """取不到对局状态(无局 ctx):pending_overlays 是 None,不拿空表冒充;其余键照常。"""
    decl = WorldDecl(next_screen=_PREP, trigger='open_box', slots=(3,))
    receipt = run_result_data_of(types.SimpleNamespace(), decl)
    assert receipt == {
        'predicted_next_screen': _PREP,
        'trigger': 'open_box',
        'slots': [3],
        'pending_overlays': None,
    }
