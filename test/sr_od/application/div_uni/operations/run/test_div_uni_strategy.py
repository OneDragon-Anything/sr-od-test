"""差分宇宙策略纯函数测试(条目自造,不经过读卡、不读配置文件)。

锁的设计约定(挑卡约定见开发 skill sr-od-dev-div-uni §3「用法要点」):
- 祝福 pick_bless:祝福优先级名单里的按名单先后排前面(星级让位);名单里
  没有的(含没对上数据表的)排在名单里有的后面,它们之间星级高的优先、
  同星级取左起第一张;策略是 None 或名单是空的等于原规则。
- 奇物 pick_curio:有负面时不挑负面(避负面先于名单);档内名单里的按名单
  先后排前面(名单先于星级);名单外的星级高的优先,星级是空的排在 1 星
  后面;没对上的排在「对上的非负面」后面、「负面」前面;黑名单里的排所有
  卡的最后(比负面还靠后),组内照原规则;一页全在黑名单里也照原规则挑。
- 方程 pick_equation:方程优先级名单里的按名单先后排前面(不比星级);
  名单里没有的(含没对上数据表的)排后面取左起第一张;策略是 None 或名单
  是空的取左起第一张。
- unknown_priority_names:名单里在数据表全部名字里对不上的,按名单先后
  返回;全对得上返回空名单。
- match_option:两边统一写法后,事件名粗筛(双向 ≥ 0.75)+标题行
  (双向 ≥ 0.8);画面读数「接受「自灭」的火种,摧毁黑匣。」对上清单里用
  『』写的同一条;「特別优惠」对上「特别优惠」;「维护市容(塔奥牌)」的
  「离开。」和「时间银行(其二)」的「密保验证失败,先离开吧。」都是没列到;
  「选择面包。」不认成「选择菠萝。」。
- plan_event_options:优先选的在前(按清单先后)、没列到的按画面、不要选的
  在后;灰色的排最后(哪怕它是优先选的,组内按画面从上到下);全是不要选的、
  全是灰色的,照样交出全部选项。
- pick_station_slot:选名单里排得最靠前的类型;同类型取左起第一张;类型读
  不出的卡当不在名单里;都不在名单里、名单是空的、一张卡都没有,返回 None。
"""

from __future__ import annotations

from sr_od.application.div_uni.obs.recognizers.div_uni_choose_common import CardRead
from sr_od.application.div_uni.operations.run.div_uni_run_utils import StationCard
from sr_od.application.div_uni.operations.run.div_uni_strategy import (
    DivUniStrategy,
    EventOptionEntry,
    EventOptionRead,
    EventPageRead,
    match_option,
    pick_bless,
    pick_curio,
    pick_equation,
    pick_station_slot,
    plan_event_options,
    unknown_priority_names,
)


def _card(slot: int, entries: list[dict] | None) -> CardRead:
    """构造一张卡:位置占位(纯函数不读坐标),序号与条目按测试场景给。"""
    return CardRead(
        card=StationCard(slot * 10, 0, slot * 10 + 9, 9, slot * 10 + 4, 4),
        slot=slot, name=f'卡{slot}', entries=entries)


def _bless(rarity: int, id: int) -> list[dict]:  # noqa: A002  数据表字段名
    """自造祝福条目(rarity 键为 None 模拟数据表里星级是空的写法)。"""
    return [{'id': id, 'name': f'祝福{id}', 'rarity': rarity, 'path': '毁灭',
             'seasons': ['乐园漫记'], 'desc': 'd'}]


def _curio(rarity: int | None, negative: bool, id: int) -> list[dict]:
    """自造奇物条目:rarity=None 模拟加权/负面奇物星级是空的写法。"""
    return [{'id': id, 'name': f'奇物{id}', 'category': '普通', 'rarity': rarity,
             'negative': negative, 'type_family': 't', 'seasons': ['乐园漫记'],
             'desc': 'd'}]


def _equation(rarity: int, id: int) -> list[dict]:  # noqa: A002  数据表字段名
    """自造方程条目(方程页挑卡不比星级,名单比对只用名字)。"""
    return [{'id': id, 'name': f'方程{id}', 'rarity': rarity, 'path1': '欢愉',
             'seasons': ['乐园漫记'], 'desc': 'd'}]


def _strategy(prefer: list[tuple[str, str]] | None = None,
              avoid: list[tuple[str, str]] | None = None,
              bless: list[str] | None = None,
              curio: list[str] | None = None,
              blacklist: list[str] | None = None,
              equation: list[str] | None = None) -> DivUniStrategy:
    """手搓策略数据:只填用到的名单,其余字段给空/默认值。"""
    return DivUniStrategy(
        event_option_priority={
            'prefer': [EventOptionEntry('prefer', e, o) for e, o in (prefer or [])],
            'avoid': [EventOptionEntry('avoid', e, o) for e, o in (avoid or [])],
        },
        shop_type_priority=['祝福商店'],
        level_type_priority=[],
        bless_priority=list(bless or []), curio_priority=list(curio or []),
        curio_blacklist=list(blacklist or []),
        equation_priority=list(equation or []),
        bless_buy_priority_only=True, curio_buy_priority_only=True,
        equation_buy_priority_only=True)


def _page(event_name: str | None,
          options: list[tuple[str, bool | None]]) -> EventPageRead:
    """手搓一页读数:options 是 (标题行, selectable),slot 按顺序从 1 起。"""
    return EventPageRead(
        event_name=event_name,
        options=[EventOptionRead(slot=idx, title=title, selectable=selectable)
                 for idx, (title, selectable) in enumerate(options, start=1)])


# ---- 祝福 pick_bless ----


def test_bless_prefers_higher_rarity() -> None:
    """星级高的优先:3 星在 1 星前面,哪怕它排在右边(名单是空的=原规则)。"""
    cards = [_card(1, _bless(1, 11)), _card(2, _bless(3, 12)), _card(3, _bless(2, 13))]
    assert pick_bless(cards, _strategy()).slot == 2


def test_bless_same_rarity_takes_leftmost() -> None:
    """同星级取左起第一张(名单是空的=原规则)。"""
    cards = [_card(1, _bless(2, 11)), _card(2, _bless(2, 12))]
    assert pick_bless(cards, _strategy()).slot == 1


def test_bless_unmatched_sorted_after_matched() -> None:
    """没对上的排在后面:1 星对上的赢过没对上的。"""
    cards = [_card(1, None), _card(2, _bless(1, 12))]
    assert pick_bless(cards, _strategy()).slot == 2


def test_bless_all_unmatched_takes_first() -> None:
    """全没对上取第一张。"""
    cards = [_card(1, None), _card(2, None), _card(3, None)]
    assert pick_bless(cards, _strategy()).slot == 1


def test_bless_listed_first_by_list_order_unlisted_follows_original() -> None:
    """祝福优先级名单:名单里的排前面(按名单先后,星级让位);名单外的
    之间照原规则(星级、左起);策略是 None 或名单是空的等于原规则。"""
    cards = [_card(1, _bless(3, 11)), _card(2, _bless(1, 12))]
    # 名单里的 1 星赢过名单外的 3 星:名单先于星级
    assert pick_bless(cards, _strategy(bless=['祝福12'])).slot == 2
    cards = [_card(1, _bless(2, 11)), _card(2, _bless(1, 12)), _card(3, _bless(3, 13))]
    # 名单里按下标先后:祝福12 在祝福13 前面
    assert pick_bless(cards, _strategy(bless=['祝福12', '祝福13'])).slot == 2
    cards = [_card(1, _bless(1, 11)), _card(2, _bless(3, 12))]
    # 名单都不在:照原规则比星级
    assert pick_bless(cards, _strategy(bless=['祝福99'])).slot == 2
    cards = [_card(1, _bless(2, 11)), _card(2, _bless(2, 12))]
    # 名单都不在:同星级左起;策略 None 与空名单同原规则
    assert pick_bless(cards, _strategy(bless=['祝福99'])).slot == 1
    assert pick_bless(cards, None).slot == 1
    assert pick_bless(cards, _strategy()).slot == 1


# ---- 奇物 pick_curio ----


def test_curio_avoids_negative() -> None:
    """有负面时不挑负面:1 星非负面赢过 3 星负面(名单是空的=原规则)。"""
    cards = [_card(1, _curio(3, True, 11)), _card(2, _curio(1, False, 12))]
    assert pick_curio(cards, _strategy()).slot == 2


def test_curio_higher_rarity_among_non_negative() -> None:
    """非负面里星级高的优先。"""
    cards = [_card(1, _curio(1, False, 11)), _card(2, _curio(2, False, 12))]
    assert pick_curio(cards, _strategy()).slot == 2


def test_curio_missing_rarity_ranks_after_one_star() -> None:
    """星级是空的排在 1 星后面(加权奇物没有星级,按 0 星排)。"""
    cards = [_card(1, _curio(None, False, 11)), _card(2, _curio(1, False, 12))]
    assert pick_curio(cards, _strategy()).slot == 2


def test_curio_unmatched_between_clean_and_negative() -> None:
    """没对上的排在「对上的非负面」后面、「负面」前面。"""
    cards = [_card(1, _curio(2, True, 11)), _card(2, None), _card(3, _curio(1, False, 13))]
    assert pick_curio(cards, _strategy()).slot == 3
    cards = [_card(1, _curio(2, True, 11)), _card(2, None)]
    assert pick_curio(cards, _strategy()).slot == 2


def test_curio_all_unmatched_takes_first() -> None:
    """全没对上取第一张。"""
    cards = [_card(1, None), _card(2, None), _card(3, None)]
    assert pick_curio(cards, _strategy()).slot == 1


def test_curio_list_sits_between_tier_and_rarity() -> None:
    """奇物优先级名单夹在「避负面」和「星级」之间:名单里的 1 星非负面
    赢过名单外的 3 星非负面(名单先于星级);名单里的负面照样输给名单外的
    非负面(避负面先于名单)。"""
    cards = [_card(1, _curio(3, False, 11)), _card(2, _curio(1, False, 12))]
    assert pick_curio(cards, _strategy(curio=['奇物12'])).slot == 2
    cards = [_card(1, _curio(3, True, 11)), _card(2, _curio(1, False, 12))]
    assert pick_curio(cards, _strategy(curio=['奇物11'])).slot == 2


def test_curio_blacklisted_last_and_all_blacklisted_follows_original() -> None:
    """奇物黑名单:黑名单里的排所有卡的最后(比负面奇物还靠后);一页全在
    黑名单里时照原规则挑(非负面在前,档内星级高的优先、左起)。"""
    cards = [_card(1, _curio(3, False, 11)), _card(2, _curio(1, False, 12))]
    # 黑名单 3 星输给名单外 1 星非负面
    assert pick_curio(cards, _strategy(blacklist=['奇物11'])).slot == 2
    cards = [_card(1, _curio(3, False, 11)), _card(2, _curio(1, True, 12))]
    # 黑名单输给名单外的负面(黑名单比负面还靠后)
    assert pick_curio(cards, _strategy(blacklist=['奇物11'])).slot == 2
    cards = [_card(1, _curio(1, False, 11)), _card(2, _curio(3, False, 12))]
    # 全在黑名单里:照原规则,非负面档内星级高的优先
    assert pick_curio(cards, _strategy(blacklist=['奇物11', '奇物12'])).slot == 2
    cards = [_card(1, _curio(3, True, 11)), _card(2, _curio(1, False, 12))]
    # 全在黑名单里:照原规则,非负面赢过负面
    assert pick_curio(cards, _strategy(blacklist=['奇物11', '奇物12'])).slot == 2


# ---- 方程 pick_equation ----


def test_equation_follows_list_then_leftmost() -> None:
    """方程优先级名单:名单里的按名单先后排前面(不比星级,1 星名单第 1 名
    赢 3 星名单外);名单外的(含没对上数据表的)排后面取左起第一张;
    名单是空的、策略是 None,取左起第一张。"""
    cards = [_card(1, _equation(3, 11)), _card(2, _equation(1, 12))]
    assert pick_equation(cards, _strategy(equation=['方程12'])).slot == 2
    cards = [_card(1, _equation(3, 11)), _card(2, _equation(1, 12)), _card(3, _equation(2, 13))]
    assert pick_equation(cards, _strategy(equation=['方程12', '方程13'])).slot == 2
    cards = [_card(1, _equation(1, 11)), _card(2, _equation(3, 12))]
    # 名单都不在:取左起第一张,不比星级
    assert pick_equation(cards, _strategy(equation=['方程99'])).slot == 1
    cards = [_card(1, None), _card(2, _equation(1, 12))]
    # 没对上数据表的卡当不在名单里
    assert pick_equation(cards, _strategy(equation=['方程12'])).slot == 2
    assert pick_equation(cards, _strategy()).slot == 1
    assert pick_equation(cards, None).slot == 1


def test_unknown_priority_names_returns_misses_in_list_order() -> None:
    """名单里在数据表全部名字里对不上的,按名单先后返回;全对得上返回
    空名单。"""
    assert unknown_priority_names(['甲', '乙', '丙'], ['乙', '丙']) == ['甲']
    assert unknown_priority_names(['乙', '甲'], ['甲', '乙']) == []
    assert unknown_priority_names([], ['甲']) == []


# ---- 选择下一站 pick_station_slot ----


def _station_read(slot: int, region_type: str | None) -> dict:
    """构造一张站点卡的卡面读数(带 read_station_card 返回的全部键)。"""
    return {'slot': slot, 'type': region_type, 'level': 1, 'level_bonus': None,
            'selected': False, 'has_beacon': False}


def test_station_pick_takes_earliest_type_in_priority() -> None:
    """选类型在名单里排得最靠前的那张:名单财富在事件前,第 1 张事件、
    第 2 张财富 → 选第 2 张。"""
    reads = [_station_read(1, '事件'), _station_read(2, '财富')]
    assert pick_station_slot(reads, ['财富', '事件']) == 2


def test_station_pick_same_type_takes_leftmost() -> None:
    """同类型抽到几张,取左起第一张。"""
    reads = [_station_read(1, '战斗'), _station_read(2, '战斗'),
             _station_read(3, '财富')]
    assert pick_station_slot(reads, ['战斗', '财富']) == 1


def test_station_pick_unmatched_or_empty_returns_none() -> None:
    """抽到的卡类型都不在名单里、名单是空的、一张卡都没有,都返回 None。"""
    reads = [_station_read(1, '事件'), _station_read(2, '冒险')]
    assert pick_station_slot(reads, ['财富']) is None
    assert pick_station_slot(reads, []) is None
    assert pick_station_slot([], ['财富']) is None


def test_station_pick_unreadable_type_skipped() -> None:
    """类型读不出的卡(type 是 None)当不在名单里、被跳过:第 1 张读不出、
    第 2 张财富 → 选第 2 张;全都读不出 → None。"""
    reads = [_station_read(1, None), _station_read(2, '财富')]
    assert pick_station_slot(reads, ['财富']) == 2
    reads = [_station_read(1, None), _station_read(2, None)]
    assert pick_station_slot(reads, ['财富']) is None


# ---- match_option ----

_STRATEGY = _strategy(
    prefer=[
        ('自灭者的火种', '拒绝。'),
        ('筑城者', '离开。'),
        ('特别优惠', '打不过，溜了溜了。'),
    ],
    avoid=[
        ('自灭者的火种', '接受『自灭』的火种，摧毁黑匣。'),
        ('菠萝面包', '选择菠萝。'),
        ('时间银行（其二）', '提取利息。'),
    ],
)


def test_match_screen_quote_variant_hits_list_entry() -> None:
    """画面把『』读成「」:读数对上清单里用『』写的同一条(档位 avoid)。"""
    matched = match_option('自灭者的火种', '接受「自灭」的火种，摧毁黑匣。', _STRATEGY)
    assert matched is not None
    assert matched.tier == 'avoid'
    assert matched.option == '接受『自灭』的火种，摧毁黑匣。'


def test_match_screen_event_name_variant_hits_list_entry() -> None:
    """画面事件名「特別优惠」(繁体別)对上清单「特别优惠」(简体别)。"""
    matched = match_option('特別优惠', '打不过，溜了溜了。', _STRATEGY)
    assert matched is not None
    assert matched.tier == 'prefer'
    assert matched.event == '特别优惠'


def test_match_same_title_of_other_event_is_unlisted() -> None:
    """「维护市容(塔奥牌)」的「离开。」:清单里「筑城者」的「离开。」
    被事件名粗筛挡住,算没列到。"""
    matched = match_option('维护市容（塔奥牌）', '离开。', _STRATEGY)
    assert matched is None


def test_match_longer_title_with_leave_is_unlisted() -> None:
    """「时间银行(其二)」的「密保验证失败,先离开吧。」:单向包含也挡住
    (双向阈值),算没列到。"""
    matched = match_option('时间银行（其二）', '密保验证失败，先离开吧。', _STRATEGY)
    assert matched is None


def test_match_similar_option_not_matched_to_list_entry() -> None:
    """「选择面包。」不认成清单里的「选择菠萝。」。"""
    matched = match_option('菠萝面包', '选择面包。', _STRATEGY)
    assert matched is None


def test_match_missing_event_name_still_matches_by_title() -> None:
    """画面事件名没读出(None)就不粗筛,标题行对得上照样命中。"""
    matched = match_option(None, '拒绝。', _STRATEGY)
    assert matched is not None and matched.tier == 'prefer'


# ---- plan_event_options ----


def test_plan_listed_first_then_unlisted_then_avoid() -> None:
    """优先选的在前(按清单先后:拒绝。在离开。前面),没列到的按画面,
    清单里不要选的在最后。"""
    page = _page(None, [('没列到甲', True), ('选择菠萝。', True),
                        ('离开。', True), ('拒绝。', True)])
    planned = plan_event_options(page, _STRATEGY)
    assert [(p.slot, p.try_order) for p in planned] == [(4, 1), (3, 2), (1, 3), (2, 4)]
    assert planned[0].tier == 'prefer'
    assert planned[2].tier is None
    assert planned[3].tier == 'avoid'


def test_plan_greyed_goes_last_even_if_preferred() -> None:
    """灰色的排最后,哪怕它是清单里优先选的。"""
    page = _page(None, [('拒绝。', False), ('没列到甲', True), ('离开。', True)])
    planned = plan_event_options(page, _STRATEGY)
    assert [(p.slot, p.tier) for p in planned] == [
        (3, 'prefer'), (2, None), (1, 'prefer')]


def test_plan_grey_groups_follow_tier_order() -> None:
    """灰色组内先按 prefer、没列到、avoid 的档位,再按画面顺序。"""
    page = _page(None, [('选择菠萝。', False), ('没列到甲', False),
                        ('拒绝。', False)])
    planned = plan_event_options(page, _STRATEGY)
    assert [p.slot for p in planned] == [3, 2, 1]


def test_plan_greyed_prefer_entries_follow_screen_order() -> None:
    """两条都是灰色的优先选条目:组内按画面从上到下,不按清单先后。"""
    page = _page(None, [('打不过，溜了溜了。', False), ('拒绝。', False)])
    planned = plan_event_options(page, _STRATEGY)
    assert [(p.slot, p.tier) for p in planned] == [(1, 'prefer'), (2, 'prefer')]


def test_plan_all_avoid_still_returns_all() -> None:
    """全是清单里不要选的:照样交出全部选项(按画面顺序)。"""
    page = _page(None, [('选择菠萝。', True), ('提取利息。', True)])
    planned = plan_event_options(page, _STRATEGY)
    assert [p.slot for p in planned] == [1, 2]
    assert all(p.tier == 'avoid' for p in planned)


def test_plan_all_greyed_still_returns_all() -> None:
    """全是灰色:照样交出全部选项。"""
    page = _page(None, [('拒绝。', False), ('选择菠萝。', False),
                        ('没列到甲', False)])
    planned = plan_event_options(page, _STRATEGY)
    assert [p.slot for p in planned] == [1, 3, 2]


def test_plan_unknown_title_read_counts_as_selectable() -> None:
    """没读到字(selectable=None)当能选,归进没列到组。"""
    page = _page(None, [(None, None), ('拒绝。', True)])
    planned = plan_event_options(page, _STRATEGY)
    assert [(p.slot, p.tier) for p in planned] == [(2, 'prefer'), (1, None)]


def test_event_plan_with_none_strategy_is_screen_order() -> None:
    """策略传空等于两份名单是空的(出处:`plan_event_options` 的说明):同一页
    分别用 None 和全空名单的策略排,尝试顺序一模一样(画面从上到下、灰色的
    最后);match_option 传 None 交回空。"""
    page = _page('某事件', [('优先。', False), ('没列到。', True), ('拒绝。', True)])
    assert ([(p.slot, p.tier, p.try_order) for p in plan_event_options(page, None)]
            == [(p.slot, p.tier, p.try_order)
                for p in plan_event_options(page, _strategy())])
    assert [(p.slot, p.try_order) for p in plan_event_options(page, None)] == [
        (2, 1), (3, 2), (1, 3)]
    assert match_option('某事件', '优先。', None) is None
