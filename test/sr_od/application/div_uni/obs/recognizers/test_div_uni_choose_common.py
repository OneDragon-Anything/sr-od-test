"""卡名与数据表比对逻辑测试(纯函数;识别器测试锁真帧,这里锁样本没覆盖的分支)。

方程读数 read_equation_cards 用 screens/差分宇宙-选择方程/ 3 张真帧锁
卡名读数与数据表对上;卡名条 y 范围(区域-方程名条)按三帧全图 OCR 卡名
y 494~528 核定,三帧裁片读数与全图 OCR 一致。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.obs.recognizers.div_uni_choose_common import (
    match_entries,
    normalize_card_name,
    read_cards,
    read_equation_cards,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    CURIO_SCREEN,
    EQUATION_SCREEN,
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

    出处:开发 skill ``sr-od-dev-div-uni`` 的 ``SKILL.md`` §3。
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


#: 方程样本帧期望:卡名 → 数据表 (id, rarity)
_EQUATION_EXPECTS: dict[str, list[tuple[str, int, int]]] = {
    '默认': [('威乐曼号', 120, 2), ('火与危险事物', 151, 2), ('彗星调教师', 128, 2)],
    '首领后-第1页': [('概念献祭典仪', 56, 3), ('黄昏金时大剧院', 89, 3),
                     ('神之唤名人', 71, 3)],
    '首领后-第2页': [('阿哈广播电台', 320, 1), ('冷知识动车', 209, 1), ('换心魔', 243, 1)],
}


def test_read_equation_cards_names_match_table(
    test_context: SrTestContext,
) -> None:
    """3 张方程样本帧:每帧 3 张卡,卡名读数与数据表对上(编号/星级),
    slot 从 1 连续(「区域-方程名条」y 范围 × 固定卡位横向范围裁片 OCR)。"""
    for state, expect in _EQUATION_EXPECTS.items():
        if not test_context.has_screen(EQUATION_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{EQUATION_SCREEN}/{state}.webp')
        image = test_context.load_screen(EQUATION_SCREEN, state)
        reads = read_equation_cards(test_context, image)
        assert reads is not None, state
        assert [(r.slot, r.name) for r in reads] == [
            (idx, e[0]) for idx, e in enumerate(expect, start=1)], state
        for read, e in zip(reads, expect, strict=True):
            assert read.entries is not None, f'{state} 卡{read.slot} {e[0]}'
            assert len(read.entries) == 1, f'{state} 卡{read.slot} 同名多条'
            assert (read.entries[0]['id'], read.entries[0]['rarity']) == (e[1], e[2]), (
                f'{state} 卡{read.slot} {e[0]}')
