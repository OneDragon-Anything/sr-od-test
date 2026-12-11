"""投资策略上报函数单测(``report_action_pick_invest_strategy_param``)。

锁的约定:上报函数只接 ``param.slot``(1 基),按 ``gs.invest_strategy_opts``
取卡名再归一;``active_strategies`` 追加与「阿哈大悦」弹窗登记与搬入前逐位一致;
名单缺席或槽位越界 → AssertionError;分组形态下 ``slot`` 落在「两个都带走」组里 → 整组每张卡各走一遍。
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


def test_take_both_group_registers_the_whole_group() -> None:
    """分组形态:右组里的卡位 → 整组每张卡都进 active_strategies,组里的「阿哈大悦」照常登记弹窗;
    左组的卡位 → 只写这一张;组里的卡位超出名单 = 分组和名单对不上,AssertionError。
    没观察到分组、不分组时只写 slot 那一张,由上面三条原有用例和模拟局盖住。"""
    opts = ['火药味', '特战资金', '阿哈大悦']

    def _gs_with(groups) -> GameState:
        gs = _make_gs()
        gs.observe(gs.invest_strategy_opts, opts, sig=_SIG_OBS)
        if groups is not None:
            gs.observe(gs.invest_strategy_groups, groups, sig=_SIG_OBS)
        return gs

    groups = (('选择一个', (1,)), ('两个都带走', (2, 3)))
    gs = _gs_with(groups)
    report_action_pick_invest_strategy_param(gs, CwActionPickInvestStrategyParam(slot=3), _SIG_LOGIC)
    assert gs.active_strategies.value == ['特战资金', '阿哈大悦']
    assert any(p.kind == 'aha' for p in gs.screen_changes.pending)

    gs = _gs_with(groups)
    report_action_pick_invest_strategy_param(gs, CwActionPickInvestStrategyParam(slot=1), _SIG_LOGIC)
    assert gs.active_strategies.value == ['火药味'] and gs.screen_changes.pending == []

    with pytest.raises(AssertionError, match='对不上'):
        report_action_pick_invest_strategy_param(
            _gs_with((('两个都带走', (2, 5)),)), CwActionPickInvestStrategyParam(slot=2), _SIG_LOGIC)
