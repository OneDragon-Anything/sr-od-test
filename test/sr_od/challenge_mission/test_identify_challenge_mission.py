"""认出真实副本的纯函数与指南数据一致性。

锁的期望表现(指南数据 = assets/game_data/interastral_peace_guide_data.yml 的现状):

- resolve_mission_by_panel_title:实机读到的四个面板标题各自认出对应分类或
  None(位面饰品提取面板的标题不在普通副本候选里,认不出来是预期);关卡名
  读脏一个字靠「先子串、后模糊兜底」救回;认出结果带该分类的单次开拓力,
  且排除入口型条目。
- parse_ornament_title:按「难度」切开世界名与难度;识别读成一条或两条
  拼起来都切得出;切不出返回 None。
- resolve_ornament_by_world:世界名(含读错一个字)在「饰品提取」分类认出,
  认不出的返回 None。
- 数据一致性七条:候选关卡名不跨分类重名、互不为子串、同分类单次开拓力
  相同(识别与匹配算法依赖这些前提);入口型条目三字段齐全且指向存在。
"""

from __future__ import annotations

import itertools

import pytest
from test.conftest import SrTestContext

from sr_od.challenge_mission.identify_challenge_mission import (
    ORNAMENT_CATEGORY_CN,
    SUPPORTED_CATEGORY_CN,
    parse_ornament_title,
    resolve_mission_by_panel_title,
    resolve_ornament_by_world,
)
from sr_od.interastral_peace_guide.guide_data import SrGuideData
from sr_od.interastral_peace_guide.guide_def import CultivationTargetBand

# 实机读到的挑战副本面板标题(最后一条是关卡名被 OCR 读错一个字的形态)
# (标题, 期望认出的分类名或 None, 期望单次开拓力或 None)
TITLE_CASES: tuple[tuple[str, str | None, int | None], ...] = (
    ('丰饶之蕾・拟造花萼（赤）', '拟造花萼（赤）', 10),
    ('烬日之形·凝滞虚影', '凝滞虚影', 30),
    ('漂泊之径·侵蚀隧洞', '侵蚀隧洞', 40),
    ('坚城不倒（位面饰品提取）', None, None),
    ('半饶之蕾・拟造花萼（赤）', '拟造花萼（赤）', 10),  # 关卡名读错一个字,靠模糊兜底救回
)


@pytest.mark.parametrize('title,cate_name,unit_power', TITLE_CASES)
def test_resolve_mission_by_panel_title(test_context: SrTestContext, title: str,
                                        cate_name: str | None,
                                        unit_power: int | None) -> None:
    resolved = resolve_mission_by_panel_title(test_context, title)

    if cate_name is None:
        assert resolved is None
        return
    assert resolved is not None
    assert resolved.mission.cate.cn == cate_name
    assert resolved.unit_power == unit_power
    assert resolved.mission.target_entry is False


@pytest.mark.parametrize('text,expected', [
    ('坚城不倒难度 V', ('坚城不倒', 'V')),  # 识别读成两条、拼成一行
    ('孽果盘生难度 V', ('孽果盘生', 'V')),  # 识别读成一条
    ('坚城不倒难度', ('坚城不倒', '')),  # 「难度」后面没有字,难度记空串
    ('坚城不倒', None),  # 切不出「难度」
])
def test_parse_ornament_title(text: str, expected: tuple[str, str] | None) -> None:
    assert parse_ornament_title(text) == expected


@pytest.mark.parametrize('world,expect_found', [
    ('坚城不倒', True),
    ('坚成不倒', True),  # 读错一个字,模糊匹配救回
    ('不存在的世界', False),
])
def test_resolve_ornament_by_world(test_context: SrTestContext, world: str,
                                   expect_found: bool) -> None:
    resolved = resolve_ornament_by_world(test_context, world)

    if not expect_found:
        assert resolved is None
        return
    assert resolved is not None
    assert resolved.mission.cate.cn == ORNAMENT_CATEGORY_CN
    assert resolved.unit_power == 40
    assert resolved.mission.target_entry is False


def _normal_missions(data: SrGuideData, cate_cn: str | None = None) -> list:
    missions = [m for m in data.mission_list if not m.target_entry]
    if cate_cn is not None:
        missions = [m for m in missions if m.cate.cn == cate_cn]
    return missions


def test_normal_mission_names_unique_across_categories(test_context: SrTestContext) -> None:
    """支持分类里的普通关卡名不跨分类重名:子串判断与模糊匹配都按名字唯一命中。"""
    owners: dict[str, set[str]] = {}
    for cate in SUPPORTED_CATEGORY_CN:
        for m in _normal_missions(test_context.guide_data, cate):
            owners.setdefault(m.mission_name, set()).add(m.cate.cn)

    duplicated = {name: cates for name, cates in owners.items() if len(cates) > 1}
    assert duplicated == {}


def test_normal_mission_names_not_substring_of_each_other(test_context: SrTestContext) -> None:
    """支持分类里的普通关卡名互不为子串:子串判断依赖最多一个命中。"""
    names = sorted({m.mission_name for m in _normal_missions(test_context.guide_data)
                    if m.cate.cn in SUPPORTED_CATEGORY_CN})
    for a, b in itertools.combinations(names, 2):
        assert a not in b and b not in a, f'关卡名 {a!r} 与 {b!r} 互为子串'


@pytest.mark.parametrize('cate_cn', SUPPORTED_CATEGORY_CN)
def test_same_power_within_category(test_context: SrTestContext, cate_cn: str) -> None:
    """支持分类里各普通关卡的单次开拓力相同:单次开拓力按分类读,不按关卡。"""
    powers = {m.power for m in _normal_missions(test_context.guide_data, cate_cn)}
    assert len(powers) == 1, f'分类 {cate_cn} 的单次开拓力不一致: {powers}'


def test_same_power_within_ornament_category(test_context: SrTestContext) -> None:
    """「饰品提取」分类下各普通关卡的单次开拓力相同:记账按入口条目的 40 算。"""
    powers = {m.power for m in _normal_missions(test_context.guide_data, ORNAMENT_CATEGORY_CN)}
    assert len(powers) == 1
    assert powers == {40}


ENTRY_SPECS: tuple[tuple[str, tuple[CultivationTargetBand, ...]], ...] = (
    ('拟造花萼（金）', (CultivationTargetBand.MATERIAL,)),
    ('拟造花萼（赤）', (CultivationTargetBand.MATERIAL,)),
    ('凝滞虚影', (CultivationTargetBand.MATERIAL,)),
    ('侵蚀隧洞', (CultivationTargetBand.CAVERN,)),
    ('饰品提取', (CultivationTargetBand.ORNAMENT,)),
)


@pytest.mark.parametrize('cate_name,bands', ENTRY_SPECS)
def test_entry_mission_fields_complete(test_context: SrTestContext, cate_name: str,
                                       bands: tuple[CultivationTargetBand, ...]) -> None:
    """入口型条目三个字段都写了、target_cate 和所在的分类同名、target_page 指向存在的分类。"""
    entry = test_context.guide_data.get_mission_by_unique_id(f'生存索引 {cate_name} 按养成目标 None')
    assert entry is not None

    assert entry.target_page is not None
    assert entry.target_bands == bands
    assert entry.target_cate is not None
    assert entry.target_cate.cn == entry.cate.cn
    assert entry.target_page.cn == '培养目标'


@pytest.mark.parametrize('cate_name', [spec[0] for spec in ENTRY_SPECS])
def test_entry_power_matches_normal_missions(test_context: SrTestContext, cate_name: str) -> None:
    """五个「按养成目标」的单次开拓力和所在分类普通副本的相同。"""
    entry = test_context.guide_data.get_mission_by_unique_id(f'生存索引 {cate_name} 按养成目标 None')
    assert entry is not None
    normal_powers = {m.power for m in _normal_missions(test_context.guide_data, cate_name)}
    assert entry.power in normal_powers
