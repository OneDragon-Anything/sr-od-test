"""``wait_result_timeout``(刷取超时收尾)的测试(镜像 quick_sweep_by_ticket.py)。

目录共用的帧名、打桩与设计约定出处见 harness.py。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import fast_sleep
from test.sr_od.operations.challenge.quick_sweep_by_ticket.harness import (
    _AREA_BTN_RESULT_CLOSE,
    _AREA_TITLE_SWEEP,
    _stub_close_popup,
    _WatchedSweep,
)

from one_dragon.base.operation.operation_round_result import OperationRoundResultEnum
from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket


def test_timeout_tail_accounts_when_result_popup_present(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超时收尾出路一:结果弹窗在,补记这个刷取轮的账后按「已记账」成功。"""
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    monkeypatch.setattr(
        QuickSweepByTicket, '_area_present',
        lambda self, screen, sn, an: (sn, an) == _AREA_BTN_RESULT_CLOSE)
    monkeypatch.setattr(QuickSweepByTicket, '_read_result_times', lambda self, screen: None)
    calls: list[tuple[int, int, int]] = []
    op._on_sweep_success = lambda t, p, tk: calls.append((t, p, tk))
    op._round_sweep_times = 2
    op._sweep_per_ticket = 1
    op._tickets_read = 5
    with fast_sleep(op):
        r = op.wait_result_timeout()
    assert r.result == OperationRoundResultEnum.SUCCESS
    assert r.status == '已记账'
    assert calls == [(2, 20, 2)]
    assert op.times == 2


def test_timeout_tail_closes_sweep_popup_and_fails(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超时收尾出路二:快刷弹窗在,关掉它并按「确认后一直没有结果」失败。"""
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    monkeypatch.setattr(
        QuickSweepByTicket, '_area_present',
        lambda self, screen, sn, an: (sn, an) == _AREA_TITLE_SWEEP)
    close_calls = _stub_close_popup(monkeypatch, {})
    with fast_sleep(op):
        r = op.wait_result_timeout()
    assert not r.is_success
    assert r.status == '确认后一直没有结果'
    assert close_calls == ['快速刷取弹窗']


def test_timeout_tail_gives_up_after_fifty_seconds(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超时收尾出路三:两个弹窗都不在,等满 10 轮(每轮 5 秒 = 50 秒)后
    按「刷取结果不明」失败;前 9 轮都是等待。
    """
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    monkeypatch.setattr(QuickSweepByTicket, '_area_present',
                        lambda self, screen, sn, an: False)
    with fast_sleep(op):
        for _ in range(9):
            r = op.wait_result_timeout()
            assert r.result == OperationRoundResultEnum.WAIT
        r = op.wait_result_timeout()
    assert not r.is_success
    assert r.status == '刷取结果不明'
