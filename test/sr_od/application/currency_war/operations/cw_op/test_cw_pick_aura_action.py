"""选主角光环动作 op 的行为测试(文件镜像 cw_op/cw_pick_aura_action.py)。

锁的设计约定:
- 零读屏:截图与找钮打成抛异常桩以后 ``run()`` 照常跑完(点击坐标全部来自画面档);
- 参数不合法(卡位 / 排 / 槽位越界)→ 构造 op 时抛 ``ValueError``;光环名单缺席 → 首轮返回失败、
  文案带原因。两种都零点击零拖拽,不上报、不写回执;
- 目标格是未知件(有东西但认不出)→ 构造 op 时抛 ``ValueError``、零点击零拖拽;带
  ``force_unknown=True`` 构造 op 不抛错(出处:flow/action-op.md「带强制参数的拒绝」);
- 目标光环卡认不出(名单里是标记):手动局构造 op 拒绝,报错写明哪一张、让带
  ``force_card_unknown=True`` 重调;实机里认不出卡的点击点(卡区中心)未实机验证,
  run 入口按「坐标未就绪」失败零点击,强制参数也不点;模拟局(点击段跳过)上报期
  最后一道守卫对所有调用方拒单,强制时照常受理、chosen_aura 写空;
- 防反选:对局状态里被选中的卡位等于目标卡位时不点卡,其余情况都点目标卡;
- 三步机械落点:点卡 = 光环卡区中心;拖角色 = 画面档预览槽位中心 → 中央主角槽中心,
  带显式拖拽时序;确认 = 画面档「按钮-确认」中心的微距拖拽;
- 确认点击发出后立即上报(光环名、归属槽)并写回执,回执与运行结果 ``data`` 都带
  ``choice`` 与 ``prev``;``prev`` 只在光环给前排角色时带 ``aura_slot`` 键;
- 模拟局点击段跳过,上报与回执照旧;参数能经 ``run_operation`` 的规整入口从字典构造。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_action_report.pick_aura import (
    AURA_SELECT_SCREEN,
    PICK_AURA_ACTOR,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
    ChannelSig,
    DeployedView,
    game_state_of,
    unknown_unit,
)
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.kernel.cw_vocab import CwActionPickAuraParam
from sr_od.application.currency_war.obs.cw_aura_select_obs import (
    A_CENTER_SLOT,
    read_aura_centers,
    read_preview_slot_points,
)
from sr_od.application.currency_war.operations.cw_op import cw_pick_aura_action as opmod
from sr_od.application.currency_war.operations.cw_op.cw_pick_aura_action import (
    _CONFIRM_AREA,
    _CONFIRM_DRAG_PX,
    CwActionPickAura,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.prep_actions import TOOL_DRAG_PRESS_WAIT_S
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.application.currency_war.telemetry.journal_query import row_sig
from sr_od.backend.operation_registry import coerce_params
from sr_od.operations.sr_operation import SrOperation

_OBS = ChannelSig(family='obs', actor='test', mode='read')
_OPTS = ('富翁的梦泡', '闪耀蓝星')


def _setup(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
           opts: tuple[str, ...] | None = _OPTS,
           selected: int | None = None):
    """挂对局容器(光环名单、被选中的卡位)、记录控制器、流水外送口;返回(状态容器, 控制器, 流水)。"""
    session = SimpleNamespace()
    gs = game_state_of(session)
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session, gs=gs), raising=False)
    if opts is not None:
        gs.observe(gs.aura_select_opts, list(opts), sig=_OBS)
    if selected is not None:
        gs.observe(gs.aura_selected_slot, selected, sig=_OBS)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(opmod.time, 'sleep', lambda _seconds: None)
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_pick_aura_test')
    return gs, ctrl, journal


def _points(test_context: SrTestContext) -> dict:
    """画面档里的机械落点:光环卡中心、前排槽 1 中心、中央主角槽中心、确认钮中心。"""
    slot_center = test_context.screen_loader.get_area(
        AURA_SELECT_SCREEN, A_CENTER_SLOT).pc_rect.center
    confirm = area_center(test_context, _CONFIRM_AREA, AURA_SELECT_SCREEN)
    return {
        'cards': read_aura_centers(test_context),
        'front1': read_preview_slot_points(test_context)['front'][0],
        'slot_center': (slot_center.x, slot_center.y),
        'confirm': (confirm.x, confirm.y),
    }


@pytest.mark.parametrize(('card', 'selected_before', 'clicks_card'),
                         [(1, 1, False), (1, None, True), (2, 1, True), (2, None, True)])
def test_three_steps_report_receipt_and_data(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        card: int, selected_before: int | None, clicks_card: bool) -> None:
    """三步执行:要不要点卡看「被选中的卡位等不等于目标卡位」;拖角色从预览前排槽 1 到
    中央主角槽;确认是确认钮中心的微距拖拽。确认发出后立即上报并写回执,运行结果 data 与
    回执都带 choice 与 prev(给前排角色时 prev 带 aura_slot 键)。"""
    gs, ctrl, journal = _setup(test_context, monkeypatch, selected=selected_before)
    pts = _points(test_context)

    result = CwActionPickAura(
        test_context, CwActionPickAuraParam(aura_card_slot=card, row='front', slot=1)).run()

    assert result.is_success, result.status
    expected_clicks = [pts['cards'][card - 1]] if clicks_card else []
    assert [(c.x, c.y) for c in ctrl.recorded_clicks] == expected_clicks
    assert ctrl.recorded_drags == [
        (pts['front1'], pts['slot_center']),
        (pts['confirm'], (pts['confirm'][0] + _CONFIRM_DRAG_PX, pts['confirm'][1])),
    ]
    prev = {'chosen_aura': None, 'aura_slot': None}
    choice = [card, 'front', 1]
    assert gs.chosen_aura.value == _OPTS[card - 1] and gs.aura_slot.value == 1
    assert gs.chosen_aura.source == 'logic' and gs.aura_slot.source == 'logic'
    assert result.data == {'choice': choice, 'prev': prev}
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['op'] == 'CwActionPickAuraParam'
    assert receipts[0]['reason'] == '' and receipts[0]['screen'] == AURA_SELECT_SCREEN
    assert receipts[0]['choice'] == choice and receipts[0]['prev'] == prev
    assert _OPTS[card - 1] in receipts[0]['detail']          # 规范名进回执 detail
    actors = {row_sig(r)['actor'] for r in journal if r.get('row') == 'write'}
    assert actors == {PICK_AURA_ACTOR}                       # 上报行与回执行同来源名


def test_back_row_leaves_aura_slot_untouched(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """光环给后台角色:拖拽源 = 后台槽位中心;只记光环名,归属槽不动,prev 不带 aura_slot 键。"""
    gs, ctrl, _journal = _setup(test_context, monkeypatch)
    gs.observe(gs.aura_slot, 2, sig=_OBS)
    back2 = read_preview_slot_points(test_context)['back'][1]

    result = CwActionPickAura(
        test_context, CwActionPickAuraParam(aura_card_slot=2, row='back', slot=2)).run()

    assert result.is_success, result.status
    assert ctrl.recorded_drags[0][0] == back2
    assert gs.chosen_aura.value == '闪耀蓝星' and gs.aura_slot.value == 2
    assert result.data['prev'] == {'chosen_aura': None}
    assert 'aura_slot' not in result.data['prev']


def test_missing_opts_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """光环名单缺席(没读过这一屏 / 离屏清场已清):首轮返回失败、文案带原因,零点击零拖拽,
    不上报不写回执。"""
    gs, ctrl, journal = _setup(test_context, monkeypatch, opts=None)

    result = CwActionPickAura(
        test_context, CwActionPickAuraParam(aura_card_slot=1, row='front', slot=1)).run()

    assert not result.is_success and '光环名单没读到' in (result.status or '')
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []
    assert gs.chosen_aura.value is None and not gs.receipts.value
    assert journal == []


@pytest.mark.parametrize(('param', 'word'), [
    (CwActionPickAuraParam(aura_card_slot=3, row='front', slot=1), '越界'),     # 卡位越界
    (CwActionPickAuraParam(aura_card_slot=1, row='front', slot=5), '越界'),     # 前排槽位越界
    (CwActionPickAuraParam(aura_card_slot=1, row='back', slot=7), '越界'),      # 6 格基线下后台槽 7 越界
    (CwActionPickAuraParam(aura_card_slot=1, row='bench', slot=1), '只能是 front/back'),  # 非法的排
    (CwActionPickAuraParam(aura_card_slot=1, row='front', slot=0), '必须 ≥ 1'),  # 目标槽位至少是 1
], ids=['卡位越界', '前排槽位越界', '后台槽位越界', '非法的排', '槽位小于 1'])
def test_invalid_param_asserts_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        param: CwActionPickAuraParam, word: str) -> None:
    """参数不合法 → 构造 op 时抛 ValueError 并带原因,op 没有执行:零点击零拖拽,不上报不写回执。"""
    gs, ctrl, journal = _setup(test_context, monkeypatch)

    with pytest.raises(ValueError, match=word):
        CwActionPickAura(test_context, param)

    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []
    assert gs.chosen_aura.value is None and not gs.receipts.value
    assert journal == []


def _setup_unknown_front_slot(test_context: SrTestContext,
                              monkeypatch: pytest.MonkeyPatch) -> tuple:
    """挂对局容器,上阵视图里前排第 1 格是未知件(有东西但认不出);返回(状态容器, 控制器)。"""
    gs, ctrl, _journal = _setup(test_context, monkeypatch)
    gs.observe(gs.deployed, DeployedView(front_slots=[unknown_unit(), None, None, None],
                                         back_slots=[None] * 6), sig=_OBS)
    return gs, ctrl


def test_unknown_slot_rejected_at_construction(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """目标格是未知件(有东西但认不出):构造 op 时抛 ValueError,文案含「是未知格」和
    「force_unknown=True」,零点击零拖拽(出处:flow/action-op.md「带强制参数的拒绝」)。"""
    _gs, ctrl = _setup_unknown_front_slot(test_context, monkeypatch)

    with pytest.raises(ValueError) as exc_info:
        CwActionPickAura(test_context, CwActionPickAuraParam(
            aura_card_slot=1, row='front', slot=1))

    message = str(exc_info.value)
    assert '前排第 1 格是未知格' in message and 'force_unknown=True' in message
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []


def test_unknown_slot_forced_constructs(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """同样的参数加 force_unknown=True:构造 op 不抛错,构造期不点击不拖拽。"""
    _gs, ctrl = _setup_unknown_front_slot(test_context, monkeypatch)

    CwActionPickAura(test_context, CwActionPickAuraParam(
        aura_card_slot=1, row='front', slot=1, force_unknown=True))

    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []


def test_unknown_card_rejected_at_construction_manual_match(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """手动局里目标光环卡认不出(名单里是标记):构造 op 时拒绝(零点击零回执),
    报错写明哪一张、让换卡重读或带 force_card_unknown=True 重调;两个开关各管一件事,
    只带 force_unknown(管目标角色格)不放行卡名这道闸。"""
    gs, ctrl, journal = _setup(test_context, monkeypatch,
                               opts=(_OPTS[0], CANDIDATE_UNKNOWN))
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)

    with pytest.raises(ValueError) as exc_info:
        CwActionPickAura(test_context, CwActionPickAuraParam(
            aura_card_slot=2, row='front', slot=1))

    message = str(exc_info.value)
    assert '主角光环第 2 张卡认不出' in message
    assert 'force_card_unknown=True' in message and 'force_unknown=True' not in message
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []
    assert list(gs.receipts.value or []) == []
    assert journal == []


def test_unknown_card_forced_fails_coordinates_zero_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """手动局带 force_card_unknown=True:构造放行;认不出卡的点击点(卡区中心)未实机验证,
    run 入口按「坐标未就绪」失败、零点击零拖拽、不上报不写回执(强制参数只放开
    「目标是认不出的卡」,不放开坐标)。"""
    gs, ctrl, journal = _setup(test_context, monkeypatch,
                               opts=(_OPTS[0], CANDIDATE_UNKNOWN))
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    op = CwActionPickAura(test_context, CwActionPickAuraParam(
        aura_card_slot=2, row='front', slot=1, force_card_unknown=True))

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success and '坐标未就绪' in (result.status or '')
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []
    assert gs.chosen_aura.value is None and list(gs.receipts.value or []) == []
    assert journal == []


def test_unknown_card_auto_match_fails_coordinates_zero_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """自动局(不装手动局读取函数):构造期的闸不生效;实机里 run 入口同样按
    「坐标未就绪」失败、零点击(认不出的卡不给点击点,和强制与否无关)。"""
    gs, ctrl, _journal = _setup(test_context, monkeypatch,
                                opts=(_OPTS[0], CANDIDATE_UNKNOWN))
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', None)
    op = CwActionPickAura(test_context, CwActionPickAuraParam(
        aura_card_slot=2, row='front', slot=1))

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success and '坐标未就绪' in (result.status or '')
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []
    assert gs.chosen_aura.value is None


def test_sim_unknown_card_without_force_rejected_at_report(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局(点击段跳过):目标卡认不出、没带强制 → 上报期最后一道守卫拒单
    (对所有调用方生效),op 以「记账拒单」失败,chosen_aura 不写、零点击。"""
    gs, ctrl, _journal = _setup(test_context, monkeypatch,
                                opts=(_OPTS[0], CANDIDATE_UNKNOWN))
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)

    result = CwActionPickAura(test_context, CwActionPickAuraParam(
        aura_card_slot=2, row='front', slot=1)).run()

    assert not result.is_success, result.status
    assert '记账拒单' in result.status
    assert 'target_unknown:aura_select_opts[2]' in result.status
    assert gs.chosen_aura.value is None
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []


def test_sim_unknown_card_forced_writes_empty_chosen_aura(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局带 force_card_unknown=True:构造放行、点击段跳过;上报受理——归属槽照记,
    chosen_aura 写空(旧名字作废),状态文案写强制执行、没记的账、上阵规模连带,
    落一行语义申报,回执的名字位置写 unknown。"""
    gs, ctrl, _journal = _setup(test_context, monkeypatch,
                                opts=(_OPTS[0], CANDIDATE_UNKNOWN))
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    monkeypatch.setattr(cw_game_state, '_DEFECT_SINK', (sink := []).append)
    gs.observe(gs.chosen_aura, _OPTS[0], sig=_OBS)

    op = CwActionPickAura(test_context, CwActionPickAuraParam(
        aura_card_slot=2, row='front', slot=1, force_card_unknown=True))
    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert gs.aura_slot.value == 1 and gs.chosen_aura.value is None
    assert result.status.startswith('强制执行(目标是未知格);')
    assert '光环「unknown」' in result.status
    assert 'forced_unknown:chosen_aura_not_recorded' in result.status
    assert '选没选中以下一次读屏为准' in result.status
    assert '上阵规模按「没有光环」算' in result.status
    assert [r['kind'] for r in sink] == ['forced_unknown_pick']
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and '光环「unknown」' in receipts[0]['detail']


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文:入口返回失败、文案指路先开局,零点击零拖拽。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)

    result = CwActionPickAura(
        test_context, CwActionPickAuraParam(aura_card_slot=1, row='front', slot=1)).run()

    assert not result.is_success and '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []


def test_zero_screenshot_zero_find(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """零截图零查找:把截图与找钮打成抛异常桩,run() 照常跑完。"""
    _setup(test_context, monkeypatch)

    def _forbid(*_a, **_k):
        raise AssertionError('动作 op 不得截图或查找')
    monkeypatch.setattr(SrOperation, 'screenshot', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid)

    result = CwActionPickAura(
        test_context, CwActionPickAuraParam(aura_card_slot=1, row='front', slot=1)).run()

    assert result.is_success, result.status


def test_drag_carries_explicit_timing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """拖角色带显式拖拽时序(按下先停 TOOL_DRAG_PRESS_WAIT_S 再移):不传时序框架是按下即移,
    游戏还没把角色拾起来,拖拽落空。"""
    _gs, ctrl, _journal = _setup(test_context, monkeypatch)
    timings: list = []
    real_drag = ctrl.drag_to

    def _record(end, start=None, duration=0.5, *, timing=None):
        timings.append(timing)
        real_drag(end, start, duration, timing=timing)
    monkeypatch.setattr(ctrl, 'drag_to', _record)

    CwActionPickAura(
        test_context, CwActionPickAuraParam(aura_card_slot=1, row='front', slot=1)).run()

    pressed = [t for t in timings if t is not None and t.press_wait > 0]
    assert len(pressed) == 1 and pressed[0].press_wait == TOOL_DRAG_PRESS_WAIT_S


def test_sim_skips_mechanical_but_reports(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局(机械点击被端口接管):点击段跳过,上报与回执照旧。"""
    gs, ctrl, _journal = _setup(test_context, monkeypatch)
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)

    result = CwActionPickAura(
        test_context, CwActionPickAuraParam(aura_card_slot=1, row='front', slot=1)).run()

    assert result.is_success, result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []
    assert gs.chosen_aura.value == '富翁的梦泡' and gs.aura_slot.value == 1
    assert len(gs.receipts.value or []) == 1


def test_param_dict_coerces_via_run_operation_entry() -> None:
    """run_operation 的参数规整入口把字典做成参数类(经 MCP 直调传得进来)。"""
    param = coerce_params(CwActionPickAura, {
        'param': {'aura_card_slot': 2, 'row': 'back', 'slot': 3}})['param']
    assert isinstance(param, CwActionPickAuraParam)
    assert (param.aura_card_slot, param.row, param.slot) == (2, 'back', 3)
