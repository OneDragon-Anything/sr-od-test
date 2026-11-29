"""位面过渡画面的读法测试(镜像 obs/cw_plane_transition_obs.py)。

锁的设计约定:

- ``read_plane_transition_frame``:归档帧上节点行读不到(读的是备战画面顶部节点条那个区域,过渡画面的
  节点行画在底部)→ ``node_slots`` 为 None;推进点 = 「区域-空白点击」的中心;
- ``build_transition_chain``:开局(节点镜像与历史序位双缺)链归位面 1;非开局链归节点镜像的位面;非开局但
  节点镜像缺 → None(行归属不可知,不猜);逐格映射 = 未来格取模板匹配的类型 / 匹配距离超阈 → none /
  末格按首领(头像匹配命中 → sift,不中 → none)。

识别链跑真画面档 + 真节点行读法;链构造用合成节点行(纯函数)。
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
from sr_od.application.currency_war.obs import cw_plane_transition_obs as omod

_FRAME: tuple[str, str] = ('货币战争-位面过渡', 'enter_plane2')
_SIG = ChannelSig(family='obs', actor='CwScreenPlaneTransition',
                  screen='货币战争-位面过渡', mode='read')


def _slot(idx: int, state: str, node_type: str | None, hu_dist: float | None,
          boss: str | None = None) -> SimpleNamespace:
    """一格节点行读数(字段同 ``cw_node_reader.NodeSlot``;只带链构造读的字段)。"""
    return SimpleNamespace(idx=idx, state=state, node_type=node_type,
                           hu_dist=hu_dist, boss=boss)


#: 合成节点行(乱序给入:链构造要按 idx 排序):未来格三种形态 + 首领末格命中。
_SLOTS: list[SimpleNamespace] = [
    _slot(2, 'upcoming', 'encounter', 0.5),
    _slot(0, 'upcoming', 'battle', 1.2),
    _slot(3, 'upcoming', None, 9.9),          # 匹配距离超阈 → none
    _slot(1, 'upcoming', 'reward', 0.1),
    _slot(5, 'current', None, None, boss='冷锋兵器工业'),
    _slot(4, 'upcoming', 'supply', 1.8),
]


def _cells(chain) -> list[tuple]:
    return [(c.token, c.channel, c.hu_dist) for c in chain.seq]


def test_read_frame_on_archived_image_row_unread_and_continue_point(
    test_context: SrTestContext) -> None:
    """归档帧:节点行读不到(None),推进点 = 「区域-空白点击」的中心。"""
    if not test_context.has_screen(*_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_FRAME[0]}/{_FRAME[1]}.webp')
    screen = test_context.load_screen(*_FRAME)

    reading = omod.read_plane_transition_frame(test_context, screen)

    assert reading.node_slots is None, '过渡画面的节点行不在备战顶部节点条区域里,归档帧上读不到'
    assert reading.continue_point == (1505, 950)


def test_build_chain_plane_attribution_and_cell_mapping() -> None:
    """链构造:开局归位面 1;非开局归节点镜像的位面;非开局镜像缺 → None;逐格映射按约定。"""
    opening = game_state_of(SimpleNamespace())
    mirrored = game_state_of(SimpleNamespace())
    mirrored.observe(mirrored.node, NodeKey(plane=2, round_num=1), sig=_SIG)
    mirrored.node_hist_pos = (1, 7)
    mirror_missing = game_state_of(SimpleNamespace())
    mirror_missing.node_hist_pos = (1, 7)

    chain_opening = omod.build_transition_chain(opening, _SLOTS)
    chain_mirrored = omod.build_transition_chain(mirrored, _SLOTS)
    chain_unknown = omod.build_transition_chain(mirror_missing, _SLOTS)

    expected = [('battle', 'hu', 1.2), ('reward', 'hu', 0.1), ('encounter', 'hu', 0.5),
                (None, 'none', None), ('supply', 'hu', 1.8), ('boss', 'sift', None)]
    assert chain_opening.plane == 1 and _cells(chain_opening) == expected
    assert chain_mirrored.plane == 2 and _cells(chain_mirrored) == expected
    assert chain_unknown is None, '非开局且节点镜像缺:行归属位面不可知,不猜'
    assert omod.build_transition_chain(None, _SLOTS) is None
    assert omod.build_transition_chain(opening, None) is None
    assert omod.build_transition_chain(opening, []) is None


def test_build_chain_boss_cell_without_avatar_hit_is_none() -> None:
    """末格首领头像没命中 → none / None,不回落模板匹配的类型。"""
    gs = game_state_of(SimpleNamespace())
    slots = [_slot(0, 'upcoming', 'battle', 1.0), _slot(1, 'upcoming', 'reward', 1.0, boss=None)]

    chain = omod.build_transition_chain(gs, slots)

    assert chain is not None and _cells(chain) == [('battle', 'hu', 1.0), (None, 'none', None)]
