"""CwScreenExpertInvite 的羁绊计数(board)来源与选卡结果测试。

锁的设计约定(契约正文 = ``cw_screen_expert_invite`` 模块 docstring 与
``observe`` docstring):选卡用的 board 取自状态容器(按上阵行读时现算),
不读画面上的羁绊面板;没有对局对象 = 空表(选卡落「现金为王」兜底)。
选卡结果 = 策略入口 ``decide_expert_invite`` 读上报进状态容器的载荷、交给
判据函数,三级判据照常成立。

演法 = 直调 observe 节点:画面门、卡区羁绊解析、坐标解算全部打桩,只留
board 的取值与上报走真实代码;选卡用真实策略对象在同一个状态容器上调入口。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

import sr_od.application.currency_war.kernel.cw_obs_core as obs_core
from sr_od.application.currency_war.kernel.cw_decision_ctx import (
    reset_decision_tag,
)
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
    CARD_AREAS,
    CwScreenExpertInvite,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1.bridge import (
    MandateV1Strategy,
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


_MERCHANTS_3 = [Unit(char_id='托帕&账账', star=3), Unit(char_id='翡翠', star=3)]
_MERCHANTS_2 = [Unit(char_id='托帕&账账', star=2), Unit(char_id='翡翠', star=2)]
_YUNLI = [Unit(char_id='云璃', star=1)]


@pytest.mark.parametrize('cards, front, back, expected', [
    pytest.param(['仙舟舰队', '千星商会', None, '欢愉'], _MERCHANTS_3, _YUNLI, 1,
                 id='①主力阵营的卡优先,排在它前面的在场阵营卡不抢'),
    pytest.param(['仙舟舰队', '欢愉', None, '公司'], _MERCHANTS_3, _YUNLI, 0,
                 id='②主力阵营没有卡,选任意在场阵营的卡'),
    pytest.param(['欢愉', '公司', '存护', None], _MERCHANTS_3, _YUNLI, -1,
                 id='③卡上没有在场阵营,现金为王'),
    pytest.param(['千星商会', '仙舟舰队', None, '欢愉'], _MERCHANTS_2, _YUNLI, 1,
                 id='千星商会成员不到三星不计,它的卡不算同线'),
])
def test_pick_result_follows_three_level_criterion(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        cards: list, front: list, back: list, expected: int) -> None:
    """容器的上阵行给定 → 观察节点把计算值上报进载荷 → 策略入口选卡,
    结果与三级判据一致。三级 = ①主力阵营(在场计数最大)的卡;②任意在场
    阵营的卡;③都不在,现金为王(-1)。"""
    monkeypatch.setattr(test_context, 'controller', FixtureController(test_context))
    monkeypatch.setattr(CwScreenExpertInvite, 'round_by_find_area',
                        lambda self, *a, **k: SimpleNamespace(is_success=True))
    monkeypatch.setattr(invite_mod, '_resolve_card_bonds',
                        lambda ctx, screen, card_area: cards[CARD_AREAS.index(card_area)])
    monkeypatch.setattr(obs_core, 'area_center',
                        lambda ctx, name, screen_name=None: SimpleNamespace(x=1, y=2))
    session = SimpleNamespace()
    gs = game_state_of(session)
    gs.observe(gs.deployed,
               DeployedView(front_slots=[*front, None], back_slots=[*back]),
               sig=_OBS_SIG)
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session, gs=gs), raising=False)

    op = CwScreenExpertInvite(test_context)
    with fast_sleep(op):
        assert op.observe().is_success
    assert list(gs.expert_invite.value.card_bonds) == cards

    reset_decision_tag()
    try:
        pick = MandateV1Strategy(gs, SimpleNamespace()).decide_expert_invite()
    finally:
        reset_decision_tag()
    assert pick.idx == expected
