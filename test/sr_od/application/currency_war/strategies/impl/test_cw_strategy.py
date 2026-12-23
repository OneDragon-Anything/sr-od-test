"""CwStrategy 所在模块的流程面测试。

- 合成确认浮层处置入口的登记(主断言对象 = ``CwStrategy``)。
- 弃置对局容器时的收尾约定(主断言对象 =
  ``discard_stale_match_container``,镜像锚 = cw_strategy.py)。

合成确认入口锁的设计约定(出处 = 开发 skill flow/strategy-contract.md
「决策入口清单」):合成确认浮层处置是基类的抽象入口,并且在决策记录闭集里。
闭集决定记录包裹挂不挂在入口上——现役策略器调一次,这次决策的标记就写进了回执
要读的槽(标记缺失 = 复盘里这个入口的动作没有决策依据)。

弃置收尾锁的设计约定:弃的是手动局的容器 → 先给那一段运行记录收尾(手动局没有
主循环局终收尾点,那一段还开着);弃的不是手动局的容器 → 不收尾。bot 入口链与
商店画面 op 独立运行时的兜底,弃置都经这一个函数——收尾写在函数体里才处处盖得住。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

import sr_od.application.currency_war.strategies.impl.cw_strategy as cw_strategy_module
from sr_od.application.currency_war.kernel.cw_decision_ctx import (
    reset_decision_tag,
    take_decision_tag,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
)
from sr_od.application.currency_war.kernel.cw_strategy_session import StrategySession
from sr_od.application.currency_war.operations.cw_entry.cw_entry_start import (
    CwEntryStart,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_shop import (
    CwScreenShop,
)
from sr_od.application.currency_war.strategies.impl.cw_strategy import (
    DECISION_ENTRY_NAMES,
    CurrencyWarMatch,
    CwStrategy,
    discard_stale_match_container,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1.bridge import (
    MandateV1Strategy,
)
from sr_od.application.currency_war.telemetry import state as cw_state


def test_synthesis_overlay_entry_gets_decision_tag() -> None:
    """合成确认浮层处置入口:基类上是抽象入口、在决策记录闭集里;现役策略器
    调用一次,回执要读的槽里留下这次决策的标记(记录包裹对它生效)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(
        gs.synthesis_overlay,
        {'ok_xy': (1821, 325), 'cancel_xy': (1707, 325)},
        sig=ChannelSig(family='obs', actor='test'),
    )
    strategy = MandateV1Strategy(gs, SimpleNamespace())  # type: ignore[arg-type]
    reset_decision_tag()
    try:
        strategy.decide_synthesis_overlay()

        assert getattr(CwStrategy.decide_synthesis_overlay, '__isabstractmethod__', False)
        assert 'decide_synthesis_overlay' in DECISION_ENTRY_NAMES
        assert take_decision_tag() == f'{MandateV1Strategy.STRATEGY_ID}:1'
    finally:
        reset_decision_tag()


class TestDiscardStaleMatchContainer:
    """弃置对局容器时的收尾约定。"""

    @pytest.fixture
    def discard_env(self, test_context: SrTestContext,
                    monkeypatch: pytest.MonkeyPatch) -> SrTestContext:
        """运行记录态是模块级单例:进场复位并清空容器,离场再复位。"""
        cw_state.reset_run_state()
        monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
        yield test_context
        cw_state.reset_run_state()

    @pytest.mark.parametrize('manual', [True, False],
                             ids=['手动局的容器', 'bot 的容器'])
    def test_closes_run_only_for_manual_container(
        self, discard_env: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        manual: bool,
    ) -> None:
        """弃的是手动局的容器 → 那一段运行记录已收尾;弃的是 bot 的容器 →
        不收尾(收尾归 bot 自己的局终收尾点)。两种情形容器都被弃置。"""
        cw_state.ensure_run_started(owner=object(), difficulty='')   # 开了没收尾的一段
        container = CurrencyWarMatch(object(), StrategySession(), None)
        container.manual = manual
        monkeypatch.setattr(discard_env, 'cw_match', container)

        assert discard_stale_match_container(discard_env, '测试弃置') is True
        assert discard_env.cw_match is None
        # 探针:有开了没收尾的运行记录时它才收尾并返回 True
        assert cw_state.close_open_run('probe', '探针') is (not manual)

    def test_bot_callers_discard_through_shared_function(
        self, discard_env: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """bot 入口链的新局弃置、商店画面 op 独立运行时的兜底:弃置都调
        ``discard_stale_match_container``(打桩记录调用;桩抛哨兵截断其后的流程)。"""
        class _Reached(Exception):
            """弃置调用点已到达。"""

        calls: list[str] = []

        def _record(ctx, reason: str) -> bool:
            calls.append(reason)
            raise _Reached

        monkeypatch.setattr(cw_strategy_module, 'discard_stale_match_container',
                            _record)

        with pytest.raises(_Reached):
            CwEntryStart(discard_env)._discard_stale_once('新局信号')  # noqa: SLF001
        with pytest.raises(_Reached):
            CwScreenShop(discard_env).observe()

        assert len(calls) == 2, f'两个调用点各走一次弃置函数,实际 {calls}'
