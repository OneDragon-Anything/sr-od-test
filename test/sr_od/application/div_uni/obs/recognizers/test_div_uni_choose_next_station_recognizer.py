"""选择下一站页识别器测试(fixture = screens/差分宇宙-选择下一站/ 的实机帧)。

用例锁(设计约定):各帧卡数与每张卡的卡面读数(类型 / 基础等级 / 加成等级 /
选中 / 信标)、类型名单比对纯函数、名单首尾字唯一性、被弹窗挡住的帧给
``options=None``。
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.obs.recognizers.div_uni_choose_next_station_recognizer import (
    DivUniChooseNextStationRecognizer,
)
from sr_od.application.div_uni.obs.recognizers.div_uni_station_card_read import (
    REGION_TYPES,
    match_region_type,
)

_SCREEN = '差分宇宙-选择下一站'

#: 各帧期望:每张卡 (type, level, level_bonus, selected, has_beacon);slot 按列表
#: 顺序 1 起。带加成的卡只此一帧(锁「加成单独读、不合计」);首领单卡帧
#: selected=false 锁「判选中不靠深色像素」(暗背景下深色像素会把没选中的卡
#: 判成选中,历史真实故障)
_EXPECTS: dict[str, list[tuple[str, int | None, int | None, bool, bool]] | None] = {
    '3cards-unselected': [
        ('财富', 1, None, False, False),
        ('商店', 1, None, False, False),
        ('冒险', 1, None, False, False),
    ],
    '3cards-bonus-level': [
        ('异常', 1, 2, False, False),
        ('事件', 2, 2, False, False),
        ('奖励', 1, 2, False, True),
    ],
    '4cards-unselected-beacon': [
        ('事件', 3, None, False, True),
        ('商店', 1, None, False, False),
        ('铸造', 1, None, False, False),
        ('储蓄间', 4, None, False, False),
    ],
    '4cards-level5': [
        ('战斗', 5, None, False, True),
        ('战斗', 3, None, False, False),
        ('事件', 3, None, False, False),
        ('储蓄间', 3, None, False, False),
    ],
    '1card-boss-unselected': [('首领', 1, None, False, False)],
    '1card-rest-unselected': [('休整', 1, None, False, False)],
    '3cards-third-selected': [
        ('财富', 1, None, False, False),
        ('商店', 2, None, False, False),
        ('冒险', 1, None, True, False),
    ],
    'popup-covered': None,
}


@pytest.fixture(scope='module')
def views(test_context: SrTestContext) -> Callable[[str], dict | None]:
    """按帧缓存识别结果:每张帧只识别一次,结果给本文件各用例共用。"""
    cache: dict[str, dict | None] = {}

    def view(state: str) -> dict | None:
        if state not in cache:
            if not test_context.has_screen(_SCREEN, state):
                pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{state}.webp')
            cache[state] = DivUniChooseNextStationRecognizer().recognize(
                test_context, test_context.load_screen(_SCREEN, state),
                test_context.screen_loader.screen_info_map[_SCREEN],
            )
        return cache[state]

    return view


def test_card_reads_match_design(views: Callable[[str], dict | None]) -> None:
    """各帧的卡数、每张卡的类型 / 基础等级 / 加成等级 / 选中 / 信标与设计一致。"""
    for state, expect in _EXPECTS.items():
        if expect is None:
            continue
        options = views(state)['options']
        assert options is not None, state
        assert len(options) == len(expect), state
        for slot, (option, exp) in enumerate(zip(options, expect, strict=True), start=1):
            assert option['slot'] == slot, f'{state} 卡{slot} 序号'
            got = (option['type'], option['level'], option['level_bonus'],
                   option['selected'], option['has_beacon'])
            assert got == exp, f'{state} 卡{slot}'


def test_bonus_level_read_separately(views: Callable[[str], dict | None]) -> None:
    """加成等级单独读、不合计:带加成帧的卡 level 不含加号后的数,其余帧全 None。"""
    bonus_cards = views('3cards-bonus-level')['options']
    assert [(c['level'], c['level_bonus']) for c in bonus_cards] == [
        (1, 2), (2, 2), (1, 2)]
    for state, expect in _EXPECTS.items():
        if state == '3cards-bonus-level' or expect is None:
            continue
        for card in views(state)['options']:
            assert card['level_bonus'] is None, f'{state} 卡{card["slot"]}'


def test_boss_single_card_not_selected(views: Callable[[str], dict | None]) -> None:
    """首领单卡(暗背景)selected=false:判选中不靠菱形区域的深色像素数。"""
    assert views('1card-boss-unselected')['options'][0]['selected'] is False


def test_popup_covered_options_none(views: Callable[[str], dict | None]) -> None:
    """被弹窗挡住的帧一张卡都找不到:options 是 None 不是空列表。"""
    assert views('popup-covered')['options'] is None


def test_match_region_type_rules() -> None:
    """名单比对纯函数:名单词原样命中;常见错字形态(多出字母)靠首字唯一定位;
    同时指向两个词或一个都对不上返回 None,不猜。"""
    for word in REGION_TYPES:
        assert match_region_type(word) == word
    assert match_region_type('储蓄间 ') == '储蓄间'
    assert match_region_type('事件m') == '事件'
    assert match_region_type('首斗') is None
    assert match_region_type('') is None
    assert match_region_type(None) is None
    assert match_region_type('abc') is None


def test_region_types_first_last_chars_unique() -> None:
    """名单 13 个词首字互不相同、尾字也互不相同:match_region_type 靠单字
    唯一定位的实现依赖,加词前必须保持。"""
    firsts = [w[0] for w in REGION_TYPES]
    lasts = [w[-1] for w in REGION_TYPES]
    assert len(set(firsts)) == len(firsts)
    assert len(set(lasts)) == len(lasts)
