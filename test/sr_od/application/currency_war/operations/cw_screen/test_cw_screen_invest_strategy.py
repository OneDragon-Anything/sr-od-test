"""投资策略画面 op 的观察节点测试(镜像 cw_screen_invest_strategy.py)。

锁的设计约定:画面刚淡入、标志还找不到时等一下重找(有次数上限,超了这一轮重试,不调读法);标志找到了
调底层函数一次,读数和写状态都在它里面,画面 op 自己不再多上报一遍;一张卡名都没读到时决策节点按
「候选读缺」显式失败,不问策略、不点。

演法 = 直调节点:标志探测、截图、可中断睡眠都换成桩,底层函数换成记录桩。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_screen_report.invest_strategy import (
    CwScreenInvestStrategyObs,
)
from sr_od.application.currency_war.obs.cw_invest_strategy_obs import (
    InvestStrategyFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_strategy as op_mod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_strategy import (
    CwScreenInvestStrategy,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_strategy_observer import (
    InvestStrategyObservation,
)

_OPTIONS = [('固定理财', 460, 489), ('退化', 960, 489), ('爆晶矿•金', 1459, 489)]
_SLOTS = [(1, 477, 855), (1, 976, 855), (1, 1474, 855)]
_SHOT = object()


@pytest.fixture
def ledger(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """假控制器 + 截图和可中断睡眠换成桩 + 没有对局上下文;返回记录桩的账本(标志探测、读、上报的先后)。"""
    monkeypatch.setattr(test_context, 'controller', FixtureController(test_context))
    monkeypatch.setattr(CwScreenInvestStrategy, 'screenshot', lambda self: _SHOT)
    monkeypatch.setattr(CwScreenInvestStrategy, '_interruptible_sleep',
                        lambda self, seconds: None)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    return []


def _anchor(hit: bool) -> SimpleNamespace:
    return SimpleNamespace(is_success=hit)


def _install_bottom(monkeypatch: pytest.MonkeyPatch, ledger: list[str], **overrides) -> None:
    """把底层函数换成记录桩:记一笔「读」,交回一份观察载体(卡名读没读到由 ``overrides`` 定)。"""
    values = {'options': list(_OPTIONS), 'refresh_counts': list(_SLOTS), 'refresh_slots': list(_SLOTS)}
    values.update(overrides)
    reading = InvestStrategyFrameReading(**values)

    def fake(ctx, screen, *, session):
        ledger.append('读')
        return InvestStrategyObservation(
            reading=reading,
            invest_strategy=CwScreenInvestStrategyObs(
                entry_ok=True, options=list(reading.options),
                refresh_slots=list(reading.refresh_slots)))

    monkeypatch.setattr(op_mod, 'observe_invest_strategy_screen', fake)


def test_observe_waits_for_anchor_then_reads_once(ledger: list[str], test_context: SrTestContext,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """标志头两次找不到、第三次找到:每次重找都重新截图,找到以后调底层函数一次,载荷挂到 op 上。"""
    probes = iter([_anchor(False), _anchor(False), _anchor(True), _anchor(True)])
    monkeypatch.setattr(CwScreenInvestStrategy, 'round_by_find_area',
                        lambda self, *a, **k: ledger.append('探') or next(probes))
    _install_bottom(monkeypatch, ledger)
    op = CwScreenInvestStrategy(test_context)

    with fast_sleep(op):
        assert op.observe().is_success

    assert ledger == ['探', '探', '探', '读']
    assert op._obs.options == _OPTIONS and op._obs.refresh_slots == _SLOTS


def test_observe_gives_up_when_anchor_never_appears(ledger: list[str],
                                                    test_context: SrTestContext,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """标志一直找不到:重找到次数上限为止,这一轮按「画面还没稳住」重试,不调底层函数,不挂载荷。"""
    monkeypatch.setattr(CwScreenInvestStrategy, 'round_by_find_area',
                        lambda self, *a, **k: ledger.append('探') or _anchor(False))
    _install_bottom(monkeypatch, ledger)
    op = CwScreenInvestStrategy(test_context)

    with fast_sleep(op):
        result = op.observe()

    assert not result.is_success and '重试' in result.status
    assert '读' not in ledger
    assert ledger.count('探') == 1 + CwScreenInvestStrategy.ENTRY_REPROBE_TIMES
    assert op._obs is None


def test_empty_options_fail_before_asking_strategy(ledger: list[str],
                                                   test_context: SrTestContext,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡名都没读到:决策节点显式失败,不问策略、不点击(没有对局上下文,问了就会报错)。"""
    monkeypatch.setattr(op_mod, 'CurrencyWarConfig',
                        lambda idx: SimpleNamespace(strategy_forbid=[]))
    op = CwScreenInvestStrategy(test_context)
    op._obs = CwScreenInvestStrategyObs(entry_ok=True, options=[])

    with fast_sleep(op):
        result = op.act()

    assert not result.is_success and '读缺' in result.status
