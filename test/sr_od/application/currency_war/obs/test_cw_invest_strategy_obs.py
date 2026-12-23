"""货币战争 投资策略画面的读法测试(文件镜像 src cw_invest_strategy_obs.py)。

锁的设计约定:

- 三个卡位逐格读卡名:读到的每条文字按文字框中心归给最近的建档卡区,格号恒等于画面物理卡位
  (整格没读到字的卡位不再让后面的卡顶上来);
- 一个卡区分到几条文字时逐条归一取第一条过得去的,拼起来才过得去的算拼出来的名字,仍不中算认不出;
- 读到的卡名逐格归一成名单里的规范名,每格一个结果:名单里的名字读错一个字照常归回原名;
  名单外的名字、和名单里两个名字同分的读数(「连击邀请」「击破邀请」只差一个字)那一格认不出,
  其它格照写——一格失败不再连坐整份名单;三张卡互不相同,多格对上同一个名字按同名冲突降级;
- 整格没读到字的卡位认不出、点击点的横向取卡区中心(读到字的格取文字中心);
- 逐卡刷新次数:读到的「刷新次数N」按横坐标配到三个卡位上,和卡位同下标是同一张卡;
- 分组形态(左组「选择一个」一张、右组「两个都带走」两张):两个组标题都读到,就从分组形态的卡名带读卡名,
  每个卡位归给离它近的组,刷新次数按组配;常规形态、单卡形态照旧从常规卡名带读,``groups`` 是 [];
  只认出一个组标题的帧照常规形态读,那条带里没有卡名,三格全是整格没读到字(不会写错状态);
- 给 agent 的结果由同一份读数拼出。

真帧上的文字识别每张图只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from one_dragon.utils.str_utils import find_by_lcs
from sr_od.application.currency_war.kernel.cw_game_state import CANDIDATE_UNKNOWN
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SLOT_APPROX,
    SLOT_EXACT,
    SLOT_UNKNOWN,
)
from sr_od.application.currency_war.obs import (
    cw_invest_strategy_obs as obs_mod,
)
from sr_od.application.currency_war.obs.cw_invest_strategy_obs import (
    INVEST_STRATEGY_SCREEN,
    InvestStrategyFrameReading,
    assign_cards_to_groups,
    read_invest_strategy_frame,
    read_strategy_slots,
    resolve_strategy_name,
    standardize_invest_strategy_options,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_strategy_observer import (
    INVEST_STRATEGY_EXTRAS_DOC,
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


def _ocr_hit(text: str, x: int, y: int = 489) -> SimpleNamespace:
    """一条识别结果桩(读数只取 ``data`` 和 ``center.x``)。"""
    return SimpleNamespace(data=text, center=SimpleNamespace(x=x, y=y))


def test_current_season_frame_resolves_slot_by_slot(
        test_context: SrTestContext) -> None:
    """本赛季的帧(「三卡-本赛季」):三个卡位逐格读出来,每格一条文字、格号恒等于物理卡位;
    逐格归一三格全是名单里的写法(「•」归成「·」)、全部精确命中,没有一格认不出;
    刷新次数逐卡对应;给 agent 的结果由同一份读数拼出,键集和字段说明一致,名字给画面上的写法。"""
    reading = _require_frame(test_context, '三卡-本赛季')
    extras = invest_strategy_extras_of(reading)

    assert _names_match(['固定理财', '退化', '爆晶矿•金'],
                        [r.raw for r in reading.resolved])
    assert [(r.canon, r.tier) for r in reading.resolved] == [
        ('固定理财', SLOT_EXACT), ('退化', SLOT_EXACT), ('爆晶矿·金', SLOT_EXACT)]
    assert all(abs(x - cx) < 60
               for x, cx in zip(reading.click_x, (463, 960, 1457), strict=True)), \
        '读到字的格点击点横向 = 文字中心,落在各自卡区附近'
    assert [slot[0] if slot else None for slot in reading.refresh_slots] == [1, 1, 1]
    assert reading.groups == [] and extras['strategy_groups'] == [], '常规形态不分组'
    assert set(extras) == set(INVEST_STRATEGY_EXTRAS_DOC)
    assert extras['strategies'] == [
        {'slot': i, 'name': r.raw, 'refresh_count': 1}
        for i, r in enumerate(reading.resolved, 1)
    ]


def test_resolve_strategy_name_tiers() -> None:
    """一条卡名过归一门的逐格结果:名单里的名字原样通过(exact);读错一个字归回原名(approx);
    名单外的名字、和名单里两个名字同分的读数(「击口邀请」对「连击邀请」「击破邀请」同分)认不出,不猜。"""
    r = resolve_strategy_name('退化')
    assert (r.canon, r.tier, r.raw) == ('退化', SLOT_EXACT, '退化')

    r = resolve_strategy_name('固定理口')
    assert (r.canon, r.tier, r.raw) == ('固定理财', SLOT_APPROX, '固定理口')
    for text in ('白衣伙伴', '击口邀请'):
        r = resolve_strategy_name(text)
        assert (r.canon, r.tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)
        assert r.raw == text


def test_standardize_demotes_duplicate_conflict() -> None:
    """同名冲突:第 1 格精确命中、第 2 格读错归到同一个名字——精确命中的留一格,相似命中的降成认不出;
    两格都精确命中同一个名字时(原文一模一样)分不出谁读错,一起降。"""
    resolved = standardize_invest_strategy_options([
        (resolve_strategy_name('爆晶矿·金'), 460),
        (resolve_strategy_name('爆晶矿金口'), 960)])
    assert (resolved[0].canon, resolved[0].tier) == ('爆晶矿·金', SLOT_EXACT)
    assert (resolved[1].canon, resolved[1].tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)
    assert resolved[1].raw == '爆晶矿金口'

    resolved = standardize_invest_strategy_options([
        (resolve_strategy_name('退化'), 460),
        (resolve_strategy_name('退化'), 960)])
    assert [(r.canon, r.tier) for r in resolved] == [
        (CANDIDATE_UNKNOWN, SLOT_UNKNOWN), (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)]


def test_read_strategy_slots_places_texts_by_area_and_falls_back_to_area_center(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """按卡区对位(打桩文字识别):每条文字归给中心离它最近的卡区;整格没读到字的卡位
    认不出、原文空串,点击点横向取卡区中心;读到字的格取第一条文字的中心。"""
    monkeypatch.setattr(obs_mod, '_ocr', lambda ctx, screen, rect: [
        _ocr_hit('固定理财', 460), _ocr_hit('爆晶矿•金', 1459)])

    slots = read_strategy_slots(test_context, object(), grouped=False)

    assert len(slots) == 3
    (r1, x1), (r2, x2), (r3, x3) = slots
    assert (r1.canon, r1.tier) == ('固定理财', SLOT_EXACT) and x1 == 460
    assert (r2.canon, r2.tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN) and r2.raw == ''
    assert x2 == 960, '整格没读到字的卡位,点击点横向取卡区中心'
    assert (r3.canon, r3.tier) == ('爆晶矿·金', SLOT_EXACT) and x3 == 1459


def test_read_strategy_slots_joins_split_texts_and_takes_first_passing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一个卡区分到几条文字(卡面徽章常被读成两截):逐条都过不去、拼起来过得去 = 拼出来的名字;
    逐条都过得去 = 取第一条;点击点横向 = 第一条文字的中心。"""
    monkeypatch.setattr(obs_mod, '_ocr', lambda ctx, screen, rect: [
        _ocr_hit('爆晶矿', 952), _ocr_hit('•金', 968)])

    slots = read_strategy_slots(test_context, object(), grouped=False)
    (_r1, x1), (r2, x2), (_r3, x3) = slots
    assert (r2.canon, r2.tier) == ('爆晶矿·金', SLOT_EXACT) and r2.raw == '爆晶矿•金' and x2 == 952, \
        '「爆晶矿」和「•金」单独都歧义,拼起来才命中;点击点取第一条的中心'
    assert x1 == 463 and x3 == 1457, '其余两格没分到文字,点击点取卡区中心'

    monkeypatch.setattr(obs_mod, '_ocr', lambda ctx, screen, rect: [
        _ocr_hit('退化', 952), _ocr_hit('固定理财', 968)])
    (r1, _x1), (r2, x2), (_r3, _x3) = read_strategy_slots(
        test_context, object(), grouped=False)
    assert (r2.canon, r2.tier) == ('退化', SLOT_EXACT) and r2.raw == '退化' and x2 == 952, \
        '两条文字都各自命中名单,取第一条'
    assert (r1.canon, r1.tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)


def test_cards_join_the_nearest_group_by_physical_slot() -> None:
    """归组(纯函数):每个卡位归给中心离它最近的组;卡位恒等于画面物理卡位(下标 + 1)。"""
    assert assign_cards_to_groups([463, 960, 1457], [487, 1205]) == [(1,), (2, 3)]
    assert assign_cards_to_groups([515, 1007, 1412], [515, 1412]) == [(1,), (2, 3)], \
        '分组形态的卡区中心照常归组,卡位仍是物理卡位'


def test_grouped_frame_reads_slots_by_card_areas(
        test_context: SrTestContext) -> None:
    """分组形态的帧(存档 take_two:左组「选择一个」一张,右组「两个都带走」两张,两组各刷新 1 次):
    两个组标题都读到,卡名从分组形态的卡名带逐格读出来并归一成名单里的写法;每个卡位归给离它近的组,
    组里的卡位恒等于物理卡位;刷新次数按组配,右组两张卡是同一条。修以前卡名只从常规卡名带读,
    这一帧读成空候选。"""
    reading = _require_frame(test_context, 'take_two')
    extras = invest_strategy_extras_of(reading)

    assert _names_match(['远见', '伙伴总动员', '和平手枪祝福'],
                        [r.raw for r in reading.resolved])
    assert [(r.canon, r.tier) for r in reading.resolved] == [
        ('远见', SLOT_EXACT), ('伙伴总动员', SLOT_EXACT), ('和平手枪祝福', SLOT_EXACT)]
    assert all(abs(x - cx) < 60
               for x, cx in zip(reading.click_x, (515, 1007, 1412), strict=True)), \
        '分组形态点击点横向 = 文字中心,落在各自卡区附近'
    assert reading.groups == [('选择一个', (1,)), ('两个都带走', (2, 3))]
    assert len(reading.refresh_counts) == 2, '一条刷新次数对应一个组'
    assert [slot[0] if slot else None for slot in reading.refresh_slots] == [1, 1, 1]
    assert reading.refresh_slots[1] == reading.refresh_slots[2], '右组两张卡用组的同一条刷新次数'
    assert extras['strategies'] == [
        {'slot': i, 'name': r.raw, 'refresh_count': 1}
        for i, r in enumerate(reading.resolved, 1)
    ]
    assert extras['strategy_groups'] == [
        {'slot': 1, 'title': '选择一个', 'card_slots': [1]},
        {'slot': 2, 'title': '两个都带走', 'card_slots': [2, 3]},
    ]


def test_only_one_group_title_reads_regular_band_into_all_unknown(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """只认出一个组标题的帧照常规形态读(fail-clean 兜底,打桩锁住):分组帧的常规卡名带里没有卡名,
    三格全是整格没读到字(认不出、原文空串、点击点取常规卡区中心),groups 是 []。兜底走样成
    「认到一个标题就读分组带」的话,读出三张卡却没有分组,agent 选右组 = 游戏两张生效、
    对局状态只入账一张的静默错账。"""
    monkeypatch.setattr(obs_mod, 'read_invest_group_titles',
                        lambda ctx, screen: [('选择一个', 487)])

    reading = obs_mod.read_invest_strategy_frame(
        test_context, test_context.load_screen(INVEST_STRATEGY_SCREEN, 'take_two'))

    assert [(r.canon, r.tier, r.raw) for r in reading.resolved] == [
        (CANDIDATE_UNKNOWN, SLOT_UNKNOWN, '')] * 3
    assert reading.click_x == [463, 960, 1457]
    assert reading.groups == []
