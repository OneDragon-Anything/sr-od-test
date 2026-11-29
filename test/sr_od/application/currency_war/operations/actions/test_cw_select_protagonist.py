"""CwSelectProtagonist 契约测试(文件镜像 src actions/cw_select_protagonist.py)。

锁的设计约定:
- 拖拽源按前后台槽位下标寻址:坐标 = 画面档槽位 area 产点(含右半部抓取偏移),
  后台格数按对局状态 ``back_layout`` 选布局档——备战部署同口径;落点 = 中央主角槽中心;
- 下标越界 / 槽位档读不出 = 显式失败,禁回退到别的槽(抓错角色);非法行 / 下标构造期拒绝;
- 拖角色带显式拖拽时序(按下先停再移):不传 timing 时框架按下即移,拖拽会落空;
- 三步顺序:点光环卡 → 拖角色入槽 → 微距确认。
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
from sr_od.application.currency_war.operations.actions.cw_select_protagonist import (
    CwSelectProtagonist,
)
from sr_od.application.currency_war.obs.cw_aura_select_obs import (
    read_preview_slot_points,
)
from sr_od.application.currency_war.prep_actions import (
    TOOL_DRAG_PRESS_WAIT_S,
)

_AURA: str = '货币战争-主角光环选择'
_F_AURA: tuple[str, str] = (_AURA, 'default')
_SIG = ChannelSig(family='obs', actor='test', mode='read')


def _require_frame(test_context: SrTestContext) -> None:
    if not test_context.has_screen(*_F_AURA):
        pytest.skip(f'存档截图缺失:screens/{_F_AURA[0]}/{_F_AURA[1]}.webp')


def _run(test_context: SrTestContext, op: CwSelectProtagonist, ctrl: CwFixtureController,
         monkeypatch: pytest.MonkeyPatch, frames: list[tuple[str, str]] | None = None):
    """挂假控制器、喂帧、跑 op(跳过框架等待);返回执行结果。"""
    if frames:
        ctrl.set_phases([{'frame': f} for f in frames])
    monkeypatch.setattr(test_context, 'controller', ctrl)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def test_drag_source_follows_slot_index_and_lands_on_center_slot(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """(front, 2):拖拽源 = 前排槽 2 的画面档产点,落点 = 中央主角槽中心;
    三步顺序 = 点光环卡 → 拖 → 微距确认。"""
    _require_frame(test_context)
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'right', 'front', 2)
    result = _run(test_context, op, ctrl, monkeypatch, [_F_AURA])

    assert result.success, f'三步链应成功,实际 {result.status!r}'
    pts = read_preview_slot_points(test_context)
    assert pts is not None
    # 记录的拖拽:[0] = 点光环卡前可能无拖;拖角色 = 唯一一条起点非空的 drag_to
    char_drags = [d for d in ctrl.recorded_drags
                  if d[0] is not None and d[0][1] < 900]
    assert len(char_drags) >= 1, f'应有拖角色入槽的拖拽,实际 {ctrl.recorded_drags}'
    start, end = char_drags[0]
    assert start == pts['front'][1], f'拖拽源应为前排槽 2 产点 {pts["front"][1]},实际 {start}'
    slot = test_context.screen_loader.get_area(_AURA, '槽-中央主角槽').pc_rect
    assert end == (slot.center.x, slot.center.y), f'落点应为中央槽中心,实际 {end}'


def test_back_slot_index_uses_layout_from_game_state(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """(back, 7):无对局上下文 = 6 格基线 → 槽 7 越界,显式失败不回退;
    对局状态 back_layout=9 → 选 9 格档,拖拽源 = 后排槽 7 产点。"""
    from types import SimpleNamespace
    _require_frame(test_context)

    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    op = CwSelectProtagonist(test_context, 'left', 'back', 7)
    result = _run(test_context, op, ctrl, monkeypatch, [_F_AURA])
    assert not result.success and '越界' in (result.status or ''), \
        f'6 格基线下槽 7 应越界失败,实际 {result.status!r}'
    assert not [d for d in ctrl.recorded_drags
                if d[0] is not None and d[0][1] < 900], '越界不该发拖角色'

    session = SimpleNamespace()
    gs = game_state_of(session)
    gs.observe(gs.back_layout, 9, sig=_SIG)
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session, gs=gs), raising=False)
    ctrl2 = CwFixtureController(test_context)
    op2 = CwSelectProtagonist(test_context, 'left', 'back', 7)
    result2 = _run(test_context, op2, ctrl2, monkeypatch, [_F_AURA])
    assert result2.success, f'9 格档下槽 7 应成功,实际 {result2.status!r}'
    pts9 = read_preview_slot_points(test_context, 9)
    start, _ = [d for d in ctrl2.recorded_drags
                if d[0] is not None and d[0][1] < 900][0]
    assert start == pts9['back'][6], f'拖拽源应为 9 格档后排槽 7 产点,实际 {start}'


def test_drag_timing_presses_then_waits_before_moving(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """拖拽时序:按下先停 TOOL_DRAG_PRESS_WAIT_S 再移(显式 DragTiming)。
    不传 timing 时框架是按下即移,游戏还没把角色拾起来,拖拽落空——
    这条锁住 op 必须带显式时序。"""
    _require_frame(test_context)
    ctrl = CwFixtureController(test_context)
    timings: list = []
    real_drag = ctrl.drag_to

    def _record(end, start=None, duration=0.5, *, timing=None):
        timings.append(timing)
        real_drag(end, start, duration, timing=timing)
    monkeypatch.setattr(ctrl, 'drag_to', _record)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch, [_F_AURA])
    assert result.success
    char_timing = [t for t in timings if t is not None and t.press_wait > 0]
    assert len(char_timing) == 1, f'拖角色应带显式时序(press_wait>0),实际 {timings!r}'
    assert char_timing[0].press_wait == TOOL_DRAG_PRESS_WAIT_S


def _popup_confirm(test_context: SrTestContext):
    return test_context.screen_loader.get_area(
        '货币战争-主角光环选择-替换确认', '按钮-确认').pc_rect.center


def test_confirm_replace_clicks_fixed_position_by_default(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """第四步缺省开:确认后对替换弹窗的确认键位置普通点击一次(不识别弹窗在不在,
    固定位置;弹窗没出来时该位置是备战角色卡,普通点击无害——不是拖拽)。"""
    _require_frame(test_context)
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1)
    result = _run(test_context, op, ctrl, monkeypatch, [_F_AURA])
    assert result.success
    target = _popup_confirm(test_context)
    hits = [c for c in ctrl.recorded_clicks
            if abs(c.x - target.x) <= 1 and abs(c.y - target.y) <= 1]
    assert len(hits) == 1, f'应普通点击一次弹窗确认位,实际 {ctrl.recorded_clicks!r}'
    assert not [d for d in ctrl.recorded_drags
                if abs(d[1][0] - target.x) <= 6 and abs(d[1][1] - target.y) <= 1], \
        '弹窗确认位不该用拖拽'


def test_confirm_replace_false_skips_step_four(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """confirm_replace=False:第四步跳过,弹窗确认位零点击(调用方自己处置弹窗)。"""
    _require_frame(test_context)
    ctrl = CwFixtureController(test_context)
    op = CwSelectProtagonist(test_context, 'left', 'front', 1, confirm_replace=False)
    result = _run(test_context, op, ctrl, monkeypatch, [_F_AURA])
    assert result.success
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
