"""位面过渡画面的读法测试(镜像 obs/cw_plane_transition_obs.py)。

锁的设计约定:

- ``read_plane_transition_frame``:当前赛季两张存档帧(进位面 2 / 进位面 3)上,金色圆盘读出的位面号对;
  底部节点行 7 格全找到、都没走过;前 6 格的图标 = 官方图标库的名字;推进点 = 「区域-空白点击」的中心;
  最右一格首领头像:裁片放大以后再比,两张都认得出(冷锋兵器工业 / 增熵能源集团;名字是对着模板图亲眼核过的);
- 上赛季那张(位面 1 打到奖励节点时):只锁结构——位面 1、9 格全找到、前 7 格走过(图标变灰)、
  走过的格子不认图标;不锁图标名(上赛季的渲染);
- ``build_transition_chain``:走过的格子 → dim;最右一格头像命中记 boss / 不中记 none;没走过的格子
  图标名在节点序列的类型词表里记类型、距离 = 1 − 匹配分,不在词表里的图标(菱形、茶歇)记 none;
  位面号读不出 / 没有格子 → None。

三张存档帧跑真识别(真画面档 + 真图标匹配 + 真首领头像比对),每张只读一次、结果给所有断言共用。
期望的图标名是游戏里真实的图标(官方图标库),匹配分只锁下限。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs import cw_plane_transition_obs as omod
from sr_od.application.currency_war.obs.cw_node_icon_matcher import ICON_TM_THR

_SCREEN: str = '货币战争-位面过渡'
_F_PLANE2: tuple[str, str] = (_SCREEN, 'enter_plane2')
_F_PLANE3: tuple[str, str] = (_SCREEN, 'enter_plane3')
_F_OLD_P1: tuple[str, str] = (_SCREEN, 'plane_1to2')

#: 当前赛季两张帧上前 6 格的图标(官方图标库的名字)。
_ICONS: list[str] = ['battle', 'diamond', 'supply', 'battle', 'encounter', 'reward']


def _load(test_context: SrTestContext, frame: tuple[str, str]):
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    return test_context.load_screen(*frame)


def test_current_season_frames_read_plane_row_and_boss(
        test_context: SrTestContext) -> None:
    """进位面 2 / 进位面 3:位面号、7 格、图标、都没走过、推进点、首领头像。"""
    r2 = omod.read_plane_transition_frame(test_context, _load(test_context, _F_PLANE2))
    r3 = omod.read_plane_transition_frame(test_context, _load(test_context, _F_PLANE3))

    for reading, plane in ((r2, 2), (r3, 3)):
        assert reading.plane == plane, reading.plane
        assert reading.continue_point == (1505, 950)
        assert [n.idx for n in reading.nodes] == list(range(7)), [n.idx for n in reading.nodes]
        assert [n.icon for n in reading.nodes[:6]] == _ICONS, [n.icon for n in reading.nodes]
        assert all(n.score is not None and n.score >= ICON_TM_THR for n in reading.nodes[:6])
        assert not any(n.passed for n in reading.nodes), '刚换位面:没有走过的格子'
        xs = [n.cx for n in reading.nodes]
        assert xs == sorted(xs) and 400 <= xs[0] <= 430 and 1490 <= xs[-1] <= 1520, xs
        assert all(n.icon is None for n in reading.nodes[6:]), '最右一格是首领头像,不认图标'
    assert r2.nodes[-1].boss == '冷锋兵器工业', '进位面 2 那张的首领头像:金发少年头像'
    assert r3.nodes[-1].boss == '增熵能源集团', '进位面 3 那张的首领头像:戴兜帽的面具像'


def test_last_season_frame_structure(test_context: SrTestContext) -> None:
    """上赛季那张(位面 1 打到奖励节点时):位面 1、9 格全找到、前 7 格走过且不认图标。"""
    reading = omod.read_plane_transition_frame(test_context, _load(test_context, _F_OLD_P1))

    assert reading.plane == 1
    assert len(reading.nodes) == 9, [n.idx for n in reading.nodes]
    assert [n.passed for n in reading.nodes] == [True] * 7 + [False, False]
    assert all(n.icon is None for n in reading.nodes[:7]), '走过的格子不认图标'


def test_build_chain_cell_mapping() -> None:
    """链构造:走过的 → dim;末格头像命中(好匹配数记 boss_good)/ 不中;词表里的图标记类型、icon_dist = 1 − 匹配分;词表外记 none。"""
    def node(idx: int, **kw) -> omod.TransitionNode:
        return omod.TransitionNode(idx=idx, cx=0, cy=0, **kw)

    hit = omod.build_transition_chain(omod.PlaneTransitionFrameReading(plane=3, nodes=[
        node(0, icon='battle', score=0.91),
        node(1, passed=True, icon=None),
        node(2, icon='diamond', score=0.91),
        node(3, icon='tea_break', score=0.95),
        node(4),
        node(5, boss='冷锋兵器工业', boss_good=10),
    ]))
    miss = omod.build_transition_chain(omod.PlaneTransitionFrameReading(
        plane=3, nodes=[node(0, icon='reward', score=0.9), node(1)]))

    cells = [(c.token, c.channel, c.icon_dist, c.boss_good) for c in hit.seq]
    assert hit.plane == 3 and cells == [
        ('battle', 'icon', 0.09, None), (None, 'dim', None, None), (None, 'none', None, None),
        (None, 'none', None, None), (None, 'none', None, None), ('boss', 'sift', None, 10)], cells
    assert [(c.token, c.channel) for c in miss.seq] == [('reward', 'icon'), (None, 'none')], \
        '末格头像没命中 → none,不回落图标匹配'

    unknown_plane = omod.PlaneTransitionFrameReading(plane=None, nodes=[node(0, icon='battle', score=0.9)])
    empty = omod.PlaneTransitionFrameReading(plane=2, nodes=[])
    assert omod.build_transition_chain(unknown_plane) is None, '看不出金色圆盘是哪个位面:不猜'
    assert omod.build_transition_chain(empty) is None
