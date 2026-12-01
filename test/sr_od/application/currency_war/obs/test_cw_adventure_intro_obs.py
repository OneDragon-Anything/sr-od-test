"""备战-奇遇介绍浮层读数层测试(纯函数拼行 + 归档帧真读真值)。

锁的设计约定(obs/cw_adventure_intro_obs.py,读法证据帧 =
sr-od-test/screens/货币战争-备战-奇遇介绍/介绍浮层):

- 纯函数:多行文字按阅读顺序(从上到下、同行按左边界从左到右)拼接,容忍同行几像素的纵坐标偏移,
  空列表或纯空白返回 None;
- 真帧真值:伙伴名牌「杨叔」、气泡说明「杨叔准备好了机械支援计划。」、两行具体效果说明拼成一整段;
- 什么都没读到的帧:三项都是 None;某个读区没建档时区域名记进 areas_missing。

真帧测试走 test_context 真实 OCR(conftest 磁盘 memo 温缓存);慢计算只算一次。
"""

from __future__ import annotations

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from one_dragon.utils import str_utils
from sr_od.application.currency_war.obs import cw_adventure_intro_obs as mod
from sr_od.application.currency_war.obs.cw_adventure_intro_obs import (
    BUBBLE_AREA,
    join_ocr_reading_order,
    read_adventure_intro_frame,
)

_FRAME: tuple[str, str] = ('货币战争-备战-奇遇介绍', '介绍浮层')

#: 归档帧上的游戏真实内容(对照画面原文)。
_EXPECTED_PARTNER: str = '杨叔'
_EXPECTED_BUBBLE: str = '杨叔准备好了机械支援计划。'
_EXPECTED_DESC: str = (
    '召唤以150速度行动的贝洛伯格机器人，行动时攻击敌方全体并造成400%基础伤害的'
    '火属性伤害，并使本场战斗中造成最多伤害的角色立即行动。'
)


def test_join_ocr_reading_order() -> None:
    """同行小偏差按 x 排序、跨行按 y 排序;空/空白返回 None。"""
    items = [
        OcrMatchResult(c=1.0, x=740, y=545, w=200, h=28, data='第二行'),
        OcrMatchResult(c=1.0, x=900, y=512, w=120, h=28, data='右半段'),
        OcrMatchResult(c=1.0, x=740, y=516, w=140, h=28, data='第一行'),
        OcrMatchResult(c=1.0, x=800, y=520, w=20, h=20, data='   '),
    ]
    assert join_ocr_reading_order(items) == '第一行右半段第二行'
    assert join_ocr_reading_order([]) is None
    assert join_ocr_reading_order([OcrMatchResult(c=1.0, x=0, y=0, w=10, h=10, data=' ')]) is None


def test_frame_truth(test_context: SrTestContext) -> None:
    """存档帧真值:伙伴名、气泡说明、两行具体效果说明一次读全。"""
    screen_name, state = _FRAME
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    screen = test_context.load_screen(screen_name, state)

    reading = read_adventure_intro_frame(test_context, screen)

    assert reading.areas_missing == []
    assert str_utils.find_by_lcs(_EXPECTED_PARTNER, reading.partner_name or '', percent=0.9), reading
    assert str_utils.find_by_lcs(_EXPECTED_BUBBLE, reading.bubble or '', percent=0.85), reading
    assert str_utils.find_by_lcs(_EXPECTED_DESC, reading.description or '', percent=0.9), reading


def test_blank_frame_and_missing_area(test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """什么都没读到的帧三项全 None;缺失的读区名记进 areas_missing。"""
    screen = np.zeros((1080, 1920, 3), dtype=np.uint8)
    real_area_rect = mod._area_rect
    monkeypatch.setattr(mod, '_area_rect', lambda ctx, name, screen_name='货币战争-备战':
                        None if name == BUBBLE_AREA
                        else real_area_rect(ctx, name, screen_name))

    reading = read_adventure_intro_frame(test_context, screen)

    assert reading.partner_name is None
    assert reading.bubble is None
    assert reading.description is None
    assert reading.areas_missing == [BUBBLE_AREA]
