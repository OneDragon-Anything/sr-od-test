"""投资策略上报函数单测(``report_action_pick_invest_strategy_param``)。

锁的约定:上报函数只接 ``param.slot``(1 基),按 ``gs.invest_strategy_opts``
取卡名再归一;``active_strategies`` 追加与「阿哈大悦」弹窗登记与搬入前逐位一致;
名单缺席或槽位越界 → AssertionError;分组形态下 ``slot`` 落在「两个都带走」组里 → 整组每张卡各走一遍;
目标格(分组 = 整组)有认不出的卡时,最后一道守卫拒单 ``target_unknown:invest_strategy_opts[格号]``
(对所有调用方生效,手动局自动局都拦——标记不是名字,不能进获得链);带 ``force_unknown``
照常受理:同组里认得出的卡照常入账、认不出的不入 ``active_strategies``,reason 写明没记的账,
落一行语义申报。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import sr_od.application.currency_war.kernel.cw_game_state as cw_game_state
from sr_od.application.currency_war.kernel.cw_action_report.pick_invest_strategy import (
    report_action_pick_invest_strategy_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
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


@pytest.mark.parametrize('manual_provider', [None, lambda: True],
                         ids=['自动局', '手动局'])
def test_unknown_slot_rejected_for_every_caller(
        monkeypatch: pytest.MonkeyPatch, manual_provider) -> None:
    """目标格认不出:拒单 ``target_unknown:invest_strategy_opts[2]``,这道守卫对所有调用方生效
    (手动局自动局都拦),active_strategies 不写。"""
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', manual_provider)
    gs = _make_gs()
    gs.observe(gs.invest_strategy_opts, ['火药味', CANDIDATE_UNKNOWN, '特战资金'],
               sig=_SIG_OBS)
    active_before = gs.active_strategies.value

    outcome = report_action_pick_invest_strategy_param(
        gs, CwActionPickInvestStrategyParam(slot=2), _SIG_LOGIC)

    assert outcome.applied is False
    assert outcome.reason == 'target_unknown:invest_strategy_opts[2]'
    assert gs.active_strategies.value == active_before


def test_unknown_group_rejects_the_group_slots_it_hits(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """「两个都带走」组里有一格认不出:组里任意一张被选,拒单码列整组里命中的那几格(逗号连)。"""
    gs = _make_gs()
    gs.observe(gs.invest_strategy_opts, ['火药味', CANDIDATE_UNKNOWN, CANDIDATE_UNKNOWN],
               sig=_SIG_OBS)
    gs.observe(gs.invest_strategy_groups,
               (('选择一个', (1,)), ('两个都带走', (2, 3))), sig=_SIG_OBS)

    outcome = report_action_pick_invest_strategy_param(
        gs, CwActionPickInvestStrategyParam(slot=2), _SIG_LOGIC)

    assert outcome.applied is False
    assert outcome.reason == 'target_unknown:invest_strategy_opts[2,3]'


def test_unknown_slot_with_force_gains_known_slots_only(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """强制选组里带认不出格的卡:受理(reason 写明 active_strategies 没记),同组里认得出的卡
    照常入账、认不出的不入,落一行语义申报(kind = forced_unknown_pick),转移声明照给。"""
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    sink: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_DEFECT_SINK', sink.append)
    gs = _make_gs()
    gs.observe(gs.invest_strategy_opts, ['火药味', '特战资金', CANDIDATE_UNKNOWN],
               sig=_SIG_OBS)
    gs.observe(gs.invest_strategy_groups,
               (('选择一个', (1,)), ('两个都带走', (2, 3))), sig=_SIG_OBS)

    outcome = report_action_pick_invest_strategy_param(
        gs, CwActionPickInvestStrategyParam(slot=2, force_unknown=True), _SIG_LOGIC)

    assert outcome.applied is True
    assert outcome.reason == 'forced_unknown:active_strategies_not_recorded'
    assert outcome.world_decl is not None
    assert gs.active_strategies.value == ['特战资金']
    assert [r['kind'] for r in sink] == ['forced_unknown_pick']
    assert sink[0]['field'] == 'invest_strategy_opts'


def test_force_keeps_aha_screen_change_for_known_slot(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """强制受理时同组里认得出的「阿哈大悦」照常入账并登记弹窗(只有认不出的那张不记)。"""
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    gs = _make_gs()
    gs.observe(gs.invest_strategy_opts, ['火药味', '阿哈大悦', CANDIDATE_UNKNOWN],
               sig=_SIG_OBS)
    gs.observe(gs.invest_strategy_groups,
               (('选择一个', (1,)), ('两个都带走', (2, 3))), sig=_SIG_OBS)

    outcome = report_action_pick_invest_strategy_param(
        gs, CwActionPickInvestStrategyParam(slot=2, force_unknown=True), _SIG_LOGIC)

    assert outcome.applied is True
    assert gs.active_strategies.value == ['阿哈大悦']
    assert any(p.kind == 'aha' for p in gs.screen_changes.pending)
