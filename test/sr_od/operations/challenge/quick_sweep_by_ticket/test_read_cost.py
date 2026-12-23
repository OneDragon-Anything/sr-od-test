"""``read_cost``(拉满读单次消耗)的测试(镜像 quick_sweep_by_ticket.py);
顶栏读数走严模式的端到端用例也在这里。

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
    _clicks_in_rect,
    _rect,
    _require_frames,
    _run,
    _stub_close_popup,
    _stub_cost_line,
    _stub_presence,
    _stub_read_times,
    _WatchedSweep,
)

from sr_od.interastral_peace_guide.power_resource_reader import ResourceBarReadings
from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket


@pytest.mark.parametrize('cost_read',
                         [(250, 24), (240, 47), pytest.param(None, id='one-word')],
                         ids=['power-mismatch', 'tickets-indivisible', 'one-word'])
def test_cost_mismatch_retries_then_unreadable(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch, cost_read: tuple[int, int] | None,
) -> None:
    """消耗行对账不过(开拓力总数对不上 / 券总数除不尽 / 整行读成一个词):
    重试用尽后关窗,按「读不到刷取消耗」成功返回。
    """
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
    _stub_read_times(monkeypatch, [24])
    _stub_cost_line(monkeypatch, [cost_read])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_UNREADABLE
    assert result.data == {'times': 0, 'tickets_left': None}
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_MAX)) >= 1
    # 第二轮起弹窗标题已在场:打开按钮只在第一轮点,不再重复点
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_SWEEP)) == 1


def test_top_bar_reads_strict_mode(
    test_context: SrTestContext,
) -> None:
    """券刷弹窗顶栏按严的模式读出三个数(券、后备、开拓力),端到端走真实识别。"""
    if not test_context.has_screen(*_POPUP_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_POPUP_FRAME[0]}/{_POPUP_FRAME[1]}.webp')
    frame = test_context.load_screen(*_POPUP_FRAME)
    readings = _read_top_bar(test_context, frame)
    assert readings is not None
    assert readings.ticket is not None
    assert readings.power is not None
    assert readings.reserve is not None
    assert readings.ticket > 0
    assert readings.power > 0


def _read_top_bar(test_context: SrTestContext,
                  frame) -> ResourceBarReadings | None:
    from sr_od.interastral_peace_guide.power_resource_reader import read_resource_bar
    return read_resource_bar(test_context, frame, '快速刷取弹窗', ticket_leading=True)
