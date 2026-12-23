"""节点抛异常走「出错就关窗」(``close_on_error``)的测试(镜像 quick_sweep_by_ticket.py)。

目录共用的帧名、打桩与设计约定出处见 harness.py。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController
from test.sr_od.operations.challenge.quick_sweep_by_ticket.harness import (
    _AREA_BTN_MAX,
    _AREA_BTN_SWEEP,
    _AREA_SWEEP_TEXT,
    _AREA_TITLE_SWEEP,
    _PANEL_FRAME,
    _POPUP_FRAME,
    _require_frames,
    _run,
    _stub_close_popup,
    _stub_presence,
    _WatchedSweep,
)

from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket


def test_node_exception_goes_to_error_close(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """节点抛异常:走失败方向的边到「出错就关窗」,按出错的节点报「读不到刷取消耗」。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
    })
    _stub_close_popup(monkeypatch, {})

    def boom(self, screen) -> int | None:
        raise RuntimeError('读数炸了')

    monkeypatch.setattr(QuickSweepByTicket, '_read_times', boom)
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_UNREADABLE
    assert result.data == {'times': 0, 'tickets_left': None}
