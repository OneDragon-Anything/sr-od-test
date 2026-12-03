"""货币战争 幕后茶歇画面的读法测试(文件镜像 src cw_tea_break_obs.py)。

锁的设计约定:

- 画面态由标题词面判:首页「幕后茶歇」/ 分支「享用茶歇」;
- 分支态选项 = 纵向聚合的选项卡,点击框 = 选项卡包围盒(中心落卡体);
- 首页态选项 = 横向聚合的双卡,点击框 = 卡上按钮框(词面「摇一摇」「聊一聊」命中的那一块),
  不是卡包围盒——首页交互是点按钮进分支。

真帧上的文字识别只跑一次(模块级缓存)。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs.cw_tea_break_obs import (
    TEA_BREAK_SCREEN,
    TeaBreakFrameReading,
    read_tea_break_frame,
)

_READINGS: dict[str, TeaBreakFrameReading] = {}


def _reading(test_context: SrTestContext, state: str) -> TeaBreakFrameReading:
    if state not in _READINGS:
        if not test_context.has_screen(TEA_BREAK_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{TEA_BREAK_SCREEN}/{state}.webp')
        _READINGS[state] = read_tea_break_frame(
            test_context, test_context.load_screen(TEA_BREAK_SCREEN, state))
    return _READINGS[state]


def test_branch_frame_reads_option_cards(test_context: SrTestContext) -> None:
    """分支态(首页点过一张卡之后):两选项自上而下——回血选项(含「回复」「生命」)+「返回」;
    点击框 = 选项卡包围盒(落在选项卡读区内)。"""
    r = _reading(test_context, '分支选项')
    assert r.kind == 'branch'
    assert len(r.units) == 2
    assert '回复' in r.units[0][0] and '生命' in r.units[0][0]
    assert r.units[1][0] == '返回'
    for _text, box in r.units:
        assert box[0] >= 1125 and box[2] <= 1860 and box[1] >= 385 and box[3] <= 865, box


def test_home_frame_reads_cards_with_button_boxes(
    test_context: SrTestContext) -> None:
    """首页态:左右两张卡各一个单元,自左向右;点击框 = 卡上按钮框(矮、窄),
    不是卡包围盒——回血卡的按钮词面「摇一摇」、另一张「聊一聊」。"""
    r = _reading(test_context, '首页双卡')
    assert r.kind == 'home'
    assert len(r.units) == 2
    left, right = r.units
    assert left[1][2] <= 960 < right[1][0], '两卡自左向右'
    assert '摇一摇' in right[0] and '生命' in right[0]
    assert '聊一聊' in left[0]
    for _text, box in r.units:
        assert box[3] - box[1] <= 60 and box[2] - box[0] <= 260, f'应是按钮框,实际 {box}'
