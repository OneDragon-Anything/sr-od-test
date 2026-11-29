"""装备标识名录 ↔ 注册表 ↔ 图标目录 ↔ 角标目录的一致性，和「一件装备带哪些标识」的算法。

锁的是会出真事故的几处：

- 图标目录里的每个文件名都是注册表的键：只入图标不登记，识别认出的名字不在注册表里，下游按名字直接查会出错。
- 注册表每条装备的标识都在名录里；每个类别都在「类别 → 标识」里（新类别漏登记 = 它的装备一个标识都没有）；
  名录里写了角标名的，角标图存在、识别层的角标表认它。
- 族目录里的每件装备都带这个族的标识：开拓商店按族分型，族目录和标识说的是同一批装备。
- ``tags_of``：名字认出来取注册表的标识，认出角标再加上角标标出的标识，两者都没有给空列表。
"""
from __future__ import annotations

from one_dragon.utils.file_utils import get_project_root
from sr_od.application.currency_war.data.cw_equipment_data import EQUIPMENTS
from sr_od.application.currency_war.data.cw_equipment_tags_data import (
    CATEGORY_TAGS,
    EQUIP_TAGS,
    tags_of,
)
from sr_od.application.currency_war.obs import cw_equipment as ce

_TEMPLATE = 'assets/template'
#: 图标目录 → 这个目录里的装备必须带的标识（族目录才有；装备栏用的库不限族）。
_ICON_DIRS: dict[str, str] = {
    'cw_equip_plaza': '',
    'cw_official_icons/train_mod': '列车专件',
    'cw_official_icons/hacker_mod': '骇客改件',
}


def _names(sub: str) -> list[str]:
    base = get_project_root() / _TEMPLATE / sub
    return sorted(p.stem for p in base.glob('*.png')) if base.is_dir() else []


def test_icon_dirs_match_registry() -> None:
    for sub in _ICON_DIRS:
        names = _names(sub)
        assert names, f'{sub} 没有图标'
        assert [n for n in names if n not in EQUIPMENTS] == [], f'{sub} 里有图标不在注册表里'


def test_family_dirs_carry_their_tag() -> None:
    for sub, tag in _ICON_DIRS.items():
        if not tag:
            continue
        assert [n for n in _names(sub) if tag not in EQUIPMENTS[n].tags] == [], f'{sub} 里有装备不带「{tag}」'


def test_tags_consistent_with_registry_and_badges() -> None:
    tags = {t for e in EQUIPMENTS.values() for t in e.tags}
    assert tags <= set(EQUIP_TAGS)
    assert {e.category for e in EQUIPMENTS.values()} <= set(CATEGORY_TAGS)
    corner = get_project_root() / _TEMPLATE / 'cw_equip_corner'
    for tag in EQUIP_TAGS.values():
        if tag.badge:
            assert tag.badge in ce._EQUIP_CORNER_BADGES, f'识别层的角标表不认「{tag.badge}」'
            png = ce._EQUIP_CORNER_BADGES[tag.badge]
            assert (corner / png).is_file(), f'标识「{tag.name}」的角标图 {png} 不存在'


def test_tags_of_name_and_badge() -> None:
    assert tags_of('领航旗帜') == ['列车专件']
    assert tags_of('随便骰子', '欢愉') == ['进阶装备', '阿哈装备']
    assert tags_of('领航旗帜', '三瓣形') == ['列车专件']
    assert tags_of(ce.EQUIP_UNKNOWN, '月牙') == ['骇客改件']
    assert tags_of(ce.EQUIP_UNKNOWN) == []
