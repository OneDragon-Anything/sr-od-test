"""``set_times``(设次数)的测试(镜像 quick_sweep_by_ticket.py)。

目录共用的帧名、打桩与设计约定出处见 harness.py。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController
from test.sr_od.operations.challenge.quick_sweep_by_ticket.harness import (
    _AREA_BTN_CONFIRM,
    _AREA_BTN_MAX,
    _AREA_BTN_MINUS,
    _AREA_BTN_SWEEP,
    _AREA_SWEEP_TEXT,
    _AREA_TITLE_RESTORE,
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
    _stub_top_bar,
    _WatchedSweep,
)

from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket


@pytest.mark.parametrize('max_times, tickets, power, expect_n, expect_minus_clicks',
                         [(10, 3, 300, 3, 21),
                          (10, 100, 30, 3, 21),
                          (2, 100, 300, 2, 22),
                          (100, 100, 300, 24, 0)],
                         ids=['by-tickets', 'by-power', 'by-plan', 'by-slider-max'])
def test_times_capped_and_confirmed(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch, max_times: int, tickets: int, power: int,
    expect_n: int, expect_minus_clicks: int,
) -> None:
    """次数被券 / 被开拓力 / 被计划 / 被滑条上限各卡一次:设到对应值后确认,
    确认后被「开拓力补充」拦下收尾(成功结束,便于断言)。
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
        (2, *_AREA_TITLE_RESTORE): True,
    })
    _stub_read_times(monkeypatch, [24, 24, expect_n])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(power, 0, tickets)])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=max_times)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_POWER_SHORT
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_MINUS)) == expect_minus_clicks
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_CONFIRM)) == 1


def test_no_tickets_closes_and_returns_no_tickets(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """券数不够一次(n=0):关窗并按「券不够」成功返回,tickets_left 是读到的券数。"""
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
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(300, 0, 0)])
    close_calls = _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_NO_TICKETS
    assert result.data == {'times': 0, 'tickets_left': 0}
    assert close_calls == ['快速刷取弹窗']


def test_no_power_closes_and_returns_power_short(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开拓力不够一次且不允许后备(n=0):关窗并按「开拓力不够」成功返回。"""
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
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(5, 0, 10)])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_POWER_SHORT
    assert result.data == {'times': 0, 'tickets_left': 10}


def test_cannot_close_reports_blocked(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """n=0 时弹窗关不掉:失败边的去向「出错就关窗」也关不掉,由它报「拦路的弹窗关不掉」。"""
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
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(300, 0, 0)])
    close_calls = _stub_close_popup(monkeypatch, {'快速刷取弹窗': [False, False]})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '拦路的弹窗关不掉'
    assert close_calls == ['快速刷取弹窗', '开拓力补充弹窗', '快速刷取弹窗']


def test_times_not_settable_returns_times_not_set(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """复读的次数一直不等于目标:重试用尽后关窗,按「次数设不上」成功返回。"""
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
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(300, 0, 100)])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_TIMES_NOT_SET
    assert result.data == {'times': 0, 'tickets_left': 100}


def test_retry_rereads_current_times(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第一次读偏大(10)、重试那一轮现读(3)再点减号:总减号次数 8+1=9,
    证明重试按现读续减、不按第一次的数续减。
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
        (2, *_AREA_TITLE_RESTORE): True,
    })
    _stub_read_times(monkeypatch, [24, 10, 3, 3, 2])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(300, 0, 100)])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=2)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_POWER_SHORT
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_MINUS)) == 9
