"""卡名与数据表比对逻辑测试(纯函数;识别器测试锁真帧,这里锁样本没覆盖的分支)。"""

from __future__ import annotations

from sr_od.application.div_uni.obs.recognizers.div_uni_choose_common import (
    match_entries,
    normalize_card_name,
)

_FAKE: list[dict] = [
    {'id': 1, 'name': '同名祝福', 'rarity': 1, 'path': '毁灭',
     'seasons': ['人间喜剧'], 'desc': 'a'},
    {'id': 2, 'name': '同名祝福', 'rarity': 2, 'path': '巡猎',
     'seasons': ['乐园漫记'], 'desc': 'b'},
    {'id': 3, 'name': '别的卡', 'rarity': 3, 'path': '记忆',
     'seasons': ['千面英雄'], 'desc': 'c'},
]


def test_same_name_multi_returns_all() -> None:
    """跨期同名:精确命中返回全部同名条目组成的列表,不只挑一条。"""
    matched = match_entries(_FAKE, '同名祝福')
    assert matched is not None
    assert [e['id'] for e in matched] == [1, 2]


def test_normalize_dot_and_miss_returns_none() -> None:
    """「·」规范成「•」后精确命中;对不上的名字返回 None 不是空列表。"""
    matched = match_entries(_FAKE, '别的卡·')
    assert matched is not None
    assert [e['id'] for e in matched] == [3]
    assert match_entries(_FAKE, '完全不相关的名字') is None
    assert match_entries(_FAKE, None) is None


def test_normalize_rules() -> None:
    """间隔号族统一成「•」、去空格。"""
    assert normalize_card_name('甘草披萨·薄荷刨冰') == '甘草披萨•薄荷刨冰'
    assert normalize_card_name('TR-303 式海马体') == 'TR-303式海马体'
    assert normalize_card_name('  唇须 ') == '唇须'
