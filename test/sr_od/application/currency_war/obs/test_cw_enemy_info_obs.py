"""遭遇敌人信息与敌人信息浮层读数层测试(纯函数解析 + 归档帧真读真值)。

锁的设计约定(obs/cw_enemy_info_obs.py):

- 纯函数:「敌人难度 N」与「敌人难度 N+M」解析(含 0 与越界拒收)、右侧选中敌人名去等级后缀与
  间隔号归一(跳过纯等级段与右侧弱点图标杂字);
- 真帧真值:
  - 货币战争-遭遇敌人信息 本季帧(遭遇其二/其三):页签激活态与点击点、38+19、词缀、天谴先锋;
  - 货币战争-遭遇敌人信息 上季帧(遭遇其一/其二):108+6、词缀、破晓战队·赤焰;
  - 货币战争-敌人信息浮层 备战帧:无页签、108、四词缀、鸣雷造物;
  - 货币战争-敌人信息浮层 逐光捡金帧:无底部栏(难度 None、词缀空)、选敌「身陷樊笼的往昔」;
- 空白帧与缺读区:不伪造,缺失区域名记进 areas_missing。
"""

from __future__ import annotations

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from one_dragon.utils import str_utils
from sr_od.application.currency_war.obs import cw_enemy_info_obs as mod
from sr_od.application.currency_war.obs.cw_enemy_info_obs import (
    DIFFICULTY_AREA,
    ENCOUNTER_ENEMY_INFO_SCREEN,
    ENEMY_INFO_SCREEN,
    canonicalize_affix_per_item,
    parse_enemy_difficulty_pair,
    parse_selected_enemy_name,
    read_enemy_info_frame,
)


def test_parse_enemy_difficulty_pair() -> None:
    """敌人难度与遭遇加成解析:纯基础、带 +加成、0/越界/无前缀拒收。"""
    assert parse_enemy_difficulty_pair(['敌人难度 38+19']) == (38, 19)
    assert parse_enemy_difficulty_pair(['敌人难度108+6']) == (108, 6)
    assert parse_enemy_difficulty_pair(['敌人难度108']) == (108, None)
    assert parse_enemy_difficulty_pair(['敌人难度0']) == (None, None)
    assert parse_enemy_difficulty_pair(['敌人难度 38+0']) == (38, None)
    assert parse_enemy_difficulty_pair(['普通文本']) == (None, None)


def test_parse_selected_enemy_name() -> None:
    """右侧选中敌人名:去等级后缀、归一间隔号、按左边界优先并跳过纯等级段。"""
    assert parse_selected_enemy_name([
        OcrMatchResult(c=0.9, x=1780, y=210, w=40, h=25, data='包来'),
        OcrMatchResult(c=0.95, x=1334, y=207, w=420, h=37, data='「身陷樊笼的往昔」／等级90'),
    ]) == '「身陷樊笼的往昔」'
    assert parse_selected_enemy_name([
        OcrMatchResult(c=0.95, x=1317, y=242, w=264, h=41, data='天谴先锋 / 等级 90'),
    ]) == '天谴先锋'
    assert parse_selected_enemy_name([
        OcrMatchResult(c=0.95, x=1315, y=245, w=220, h=35, data='破晓战队•赤焰'),
        OcrMatchResult(c=0.95, x=1565, y=247, w=107, h=31, data='/ 等级 90'),
    ]) == '破晓战队·赤焰'
    assert parse_selected_enemy_name([
        OcrMatchResult(c=0.95, x=1565, y=247, w=107, h=31, data='/ 等级 90'),
    ]) is None


def test_encounter_current_season_frame(test_context: SrTestContext) -> None:
    """遭遇敌人信息本季存档帧:遭遇其二(高亮)/遭遇其三、38+19、词缀与天谴先锋。"""
    state = '遭遇其二-其三'
    if not test_context.has_screen(ENCOUNTER_ENEMY_INFO_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{ENCOUNTER_ENEMY_INFO_SCREEN}/{state}.webp')
    screen = test_context.load_screen(ENCOUNTER_ENEMY_INFO_SCREEN, state)

    reading = read_enemy_info_frame(test_context, screen, screen_name=ENCOUNTER_ENEMY_INFO_SCREEN)

    assert reading.areas_missing == []
    assert [(t.label, t.active) for t in reading.tabs] == [('遭遇其二', True), ('遭遇其三', False)]
    assert reading.enemy_difficulty == 38
    assert reading.enemy_difficulty_bonus == 19
    assert reading.affixes == ['侵蚀·第三位面强化', '时间刺客']
    assert str_utils.find_by_lcs('天谴先锋', reading.selected_enemy or '', percent=0.9), reading


def test_encounter_legacy_frame(test_context: SrTestContext) -> None:
    """遭遇敌人信息上季存档帧:遭遇其一(高亮)/遭遇其二、108+6、四词缀与破晓战队·赤焰。"""
    state = '详情页'
    if not test_context.has_screen(ENCOUNTER_ENEMY_INFO_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{ENCOUNTER_ENEMY_INFO_SCREEN}/{state}.webp')
    screen = test_context.load_screen(ENCOUNTER_ENEMY_INFO_SCREEN, state)

    reading = read_enemy_info_frame(test_context, screen, screen_name=ENCOUNTER_ENEMY_INFO_SCREEN)

    assert reading.areas_missing == []
    assert [(t.label, t.active) for t in reading.tabs] == [('遭遇其一', True), ('遭遇其二', False)]
    assert reading.enemy_difficulty == 108
    assert reading.enemy_difficulty_bonus == 6
    assert reading.affixes == ['随从强化', '忽快忽慢', '形单影只', '极速制冷']
    assert str_utils.find_by_lcs('破晓战队·赤焰', reading.selected_enemy or '', percent=0.85), reading


def test_canonicalize_affix_per_item() -> None:
    """词缀逐条纠名:精确命中、LCS 纠错、侵蚀前缀(含漏读间隔号)不折叠、未知保留原文。"""
    assert canonicalize_affix_per_item(['时间刺客', '随从強化']) == ['时间刺客', '随从强化']
    assert canonicalize_affix_per_item(['侵蚀·第三位面强化', '侵蚀第三位面强化']) == [
        '侵蚀·第三位面强化', '侵蚀第三位面强化',
    ]
    assert canonicalize_affix_per_item(['根本不存在的词缀']) == ['根本不存在的词缀']
    assert canonicalize_affix_per_item([]) == []


def test_non_encounter_cw_frame(test_context: SrTestContext) -> None:
    """非遭遇敌人信息浮层(货币战争备战帧):无页签、108、四词缀、鸣雷造物。"""
    state = '敌人信息浮层'
    if not test_context.has_screen(ENEMY_INFO_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{ENEMY_INFO_SCREEN}/{state}.webp')
    cw_screen = test_context.load_screen(ENEMY_INFO_SCREEN, state)
    cw_reading = read_enemy_info_frame(test_context, cw_screen, screen_name=ENEMY_INFO_SCREEN)
    assert cw_reading.areas_missing == []
    assert cw_reading.tabs == []
    assert cw_reading.enemy_difficulty == 108
    assert cw_reading.enemy_difficulty_bonus is None
    assert cw_reading.affixes == ['第三位面强化', '后台熄火', '灼热轰炸', '忍无可忍']
    assert str_utils.find_by_lcs('鸣雷造物', cw_reading.selected_enemy or '', percent=0.9)


def test_non_encounter_moc_frame(test_context: SrTestContext) -> None:
    """非遭遇敌人信息浮层(逐光捡金帧):无底部栏(难度 None、词缀空)、选敌「身陷樊笼的往昔」。"""
    state = '敌方信息-逐光捡金物竞天择其十'
    if not test_context.has_screen(ENEMY_INFO_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{ENEMY_INFO_SCREEN}/{state}.webp')
    moc_screen = test_context.load_screen(ENEMY_INFO_SCREEN, state)
    moc_reading = read_enemy_info_frame(test_context, moc_screen, screen_name=ENEMY_INFO_SCREEN)
    assert moc_reading.areas_missing == []
    assert moc_reading.tabs == []
    assert moc_reading.enemy_difficulty is None
    assert moc_reading.enemy_difficulty_bonus is None
    assert moc_reading.affixes == []
    assert str_utils.find_by_lcs('身陷樊笼的往昔', moc_reading.selected_enemy or '', percent=0.85)


def test_blank_frame_and_missing_area(test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """空白帧全空/None;缺失的读区名记进 areas_missing。"""
    screen = np.zeros((1080, 1920, 3), dtype=np.uint8)
    real_area_rect = mod._area_rect
    monkeypatch.setattr(mod, '_area_rect', lambda ctx, name, screen_name='货币战争-备战':
                        None if name == DIFFICULTY_AREA
                        else real_area_rect(ctx, name, screen_name))

    reading = read_enemy_info_frame(test_context, screen, screen_name=ENCOUNTER_ENEMY_INFO_SCREEN)

    assert reading.tabs == []
    assert reading.enemy_difficulty is None
    assert reading.enemy_difficulty_bonus is None
    assert reading.affixes == []
    assert reading.selected_enemy is None
    assert reading.areas_missing == [DIFFICULTY_AREA]
