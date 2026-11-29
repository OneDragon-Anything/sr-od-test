"""接管补采编排的门节点测试(``CwEntryPlaneIntel.gate``;镜像 cw_entry/cw_entry_plane_intel.py)。

锁的设计约定:首领名单三格都有名字才跳过补采;只填了一格(或者简报上只读出两个名字)时门放行,
不然另外两个位面的首领永远补不回来。画面合法这一重用存档帧验(位面详情帧 → 放行到名单判定)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.operations.cw_entry.cw_entry_plane_intel import (
    _GATE_PASS_STATUS,
    CwEntryPlaneIntel,
)

_PD: str = '货币战争-位面详情'
_SIG_OBS = ChannelSig(family='obs', actor='test', screen=_PD, mode='read')


@pytest.mark.parametrize(('bosses', 'skips'), [
    ([None, '首领二', None], False),   # MCP 的画面观察器只填了一格
    (['首领一', '首领二'], False),       # 简报只读出两个名字
    (['首领一', '首领二', '首领三'], True),
])
def test_gate_skips_only_when_boss_roster_is_complete(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        bosses: list, skips: bool) -> None:
    if not test_context.has_screen(_PD, '位面详情全屏'):
        pytest.skip(f'存档截图缺失:screens/{_PD}/位面详情全屏.webp')
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': (_PD, '位面详情全屏')}])
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    match.gs.observe(match.gs.plane_bosses, bosses, evidence='test_seed', sig=_SIG_OBS)
    match.gs.observe(match.gs.enemy_affixes, [], evidence='test_seed', sig=_SIG_OBS)
    op = CwEntryPlaneIntel(test_context)

    with fast_sleep(op):
        op.screenshot()   # 正式执行时框架每一轮开头先截一张;直接调节点要自己截
        rs = op.gate()

    assert rs.is_success, rs.status
    assert (rs.status == CwEntryPlaneIntel.STATUS_SKIP) is skips
    if not skips:
        assert rs.status == _GATE_PASS_STATUS
