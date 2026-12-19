"""位面过渡画面的观察函数与画面观察器测试(镜像 cw_screen_plane_transition_observer.py)。

锁的设计约定:

- ``observe_plane_transition_screen``:有对局上下文且读出节点序列 → 经 ``report_screen_plane_transition_obs``
  写 ``node_path``,再按位合并进节点台账(来源 transition_row)。位面号取自画面上的金色圆盘,不看状态容器里
  记的当前位面(刚换位面时两者差一位面);
- 开局(位面 1 且没有走过的格子)→ 另写 ``node_path_baseline``,只写一次;有走过的格子的位面 1 那一行不写基线,
  台账按位合并(走过的格子是 None,不动旧值);
- 节点序列缺位(看不出位面号 / 一格都没读到)→ 什么都不写,回执「没写」带本画面的原因;读数照样给;
- 没有对局上下文、传图片路径读的历史图:都不写;
- 投资环境变异窗内:台账不写,现行序列照写。

进位面 2 那张存档帧跑真读法(真画面档 + 真图标匹配);开局、走过、缺位这几种形态没有当前赛季的存档帧,
读法打桩成合成读数。上报走真函数。
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_exec_state import get_node_ledger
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
    LEDGER_SOURCE,
    PLANE_TRANSITION_EXTRAS_DOC,
    PlaneTransitionObserver,
    observe_plane_transition_screen,
)
from sr_od.context.frame_source import offline_frame

_FRAME: tuple[str, str] = ('货币战争-位面过渡', 'enter_plane2')
_SIG = ChannelSig(family='obs', actor='test', screen='货币战争-位面过渡', mode='read')

#: 进位面 2 那张存档帧上,底部节点行前 6 格的节点类型(第 2 格菱形 = 带投资策略选择的战斗格,记 battle)。
_TOKENS_P2_HEAD: list = ['battle', 'battle', 'supply', 'battle', 'encounter', 'reward']


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _node(idx: int, **kw) -> obs_mod.TransitionNode:
    return obs_mod.TransitionNode(idx=idx, cx=0, cy=0, **kw)


def _stub_reading(monkeypatch: pytest.MonkeyPatch, reading: obs_mod.PlaneTransitionFrameReading) -> None:
    """把读法换成固定读数(打在观察模块里,读法是在那里按名字调的)。"""
    monkeypatch.setattr(omod, 'read_plane_transition_frame', lambda c, s: reading)


def _tokens(chain) -> list:
    return [c.token for c in chain.seq]


def test_real_row_writes_current_chain_and_ledger(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """进位面 2 的存档帧:现行序列归位面 2(状态容器里的当前位面还停在位面 1)、不写基线、台账落位面 2。"""
    if not test_context.has_screen(*_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_FRAME[0]}/{_FRAME[1]}.webp')
    frame = test_context.load_screen(*_FRAME)
    match = _match(test_context, monkeypatch)
    match.gs.observe(match.gs.node, NodeKey(plane=1, round_num=9), sig=_SIG)   # 刚打完位面 1 的首领

    obs = observe_plane_transition_screen(test_context, frame, session=match.session)
    receipt = PlaneTransitionObserver().observe(test_context, frame, None)

    assert obs.chain_unread is False
    boss = obs.reading.nodes[-1].boss
    tokens = _TOKENS_P2_HEAD + ['boss' if boss else None]   # 末格:头像比中才记 boss
    assert match.gs.node_path.value.plane == 2 and _tokens(match.gs.node_path.value) == tokens
    assert match.gs.node_path.evidence == 'transition_row'
    assert match.gs.node_path_baseline.value is None, '不是开局,不写基线'
    ledger = get_node_ledger(match.session)
    assert ledger.seq_by_plane == {2: tokens} and ledger.seq_source == {2: LEDGER_SOURCE}
    assert receipt['written'] is True and receipt['reason'] is None
    extras = receipt['extras']
    assert set(extras) == set(PLANE_TRANSITION_EXTRAS_DOC)
    assert extras['plane'] == 2 and extras['continue_point'] == (1505, 950)
    assert [n['icon'] for n in extras['nodes'][:6]] == ['battle', 'diamond', 'supply', 'battle', 'encounter', 'reward']
    assert extras['nodes'][-1]['boss'] == boss
    assert [c['token'] for c in extras['chain']['seq']] == tokens, '给 agent 看的序列和写进状态容器的是同一份'


def test_opening_writes_baseline_once_and_passed_row_keeps_it(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """开局(位面 1、没有走过的格子)→ 基线写一次;之后位面 1 有走过的格子的那一行不碰基线,台账按位合并。"""
    match = _match(test_context, monkeypatch)
    _stub_reading(monkeypatch, obs_mod.PlaneTransitionFrameReading(plane=1, nodes=[
        _node(0, icon='battle', score=0.9), _node(1, icon='supply', score=0.9),
        _node(2, boss='凛冬经贸联合体', boss_good=9)]))
    observe_plane_transition_screen(test_context, object(), session=match.session)

    baseline = match.gs.node_path_baseline.value
    assert baseline is not None and _tokens(baseline) == ['battle', 'supply', 'boss']
    assert match.gs.node_path_baseline.evidence == 'transition_row'
    assert get_node_ledger(match.session).seq_by_plane == {1: ['battle', 'supply', 'boss']}

    _stub_reading(monkeypatch, obs_mod.PlaneTransitionFrameReading(plane=1, nodes=[
        _node(0, passed=True), _node(1, icon='reward', score=0.9), _node(2, boss=None)]))
    observe_plane_transition_screen(test_context, object(), session=match.session)

    assert match.gs.node_path_baseline.value == baseline, '基线只写一次'
    assert [(c.token, c.channel) for c in match.gs.node_path.value.seq] == [
        (None, 'dim'), ('reward', 'icon'), (None, 'none')]
    assert get_node_ledger(match.session).seq_by_plane == {1: ['battle', 'reward', 'boss']}, \
        '按位合并:走过的格子、没认出的格子是 None,不动旧值'


def test_chain_missing_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """节点序列缺位的两种形态(看不出位面号 / 一格都没读到):什么都不写,回执「没写」带本画面的原因。"""
    match = _match(test_context, monkeypatch)
    _stub_reading(monkeypatch, obs_mod.PlaneTransitionFrameReading(
        plane=None, nodes=[_node(0, icon='battle', score=0.9)]))

    receipt = PlaneTransitionObserver().observe(test_context, object(), None)

    assert match.gs.node_path.value is None and match.gs.node_path_baseline.value is None
    assert get_node_ledger(match.session).seq_by_plane == {}
    assert receipt['written'] is False and receipt['reason'] == CHAIN_UNREAD_REASON
    assert receipt['extras']['plane'] is None and receipt['extras']['chain'] is None
    assert len(receipt['extras']['nodes']) == 1, '读数照样给'

    _stub_reading(monkeypatch, obs_mod.PlaneTransitionFrameReading(plane=2, nodes=[]))
    empty_receipt = PlaneTransitionObserver().observe(test_context, object(), None)

    assert empty_receipt['written'] is False and empty_receipt['reason'] == CHAIN_UNREAD_REASON
    assert empty_receipt['extras'] == {'plane': 2, 'nodes': None, 'chain': None,
                                       'continue_point': None}, '一行都没读到是 null,不是空列表'


def test_without_match_context_or_on_historical_image_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不写,序列不拼(没有状态容器可写);读数照样有。"""
    _stub_reading(monkeypatch, obs_mod.PlaneTransitionFrameReading(
        plane=2, nodes=[_node(0, icon='battle', score=0.9)]))
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)

    no_match = PlaneTransitionObserver().observe(test_context, object(), None)

    match = _match(test_context, monkeypatch)   # 挂上对局上下文以后再按历史图读
    with offline_frame():
        historical = PlaneTransitionObserver().observe(test_context, object(), None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert no_match['extras'] == historical['extras'] == {
        'plane': 2, 'nodes': [{'slot': 1, 'cx': 0, 'cy': 0, 'passed': False, 'icon': 'battle', 'score': 0.9, 'boss': None}],
        'chain': None, 'continue_point': None}
    assert match.gs.node_path.value is None and get_node_ledger(match.session).seq_by_plane == {}


def test_ledger_not_written_inside_env_grace_window(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """投资环境变异窗内:台账不写(和备战顶部那一处同一个守卫),现行序列照写。"""
    match = _match(test_context, monkeypatch)
    _stub_reading(monkeypatch, obs_mod.PlaneTransitionFrameReading(
        plane=2, nodes=[_node(0, icon='battle', score=0.9), _node(1, boss=None)]))
    get_node_ledger(match.session).env_grace_until = time.monotonic() + 60

    observe_plane_transition_screen(test_context, object(), session=match.session)

    assert match.gs.node_path.value is not None and match.gs.node_path.value.plane == 2
    assert get_node_ledger(match.session).seq_by_plane == {}
