"""``wait_result``(等结果)与整轮记账的测试(镜像 quick_sweep_by_ticket.py)。

目录共用的帧名、打桩与设计约定出处见 harness.py。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep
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

from one_dragon.base.operation.operation_round_result import OperationRoundResultEnum
from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket


def test_wait_result_counts_rounds_before_reconfirm(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """白盒:确认后弹窗还在,前 10 个识别轮次只等不重发,第 10 轮才重发一次。"""
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    monkeypatch.setattr(
        QuickSweepByTicket, '_area_present',
        lambda self, screen, sn, an: (sn, an) == _AREA_TITLE_SWEEP)
    with fast_sleep(op):
        for _ in range(9):
            r = op.wait_result()
            assert r.result == OperationRoundResultEnum.WAIT
        r = op.wait_result()
    assert r.result == OperationRoundResultEnum.SUCCESS
    assert r.status == '重发确认'
    assert op._reconfirm_count == 1


def test_two_rounds_then_close(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """连刷两个刷取轮后关闭:记账每轮交回调一次,第二轮「再来一次」只点了一次,
    关闭后以结果弹窗自己的标题消失才算「刷完」。
    """
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_CONFIRM)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_RESULT_AGAIN)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_CONFIRM)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_RESULT_CLOSE)},
        {'frame': _PANEL_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (3, *_AREA_BTN_RESULT_CLOSE): True,
        (3, *_AREA_TITLE_RESULT): True,
        (4, *_AREA_TITLE_SWEEP): True,
        (4, *_AREA_BTN_RESULT_CLOSE): True,
        (5, *_AREA_BTN_RESULT_CLOSE): True,
        (5, *_AREA_TITLE_RESULT): True,
    })
    _stub_read_times(monkeypatch, [1, 1, 1, 1, 1, 1])
    _stub_cost_line(monkeypatch, [(10, 1)])
    _stub_top_bar(monkeypatch, [(300, 0, 2)])
    _stub_find_and_click(monkeypatch, {_AREA_BTN_RESULT_AGAIN[1], _AREA_BTN_RESULT_CLOSE[1]})
    calls: list[tuple[int, int, int]] = []
    op = _WatchedSweep(test_context, unit_power=10, max_times=2,
                       on_sweep_success=lambda t, p, tk: calls.append((t, p, tk)))
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_FINISHED
    assert result.data == {'times': 2, 'tickets_left': 0}
    assert calls == [(1, 10, 1), (1, 10, 1)]
    assert op.times == 2
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_AGAIN)) == 1
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_CLOSE)) == 1


def test_result_times_mismatch_accounts_set_times(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """白盒:结果弹窗读数与设的次数不一致时,只存截图写日志,记账仍按自己设的次数
    (出处 = quick_sweep_by_ticket.py ``_account_round`` 的交叉核对分支)。
    """
    op = _WatchedSweep(test_context, unit_power=10, max_times=3)
    monkeypatch.setattr(
        QuickSweepByTicket, '_area_present',
        lambda self, screen, sn, an: (sn, an) == _AREA_BTN_RESULT_CLOSE)
    monkeypatch.setattr(QuickSweepByTicket, '_read_result_times', lambda self, screen: 1)
    calls: list[tuple[int, int, int]] = []
    op._on_sweep_success = lambda t, p, tk: calls.append((t, p, tk))
    op._round_sweep_times = 3
    op._sweep_per_ticket = 1
    with fast_sleep(op):
        r = op.wait_result()
    assert r.result == OperationRoundResultEnum.SUCCESS
    assert r.status == '已记账'
    assert calls == [(3, 30, 3)]
    assert op.times == 3
