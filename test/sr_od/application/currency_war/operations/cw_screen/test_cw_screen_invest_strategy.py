"""投资策略画面 op 的观察节点测试(镜像 cw_screen_invest_strategy.py)。

锁的设计约定:画面刚淡入、标志还找不到时等一下重找(有次数上限,超了这一轮重试,不调读法);标志找到了
调底层函数一次,读数和写状态都在它里面,画面 op 自己不另上报;名单里有认不出的格时这一轮失败(读到的载荷
不挂到 op 上,交回重读);画面档缺卡名带或卡区(配置问题)时同样失败;名单干净时载荷挂到 op 上;一张卡名都
没读到(缺档)时决策节点按「候选读缺」显式失败,不问策略、不点;观察节点接到真正的底层函数上,读完状态
容器里就是这一帧的读数。

演法 = 直调节点:标志探测、截图、可中断睡眠都换成桩,底层函数换成记录桩(接线那条只换读法)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SLOT_EXACT,
    SLOT_UNKNOWN,
    SlotResolve,
)
from sr_od.application.currency_war.kernel.cw_screen_report.invest_strategy import (
    CwScreenInvestStrategyObs,
)
from sr_od.application.currency_war.obs.cw_invest_strategy_obs import (
    InvestStrategyFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_strategy as op_mod,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_strategy_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_strategy import (
    CwScreenInvestStrategy,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_strategy_observer import (
    InvestStrategyObservation,
)

_CANON_NAMES = ['固定理财', '退化', '爆晶矿·金']
_CLICK_X = [460, 960, 1459]
_SLOTS = [(1, 477, 855), (1, 976, 855), (1, 1474, 855)]
_BAND_Y = 480
_SHOT = object()


@pytest.fixture
def ledger(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """假控制器 + 截图和可中断睡眠换成桩 + 没有对局上下文;返回记录桩的账本(标志探测、读的先后)。"""
    monkeypatch.setattr(test_context, 'controller', FixtureController(test_context))
    monkeypatch.setattr(CwScreenInvestStrategy, 'screenshot', lambda self: _SHOT)
    monkeypatch.setattr(CwScreenInvestStrategy, '_interruptible_sleep',
                        lambda self, seconds: None)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    return []


def _anchor(hit: bool) -> SimpleNamespace:
    return SimpleNamespace(is_success=hit)


def _resolved(canon_tiers: list[tuple[str, str]],
              raws: list[str] | None = None) -> list[SlotResolve]:
    """按 (规范名, 档位) 造逐格归一结果;``raws`` 缺省取规范名当原文。"""
    out = []
    for i, (canon, tier) in enumerate(canon_tiers):
        raw = raws[i] if raws else canon
        out.append(SlotResolve(canon=canon, tier=tier,
                               raw='' if tier == SLOT_UNKNOWN and raw == canon else raw))
    return out


def _reading(**overrides) -> InvestStrategyFrameReading:
    """一份投资策略读数(三张卡都在名单里);``overrides`` 换掉其中几项。"""
    values = {'resolved': _resolved([(n, SLOT_EXACT) for n in _CANON_NAMES]),
              'click_x': list(_CLICK_X),
              'refresh_counts': list(_SLOTS), 'refresh_slots': list(_SLOTS)}
    values.update(overrides)
    return InvestStrategyFrameReading(**values)


def _install_bottom(monkeypatch: pytest.MonkeyPatch, ledger: list[str],
                    **overrides) -> None:
    """把底层函数换成记录桩:记一笔「读」,交回一份观察载体(名单里有没有认不出的格由 ``overrides`` 定;
    载体的 ``names_unlisted`` 是真实现的属性,按载荷名单里的标记现算)。"""
    reading = _reading(**overrides)

    def fake(ctx, screen, *, session):
        ledger.append('读')
        obs = InvestStrategyObservation(reading=reading)
        if reading.resolved:
            obs.invest_strategy = CwScreenInvestStrategyObs(
                entry_ok=True,
                options=[(r.canon, x, _BAND_Y)
                         for r, x in zip(reading.resolved, reading.click_x, strict=True)],
                refresh_slots=list(reading.refresh_slots))
        return obs

    monkeypatch.setattr(op_mod, 'observe_invest_strategy_screen', fake)


def test_observe_waits_for_anchor_then_reads_once(ledger: list[str], test_context: SrTestContext,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """标志头两次找不到、第三次找到:每次重找都重新截图,找到以后调底层函数一次,载荷(逐格名单)挂到 op 上。"""
    probes = iter([_anchor(False), _anchor(False), _anchor(True), _anchor(True)])
    monkeypatch.setattr(CwScreenInvestStrategy, 'round_by_find_area',
                        lambda self, *a, **k: ledger.append('探') or next(probes))
    _install_bottom(monkeypatch, ledger)
    op = CwScreenInvestStrategy(test_context)

    with fast_sleep(op):
        assert op.observe().is_success

    assert ledger == ['探', '探', '探', '读']
    assert op._obs.options == [(n, x, _BAND_Y)
                               for n, x in zip(_CANON_NAMES, _CLICK_X, strict=True)]
    assert op._obs.refresh_slots == _SLOTS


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


def test_observe_unlisted_names_fail_without_keeping_payload(
        ledger: list[str], test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """名单里有认不出的格:这一轮失败(名单已带标记写进状态),载荷不挂到 op 上(下一轮重新读屏)。"""
    monkeypatch.setattr(CwScreenInvestStrategy, 'round_by_find_area',
                        lambda self, *a, **k: _anchor(True))
    _install_bottom(monkeypatch, ledger,
                    resolved=_resolved([('固定理财', SLOT_EXACT),
                                        (CANDIDATE_UNKNOWN, SLOT_UNKNOWN),
                                        ('爆晶矿·金', SLOT_EXACT)]))
    op = CwScreenInvestStrategy(test_context)

    with fast_sleep(op):
        result = op.observe()

    assert not result.is_success and '认不出的格' in result.status
    assert ledger == ['读'] and op._obs is None


def test_observe_missing_areas_fail_with_config_reason(
        ledger: list[str], test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """画面档缺卡名带或卡区(配置问题):底层函数交回载荷为空的载体,这一轮失败,载荷不挂。"""
    monkeypatch.setattr(CwScreenInvestStrategy, 'round_by_find_area',
                        lambda self, *a, **k: _anchor(True))

    def fake(ctx, screen, *, session):
        ledger.append('读')
        return InvestStrategyObservation(reading=InvestStrategyFrameReading())

    monkeypatch.setattr(op_mod, 'observe_invest_strategy_screen', fake)
    op = CwScreenInvestStrategy(test_context)

    with fast_sleep(op):
        result = op.observe()

    assert not result.is_success and '卡名带或卡区' in result.status
    assert ledger == ['读'] and op._obs is None


def test_observe_writes_state_through_the_real_bottom_function(
        ledger: list[str], test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """接线:观察节点 → 真正的底层函数 → 状态容器。只把读法换成桩、对局容器挂上;
    读完以后状态容器里的卡名(逐格名单)和逐卡刷新次数就是这一帧读到的
    (画面 op 取会话的那一行写错时这条会红)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    monkeypatch.setattr(CwScreenInvestStrategy, 'round_by_find_area',
                        lambda self, *a, **k: _anchor(True))
    monkeypatch.setattr(omod, 'read_invest_strategy_frame', lambda ctx, screen: _reading())
    op = CwScreenInvestStrategy(test_context)

    with fast_sleep(op):
        assert op.observe().is_success

    assert (match.gs.invest_strategy_opts.value, match.gs.strategy_refresh_left.value) == (
        _CANON_NAMES, {'固定理财': 1, '退化': 1, '爆晶矿·金': 1})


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
