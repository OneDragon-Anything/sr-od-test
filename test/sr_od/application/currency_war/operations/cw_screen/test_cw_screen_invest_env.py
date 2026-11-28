"""投资环境画面 op 的观察节点测试(镜像 cw_screen_invest_env.py)。

锁的设计约定:观察节点调底层函数一次,读数和写状态都在它里面;卡名对不上名单时这一轮失败
(读到的载荷不挂到 op 上);一张卡名都没读到时决策节点按「候选读缺」显式失败,不问策略、不点。

演法 = 直调节点:画面门打桩放行,底层函数换成记录桩,截图换成固定对象。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_screen_report.invest_env import (
    CwScreenInvestEnvObs,
)
from sr_od.application.currency_war.obs.cw_invest_env_obs import InvestEnvFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_env as op_mod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_env import (
    CwScreenInvestEnv,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_env_observer import (
    InvestEnvObservation,
)

_OPTIONS = [('小小巨人邀请', 438), ('二手市场', 960), ('过剩经费', 1480)]
_SHOT = object()


@pytest.fixture
def env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """假控制器 + 画面门放行 + 截图换成固定对象 + 没有对局上下文;返回记录桩的账本。"""
    monkeypatch.setattr(test_context, 'controller', FixtureController(test_context))
    monkeypatch.setattr(CwScreenInvestEnv, 'round_by_find_area',
                        lambda self, *a, **k: _OK)
    monkeypatch.setattr(CwScreenInvestEnv, 'screenshot', lambda self: _SHOT)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    return []


_OK = SimpleNamespace(is_success=True)


def _install_bottom(monkeypatch: pytest.MonkeyPatch, ledger: list[str], **overrides) -> None:
    """把底层函数换成记录桩:记一笔「读」,交回一份观察载体(卡名对不对得上名单由 ``overrides`` 定)。"""
    values = {'options': list(_OPTIONS), 'options_canonical': list(_OPTIONS),
              'refresh': (1, 769, 982)}
    values.update(overrides)
    reading = InvestEnvFrameReading(**values)
    failed = reading.options_canonical is None

    def fake(ctx, screen, *, session):
        ledger.append('读')
        return InvestEnvObservation(
            reading=reading,
            invest_env=None if failed else CwScreenInvestEnvObs(
                hit=True, options=list(reading.options_canonical), refresh=reading.refresh))

    monkeypatch.setattr(op_mod, 'observe_invest_env_screen', fake)


def test_observe_reads_once_and_keeps_payload(env: list[str], test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """卡名都在名单里:底层函数调一次,读到的载荷挂到 op 上给决策节点用。"""
    _install_bottom(monkeypatch, env)
    op = CwScreenInvestEnv(test_context)

    with fast_sleep(op):
        assert op.observe().is_success

    assert env == ['读']
    assert op._obs.options == _OPTIONS and op._obs.refresh == (1, 769, 982)


def test_observe_unlisted_names_fail_without_keeping_payload(
        env: list[str], test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """卡名对不上名单:这一轮失败,载荷不挂到 op 上(下一轮重新观察)。"""
    _install_bottom(monkeypatch, env, options_canonical=None)
    op = CwScreenInvestEnv(test_context)

    with fast_sleep(op):
        result = op.observe()

    assert not result.is_success
    assert env == ['读'] and op._obs is None


def test_empty_options_fail_before_asking_strategy(env: list[str], test_context: SrTestContext) -> None:
    """一张卡名都没读到:决策节点显式失败,不问策略、不点击(没有对局上下文,问了就会报错)。"""
    op = CwScreenInvestEnv(test_context)
    op._obs = CwScreenInvestEnvObs(hit=True, options=[])

    with fast_sleep(op):
        result = op.act()

    assert not result.is_success and '读缺' in result.status
