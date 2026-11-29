"""备战画面「接管补采委派」的首领名单分支测试(``CwScreenPrep._delegate_plane_intel_if_needed``;
镜像 cw_screen/cw_screen_prep.py)。

锁的设计约定:首领名单三格都有名字才不委派;只填了一格(或者简报上只读出两个名字)时委派
CwEntryPlaneIntel 去补,不然另外两个位面的首领永远补不回来。词缀随机态那一支、半开帧守卫不在
这条测试的断言面(住 test_prep_special_flow.py)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.operations.cw_entry import (
    cw_entry_plane_intel as entry_mod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_prep import (
    CwScreenPrep,
)
from sr_od.application.currency_war.sim import cw_sim_ports

_SIG_OBS = ChannelSig(family='obs', actor='test', screen='货币战争-备战', mode='read')


@pytest.mark.parametrize('bosses', [
    [None, '首领二', None],   # MCP 的画面观察器只填了一格
    ['首领一', '首领二'],       # 简报只读出两个名字
])
def test_delegate_runs_until_boss_roster_is_complete(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, bosses: list) -> None:
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session), strategy=object(),
                            opened_via='takeover', probed=False)
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    delegated: list[str] = []

    class _EntryStub:
        def __init__(self, ctx) -> None:
            pass

        def execute(self) -> OperationResult:
            delegated.append('委派')
            return OperationResult(True, status='补采完成')

    monkeypatch.setattr(entry_mod, 'CwEntryPlaneIntel', _EntryStub)
    monkeypatch.setattr(cw_sim_ports, 'sim_or_live_node_sequence', lambda live_read: ['可读'])
    gs = match.gs
    gs.observe(gs.plane_bosses, bosses, evidence='test_seed', sig=_SIG_OBS)
    op = CwScreenPrep(test_context)

    with fast_sleep(op):
        rs = op._delegate_plane_intel_if_needed(session)

    assert rs is not None and rs.is_success, getattr(rs, 'status', None)
    assert delegated == ['委派']

    gs.observe(gs.enemy_affixes, [], evidence='test_seed', sig=_SIG_OBS)
    gs.observe(gs.plane_bosses, ['首领一', '首领二', '首领三'], evidence='collect', sig=_SIG_OBS)
    with fast_sleep(op):
        again = op._delegate_plane_intel_if_needed(session)

    assert again is None
    assert delegated == ['委派']
