"""``maybe_emit_chain_diff`` 测试(镜像 kernel/cw_game_state.py 的这个函数)。

锁的设计约定(契约正文 = 函数 docstring):

- 位面门:基线和现行链不是同一个位面 → 不比、清候选(位面 2 的备战帧不会拿位面 1 的基线比出假差异);
- 同一个位面、有差异:连续两帧读数一致才落行(第一帧只记候选),返回值 = 是否落行。

基线和现行链用合成读数(不碰画面);流水外送缺省关,本测试零文件 IO。
"""
from __future__ import annotations

from types import SimpleNamespace

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    GameState,
    NodeChain,
    TokenCell,
    game_state_of,
    maybe_emit_chain_diff,
)

_SIG = ChannelSig(family='obs', actor='test', screen='货币战争-备战', mode='read')


def _chain(plane: int, tokens: list) -> NodeChain:
    return NodeChain(plane=plane, seq=[
        TokenCell(t, 'icon', 0.1) if t else TokenCell(None, 'none') for t in tokens])


def _diff(gs: GameState) -> bool:
    return maybe_emit_chain_diff(gs, snapshot=False, in_mutation_window=False, sig=_SIG)


def test_cross_plane_never_diffs_and_same_plane_needs_two_frames() -> None:
    session = SimpleNamespace()
    gs = game_state_of(session)
    gs.observe(gs.node_path_baseline, _chain(1, ['reward', 'reward', 'battle']), sig=_SIG)

    gs.observe(gs.node_path, _chain(2, ['battle', 'battle', 'supply']), sig=_SIG)
    assert _diff(gs) is False
    assert _diff(gs) is False, '位面不同:连比两帧也不落行'
    assert gs.node_path_diff_pending is None

    gs.observe(gs.node_path, _chain(1, ['reward', 'encounter', 'battle']), sig=_SIG)
    assert _diff(gs) is False, '同一个位面、有差异:第一帧只记候选'
    assert _diff(gs) is True, '连续两帧读数一致才落行'
