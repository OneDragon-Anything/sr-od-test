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


def test_prep_row_boss_label_covers_boss_slot_only(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """「首领」标签只允许落到最右首领槽:boss 前夕当前格在相邻槽时,标签属即将到来的
    boss 槽,不得覆盖当前格;boss 当轮(当前格 = 最右槽)照常落槽。

    「首领」标签不止出现在当前节点下方——boss 前夕也画在即将到来的 boss 槽下
    (308c7b25a 2-7 局 P0 先例);节点条槽距 96px < 标签位置门容差 110,位置门对
    相邻槽无判别力,故 boss 标签的覆盖以「当前格即最右槽」为准(槽对象同一性,
    不引入紧容差)。回归背景:boss 轮次门 None 洞修复后位置门放行 x 对齐标签,
    boss 前夕最后一轮备战帧(当前格 idx7,cx=1259)会吃下 boss 槽标签(x≈1355,
    差 96≤110)把 idx7 误标 boss。标签 OCR 桩注入(标签形态构造,帧内原本无
    「首领」标签在场);帧 = 第 9 局金血首领局归档帧:1-8 备战帧真实当前格
    idx7、1-9 首领当轮帧当前格 idx8 = 最右槽。
    """
    from sr_od.application.currency_war.obs import cw_observation as obs
    _eve, _boss_round = '节点条-9局1-8', '节点条-9局1-9首领当轮'
    for state in (_eve, _boss_round):
        if not test_context.has_screen(_PREP, state):
            pytest.skip(f'存档截图缺失:screens/{_PREP}/{state}.webp')
    monkeypatch.setattr(obs, '_node_type_label',
                        lambda ctx, screen: ('boss', 1355))

    slots = read_node_sequence(test_context, test_context.load_screen(_PREP, _eve))

    assert slots is not None and slots[7].state == 'current', \
        None if slots is None else [s.state for s in slots]
    assert slots[7].node_type is None, \
        'boss 前夕:「首领」标签属 upcoming boss 槽,不得覆盖相邻当前格(idx7)'
    assert slots[-1].node_type is None, \
        '未到 boss 的首领槽类型只由头像比对定,标签覆盖不得落在最右槽外的写面上'

    slots9 = read_node_sequence(test_context, test_context.load_screen(_PREP, _boss_round))

    assert slots9 is not None and slots9[-1].state == 'current', \
        None if slots9 is None else [s.state for s in slots9]
    assert slots9[-1].node_type == 'boss', \
        'boss 当轮:当前格即最右槽,「首领」标签应照常落到首领槽(主形态不误拦)'
