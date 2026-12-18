"""挑卡规则纯函数测试(条目自造,不经过读卡)。

锁的设计约定(迭代 2026-12-18-div-uni-choose-bless-curio design §2.3、§2.7):
- 祝福 pick_bless:星级高的优先;同星级取左起第一张;没对上的排在后面;
  全没对上取第一张。
- 奇物 pick_curio:有负面时不挑负面;非负面里星级高的优先;星级是空的排在
  1 星后面;没对上的排在「对上的非负面」后面、「负面」前面;全没对上取
  第一张。
"""

from __future__ import annotations

from sr_od.application.div_uni.obs.recognizers.div_uni_choose_common import CardRead
from sr_od.application.div_uni.operations.run.div_uni_pick_card import (
    pick_bless,
    pick_curio,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import StationCard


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


# ---- 祝福 pick_bless ----


def test_bless_prefers_higher_rarity() -> None:
    """星级高的优先:3 星在 1 星前面,哪怕它排在右边。"""
    cards = [_card(1, _bless(1, 11)), _card(2, _bless(3, 12)), _card(3, _bless(2, 13))]
    assert pick_bless(cards).slot == 2


def test_bless_same_rarity_takes_leftmost() -> None:
    """同星级取左起第一张。"""
    cards = [_card(1, _bless(2, 11)), _card(2, _bless(2, 12))]
    assert pick_bless(cards).slot == 1


def test_bless_unmatched_sorted_after_matched() -> None:
    """没对上的排在后面:1 星对上的赢过没对上的。"""
    cards = [_card(1, None), _card(2, _bless(1, 12))]
    assert pick_bless(cards).slot == 2


def test_bless_all_unmatched_takes_first() -> None:
    """全没对上取第一张。"""
    cards = [_card(1, None), _card(2, None), _card(3, None)]
    assert pick_bless(cards).slot == 1


# ---- 奇物 pick_curio ----


def test_curio_avoids_negative() -> None:
    """有负面时不挑负面:1 星非负面赢过 3 星负面。"""
    cards = [_card(1, _curio(3, True, 11)), _card(2, _curio(1, False, 12))]
    assert pick_curio(cards).slot == 2


def test_curio_higher_rarity_among_non_negative() -> None:
    """非负面里星级高的优先。"""
    cards = [_card(1, _curio(1, False, 11)), _card(2, _curio(2, False, 12))]
    assert pick_curio(cards).slot == 2


def test_curio_missing_rarity_ranks_after_one_star() -> None:
    """星级是空的排在 1 星后面(加权奇物没有星级,按 0 星排)。"""
    cards = [_card(1, _curio(None, False, 11)), _card(2, _curio(1, False, 12))]
    assert pick_curio(cards).slot == 2


def test_curio_unmatched_between_clean_and_negative() -> None:
    """没对上的排在「对上的非负面」后面、「负面」前面。"""
    cards = [_card(1, _curio(2, True, 11)), _card(2, None), _card(3, _curio(1, False, 13))]
    assert pick_curio(cards).slot == 3
    cards = [_card(1, _curio(2, True, 11)), _card(2, None)]
    assert pick_curio(cards).slot == 2


def test_curio_all_unmatched_takes_first() -> None:
    """全没对上取第一张。"""
    cards = [_card(1, None), _card(2, None), _card(3, None)]
    assert pick_curio(cards).slot == 1
