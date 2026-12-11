"""位面过渡画面的读法测试(镜像 obs/cw_plane_transition_obs.py)。

锁的设计约定:

- ``read_plane_transition_frame``:当前赛季两张存档帧(进位面 2 / 进位面 3)上,金色圆盘读出的位面号对;
  底部节点行 7 格全找到、都没走过;前 6 格的图标 = 官方图标库的名字;推进点 = 「区域-空白点击」的中心;
  最右一格首领头像:裁片放大以后再比,两张都认得出(冷锋兵器工业 / 增熵能源集团;名字是对着模板图亲眼核过的);
- 上赛季那张(位面 1 打到奖励节点时):只锁结构——位面 1、9 格全找到、前 7 格走过(图标变灰)、
  走过的格子不认图标;不锁图标名(上赛季的渲染);
- 两条实机帧(第 7 局进位面 3 / 第 2 局开局进位面 1,只有 png 版本):判别力用例——
  菱形格 = 带投资策略选择的战斗节点,修后 token=battle / channel=icon(游戏内标签直证:
  进格后图标变交叉剑、标签读「战斗」),其余图标 → 类型的映射回归不变;
- ``build_transition_chain``:走过的格子 → dim;最右一格头像命中记 boss / 不中记 none;没走过的格子
  图标名在节点序列的类型词表里记类型、距离 = 1 − 匹配分,不在词表里的图标(茶歇)记 none;
  位面号读不出 / 没有格子 → None。

存档帧跑真识别(真画面档 + 真图标匹配 + 真首领头像比对),每张只读一次、结果给所有断言共用。
期望的图标名是游戏里真实的图标(官方图标库),匹配分只锁下限。
"""
from __future__ import annotations

from pathlib import Path

import pytest
from test.conftest import SrTestContext

from one_dragon.utils import cv2_utils
from sr_od.application.currency_war.obs import cw_plane_transition_obs as omod
from sr_od.application.currency_war.obs.cw_node_icon_matcher import ICON_TM_THR

_SCREEN: str = '货币战争-位面过渡'
_F_PLANE2: tuple[str, str] = (_SCREEN, 'enter_plane2')
_F_PLANE3: tuple[str, str] = (_SCREEN, 'enter_plane3')
_F_OLD_P1: tuple[str, str] = (_SCREEN, 'plane_1to2')
_PNG_P3: str = 'midgame_enter_plane3_live_g7'
_PNG_P1: str = 'opening_enter_plane1_live_g2'

#: 当前赛季两张帧上前 6 格的图标(官方图标库的名字)。
_ICONS: list[str] = ['battle', 'diamond', 'supply', 'battle', 'encounter', 'reward']


def _load(test_context: SrTestContext, frame: tuple[str, str]):
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    return test_context.load_screen(*frame)


def _load_png(name: str):
    """加载一张只有 png 版本的存档帧;缺图 skip(设计约定已由 webp 用例锁,帧缺失不误报)。"""
    path = Path(__file__).parents[5] / 'screens' / _SCREEN / f'{name}.png'
    if not path.exists():
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{name}.png')
    return cv2_utils.read_image(str(path))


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


def test_diamond_token_battle_on_plane3_live_frame(
        test_context: SrTestContext) -> None:
    """判别力(实机帧,第 7 局进位面 3):菱形格(第 2 格)token=battle / channel=icon;
    其余格图标 → 类型映射回归不变;末格首领头像比中(深穹智械科技)。"""
    reading = omod.read_plane_transition_frame(test_context, _load_png(_PNG_P3))

    assert reading.plane == 3 and [n.icon for n in reading.nodes[:6]] == _ICONS
    assert reading.nodes[1].score is not None and reading.nodes[1].score >= ICON_TM_THR, \
        '菱形格识别层健康:匹配分过阈值,缺的只是类型映射'
    assert not any(n.passed for n in reading.nodes)

    chain = omod.build_transition_chain(reading)

    assert chain is not None and chain.plane == 3
    assert [(c.token, c.channel) for c in chain.seq] == [
        ('battle', 'icon'), ('battle', 'icon'), ('supply', 'icon'),
        ('battle', 'icon'), ('encounter', 'icon'), ('reward', 'icon'),
        ('boss', 'sift')], [(c.token, c.channel) for c in chain.seq]
    assert chain.seq[1].icon_dist == pytest.approx(1 - reading.nodes[1].score, abs=1e-4), \
        '菱形格:icon_dist = 1 − 匹配分,与普通图标格同一记法'
    assert reading.nodes[-1].boss == '深穹智械科技'


def test_diamond_token_battle_on_plane1_live_frame(
        test_context: SrTestContext) -> None:
    """判别力(实机帧,第 2 局开局进位面 1):菱形格(第 3 格)token=battle / channel=icon;
    该帧位面 1 且无走过格,满足开局基线条件。末格首领头像比中(火花网络传媒)。"""
    reading = omod.read_plane_transition_frame(test_context, _load_png(_PNG_P1))

    assert reading.plane == 1 and len(reading.nodes) == 9
    assert reading.nodes[2].icon == 'diamond'
    assert reading.nodes[2].score is not None and reading.nodes[2].score >= ICON_TM_THR
    assert not any(n.passed for n in reading.nodes), '开局帧:没有走过的格子'

    chain = omod.build_transition_chain(reading)

    assert chain is not None and chain.plane == 1
    assert [(c.token, c.channel) for c in chain.seq] == [
        ('reward', 'icon'), ('reward', 'icon'), ('battle', 'icon'),
        ('battle', 'icon'), ('supply', 'icon'), ('battle', 'icon'),
        ('encounter', 'icon'), ('reward', 'icon'), ('boss', 'sift')], \
        [(c.token, c.channel) for c in chain.seq]
    assert chain.seq[2].icon_dist == pytest.approx(1 - reading.nodes[2].score, abs=1e-4)
    assert reading.nodes[-1].boss == '火花网络传媒'


def test_build_chain_cell_mapping() -> None:
    """链构造:走过的 → dim;末格头像命中(好匹配数记 boss_good)/ 不中;词表里的图标记类型、icon_dist = 1 − 匹配分;词表外记 none(菱形已收进词表 = battle,茶歇仍词表外)。"""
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
        ('battle', 'icon', 0.09, None), (None, 'dim', None, None), ('battle', 'icon', 0.09, None),
        (None, 'none', None, None), (None, 'none', None, None), ('boss', 'sift', None, 10)], cells
    assert [(c.token, c.channel) for c in miss.seq] == [('reward', 'icon'), (None, 'none')], \
        '末格头像没命中 → none,不回落图标匹配'

    unknown_plane = omod.PlaneTransitionFrameReading(plane=None, nodes=[node(0, icon='battle', score=0.9)])
    empty = omod.PlaneTransitionFrameReading(plane=2, nodes=[])
    assert omod.build_transition_chain(unknown_plane) is None, '看不出金色圆盘是哪个位面:不猜'
    assert omod.build_transition_chain(empty) is None
