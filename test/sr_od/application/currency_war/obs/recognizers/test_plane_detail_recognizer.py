"""位面详情节点条识别(``classify_node_bar`` 多尺度模板匹配 + ``PlaneDetailRecognizer``
extras 契约)fixture 回归。

锁的设计约定(标定依据见 src plane_detail_recognizer.py 常量注释与模板库 README):
- 节点条为均匀网格,识别 = 官方图标模板(assets/template/cw_plane_node_icons/,128px 原尺寸)
  灰度多尺度 TM + 节点行 y 过滤 + 网格补槽;类型口径与详情条「文本-节点类型名」游戏内名一致:
  battle/encounter/supply/reward/boss/tea_break;
- **末位槽恒 boss**(按位置定):首领节点实机渲染为头像+星芒框,翼形徽章模板匹配不到
  ——锁这个物理事实,槽位仍按网格产出 boss(伙伴贴纸遮挡首领帧不产生 unknown 槽);
- 七节点帧(位面 2/3,间距 181)与九节点帧(位面 1,间距 136)两种网格都回归;
- 当前节点金环高亮态照常命中(匹配分最低的形态,阈值下限的标定依据);
- diamond = 游戏内名未实证的图标(视觉名占位),照实出现在读数里;
- 识别器 extras 契约:``{'node_types': [{slot, type, cx, cy}, ...]}``,slot 条内 1 基。

fixture:货币战争-位面详情/位面2-七节点-幕后茶歇.webp(七节点,末位被奇遇伙伴贴纸遮挡)、
位面boss图标位-补给图标-语料帧A.png(九节点,1-1 奖励为当前节点)、
位面boss图标位-战斗图标-语料帧.png(七节点,末位第 6 槽为奖励)。缺帧/缺模板 → skip。
"""
from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np
import pytest

from one_dragon.base.geometry.rectangle import Rect
from sr_od.application.currency_war.obs.recognizers.plane_detail_recognizer import (
    classify_node_bar,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext

#: 节点条搜索带 = 画面档「区域-节点条」pc_rect(建档单一源的测试侧镜像)
_NODE_BAR_RECT = Rect(385, 514, 1596, 661)

#: 端到端帧:位面 2 七节点(当前 2-1 战斗;末位首领被贴纸遮挡 → 按位置落 boss)
_SEVEN_NODE_FRAME = '位面2-七节点-幕后茶歇'

#: 九节点帧真值(1-1 奖励为当前节点,人工核图确认的图标序列)
_NINE_NODE_EXPECTED = ['reward', 'reward', 'diamond', 'battle', 'supply',
                       'battle', 'encounter', 'tea_break', 'boss']

#: 七节点帧真值(末位第 6 槽为奖励节点的变体序列)
_SEVEN_REWARD_VARIANT_EXPECTED = ['battle', 'diamond', 'supply', 'battle',
                                  'encounter', 'reward', 'boss']


def _screens_dir() -> Path:
    """向上定位中央归档库 ``screens/``(同 test_battle_prep_recognizer 手法)。"""
    p = Path(__file__)
    while p != p.parent:
        cand = p / 'screens'
        if cand.is_dir() and (any(cand.glob('*/*.webp')) or any(cand.glob('*/*.png'))):
            return cand
        p = p.parent
    raise RuntimeError('未找到 screens/ 归档库')


@cache
def _load_frame(name: str) -> np.ndarray | None:
    """读 fixture 帧(RGB 口径,框架截图同口径);缺失 → None。"""
    d = _screens_dir() / '货币战争-位面详情'
    for suffix in ('.webp', '.png'):
        f = d / f'{name}{suffix}'
        if f.is_file():
            img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
            return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    return None


def _require_frame(name: str) -> np.ndarray:
    img = _load_frame(name)
    if img is None:
        pytest.skip(f'存档截图缺失:screens/货币战争-位面详情/{name}')
    return img


def test_seven_node_frame_reads_full_sequence() -> None:
    """七节点帧(位面 2):全序列按游戏内名读出、槽号 1-7、末位贴纸遮挡仍落 boss。

    真值人工核图确认:当前 2-1 战斗(金环高亮态=阈值下限标定形态) → 菱形 → 补给 →
    战斗 → 遭遇 → 幕后茶歇 → 首领(被奇遇伙伴贴纸遮住图标)。
    """
    out = classify_node_bar(_require_frame(_SEVEN_NODE_FRAME), _NODE_BAR_RECT)
    assert out is not None
    assert [(d['slot'], d['type']) for d in out] == [
        (1, 'battle'), (2, 'diamond'), (3, 'supply'), (4, 'battle'),
        (5, 'encounter'), (6, 'tea_break'), (7, 'boss')]
    # 几何契约:节点一行排布(cy 恒定)+ 均匀网格 + 点击坐标为 1080p 绝对值
    cys = {d['cy'] for d in out}
    assert max(cys) - min(cys) <= 6
    xs = [d['cx'] for d in out]
    assert all(440 <= x <= 1535 for x in xs)
    diffs = [b - a for a, b in zip(xs, xs[1:], strict=False)]
    assert all(abs(d - 181) <= 3 for d in diffs)


def test_nine_node_frame_reads_full_sequence() -> None:
    """九节点帧(位面 1):变间距网格(136) + 奖励/茶歇读数 + 当前节点高亮态照常命中。"""
    out = classify_node_bar(
        _require_frame('位面boss图标位-补给图标-语料帧A'), _NODE_BAR_RECT)
    assert out is not None
    assert [d['type'] for d in out] == _NINE_NODE_EXPECTED
    assert [d['slot'] for d in out] == list(range(1, len(_NINE_NODE_EXPECTED) + 1))
    xs = [d['cx'] for d in out]
    diffs = [b - a for a, b in zip(xs, xs[1:], strict=False)]
    assert all(abs(d - 136) <= 3 for d in diffs)


def test_seven_node_reward_variant_sequence() -> None:
    """七节点奖励变体帧:第 6 槽为奖励节点(真值人工核图确认),识别不与茶歇混淆。"""
    out = classify_node_bar(
        _require_frame('位面boss图标位-战斗图标-语料帧'), _NODE_BAR_RECT)
    assert out is not None
    assert [d['type'] for d in out] == _SEVEN_REWARD_VARIANT_EXPECTED


def test_recognizer_extras_contract(test_context: SrTestContext) -> None:
    """识别器 extras 契约:键名 node_types、元素字段 slot/type/cx/cy、槽号 1 基 int。

    跑真实画面档 area 读取路径(screen_loader),不走测试侧镜像 rect。
    """
    from sr_od.application.currency_war.obs.recognizers.plane_detail_recognizer import (
        PlaneDetailRecognizer,
    )
    if not test_context.has_screen('货币战争-位面详情', _SEVEN_NODE_FRAME):
        pytest.skip(f'存档截图缺失:screens/货币战争-位面详情/{_SEVEN_NODE_FRAME}.webp')
    frame = test_context.load_screen('货币战争-位面详情', _SEVEN_NODE_FRAME)
    extras = PlaneDetailRecognizer().recognize(test_context, frame, None)  # type: ignore[arg-type]
    assert extras is not None and set(extras.keys()) == {'node_types'}
    nodes = extras['node_types']
    assert len(nodes) == 7
    assert nodes[0] == {'slot': 1, 'type': 'battle', 'cx': nodes[0]['cx'], 'cy': nodes[0]['cy']}
    assert all(isinstance(d['slot'], int) and isinstance(d['cx'], int)
               and isinstance(d['cy'], int) for d in nodes)
    assert {d['type'] for d in nodes} == {
        'battle', 'diamond', 'supply', 'encounter', 'tea_break', 'boss'}
