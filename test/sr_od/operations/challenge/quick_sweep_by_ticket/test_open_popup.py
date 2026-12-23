"""``open_popup``(打开刷取弹窗)的测试(镜像 quick_sweep_by_ticket.py)。

目录共用的帧名、打桩与设计约定出处见 harness.py。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController
from test.sr_od.operations.challenge.quick_sweep_by_ticket.harness import (
    _AREA_BTN_SWEEP,
    _AREA_SWEEP_TEXT,
    _PANEL_FRAME,
    _POPUP_FRAME,
    _clicks_in_rect,
    _rect,
    _require_frames,
    _run,
    _stub_close_popup,
    _stub_presence,
    _WatchedSweep,
)

from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket


def test_popup_never_opens_closes_and_returns_dialog_not_open(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点了按钮 4 个识别轮次标题没出现:关窗并按「弹窗没打开」成功返回,按钮只点过一次。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {(0, *_AREA_SWEEP_TEXT): True})
    close_calls = _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_DIALOG_NOT_OPEN
    assert result.data == {'times': 0, 'tickets_left': None}
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_SWEEP)) == 1
    assert close_calls == ['开拓力补充弹窗', '快速刷取弹窗']
