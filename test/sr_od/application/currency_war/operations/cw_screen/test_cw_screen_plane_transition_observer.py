"""位面过渡画面的观察函数与画面观察器测试(镜像 cw_screen_plane_transition_observer.py)。

锁的设计约定:

- ``observe_plane_transition_screen``:有对局上下文且读出链值 → 经 ``report_screen_plane_transition_obs``
  写现行链;开局过渡屏另写基线链,非开局只写现行链(位面 = 节点镜像的位面);
- 链值缺位(节点行读不出 / 非开局且节点镜像缺)→ 什么都不写,回执「没写」带本画面的原因;读数照样给;
- 没有对局上下文、传图片路径读的历史图:都不写;推进点照样有。

上报走真函数(写哪个字段、开局的基线门都是它的事,这里锁编排结果);节点行读数打桩成合成读数。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    NodeKey,
    game_state_of,
)
from sr_od.application.currency_war.obs import cw_plane_transition_obs as obs_mod
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_plane_transition_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_plane_transition_observer import (
    CHAIN_UNREAD_REASON,
    PLANE_TRANSITION_EXTRAS_DOC,
    PlaneTransitionObserver,
)
from sr_od.context.frame_source import offline_frame

_SIG = ChannelSig(family='obs', actor='test', screen='货币战争-位面过渡', mode='read')
_SLOTS: list[SimpleNamespace] = [
    SimpleNamespace(idx=0, state='upcoming', node_type='battle', hu_dist=1.2, boss=None),
    SimpleNamespace(idx=1, state='upcoming', node_type='reward', hu_dist=0.1, boss=None),
    SimpleNamespace(idx=2, state='upcoming', node_type=None, hu_dist=9.9, boss=None),
    SimpleNamespace(idx=3, state='current', node_type=None, hu_dist=None, boss='冷锋兵器工业'),
]
_CELLS: list[dict] = [
    {'token': 'battle', 'channel': 'hu', 'hu_dist': 1.2},
    {'token': 'reward', 'channel': 'hu', 'hu_dist': 0.1},
    {'token': None, 'channel': 'none', 'hu_dist': None},
    {'token': 'boss', 'channel': 'sift', 'hu_dist': None},
]


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
           mirror_plane: int | None) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例);``mirror_plane`` 不为空 = 节点镜像在该位面、
    历史序位在位面 1 第 7 轮(非开局形态)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    if mirror_plane is not None:
        match.gs.observe(match.gs.node, NodeKey(plane=mirror_plane, round_num=1), sig=_SIG)
        match.gs.node_hist_pos = (1, 7)
    return match


def _cells(chain) -> list[tuple]:
    return [(c.token, c.channel, c.hu_dist) for c in chain.seq]


def test_row_read_writes_current_chain_and_opening_writes_baseline(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """读出链值:开局 → 现行链 + 基线链都写(位面 1);非开局 → 只写现行链(位面 = 节点镜像的位面)。"""
    monkeypatch.setattr(obs_mod, 'read_node_sequence', lambda c, s: list(_SLOTS))
    opening = _match(test_context, monkeypatch, mirror_plane=None)
    expected_cells = [(d['token'], d['channel'], d['hu_dist']) for d in _CELLS]

    obs = omod.observe_plane_transition_screen(test_context, object(), session=opening.session)
    receipt = PlaneTransitionObserver().observe(test_context, object(), None)

    assert obs.transition.chain is not None and obs.transition.chain.plane == 1
    assert _cells(opening.gs.node_path.value) == expected_cells
    assert _cells(opening.gs.node_path_baseline.value) == expected_cells, '开局过渡屏 = 基线来源'
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['extras'] == {'chain': {'plane': 1, 'seq': _CELLS}, 'continue_point': (1505, 950)}
    assert set(receipt['extras']) == set(PLANE_TRANSITION_EXTRAS_DOC)

    mirrored = _match(test_context, monkeypatch, mirror_plane=2)
    omod.observe_plane_transition_screen(test_context, object(), session=mirrored.session)

    assert _cells(mirrored.gs.node_path.value) == expected_cells and mirrored.gs.node_path.value.plane == 2
    assert mirrored.gs.node_path_baseline.value is None, '非开局过渡屏不写基线'


def test_chain_missing_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """链值缺位的两种形态(节点行读不出 / 非开局且节点镜像缺):什么都不写,回执「没写」带本画面的原因。"""
    monkeypatch.setattr(obs_mod, 'read_node_sequence', lambda c, s: None)
    match = _match(test_context, monkeypatch, mirror_plane=None)

    unread_receipt = PlaneTransitionObserver().observe(test_context, object(), None)

    assert match.gs.node_path.value is None and match.gs.node_path_baseline.value is None
    assert unread_receipt['written'] is False and unread_receipt['reason'] == CHAIN_UNREAD_REASON
    assert unread_receipt['extras'] == {'chain': None, 'continue_point': (1505, 950)}

    match = _match(test_context, monkeypatch, mirror_plane=None)   # 只给历史序位:非开局,节点镜像仍缺
    match.gs.node_hist_pos = (1, 7)
    monkeypatch.setattr(obs_mod, 'read_node_sequence', lambda c, s: list(_SLOTS))
    unknown_receipt = PlaneTransitionObserver().observe(test_context, object(), None)

    assert match.gs.node_path.value is None, '非开局且节点镜像缺:行归属位面不可知,不猜'
    assert unknown_receipt['written'] is False and unknown_receipt['reason'] == CHAIN_UNREAD_REASON


def test_without_match_context_or_on_historical_image_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不写;节点行照样读,链值拼不出(没有状态容器判位面归属)。"""
    monkeypatch.setattr(obs_mod, 'read_node_sequence', lambda c, s: list(_SLOTS))
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)

    no_match = PlaneTransitionObserver().observe(test_context, object(), None)

    match = _match(test_context, monkeypatch, mirror_plane=None)   # 挂上对局上下文以后再按历史图读
    with offline_frame():
        historical = PlaneTransitionObserver().observe(test_context, object(), None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert no_match['extras'] == historical['extras'] == {'chain': None, 'continue_point': (1505, 950)}
    assert match.gs.node_path.value is None and match.gs.node_path_baseline.value is None
