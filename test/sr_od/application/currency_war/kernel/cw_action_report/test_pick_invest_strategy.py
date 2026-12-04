"""投资策略上报函数单测(``report_action_pick_invest_strategy_param``)。

锁的约定:上报函数只接 ``param.slot``(1 基),按 ``gs.invest_strategy_opts``
取卡名再归一;``active_strategies`` 追加与「阿哈大悦」弹窗登记与搬入前逐位一致;
名单缺席或槽位越界 → AssertionError。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel.cw_action_report.pick_invest_strategy import (
    report_action_pick_invest_strategy_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    GameState,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickInvestStrategyParam,
)

_SIG_OBS = ChannelSig(family='obs', actor='test_obs', mode='read')
_SIG_LOGIC = ChannelSig(family='logic_action', actor='CwActionPickInvestOp', mode='compute')


def _make_gs() -> GameState:
    return game_state_of(SimpleNamespace())


def test_pick_invest_strategy_appends_active_strategies_from_state() -> None:
    """只给 slot=2 + 预置 invest_strategy_opts → active_strategies 写入归一卡名。"""
    gs = _make_gs()
    gs.observe(gs.invest_strategy_opts, ['火药味', '特战资金', '阿哈大悦'], sig=_SIG_OBS)

    outcome = report_action_pick_invest_strategy_param(
        gs, CwActionPickInvestStrategyParam(slot=2), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'gain_chain_applied'
    assert '特战资金' in (gs.active_strategies.value or [])
    assert gs.screen_changes.pending == []


def test_pick_invest_strategy_aha_registers_screen_change() -> None:
    """选中「阿哈大悦」→ 写入 active_strategies 并登记 aha 弹窗。"""
    gs = _make_gs()
    gs.observe(gs.invest_strategy_opts, ['火药味', '阿哈大悦', '特战资金'], sig=_SIG_OBS)

    outcome = report_action_pick_invest_strategy_param(
        gs, CwActionPickInvestStrategyParam(slot=2), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'gain_chain_applied'
    assert '阿哈大悦' in (gs.active_strategies.value or [])
    assert any(p.kind == 'aha' for p in gs.screen_changes.pending)


@pytest.mark.parametrize('opts,slot', [
    (None, 1),
    ([], 1),
    (['火药味'], 2),
    (['火药味'], 0),
])
def test_pick_invest_strategy_missing_or_oob_asserts(
        opts: list[str] | None, slot: int) -> None:
    """名单缺席或槽位越界 → AssertionError。"""
    gs = _make_gs()
    if opts is not None:
        gs.observe(gs.invest_strategy_opts, opts, sig=_SIG_OBS)

    with pytest.raises(AssertionError, match='越界|缺席'):
        report_action_pick_invest_strategy_param(
            gs, CwActionPickInvestStrategyParam(slot=slot), _SIG_LOGIC)
