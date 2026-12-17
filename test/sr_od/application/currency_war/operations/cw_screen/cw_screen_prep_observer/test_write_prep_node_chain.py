"""备战帧现行链写端(``_write_prep_node_chain``)的槽序表写入门测试
(镜像 operations/cw_screen/cw_screen_prep_observer.py 的槽序表写点;契约正文 = 函数 docstring)。

锁的设计约定:槽序表 = 每位面首帧采集写入(NodeBooks 字段契约)——只在「当前格下标 = 轮数 − 1
(对齐)且当前格下标 = 0(位面第 1 轮)」的对齐帧写入;位面中段的帧走过格类型恒空,拼出来的
是从当前轮开始、尾部被截掉的表,一律不写;write-once-per-plane(同位面第二次满足条件不覆写)。
"""
from __future__ import annotations

import types

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    NodeKey,
    game_state_of,
)
from sr_od.application.currency_war.obs.cw_node_reader import NodeSlot
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)

_SIG = ChannelSig(family='obs', actor='test', screen='货币战争-备战', mode='read')


def _slots(states_types: list[tuple[str, str | None]]) -> list[NodeSlot]:
    """按 (state, node_type) 顺序造一排节点槽(槽号 = 下标;走过的格与首领格类型恒空)。"""
    return [NodeSlot(idx=i, cx=i * 96, cy=0, state=st, node_type=nt, icon_dist=None)
            for i, (st, nt) in enumerate(states_types)]


def _set_node(session: types.SimpleNamespace, plane: int, round_num: int) -> None:
    gs = game_state_of(session)
    gs.observe(gs.node, NodeKey(plane=plane, round_num=round_num), sig=_SIG)


def test_mid_plane_frame_skips_table(manual_env) -> None:
    """位面中段的帧不写槽序表:走过格类型恒空,拼出来的是截断表(第 9 局 P1 落盘形态重放)。"""
    session = manual_env.match.session
    _set_node(session, plane=1, round_num=3)
    slots = _slots([('past', None), ('past', None), ('current', 'battle'),
                    ('upcoming', 'battle'), ('upcoming', 'supply'), ('upcoming', 'battle'),
                    ('upcoming', 'encounter'), ('upcoming', 'reward'), ('upcoming', None)])

    pmod._write_prep_node_chain(session, slots, _SIG)

    nb = game_state_of(session).node_books
    assert nb.plane_node_table is None, nb.plane_node_table
    assert nb.plane_node_table_plane is None


def test_first_round_aligned_frame_writes_table(manual_env) -> None:
    """位面第 1 轮的对齐帧写入:内容 = 有类型的格子按槽序排出(首领格类型恒空,不在表内)。"""
    session = manual_env.match.session
    _set_node(session, plane=1, round_num=1)
    slots = _slots([('current', 'reward'), ('upcoming', 'battle'), ('upcoming', 'battle'),
                    ('upcoming', 'battle'), ('upcoming', 'supply'), ('upcoming', 'battle'),
                    ('upcoming', 'encounter'), ('upcoming', 'reward'), ('upcoming', None)])

    pmod._write_prep_node_chain(session, slots, _SIG)

    nb = game_state_of(session).node_books
    assert nb.plane_node_table == ['reward', 'battle', 'battle', 'battle',
                                   'supply', 'battle', 'encounter', 'reward']
    assert nb.plane_node_table_plane == 1


def test_misaligned_frames_skip_table(manual_env) -> None:
    """不对齐帧不写:当前格下标 0 但轮数 2(槽枚举左移)、当前格下标 1 轮数 3,两种形态都不写。"""
    session = manual_env.match.session
    _set_node(session, plane=1, round_num=2)
    slots = _slots([('current', 'battle'), ('upcoming', 'battle'), ('upcoming', 'supply'),
                    ('upcoming', 'battle'), ('upcoming', 'encounter'), ('upcoming', 'reward'),
                    ('upcoming', 'battle'), ('upcoming', 'reward'), ('upcoming', None)])

    pmod._write_prep_node_chain(session, slots, _SIG)

    nb = game_state_of(session).node_books
    assert nb.plane_node_table is None

    _set_node(session, plane=1, round_num=3)
    slots = _slots([('past', None), ('current', 'battle'), ('upcoming', 'supply'),
                    ('upcoming', 'battle'), ('upcoming', 'encounter'), ('upcoming', 'reward'),
                    ('upcoming', 'battle'), ('upcoming', 'reward'), ('upcoming', None)])

    pmod._write_prep_node_chain(session, slots, _SIG)

    assert game_state_of(session).node_books.plane_node_table is None


def test_same_plane_second_qualifying_frame_keeps_first_table(manual_env) -> None:
    """同位面第二次满足写入条件不覆写(每个位面只写一次)。"""
    session = manual_env.match.session
    _set_node(session, plane=1, round_num=1)
    first = _slots([('current', 'reward'), ('upcoming', 'battle'), ('upcoming', 'battle'),
                    ('upcoming', 'battle'), ('upcoming', 'supply'), ('upcoming', 'battle'),
                    ('upcoming', 'encounter'), ('upcoming', 'reward'), ('upcoming', None)])
    pmod._write_prep_node_chain(session, first, _SIG)

    second = _slots([('current', 'battle'), ('upcoming', 'battle'), ('upcoming', 'supply'),
                     ('upcoming', 'battle'), ('upcoming', 'encounter'), ('upcoming', 'reward'),
                     ('upcoming', 'battle'), ('upcoming', 'reward'), ('upcoming', None)])
    pmod._write_prep_node_chain(session, second, _SIG)

    nb = game_state_of(session).node_books
    assert nb.plane_node_table == ['reward', 'battle', 'battle', 'battle',
                                   'supply', 'battle', 'encounter', 'reward']
    assert nb.plane_lengths_seen == [8]
