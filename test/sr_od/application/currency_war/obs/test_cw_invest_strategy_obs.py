"""货币战争 投资策略画面的读法测试(文件镜像 src cw_invest_strategy_obs.py)。

锁的设计约定:

- 卡名从「区域-卡名行」读,按画面从左到右;期望写游戏里的真名,读得对不对用相似度判;
- 读到的卡名要归一成名单里的规范名:本赛季帧上的三张归一以后就是名单里的写法;名单里的名字读错
  一个字照常归回原名,和名单里两个名字同分的读数(「连击邀请」「击破邀请」只差一个字)、名单外的
  名字、两张卡同名都是失败,不猜;
- 逐卡刷新次数:读到的「刷新次数N」按横坐标配到三张卡上,和卡名同下标是同一张卡;
- 分组形态(左组「选择一个」一张、右组「两个都带走」两张):两个组标题都读到,就从分组形态的卡名带读卡名,每张卡归给离它近的组,
  刷新次数按组配。常规形态、单卡形态照旧从常规卡名带读,``groups`` 是 [];只认出一个组标题的帧照常规形态读,是空候选(fail-clean 兜底);
- 给 agent 的结果由同一份读数拼出。

真帧上的文字识别每张图只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from one_dragon.utils.str_utils import find_by_lcs
from sr_od.application.currency_war.obs import (
    cw_invest_strategy_obs as obs_mod,
)
from sr_od.application.currency_war.obs.cw_invest_strategy_obs import (
    INVEST_STRATEGY_SCREEN,
    InvestStrategyFrameReading,
    assign_cards_to_groups,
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


def test_current_season_frame_names_resolve_to_registry_names(
    test_context: SrTestContext) -> None:
    """本赛季的帧(「三卡-本赛季」):三张卡名读出来,归一成名单里的写法(画面上的「•」归成「·」);
    刷新次数都是 1;给 agent 的结果由同一份读数拼出,名字给画面上的写法、刷新次数逐卡对应。"""
    reading = _require_frame(test_context, '三卡-本赛季')
    extras = invest_strategy_extras_of(reading)

    assert _names_match(['固定理财', '退化', '爆晶矿•金'],
                        [n for n, _x, _y in reading.options])
    assert [n for n, _x, _y in reading.options_canonical] == ['固定理财', '退化', '爆晶矿·金']
    assert [slot[0] if slot else None for slot in reading.refresh_slots] == [1, 1, 1]
    assert reading.groups == [] and extras['strategy_groups'] == [], '常规形态不分组'
    assert extras['strategies'] == [
        {'slot': i, 'name': n, 'refresh_count': 1}
        for i, (n, _x, _y) in enumerate(reading.options, 1)
    ]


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


def test_cards_join_the_nearest_group() -> None:
    """归组(纯函数):每张卡归给中心离它最近的组;左组那张没读到时左组是空的,右组的卡位照旧按读到的卡从 1 数。"""
    assert assign_cards_to_groups([511, 1004, 1407], [487, 1205]) == [(1,), (2, 3)]
    assert assign_cards_to_groups([1004, 1407], [487, 1205]) == [(), (1, 2)]


def test_grouped_frame_reads_cards_from_grouped_band_into_groups(
        test_context: SrTestContext) -> None:
    """分组形态的帧(存档 take_two:左组「选择一个」一张,右组「两个都带走」两张,两组各刷新 1 次):
    两个组标题都读到,卡名从分组形态的卡名带读出来并归一成名单里的写法;每张卡归给离它近的组;
    刷新次数按组配,右组两张卡是同一条;给 agent 的 strategies 照旧,另给 strategy_groups。
    修以前卡名只从常规卡名带读,这一帧读成空候选。"""
    reading = _require_frame(test_context, 'take_two')
    extras = invest_strategy_extras_of(reading)

    assert _names_match(['远见', '伙伴总动员', '和平手枪祝福'],
                        [n for n, _x, _y in reading.options])
    assert [n for n, _x, _y in reading.options_canonical] == ['远见', '伙伴总动员', '和平手枪祝福']
    assert reading.groups == [('选择一个', (1,)), ('两个都带走', (2, 3))]
    assert len(reading.refresh_counts) == 2, '一条刷新次数对应一个组'
    assert [slot[0] if slot else None for slot in reading.refresh_slots] == [1, 1, 1]
    assert reading.refresh_slots[1] == reading.refresh_slots[2], '右组两张卡用组的同一条刷新次数'
    assert extras['strategies'] == [
        {'slot': i, 'name': n, 'refresh_count': 1}
        for i, (n, _x, _y) in enumerate(reading.options, 1)
    ]
    assert extras['strategy_groups'] == [
        {'slot': 1, 'title': '选择一个', 'card_slots': [1]},
        {'slot': 2, 'title': '两个都带走', 'card_slots': [2, 3]},
    ]


def test_only_one_group_title_still_reads_the_regular_band(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """只认出一个组标题的帧照常规形态读(fail-clean 兜底,打桩锁住):分组帧的常规卡名带里没有卡名,
    读数是空候选、groups 是 []。兜底走样成「认到一个标题就读分组带」的话,读出三张卡却没有分组,
    agent 选右组 = 游戏两张生效、对局状态只入账一张的静默错账。"""
    monkeypatch.setattr(obs_mod, 'read_invest_group_titles',
                        lambda ctx, screen: [('选择一个', 487)])

    reading = obs_mod.read_invest_strategy_frame(
        test_context, test_context.load_screen(INVEST_STRATEGY_SCREEN, 'take_two'))

    assert reading.options == []
    assert reading.options_canonical == []
    assert reading.groups == []
