"""备战顶部节点行的整行读法(``read_node_sequence``)和节点序列构造(``build_prep_node_chain``)测试
(镜像 obs/cw_observation.py 的这两个函数;契约正文 = 两个函数的 docstring)。

锁的设计约定:

- ``read_node_sequence``:当前格的类型取它下面的节点名标签(只有当前格有标签);未来格的类型来自图标
  (菱形 = 带投资策略选择的战斗格,记 battle;图标对不上的记没认出);
- ``build_prep_node_chain``:走过的格 dim;当前格这一局还没有可沿用的读数时 none;认出类型的未来格
  记 icon + 图标匹配距离 icon_dist(1 − 匹配分);没认出的未来格 none;最右一格首领头像认出来记 boss + sift。

真帧 = 当前版本的备战存档帧(顶部节点条:当前格交叉剑、下面写「战斗」;未来格从左到右 = 菱形、
购物袋、交叉剑、三个箭头、宝箱、首领头像)。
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
from sr_od.application.currency_war.obs.cw_node_icon_matcher import ICON_TM_THR
from sr_od.application.currency_war.obs.cw_observation import (
    build_prep_node_chain,
    read_node_sequence,
)

_PREP: str = '货币战争-备战'
_FRAME: str = 'equipped_flame_read'
_SIG = ChannelSig(family='obs', actor='test', screen=_PREP, mode='read')


def test_prep_row_reads_label_and_builds_chain(test_context: SrTestContext) -> None:
    """当前格类型来自节点名标签;节点序列里未来格按图标记类型,菱形那格记 battle;首领头像那格头像比中记 boss。"""
    if not test_context.has_screen(_PREP, _FRAME):
        pytest.skip(f'存档截图缺失:screens/{_PREP}/{_FRAME}.webp')
    frame = test_context.load_screen(_PREP, _FRAME)

    slots = read_node_sequence(test_context, frame)

    assert slots is not None and [s.state for s in slots] == ['current'] + ['upcoming'] * 6, \
        None if slots is None else [s.state for s in slots]
    assert slots[0].node_type == 'battle', '当前格的类型来自它下面的节点名标签「战斗」'

    session = SimpleNamespace()
    gs = game_state_of(session)
    gs.observe(gs.node, NodeKey(plane=3, round_num=1), sig=_SIG)

    chain = build_prep_node_chain(session, slots)

    assert chain is not None and chain.plane == 3
    cells = [(c.token, c.channel) for c in chain.seq]
    assert cells == [(None, 'none'), ('battle', 'icon'), ('supply', 'icon'), ('battle', 'icon'),
                     ('encounter', 'icon'), ('reward', 'icon'), ('boss', 'sift')], cells
    assert all(chain.seq[i].icon_dist is not None and chain.seq[i].icon_dist <= 1 - ICON_TM_THR
               for i in (1, 2, 3, 4, 5)), '认出来的格子:图标匹配距离 = 1 − 匹配分,匹配分 ≥ 阈值'
    assert chain.seq[6].boss_good is not None, '首领格:头像比对的好匹配数记在 boss_good'
