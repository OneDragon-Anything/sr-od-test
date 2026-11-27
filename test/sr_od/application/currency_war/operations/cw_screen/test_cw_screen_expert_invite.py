"""CwScreenExpertInvite 观察节点的羁绊计数(board)来源测试。

锁的设计约定(契约正文 = ``cw_screen_expert_invite`` 模块 docstring 与
``observe`` docstring):选卡用的 board 取自状态容器(按上阵行读时现算),
不读画面上的羁绊面板;没有对局对象 = 空表(选卡落「现金为王」兜底)。

演法 = 直调 observe 节点:画面门、卡区羁绊解析、坐标解算全部打桩,只留
board 的取值与上报走真实代码。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

import sr_od.application.currency_war.kernel.cw_obs_core as obs_core
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    DeployedView,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_expert_invite as invite_mod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_expert_invite import (
    CwScreenExpertInvite,
)

_OBS_SIG = ChannelSig(family='obs', actor='test', mode='read')


@pytest.mark.parametrize('with_match', [True, False], ids=['有对局', '没有对局'])
def test_observe_board_comes_from_state_container(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        with_match: bool) -> None:
    """观察节点上报的 board = 状态容器按上阵行现算的值;没有对局对象 = 空表。"""
    monkeypatch.setattr(test_context, 'controller', FixtureController(test_context))
    monkeypatch.setattr(CwScreenExpertInvite, 'round_by_find_area',
                        lambda self, *a, **k: SimpleNamespace(is_success=True))
    monkeypatch.setattr(invite_mod, '_resolve_card_bonds',
                        lambda ctx, screen, card_area: None)
    monkeypatch.setattr(obs_core, 'area_center',
                        lambda ctx, name, screen_name=None: SimpleNamespace(x=1, y=2))

    expected: dict[str, int] = {}
    if with_match:
        session = SimpleNamespace()
        gs = game_state_of(session)
        gs.observe(gs.deployed, DeployedView(
            front_slots=[Unit(char_id='云璃', star=1), None, None, None],
            back_slots=[Unit(char_id='知更鸟·晴歌', star=3)]), sig=_OBS_SIG)
        expected = dict(gs.board.value)
        assert expected['千星商会'] == 1, '期望值本身应非空(防两边同时为空)'
        monkeypatch.setattr(test_context, 'cw_match',
                            SimpleNamespace(session=session, gs=gs), raising=False)
    else:
        monkeypatch.setattr(test_context, 'cw_match', None, raising=False)

    op = CwScreenExpertInvite(test_context)
    with fast_sleep(op):
        result = op.observe()

    assert result.is_success, f'入口门已打桩放行,观察应成功,实际 {result.status!r}'
    assert op._obs.board == expected
    if with_match:
        assert gs.expert_invite.value.board == expected, '上报进状态容器的也是这份值'
