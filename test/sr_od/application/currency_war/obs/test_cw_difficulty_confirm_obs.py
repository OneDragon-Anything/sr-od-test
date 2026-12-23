"""难度确认画面读数层测试(纯函数解析 + 归档帧真读真值)。

锁的设计约定(obs/cw_difficulty_confirm_obs.py,读法证据帧 =
sr-od-test/screens/货币战争-难度确认/):

- 纯函数:职级代号精确匹配与称号拼接容错(A5 / A6投资 / A8-5)、正整数解析、焦点带档位号排除锁图标
  误读与取最高字框;
- 真帧真值:当前第 4 档、拖到顶第 3 档(全屏漏检走裁剪兜底)、第 5 档锁定(排除锁图标误读)、
  两位数档位(A8 第 40 档)、带锁第 4 档(锁图标与档位号熔合成一个框,门判在场、相交排除拒掉熔合框,
  恢复重读从锁区右侧读回档位号);
- 什么都没读到的帧:三项全 None;某个读区没建档时区域名记进 areas_missing。

真帧测试走 test_context 真实 OCR(conftest 磁盘 memo 温缓存);慢计算只算一次。
"""

from __future__ import annotations

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from sr_od.application.currency_war.obs import cw_difficulty_confirm_obs as mod
from sr_od.application.currency_war.obs.cw_difficulty_confirm_obs import (
    TIER_AREA,
    parse_positive_int,
    parse_selected_difficulty,
    pick_tier_number,
    read_difficulty_confirm_frame,
    read_selected_difficulty,
)


def test_parse_selected_difficulty() -> None:
    """职级代号:整段精确优先,称号拼接降级提取,非职级文字返回空串。"""
    assert parse_selected_difficulty(['A5', '紫金']) == 'A5'
    assert parse_selected_difficulty(['A8-5']) == 'A8-5'
    assert parse_selected_difficulty(['A6投资']) == 'A6'
    assert parse_selected_difficulty(['A8财富']) == 'A8'
    assert parse_selected_difficulty(['A5B']) == ''
    assert parse_selected_difficulty(['当前职级难度效果', '敌人难度+1']) == ''
    assert parse_selected_difficulty([]) == ''


def test_parse_positive_int_and_pick_tier_number() -> None:
    """正整数解析与焦点带档位挑框:排除 0 与锁图标误读、忽略非数字、多块取字高最高。
    锁图标在场时拒掉和它认成一框的识别框,锁不在场不拒。"""
    assert parse_positive_int(['35']) == 35
    assert parse_positive_int(['敌人难度', '108']) == 108
    assert parse_positive_int(['0']) is None
    assert parse_positive_int(['晋升赛']) is None

    lock_rect = Rect(201, 397, 246, 450)
    hits = [
        OcrMatchResult(c=0.57, x=190, y=393, w=61, h=62, data='6'),
        OcrMatchResult(c=1.00, x=245, y=379, w=70, h=99, data='5'),
    ]
    assert pick_tier_number(hits, lock_rect) == 5
    # 即使不传 lock_rect,也按字高优先选出大数字
    assert pick_tier_number(hits, None) == 5
    assert pick_tier_number([OcrMatchResult(c=0.95, x=245, y=380, w=60, h=80, data='0')],
                            lock_rect) is None
    assert pick_tier_number([OcrMatchResult(c=0.95, x=220, y=400, w=100, h=40, data='晋升赛')],
                            lock_rect) is None
    # 锁图标和档位号认成一个框(证据帧裁剪路径的真框,与锁区相交 11.9%):锁图标在场就拒
    fused = OcrMatchResult(c=0.85, x=190, y=354, w=156, h=129, data='84')
    assert pick_tier_number([fused], lock_rect, lock_present=True) is None
    # 两位数档的真框(a8 裁剪路径,与锁区相交 13%):锁图标不在场就不拒
    two_digit = OcrMatchResult(c=1.00, x=201, y=366, w=157, h=117, data='40')
    assert pick_tier_number([two_digit], lock_rect, lock_present=False) == 40


@pytest.mark.parametrize(
    ('state', 'expected_rank', 'expected_tier', 'expected_enemy'),
    [
        ('a5_第4档-当前', 'A5', 4, 35),
        ('a5_第3档-拖到顶', 'A5', 3, 34),
        ('a5_第5档-锁定', 'A5', 5, 36),
        ('a8', 'A8', 40, 108),
        ('a8_第4档-锁定', 'A8', 4, 70),
    ],
)
def test_frame_truth(
    test_context: SrTestContext,
    state: str,
    expected_rank: str,
    expected_tier: int,
    expected_enemy: int,
) -> None:
    """存档帧真值:职级、档位序号、敌人难度一次读准。"""
    screen_name = '货币战争-难度确认'
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    screen = test_context.load_screen(screen_name, state)

    reading = read_difficulty_confirm_frame(test_context, screen)

    assert reading.areas_missing == []
    assert reading.rank == expected_rank
    assert reading.tier == expected_tier
    assert reading.enemy_difficulty == expected_enemy
    assert read_selected_difficulty(test_context, screen) == expected_rank


def test_two_digit_tier_recovered_by_reread_when_lock_present(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门开着时,两位数档自己的框与锁区相交 13%,两条路径都被拒;恢复重读从锁区右侧读回「40」。
    锁的是恢复重读的裁剪左缘不能再往右挪:「4」被削,读数就不稳。"""
    screen_name = '货币战争-难度确认'
    if not test_context.has_screen(screen_name, 'a8'):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/a8.webp')
    monkeypatch.setattr(mod, '_focus_lock_present', lambda ctx, screen: True)
    screen = test_context.load_screen(screen_name, 'a8')

    assert read_difficulty_confirm_frame(test_context, screen).tier == 40


def test_blank_frame_and_missing_area(test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """什么都没读到的帧三项全 None;缺失的读区名记进 areas_missing。"""
    screen = np.zeros((1080, 1920, 3), dtype=np.uint8)
    real_area_rect = mod._area_rect
    monkeypatch.setattr(mod, '_area_rect', lambda ctx, name, screen_name='货币战争-备战':
                        None if name == TIER_AREA
                        else real_area_rect(ctx, name, screen_name))

    reading = read_difficulty_confirm_frame(test_context, screen)

    assert reading.rank is None
    assert reading.tier is None
    assert reading.enemy_difficulty is None
    assert reading.areas_missing == [TIER_AREA]
