"""梦境交织共舞 MCP 原语(CwDreamDanceSelect)测试(fixture harness 剧本)。

锁的设计约定(零 until 零判效,用户裁定):
- 构造:cx1/cy1 越界 → ValueError;cx2/cy2 只给一个 → ValueError;两点越界 → ValueError;
- 非本画面入口:round_fail 带画面名,零点击(模态误在他屏调用会点到别的东西);
- 本画面一点:点传入坐标 → 「按钮-确认选择」,固定等待,无 until;
- 本画面两点:点击序列 = 点 1 → 点 2 → 确认;data 带两点坐标。

演法 = 归档帧剧本,``fast_sleep`` 跳过框架等待与原语内固定等待;记录型 controller。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.operations.actions.cw_dream_dance_select import (
    CwDreamDanceSelect,
)

_SCREEN: str = '货币战争-备战-梦境交织共舞'
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'shop_closed')


class _RecordingController(FixtureController):
    """记录型 controller:mouse_move/click 顺序。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.events: list[tuple[str, tuple[int, int]]] = []

    def mouse_move(self, pos) -> None:
        self.events.append(('mouse_move', (int(pos.x), int(pos.y))))

    def click(self, pos=None, press_time: float = 0, pc_alt: bool = False,
              gamepad_key: str | None = None) -> bool:
        if pos is not None:
            self.events.append(('click', (int(pos.x), int(pos.y))))
        return FixtureController.click(self, pos, press_time=press_time,
                                       pc_alt=pc_alt, gamepad_key=gamepad_key)


def _run(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
         frame: tuple[str, str], op):
    ctrl = _RecordingController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute(), ctrl
    finally:
        reset_running_state(test_context, op)


def test_constructor_validation(test_context: SrTestContext) -> None:
    """构造校验:越界 / 只给 cx2 → ValueError(带范围说明)。"""
    with pytest.raises(ValueError, match='画面内'):
        CwDreamDanceSelect(test_context, cx1=-1, cy1=100)
    with pytest.raises(ValueError, match='画面内'):
        CwDreamDanceSelect(test_context, cx1=100, cy1=2000)
    with pytest.raises(ValueError, match='成对'):
        CwDreamDanceSelect(test_context, cx1=100, cy1=100, cx2=200)
    with pytest.raises(ValueError, match='成对'):
        CwDreamDanceSelect(test_context, cx1=100, cy1=100, cy2=200)
    with pytest.raises(ValueError, match='画面内'):
        CwDreamDanceSelect(test_context, cx1=100, cy1=100, cx2=200, cy2=5000)


def test_single_point_then_confirm(test_context: SrTestContext,
                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """本画面一点:点传入坐标 → 确认;data 带第一点坐标。"""
    result, ctrl = _run(test_context, monkeypatch, (_SCREEN, 'selected1'),
                        CwDreamDanceSelect(test_context, cx1=1164, cy1=357))
    assert result.success, result.status
    assert ctrl.events[:2] == [('mouse_move', (1164, 357)), ('click', (1164, 357))], ctrl.events
    assert len(ctrl.recorded_clicks) == 2, ctrl.recorded_clicks
    assert ctrl.click_hit_area(_SCREEN, '按钮-确认选择')
    assert result.data['cx1'] == 1164 and result.data['cy1'] == 357


def test_two_points_then_confirm(test_context: SrTestContext,
                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """本画面两点:点 1 → 点 2 → 确认;data 带两点坐标。"""
    result, ctrl = _run(test_context, monkeypatch, (_SCREEN, 'initial'),
                        CwDreamDanceSelect(test_context, cx1=927, cy1=357,
                                           cx2=1164, cy2=357))
    assert result.success, result.status
    assert ctrl.events[:4] == [
        ('mouse_move', (927, 357)), ('click', (927, 357)),
        ('mouse_move', (1164, 357)), ('click', (1164, 357)),
    ], ctrl.events
    assert len(ctrl.recorded_clicks) == 3, ctrl.recorded_clicks
    assert ctrl.click_hit_area(_SCREEN, '按钮-确认选择')
    assert (result.data['cx2'], result.data['cy2']) == (1164, 357)


def test_wrong_screen_named_fail_zero_click(test_context: SrTestContext,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """非本画面入口(模态防误点守卫):round_fail 带画面名,零点击。"""
    result, ctrl = _run(test_context, monkeypatch, _PREP_FRAME,
                        CwDreamDanceSelect(test_context, cx1=100, cy1=100))
    assert not result.success and '不在梦境交织共舞画面' in result.status, result.status
    assert ctrl.recorded_clicks == []
