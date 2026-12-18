"""指南数据加载:入口型条目(「按养成目标」)的表示与体力计划取数顺序。

锁的期望表现(出处:src/sr_od/interastral_peace_guide/guide_data.py 与
guide_def.py 的 link_entry_fields / get_mission_by_unique_id /
sort_mission_list_for_power_plan / GuideMission.target_entry 的 docstring):

- 五条「按养成目标」各写在分类 mission_list 第一条:标识
  「生存索引 {类型} 按养成目标 None」带不带结尾 None 都查得到;
  target_entry 为真、target_bands 是设计写的那几段、target_page 与
  target_cate 回填成 GuideCategory 对象;power 是本类型挑战一次的开拓力。
- 「培养目标」分类是导航目标:数据里有、mission_list 为空、体力计划分类
  下拉不列它;五个入口条目的 target_page 都回填成它。
- get_mission_list_in_power_plan 排序:入口型条目固定排第一,其余保持
  指南数据里的先后;普通副本条目不受影响(power 读入照旧)。
"""

from __future__ import annotations

import pytest

from sr_od.interastral_peace_guide.guide_data import (
    SrGuideData,
    sort_mission_list_for_power_plan,
)
from sr_od.interastral_peace_guide.guide_def import (
    CultivationTargetBand,
    GuideCategory,
    GuideMission,
    GuideTab,
)

# (分类名, 入口型条目 power, 看培养目标页哪几段)
ENTRY_SPECS: tuple[tuple[str, int, tuple[CultivationTargetBand, ...]], ...] = (
    ('拟造花萼（金）', 10, (CultivationTargetBand.MATERIAL,)),
    ('拟造花萼（赤）', 10, (CultivationTargetBand.MATERIAL,)),
    ('凝滞虚影', 30, (CultivationTargetBand.MATERIAL,)),
    ('侵蚀隧洞', 40, (CultivationTargetBand.CAVERN,)),
    ('饰品提取', 40, (CultivationTargetBand.ORNAMENT,)),
)


@pytest.fixture(scope='module')
def guide_data() -> SrGuideData:
    return SrGuideData()


@pytest.mark.parametrize('cate_name,power,bands', ENTRY_SPECS)
def test_entry_mission_loaded(guide_data: SrGuideData, cate_name: str,
                              power: int, bands: tuple[CultivationTargetBand, ...]) -> None:
    """每条「按养成目标」:带/不带结尾 None 都查得到,入口字段与回填、power 全对。"""
    with_suffix = guide_data.get_mission_by_unique_id(f'生存索引 {cate_name} 按养成目标 None')
    without_suffix = guide_data.get_mission_by_unique_id(f'生存索引 {cate_name} 按养成目标')

    assert with_suffix is not None
    assert with_suffix is without_suffix

    assert with_suffix.target_entry is True
    assert with_suffix.target_bands == bands
    assert isinstance(with_suffix.target_page, GuideCategory)
    assert isinstance(with_suffix.target_cate, GuideCategory)
    assert with_suffix.target_cate.cn == cate_name
    assert with_suffix.power == power


def test_entry_mission_first_in_power_plan(guide_data: SrGuideData) -> None:
    """真实数据里五个分类的体力计划副本列表,第一项都是本分类的「按养成目标」。"""
    for cate_name, _, _ in ENTRY_SPECS:
        category = next(i for i in guide_data.category_list if i.cn == cate_name)
        mission_list = guide_data.get_mission_list_in_power_plan(category)

        assert len(mission_list) > 1
        first = mission_list[0].value
        assert first.target_entry is True
        assert first.mission_name == '按养成目标'
        assert first.cate.cn == cate_name


def test_cultivation_category_is_navigation_only(guide_data: SrGuideData) -> None:
    """「培养目标」分类只作导航目标:数据里有、没有关卡、体力计划分类下拉不列它、入口条目都指向它。"""
    category = next(i for i in guide_data.category_list if i.cn == '培养目标')
    assert guide_data.category_2_mission[category.unique_id] == []
    assert all(i.value.cn != '培养目标' for i in guide_data.get_category_list_in_power_plan())

    for cate_name, _, _ in ENTRY_SPECS:
        entry = guide_data.get_mission_by_unique_id(f'生存索引 {cate_name} 按养成目标 None')
        assert entry.target_page is category


def test_normal_mission_power_unchanged(guide_data: SrGuideData) -> None:
    """改动没有波及普通关卡:抽各分类代表副本的 power 与改动前一致。"""
    cases: tuple[tuple[str, str, int], ...] = (
        ('拟造花萼（金）', '回忆之蕾', 10),
        ('拟造花萼（赤）', '毁灭之蕾', 10),
        ('凝滞虚影', '溟簇之形', 30),
        ('侵蚀隧洞', '密伶之径', 40),
        ('饰品提取', '坚城不倒', 40),
    )
    for cate_name, mission_name, power in cases:
        mission = next(m for m in guide_data.category_2_mission[f'生存索引 {cate_name}']
                       if m.mission_name == mission_name)
        assert mission.power == power
        assert mission.target_entry is False


def test_echo_of_war_mission_count_and_first(guide_data: SrGuideData) -> None:
    """历战余响分类 10 关,排第一的是「贪欢的月亮」。"""
    missions = guide_data.category_2_mission['生存索引 历战余响']
    assert len(missions) == 10
    assert missions[0].display_name == '贪欢的月亮'


def test_mission_unique_id_no_duplicate(guide_data: SrGuideData) -> None:
    """全注册表关卡的唯一标识不重复。"""
    all_ids = [m.unique_id
               for missions in guide_data.category_2_mission.values() for m in missions]
    assert len(all_ids) == len(set(all_ids))


def test_sort_puts_entry_first_keeps_rest_order() -> None:
    """手造列表、入口型条目放在最后:排完它在第一,其余保持原来的先后。"""
    tab = GuideTab('生存索引')
    cate = GuideCategory(tab, '拟造花萼（金）')
    first = GuideMission(cate, '回忆之蕾', 10)
    second = GuideMission(cate, '以太之蕾', 10)
    entry = GuideMission(cate, '按养成目标', 10, target_page='培养目标',
                         target_bands=(CultivationTargetBand.MATERIAL,),
                         target_cate='拟造花萼（金）')

    sorted_list = sort_mission_list_for_power_plan([first, second, entry])

    assert sorted_list[0] is entry
    assert sorted_list[1:] == [first, second]
