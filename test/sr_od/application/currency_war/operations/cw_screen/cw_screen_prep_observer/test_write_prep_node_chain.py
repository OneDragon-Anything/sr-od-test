"""备战帧现行链写端(``_write_prep_node_chain``)的槽序表写入测试
(镜像 operations/cw_screen/cw_screen_prep_observer.py 的槽序表写点;契约正文 = 函数 docstring)。

锁的设计约定:槽序表 = 每位面首帧采集写入(NodeBooks 字段契约)——只在「当前格下标 = 轮数 − 1
(对齐)且当前格下标 = 0(位面第 1 轮)」的对齐帧写入;位面中段的帧走过格类型恒空,拼出来的
是从当前轮开始、尾部被截掉的表,一律不写;表要写就写完整的(不变量:格数对、尾位 boss)——
中间格有没认出的该帧不写,尾格补 boss(头像命中,或格数与本位面模型表长度互恰);
write-once-per-plane(同位面第二次满足条件不覆写)。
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


def _slots(states_types: list[tuple[str, str | None]],
           last_boss: str | None = None) -> list[NodeSlot]:
    """按 (state, node_type) 顺序造一排节点槽(槽号 = 下标;走过的格与首领格类型恒空,
    首领格只由头像比对定)。last_boss = 最右格 SIFT 认出的首领名(命中时才有)。"""
    slots = [NodeSlot(idx=i, cx=i * 96, cy=0, state=st, node_type=nt, icon_dist=None)
             for i, (st, nt) in enumerate(states_types)]
    slots[-1].boss = last_boss
    return slots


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


def test_first_round_aligned_frame_with_boss_hit_writes_full_table(manual_env) -> None:
    """位面第 1 轮的健康帧(尾格类型空、头像认出首领)→ 写入完整表:9 项,尾项是 boss。"""
    session = manual_env.match.session
    _set_node(session, plane=1, round_num=1)
    slots = _slots([('current', 'reward'), ('upcoming', 'battle'), ('upcoming', 'battle'),
                    ('upcoming', 'battle'), ('upcoming', 'supply'), ('upcoming', 'battle'),
                    ('upcoming', 'encounter'), ('upcoming', 'reward'), ('upcoming', None)],
                   last_boss='金血记忆体联盟')

    pmod._write_prep_node_chain(session, slots, _SIG)

    nb = game_state_of(session).node_books
    assert nb.plane_node_table == ['reward', 'battle', 'battle', 'battle',
                                   'supply', 'battle', 'encounter', 'reward', 'boss']
    assert nb.plane_node_table_plane == 1


def test_middle_slot_unrecognized_skips_frame(manual_env) -> None:
    """同一帧但中间有一格类型没认出 → 这一帧不写(表还是 None;轮 1 后续帧再试)。"""
    session = manual_env.match.session
    _set_node(session, plane=1, round_num=1)
    slots = _slots([('current', 'reward'), ('upcoming', 'battle'), ('upcoming', None),
                    ('upcoming', 'battle'), ('upcoming', 'supply'), ('upcoming', 'battle'),
                    ('upcoming', 'encounter'), ('upcoming', 'reward'), ('upcoming', None)],
                   last_boss='金血记忆体联盟')

    pmod._write_prep_node_chain(session, slots, _SIG)

    nb = game_state_of(session).node_books
    assert nb.plane_node_table is None
    assert nb.plane_node_table_plane is None


def test_boss_miss_with_model_length_match_writes_table(manual_env) -> None:
    """尾格没认出头像、格数等于本位面模型表长度(9)→ 位置先验 + 长度互恰成立,照样写入,尾项 boss。"""
    session = manual_env.match.session
    _set_node(session, plane=1, round_num=1)
    slots = _slots([('current', 'reward'), ('upcoming', 'battle'), ('upcoming', 'battle'),
                    ('upcoming', 'battle'), ('upcoming', 'supply'), ('upcoming', 'battle'),
                    ('upcoming', 'encounter'), ('upcoming', 'reward'), ('upcoming', None)])

    pmod._write_prep_node_chain(session, slots, _SIG)

    nb = game_state_of(session).node_books
    assert nb.plane_node_table == ['reward', 'battle', 'battle', 'battle',
                                   'supply', 'battle', 'encounter', 'reward', 'boss']
    assert nb.plane_node_table_plane == 1


def test_boss_miss_with_length_mismatch_skips_frame(manual_env) -> None:
    """尾格没认出头像、格数比模型表长度多一格(怕是漏检了格子)→ 这一帧不写。"""
    session = manual_env.match.session
    _set_node(session, plane=1, round_num=1)
    slots = _slots([('current', 'reward'), ('upcoming', 'battle'), ('upcoming', 'battle'),
                    ('upcoming', 'battle'), ('upcoming', 'supply'), ('upcoming', 'battle'),
                    ('upcoming', 'encounter'), ('upcoming', 'reward'), ('upcoming', 'battle'),
                    ('upcoming', None)])

    pmod._write_prep_node_chain(session, slots, _SIG)

    assert game_state_of(session).node_books.plane_node_table is None


def test_boss_hit_with_length_mismatch_skips_frame(manual_env) -> None:
    """尾格认出了头像、但格数比模型表长度少一格(怕是漏检了中间的圆)→ 这一帧不写:
    头像命中不豁免格数互恰,漏检一个圆照样会写出左移一位的表。"""
    session = manual_env.match.session
    _set_node(session, plane=1, round_num=1)
    slots = _slots([('current', 'reward'), ('upcoming', 'battle'), ('upcoming', 'battle'),
                    ('upcoming', 'battle'), ('upcoming', 'supply'), ('upcoming', 'battle'),
                    ('upcoming', 'encounter'), ('upcoming', None)],
                   last_boss='金血记忆体联盟')

    pmod._write_prep_node_chain(session, slots, _SIG)

    assert game_state_of(session).node_books.plane_node_table is None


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
                                   'supply', 'battle', 'encounter', 'reward', 'boss']
    assert nb.plane_lengths_seen == [9]
