"""CwSelectProtagonist 契约测试(文件镜像 src cw_screen/cw_select_protagonist.py)。

锁的设计约定:
- 入口锚定 fail-closed:首节点限定 {货币战争-主角光环选择, 货币战争-备战-选择主角}
  集合;集合外显式失败零动作;变体态自动点「选择主角」钮进入,until 光环屏
  标题出现才算成;
- 拖拽源按前后台槽位下标寻址:坐标 = 画面档槽位 area 产点(含右半部抓取偏移),
  后台格数按对局状态 ``back_layout`` 选布局档——备战部署同口径;落点 = 中央主角槽中心;
- 下标越界 / 槽位档读不出 = 显式失败,禁回退到别的槽(抓错角色);非法行 / 下标构造期拒绝;
- 拖角色带显式拖拽时序(按下先停再移):不传 timing 时框架按下即移,拖拽会落空;
- 判效 = 画面证据(横幅文案三态 / 中央槽占用 / 光环标题消失 / 弹窗标记消失),
  不是机械发出即成功——判效帧序列 = 点卡前(横幅含「光环」)→ 选卡后
  (left_selected_slot_empty)→ 拖入后(nakexia_selected_left)→ 离开(prep);
- 四步顺序:入口锚定 → 点光环卡 → 拖角色入槽 → 确认(→ 替换弹窗仅弹出时点)。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import (
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.obs.cw_aura_select_obs import (
    read_preview_slot_points,
)
from sr_od.application.currency_war.operations.cw_screen.cw_select_protagonist import (
    CwSelectProtagonist,
)
from sr_od.application.currency_war.prep_actions import (
    TOOL_DRAG_PRESS_WAIT_S,
)

_AURA: str = '货币战争-主角光环选择'
_SELECT_HERO: str = '货币战争-备战-选择主角'
_POPUP: str = '货币战争-主角光环选择-替换确认'
_F_AURA: tuple[str, str] = (_AURA, 'default')
#: 双缺态帧(局 52 f24 实证帧入库;横幅 = 「尚未选择主角角色和光环」,中央槽空)。
_F_BOTH_UNSELECTED: tuple[str, str] = (_AURA, 'both_unselected')
#: 选卡后的帧(横幅 = 「尚未选择角色作为主角」,中央槽空)。
_F_CARD_SELECTED: tuple[str, str] = (_AURA, 'left_selected_slot_empty')
#: 拖入主角后的帧(中央槽占用,横幅消失)。
_F_SLOT_FILLED: tuple[str, str] = (_AURA, 'nakexia_selected_left')
_F_PREP: tuple[str, str] = ('货币战争-备战', 'deployed_2star')
_F_POPUP: tuple[str, str] = (_POPUP, 'nakexia_aura_keep')
_F_SELECT_HERO: tuple[str, str] = (_SELECT_HERO, '奇兽花园横幅-4只0of3')
_SIG = ChannelSig(family='obs', actor='test', mode='read')

#: 标准四段剧本:光环屏(点卡推进)→ 选卡态(拖拽推进)→ 入槽态(微距确认推进)
#: → 备战(终帧)。判效帧与各步判据一一对应。
_full_chain: list[dict] = [
    {'frame': _F_BOTH_UNSELECTED, 'exit': ('on_click_in', _AURA, '卡-左光环')},
    {'frame': _F_CARD_SELECTED, 'exit': ('on_action',)},
    {'frame': _F_SLOT_FILLED, 'exit': ('on_action',)},
    {'frame': _F_PREP},
]


def _require_frames(test_context: SrTestContext, *frames: tuple[str, str]) -> None:
    for screen_name, state in (frames or (_F_AURA,)):
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _run(test_context: SrTestContext, op: CwSelectProtagonist, ctrl: CwFixtureController,
         monkeypatch: pytest.MonkeyPatch, frames: list[dict] | None = None):
    """挂假控制器、喂帧、跑 op(跳过框架等待);返回执行结果。"""
    ctrl.set_phases(frames if frames is not None
                    else [{'frame': f} for f in [_F_AURA]])
    monkeypatch.setattr(test_context, 'controller', ctrl)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _char_drags(ctrl: CwFixtureController) -> list:
    """只取「拖角色入槽」的拖拽(起点非空且预览区 y<900;确认钮微距拖拽 y≈955 排除)。"""
    return [d for d in ctrl.recorded_drags
            if d[0] is not None and d[0][1] < 900]


def test_entry_anchor_fails_closed_on_wrong_screen(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """入口锚定 fail-closed:集合外画面(备战帧)显式失败,零点击零拖拽。"""
    _require_frames(test_context, _F_PREP)
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch,
                  [{'frame': _F_PREP}])
    assert not result.success and '不在选择主角画面' in (result.status or ''), \
        f'集合外画面应显式失败,实际 {result.status!r}'
    assert not ctrl.recorded_clicks and not ctrl.recorded_drags, \
        f'锚定失败不该发任何动作,实际 {ctrl.recorded_clicks!r} {ctrl.recorded_drags!r}'


def test_entry_anchor_routes_through_select_hero_variant(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """入口锚定含变体态:起点 = 备战-选择主角,先点「选择主角」钮进入光环屏
    (until 标题出现),再走完整四步链。"""
    _require_frames(test_context, _F_SELECT_HERO, *_full_chain_frames())
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch, [
        {'frame': _F_SELECT_HERO, 'exit': ('on_click_in', _SELECT_HERO, '按钮-选择主角')},
        *_full_chain,
    ])
    assert result.success, f'变体态进入后四步链应成功,实际 {result.status!r}'
    assert ctrl.click_hit_area(_SELECT_HERO, '按钮-选择主角'), \
        f'应先点变体态「选择主角」钮,实际 {ctrl.recorded_clicks!r}'


def _full_chain_frames() -> list[tuple[str, str]]:
    return [_F_BOTH_UNSELECTED, _F_CARD_SELECTED, _F_SLOT_FILLED, _F_PREP]


def test_drag_source_follows_slot_index_and_lands_on_center_slot(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """(front, 2):拖拽源 = 前排槽 2 的画面档产点,落点 = 中央主角槽中心;
    四步顺序 = 入口锚定 → 点光环卡 → 拖 → 微距确认。"""
    _require_frames(test_context, *_full_chain_frames())
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'right', 'front', 2)
    result = _run(test_context, op, ctrl, monkeypatch, [
        {'frame': _F_BOTH_UNSELECTED, 'exit': ('on_click_in', _AURA, '卡-右光环')},
        {'frame': _F_CARD_SELECTED, 'exit': ('on_action',)},
        {'frame': _F_SLOT_FILLED, 'exit': ('on_action',)},
        {'frame': _F_PREP},
    ])

    assert result.success, f'四步链应成功,实际 {result.status!r}'
    pts = read_preview_slot_points(test_context)
    assert pts is not None
    char_drags = _char_drags(ctrl)
    assert len(char_drags) >= 1, f'应有拖角色入槽的拖拽,实际 {ctrl.recorded_drags}'
    start, end = char_drags[0]
    assert start == pts['front'][1], f'拖拽源应为前排槽 2 产点 {pts["front"][1]},实际 {start}'
    slot = test_context.screen_loader.get_area(_AURA, '槽-中央主角槽').pc_rect
    assert end == (slot.center.x, slot.center.y), f'落点应为中央槽中心,实际 {end}'


def test_card_select_evidence_checks_banner_before_reclick(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """选卡判效先查后点:卡已选中(横幅无「光环」)时不再点卡(重复点可能反选),
    直接放行;判效证据 = 横幅文案。"""
    _require_frames(test_context, _F_CARD_SELECTED)
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch, [
        {'frame': _F_CARD_SELECTED, 'exit': ('on_action',)},
        {'frame': _F_SLOT_FILLED, 'exit': ('on_action',)},
        {'frame': _F_PREP},
    ])
    assert result.success, f'已选中态应跳过点卡直接放行,实际 {result.status!r}'
    assert not ctrl.click_hit_area(_AURA, '卡-左光环'), \
        f'已选中态不该再点光环卡,实际 {ctrl.recorded_clicks!r}'


def test_card_click_without_effect_fails_honestly(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点卡无画面证据(帧停留双缺态,横幅仍含「光环」)= 如实失败,不假成功。"""
    _require_frames(test_context, _F_BOTH_UNSELECTED)
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch, [{'frame': _F_BOTH_UNSELECTED}])
    assert not result.success and '点卡未生效' in (result.status or ''), \
        f'点卡判效不过应如实失败,实际 {result.status!r}'


def test_drag_without_slot_evidence_fails_honestly(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """拖后中央槽仍空(帧停留选卡态)= 判效不过,如实失败不假成功。"""
    _require_frames(test_context, _F_CARD_SELECTED)
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch, [
        {'frame': _F_CARD_SELECTED, 'exit': ('on_polls', 1)},
    ])
    assert not result.success and '中央主角槽仍空' in (result.status or ''), \
        f'拖拽判效不过应如实失败,实际 {result.status!r}'


def test_back_slot_index_uses_layout_from_game_state(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """(back, 7):无对局上下文 = 6 格基线 → 槽 7 越界,显式失败不回退;
    对局状态 back_layout=9 → 选 9 格档,拖拽源 = 后排槽 7 产点。"""
    from types import SimpleNamespace
    _require_frames(test_context, *_full_chain_frames())

    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    op = CwSelectProtagonist(test_context, 'left', 'back', 7)
    result = _run(test_context, op, ctrl, monkeypatch, [
        {'frame': _F_AURA, 'exit': ('on_click_in', _AURA, '卡-左光环')},
        {'frame': _F_CARD_SELECTED},
    ])
    assert not result.success and '越界' in (result.status or ''), \
        f'6 格基线下槽 7 应越界失败,实际 {result.status!r}'
    assert not _char_drags(ctrl), '越界不该发拖角色'

    session = SimpleNamespace()
    gs = game_state_of(session)
    gs.observe(gs.back_layout, 9, sig=_SIG)
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session, gs=gs), raising=False)
    ctrl2 = CwFixtureController(test_context)
    op2 = CwSelectProtagonist(test_context, 'left', 'back', 7)
    result2 = _run(test_context, op2, ctrl2, monkeypatch, _full_chain)
    assert result2.success, f'9 格档下槽 7 应成功,实际 {result2.status!r}'
    pts9 = read_preview_slot_points(test_context, 9)
    start, _ = _char_drags(ctrl2)[0]
    assert start == pts9['back'][6], f'拖拽源应为 9 格档后排槽 7 产点,实际 {start}'


def test_drag_timing_presses_then_waits_before_moving(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """拖拽时序:按下先停 TOOL_DRAG_PRESS_WAIT_S 再移(显式 DragTiming)。
    不传 timing 时框架是按下即移,游戏还没把角色拾起来,拖拽落空——
    这条锁住 op 必须带显式时序。"""
    _require_frames(test_context, *_full_chain_frames())
    ctrl = CwFixtureController(test_context)
    timings: list = []
    real_drag = ctrl.drag_to

    def _record(end, start=None, duration=0.5, *, timing=None):
        timings.append(timing)
        real_drag(end, start, duration, timing=timing)
    monkeypatch.setattr(ctrl, 'drag_to', _record)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch, _full_chain)
    assert result.success
    char_timing = [t for t in timings if t is not None and t.press_wait > 0]
    assert len(char_timing) == 1, f'拖角色应带显式时序(press_wait>0),实际 {timings!r}'
    assert char_timing[0].press_wait == TOOL_DRAG_PRESS_WAIT_S


def _popup_confirm(test_context: SrTestContext):
    return test_context.screen_loader.get_area(_POPUP, '按钮-确认').pc_rect.center


def test_replace_popup_confirmed_only_when_present(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """替换弹窗只有真弹出(确认后转场帧 = 弹窗)才点它的确认键,判效 =
    弹窗标记文案消失;无弹窗路径(直接回备战)零弹窗点击。"""
    _require_frames(test_context, *_full_chain_frames(), _F_POPUP)
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch,
                  _full_chain[:3] + [
                      {'frame': _F_POPUP, 'exit': ('on_click_in', _POPUP, '按钮-确认')},
                      {'frame': _F_PREP},
                  ])
    assert result.success, f'弹窗路径应成功,实际 {result.status!r}'
    target = _popup_confirm(test_context)
    hits = [c for c in ctrl.recorded_clicks
            if abs(c.x - target.x) <= 1 and abs(c.y - target.y) <= 1]
    assert len(hits) == 1, f'弹窗确认位应普通点击一次,实际 {ctrl.recorded_clicks!r}'
    assert not [d for d in ctrl.recorded_drags
                if abs(d[1][0] - target.x) <= 6 and abs(d[1][1] - target.y) <= 1], \
        '弹窗确认位不该用拖拽'


def test_no_popup_when_back_to_prep_directly(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """目标角色无光环:确认后直接回备战,零弹窗点击(旧契约「固定位置盲点」
    已废——判效认弹窗在场与否分流)。"""
    _require_frames(test_context, *_full_chain_frames())
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch, _full_chain)
    assert result.success, f'无弹窗路径应成功,实际 {result.status!r}'
    target = _popup_confirm(test_context)
    assert not [c for c in ctrl.recorded_clicks
                if abs(c.x - target.x) <= 1 and abs(c.y - target.y) <= 1], \
        f'无弹窗时不该点弹窗确认位,实际 {ctrl.recorded_clicks!r}'


def test_confirm_replace_false_leaves_popup_to_caller(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """confirm_replace=False:弹窗在场时本 op 不点它,如实报交调用方后结束。"""
    _require_frames(test_context, *_full_chain_frames(), _F_POPUP)
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1, confirm_replace=False)
    result = _run(test_context, op, ctrl, monkeypatch,
                  _full_chain[:3] + [{'frame': _F_POPUP}])
    assert result.success and '交调用方' in (result.status or ''), \
        f'参数关闭时弹窗应交调用方,实际 {result.status!r}'
    target = _popup_confirm(test_context)
    assert not [c for c in ctrl.recorded_clicks
                if abs(c.x - target.x) <= 1 and abs(c.y - target.y) <= 1], \
        '参数关闭时不该点弹窗确认位'


def test_invalid_args_rejected_at_construction(test_context: SrTestContext) -> None:
    """非法光环侧 / 非法行 / 下标 < 1 = 构造期 ValueError,不发任何动作。"""
    with pytest.raises(ValueError):
        CwSelectProtagonist(test_context, 'middle', 'front', 1)
    with pytest.raises(ValueError):
        CwSelectProtagonist(test_context, 'left', 'bench', 1)
    with pytest.raises(ValueError):
        CwSelectProtagonist(test_context, 'left', 'front', 0)
