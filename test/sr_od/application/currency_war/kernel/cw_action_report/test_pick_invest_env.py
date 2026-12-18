"""投资环境上报函数单测(``report_action_pick_invest_env_param``)。

锁的约定:目标格认不出时,最后一道守卫拒单 ``target_unknown:invest_env_opts[格号]``
(对所有调用方生效,手动局自动局都拦——标记不是名字,不能进获得链);带 ``force_unknown``
照常受理但 ``active_env`` 不写(选了哪个环境记不了),reason 写明没记的账,落一行语义申报;
正常名字照走获得链;名单缺席或槽位越界 → ValueError。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import sr_od.application.currency_war.kernel.cw_game_state as cw_game_state
from sr_od.application.currency_war.kernel.cw_action_report.pick_invest_env import (
    report_action_pick_invest_env_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
    ChannelSig,
    GameState,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickInvestEnvParam,
)

_SIG_OBS = ChannelSig(family='obs', actor='test_obs', mode='read')
_SIG_LOGIC = ChannelSig(family='logic_action', actor='CwActionPickInvestOp', mode='compute')


def _make_gs() -> GameState:
    return game_state_of(SimpleNamespace())


def test_pick_invest_env_walks_gain_chain_for_listed_name() -> None:
    """名单里的名字:照走获得链,active_env 注册,reason = gain_chain_applied。"""
    gs = _make_gs()
    gs.observe(gs.invest_env_opts, ['特权阶级', '二手市场', '过剩经费'], sig=_SIG_OBS)

    outcome = report_action_pick_invest_env_param(
        gs, CwActionPickInvestEnvParam(slot=2), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'gain_chain_applied'
    assert gs.active_env.value == '二手市场'


@pytest.mark.parametrize('manual_provider', [None, lambda: True],
                         ids=['自动局', '手动局'])
def test_unknown_slot_rejected_for_every_caller(
        monkeypatch: pytest.MonkeyPatch, manual_provider) -> None:
    """目标格认不出:拒单 ``target_unknown:invest_env_opts[2]``,这道守卫对所有调用方生效
    (手动局自动局都拦),active_env 不写。"""
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', manual_provider)
    gs = _make_gs()
    gs.observe(gs.invest_env_opts, ['特权阶级', CANDIDATE_UNKNOWN, '过剩经费'],
               sig=_SIG_OBS)
    env_before = gs.active_env.value

    outcome = report_action_pick_invest_env_param(
        gs, CwActionPickInvestEnvParam(slot=2), _SIG_LOGIC)

    assert outcome.applied is False
    assert outcome.reason == 'target_unknown:invest_env_opts[2]'
    assert gs.active_env.value == env_before


def test_unknown_slot_with_force_applies_but_records_nothing(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """强制选认不出的卡:受理(reason 写明 active_env 没记),active_env 不写,
    落一行语义申报(kind = forced_unknown_pick),转移声明照给。"""
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    sink: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_DEFECT_SINK', sink.append)
    gs = _make_gs()
    gs.observe(gs.invest_env_opts, ['特权阶级', CANDIDATE_UNKNOWN, '过剩经费'],
               sig=_SIG_OBS)
    env_before = gs.active_env.value

    outcome = report_action_pick_invest_env_param(
        gs, CwActionPickInvestEnvParam(slot=2, force_unknown=True), _SIG_LOGIC)

    assert outcome.applied is True
    assert outcome.reason == 'forced_unknown:active_env_not_recorded'
    assert outcome.world_decl is not None
    assert gs.active_env.value == env_before
    assert [r['kind'] for r in sink] == ['forced_unknown_pick']
    assert sink[0]['field'] == 'invest_env_opts'


@pytest.mark.parametrize('opts,slot', [
    (None, 1),
    (['特权阶级', '二手市场'], 3),
])
def test_missing_opts_or_out_of_range_raises(opts, slot) -> None:
    """名单缺席 / 槽位越界 = 响亮失败(异常上抛;选卡链发生时观察必然已完成,此态 = 代码 bug)。"""
    gs = _make_gs()
    if opts is not None:
        gs.observe(gs.invest_env_opts, opts, sig=_SIG_OBS)
    with pytest.raises(ValueError):
        report_action_pick_invest_env_param(
            gs, CwActionPickInvestEnvParam(slot=slot), _SIG_LOGIC)
