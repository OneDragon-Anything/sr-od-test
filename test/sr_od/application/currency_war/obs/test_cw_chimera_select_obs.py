"""货币战争 奇兽花园选择画面的读法测试(文件镜像 src cw_chimera_select_obs.py)。

锁的设计约定:

- 一个画面两种面板:标题区命中「奇兽花园」= 招聘面板;标题是道具名 = 道具使用面板;
- 招聘面板候选固定三张(点击点 = 选项卡中心);道具面板候选在卡带内按名字定位(点击点 = 名字簇中心 x,
  卡带中心 y),「详情」与不足两个汉字的装饰记号不算名字,拆成多段的名字并回一簇;
- 选中态 = 「请选择奇美拉」提示不在场;刷新剩余次数读不到(3 档面板没有刷新区)= None,刷新用完读 0。

真帧上的文字识别每张图只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.obs.cw_chimera_select_obs import (
    CHIMERA_SELECT_SCREEN,
    ChimeraSelectFrameReading,
    cluster_item_names,
    filter_item_name_rows,
    read_chimera_select_frame,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext


_READINGS: dict[str, ChimeraSelectFrameReading] = {}


def _require_frame(test_context: SrTestContext, state: str) -> ChimeraSelectFrameReading:
    """加载一张奇兽花园选择存档图、认一遍;读数模块级缓存共用;缺图 skip。"""
    global _READINGS
    if state in _READINGS:
        return _READINGS[state]
    if not test_context.has_screen(CHIMERA_SELECT_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{CHIMERA_SELECT_SCREEN}/{state}.webp')
    _READINGS[state] = read_chimera_select_frame(
        test_context, test_context.load_screen(CHIMERA_SELECT_SCREEN, state))
    return _READINGS[state]


def test_item_name_rows_filter_and_cluster() -> None:
    """道具面板名字筛与簇:「详情」与单字符记号剔除;同一名字拆成两段并回一簇,簇中心取两段平均。"""
    rows = [('详情', 932, 403), ('x', 820, 350), ('努努斯', 922, 350),
            ('咕噜', 1140, 350), ('鱼儿', 1180, 350), ('详情', 1179, 403)]
    names = filter_item_name_rows(rows, y_lo=330, y_hi=375)
    assert names == [('努努斯', 922), ('咕噜', 1140), ('鱼儿', 1180)]
    assert cluster_item_names(names) == [('努努斯', 922), ('咕噜鱼儿', 1160)]
    # 相距远的两段是两个候选,不并簇。
    assert cluster_item_names([('金币', 500), ('蜜果羹', 900)]) == [('金币', 500), ('蜜果羹', 900)]


def test_recruit_panel_frames(test_context: SrTestContext) -> None:
    """招聘面板三帧:未选态 / 已选态 / 5 档可刷新 + 刷新后读 0 且出道具候选;候选数与点击点固定。"""
    unselected = _require_frame(test_context, '3档-未选择')
    assert (unselected.title, unselected.is_recruit, unselected.selected, unselected.refresh_left) \
        == ('奇兽花园', True, False, None)
    assert [c.name for c in unselected.candidates] == ['燕麦粥', '努努斯', '猫咪神偷']
    assert [c.xy for c in unselected.candidates] == [(638, 305), (1050, 305), (1458, 305)]

    selected = _require_frame(test_context, '3档-已选努努斯')
    assert selected.selected is True

    tier5 = _require_frame(test_context, '5档-可刷新')
    assert tier5.refresh_left == 1
    # 升星版卡:效果文字带「→」。
    assert any('→' in c.effect for c in tier5.candidates)

    after = _require_frame(test_context, '5档-刷新后-道具候选')
    assert after.refresh_left == 0
    assert [c.name for c in after.candidates] == ['猫咪神偷', '奇美拉投影仪', '奇巧零食']


def test_item_panel_frame(test_context: SrTestContext) -> None:
    """道具使用面板:标题 = 道具名,不是招聘面板;候选 = 已入住奇美拉,点击点 y = 卡带中心。"""
    reading = _require_frame(test_context, '道具面板-奇巧零食')
    assert (reading.title, reading.is_recruit, reading.selected, reading.refresh_left) \
        == ('奇巧零食', False, False, None)
    assert [c.name for c in reading.candidates] == ['努努斯', '咕噜鱼儿']
    assert all(c.xy is not None and c.xy[1] == 302 for c in reading.candidates)
    assert all(c.effect == '' for c in reading.candidates)
