"""货币战争 投资策略画面的读法测试(文件镜像 src cw_invest_strategy_obs.py)。

锁的设计约定:

- 卡名从「区域-卡名行」读,按画面从左到右;期望写游戏里的真名,读得对不对用相似度判;
- 读到的卡名要归一成名单里的规范名:本赛季帧上的三张归一以后就是名单里的写法;归档帧(上赛季画面)
  上的三张不在名单里,整帧归一失败;名单里的名字读错一个字照常归回原名,和名单里两个名字同分的读数
  (「连击邀请」「击破邀请」只差一个字)、名单外的名字、两张卡同名都是失败,不猜;
- 逐卡刷新次数:读到的「刷新次数N」按横坐标配到三张卡上,和卡名同下标是同一张卡;刷新用完的那张读出 0;
- 给 agent 的结果由同一份读数拼出。

真帧上的文字识别每张图只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from one_dragon.utils.str_utils import find_by_lcs
from sr_od.application.currency_war.obs.cw_invest_strategy_obs import (
    INVEST_STRATEGY_SCREEN,
    InvestStrategyFrameReading,
    read_invest_strategy_frame,
    standardize_invest_strategy_options,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_strategy_observer import (
    invest_strategy_extras_of,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext


_READINGS: dict[str, InvestStrategyFrameReading] = {}


def _require_frame(test_context: SrTestContext, state: str) -> InvestStrategyFrameReading:
    """加载一张投资策略存档图、认一遍;读数模块级缓存共用;缺图 skip。"""
    global _READINGS
    if state in _READINGS:
        return _READINGS[state]
    if not test_context.has_screen(INVEST_STRATEGY_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{INVEST_STRATEGY_SCREEN}/{state}.webp')
    _READINGS[state] = read_invest_strategy_frame(
        test_context, test_context.load_screen(INVEST_STRATEGY_SCREEN, state))
    return _READINGS[state]


def _names_match(truth: list[str], read: list[str]) -> bool:
    """读到的名字和游戏里的真名逐个对(按位置),每个都要像。"""
    return len(truth) == len(read) and all(
        find_by_lcs(t, r, percent=0.8) for t, r in zip(truth, read, strict=True))


def test_archive_frame_reads_names_refresh_and_extras_from_one_reading(
        test_context: SrTestContext) -> None:
    """归档帧(上赛季画面):三张卡名按画面从左到右读出来(画面上的写法);每张卡的刷新次数都是 1,
    和卡名同下标;这三张不在现在的名单里,整帧归一失败。给 agent 的结果由同一份读数拼出。"""
    reading = _require_frame(test_context, 'default')
    extras = invest_strategy_extras_of(reading)

    assert _names_match(['回收计划', '白衣伙伴', '借力打力'],
                        [n for n, _x, _y in reading.options])
    assert [slot[0] if slot else None for slot in reading.refresh_slots] == [1, 1, 1]
    assert reading.options_canonical is None
    assert extras['strategies'] == [n for n, _x, _y in reading.options]
    assert extras['refresh_counts'] == [1, 1, 1]


def test_exhausted_card_reads_zero_refresh(test_context: SrTestContext) -> None:
    """归档帧「card3_refreshed」:第三张卡刷新用完,次数读出 0(灰着也读得出),不是读不到。"""
    reading = _require_frame(test_context, 'card3_refreshed')

    assert [slot[0] if slot else None for slot in reading.refresh_slots] == [1, 1, 0]
    assert invest_strategy_extras_of(reading)['refresh_counts'] == [1, 1, 0]


def test_current_season_frame_names_resolve_to_registry_names(
        test_context: SrTestContext) -> None:
    """本赛季的帧(「三卡-本赛季」):三张卡名读出来,归一成名单里的写法(画面上的「•」归成「·」);
    刷新次数都是 1。"""
    reading = _require_frame(test_context, '三卡-本赛季')

    assert _names_match(['固定理财', '退化', '爆晶矿•金'],
                        [n for n, _x, _y in reading.options])
    assert [n for n, _x, _y in reading.options_canonical] == ['固定理财', '退化', '爆晶矿·金']
    assert [slot[0] if slot else None for slot in reading.refresh_slots] == [1, 1, 1]


def test_standardize_guesses_nothing_between_near_names() -> None:
    """归一:名单里的名字原样通过;读错一个字归回原名;两张卡对上同一个名字、名单外的名字、
    和名单里几个名字同分的读数(「击口邀请」对「连击邀请」「击破邀请」「追击邀请」同分)都是失败,不猜。"""
    listed = [('固定理财', 460, 489), ('退化', 960, 489), ('爆晶矿·金', 1459, 489)]
    assert standardize_invest_strategy_options(listed) == listed
    assert standardize_invest_strategy_options(
        [('固定理口', 460, 489), ('退化', 960, 489)]) == [('固定理财', 460, 489), ('退化', 960, 489)]
    assert standardize_invest_strategy_options(
        [('固定理财', 460, 489), ('固定理财', 960, 489)]) is None
    assert standardize_invest_strategy_options([('白衣伙伴', 460, 489)]) is None
    assert standardize_invest_strategy_options([('击口邀请', 460, 489)]) is None
