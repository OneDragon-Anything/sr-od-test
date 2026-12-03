"""机心巧匠改装 MCP 原语(CwMachinistModuleSelect)测试(fixture harness 剧本)。

锁的设计约定(零 until 零判效,用户裁定):
- 构造:cx/cy 越界 → ValueError(带范围说明);
- 非本画面入口:round_fail 带画面名,零点击(模态误在他屏调用会点到别的东西);
- 本画面:点传入坐标 → 固定等待 → 「按钮-确认选择」,无 until;data 带坐标。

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

from sr_od.application.currency_war.operations.actions.cw_machinist_module_select import (
    CwMachinistModuleSelect,
)

_SCREEN: str = '货币战争-备战-机心巧匠改装'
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
    """构造校验:越界 → ValueError(带范围说明)。"""
    with pytest.raises(ValueError, match='画面内'):
        CwMachinistModuleSelect(test_context, cx=-1, cy=100)
    with pytest.raises(ValueError, match='画面内'):
        CwMachinistModuleSelect(test_context, cx=100, cy=2000)


def test_pick_then_confirm(test_context: SrTestContext,
                           monkeypatch: pytest.MonkeyPatch) -> None:
    """本画面:点传入坐标 → 确认;data 带坐标(读完即用的 extras cx/cy)。"""
    result, ctrl = _run(test_context, monkeypatch, (_SCREEN, '四卡-未选'),
                        CwMachinistModuleSelect(test_context, cx=810, cy=374))
    assert result.success, result.status
    assert ctrl.events[:2] == [('mouse_move', (810, 374)), ('click', (810, 374))], \
        ctrl.events
    assert len(ctrl.recorded_clicks) == 2, ctrl.recorded_clicks
    assert ctrl.click_hit_area(_SCREEN, '按钮-确认选择')
    assert result.data == {'cx': 810, 'cy': 374}


def test_wrong_screen_named_fail_zero_click(test_context: SrTestContext,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """非本画面入口(模态防误点守卫):round_fail 带画面名,零点击。"""
    result, ctrl = _run(test_context, monkeypatch, _PREP_FRAME,
                        CwMachinistModuleSelect(test_context, cx=100, cy=100))
    assert not result.success and '不在机心巧匠改装画面' in result.status, result.status
    assert ctrl.recorded_clicks == []
