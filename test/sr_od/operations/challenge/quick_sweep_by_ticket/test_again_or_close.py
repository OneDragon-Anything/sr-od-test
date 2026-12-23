"""``again_or_close``(再来一次或关闭)的测试(镜像 quick_sweep_by_ticket.py)。

目录共用的帧名、打桩与设计约定出处见 harness.py。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController
from test.sr_od.operations.challenge.quick_sweep_by_ticket.harness import (
    _AREA_BTN_CONFIRM,
    _AREA_BTN_MAX,
    _AREA_BTN_RESULT_AGAIN,
    _AREA_BTN_RESULT_CLOSE,
    _AREA_BTN_SWEEP,
    _AREA_SWEEP_TEXT,
    _AREA_TITLE_RESULT,
    _AREA_TITLE_SWEEP,
    _PANEL_FRAME,
    _POPUP_FRAME,
    _clicks_in_rect,
    _rect,
    _require_frames,
    _run,
    _stub_cost_line,
    _stub_find_and_click,
    _stub_presence,
    _stub_read_times,
    _stub_top_bar,
    _WatchedSweep,
)

from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket


def test_round_limit_returns_finished(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """刷取轮数到兜底上限(剩余次数 ÷ 每轮上限向上取整 + 2)按「刷完」成功返回,
    已刷到的次数照常记了账;这个剧本里「再来一次」一次都没点(每轮标题直接在)。
    """
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_CONFIRM)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (3, *_AREA_TITLE_SWEEP): True,
        (3, *_AREA_BTN_RESULT_CLOSE): True,
    })
    _stub_read_times(monkeypatch, [24, 1, 1] * 4)
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(10, 0, 100)])
    _stub_find_and_click(monkeypatch, {_AREA_BTN_RESULT_AGAIN[1], _AREA_BTN_RESULT_CLOSE[1]})
    calls: list[tuple[int, int, int]] = []
    op = _WatchedSweep(test_context, unit_power=10, max_times=24,
                       on_sweep_success=lambda t, p, tk: calls.append((t, p, tk)))
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_FINISHED
    assert result.data == {'times': 4, 'tickets_left': 96}
    assert calls == [(1, 10, 1)] * 4
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_AGAIN)) == 0
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_CLOSE)) == 0


def test_close_never_back_to_panel_fails(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点关闭后 4 个识别轮次结果弹窗标题还在:按「关闭后没回到面板」失败,关闭只点一次。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (2, *_AREA_BTN_RESULT_CLOSE): True,
        (2, *_AREA_TITLE_RESULT): True,
    })
    _stub_read_times(monkeypatch, [24, 1, 1])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(10, 0, 100)])
    _stub_find_and_click(monkeypatch, {_AREA_BTN_RESULT_CLOSE[1]})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '关闭后没回到面板'
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_CLOSE)) == 1
