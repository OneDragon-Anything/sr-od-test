"""``check_entry``(入口判定)的测试(镜像 quick_sweep_by_ticket.py)。

目录共用的帧名、打桩与设计约定出处见 harness.py。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController
from test.sr_od.operations.challenge.quick_sweep_by_ticket.harness import (
    _PANEL_FRAME,
    _TEAM_FRAME,
    _require_frames,
    _run,
    _stub_presence,
    _WatchedSweep,
)

from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket


def test_entry_not_on_panel_fails(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> None:
    """编队帧认不出挑战副本:按「不在挑战副本面板」失败,不点任何东西。"""
    _require_frames(test_context, [_TEAM_FRAME])
    fixture_controller.set_phases([{'frame': _TEAM_FRAME}])
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '不在挑战副本面板'
    assert fixture_controller.recorded_clicks == []


def test_no_fast_sweep_text_returns_not_supported(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """面板上没有「快速刷取」文字:按「该副本没有快速刷取」成功返回,不点任何按钮。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME}])
    _stub_presence(monkeypatch, fixture_controller, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_NOT_SUPPORTED
    assert result.data == {'times': 0, 'tickets_left': None}
    assert fixture_controller.recorded_clicks == []
