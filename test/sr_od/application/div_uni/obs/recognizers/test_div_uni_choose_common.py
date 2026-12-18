"""卡名与数据表比对逻辑测试(纯函数;识别器测试锁真帧,这里锁样本没覆盖的分支)。"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.obs.recognizers.div_uni_choose_common import (
    match_entries,
    normalize_card_name,
    read_cards,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    CURIO_SCREEN,
    find_curio_cards,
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


def test_read_cards_assembles_entries_and_slots(
    test_context: SrTestContext,
) -> None:
    """read_cards 的组装结果(奇物样本帧「未选」):每张卡的 entries 是数据
    表原始条目(带 negative 键,op 挑卡规则的输入前提)、slot 从 1 连续、
    name 与识别器测试的期望一致。

    出处:迭代 2026-12-18-div-uni-choose-bless-curio design §2.2、§2.7。
    """
    if not test_context.has_screen(CURIO_SCREEN, '未选'):
        pytest.skip(f'存档截图缺失:screens/{CURIO_SCREEN}/未选.webp')
    image = test_context.load_screen(CURIO_SCREEN, '未选')
    reads = read_cards(
        test_context, image, CURIO_SCREEN,
        find_cards=find_curio_cards,
        entries=test_context.div_uni_service.curios)
    assert reads is not None, '奇物页固定卡位恒给出 3 张,不应返回 None'
    assert [(r.slot, r.name) for r in reads] == [
        (1, '危险记忆存储器'), (2, '无人通讯'), (3, '终末之音')]
    for read in reads:
        assert read.entries is not None, f'卡{read.slot} {read.name}'
        assert len(read.entries) == 1, f'卡{read.slot} 同名多条'
        assert 'negative' in read.entries[0], 'entries 应是数据表原始条目(带 negative 键)'
