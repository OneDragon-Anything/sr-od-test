"""装备基础名称名录 ↔ 注册表 ↔ 图标目录 ↔ 角标目录的一致性，和「一件装备带哪些基础名称」的算法。

锁的是会出真事故的几处：

- 图标目录里的每个文件名都是注册表的键：只入图标不登记，识别认出的名字不在注册表里，下游按名字直接查会出错。
- 注册表每条装备的基础名称都在名录里；每个类别都在「类别 → 基础名称」里（新类别漏登记 = 它的装备一个基础名称都没有）；
  名录里写了角标名的，角标图存在、识别层的角标表认它。
- 开拓商店认「这张卡是不是列车改件」用的图 = 图标库里类别是列车改件的装备：注册表里每件列车改件都得有图，少一张，那种卡商店就认不出。

- ``basic_names_of``：名字认出来取注册表的基础名称，认出角标再加上角标标出的基础名称，两者都没有给空列表。
- 合成材料里的宝石和垃圾袋的类别照官方数据落：生成器曾经把合成材料一律记成简易装备，晶矿掉装备会抽到它们。
"""
from __future__ import annotations

from one_dragon.utils.file_utils import get_project_root
from sr_od.application.currency_war.data.cw_equipment_basic_names_data import (
    CATEGORY_BASIC_NAMES,
    EQUIP_BASIC_NAMES,
    basic_names_of,
)
from sr_od.application.currency_war.data.cw_equipment_data import (
    EQUIP_ALIASES,
    EQUIPMENTS,
    get_equip,
)
from sr_od.application.currency_war.obs import cw_equipment as ce
from sr_od.application.currency_war.obs.cw_trainshop_obs import _TRAIN_MOD_CATEGORY

_TEMPLATE = 'assets/template'
#: 装备图标库：每件装备一张图，文件名是装备名或它的别名
_ICON_DIR = 'cw_equip_plaza'


def _names(sub: str) -> list[str]:
    base = get_project_root() / _TEMPLATE / sub
    return sorted(p.stem for p in base.glob('*.png')) if base.is_dir() else []


def test_icon_dirs_match_registry() -> None:
    """图标库里的每个文件名都是装备名或它的别名；是别名的（装备名带符号时按别名命名），认装备的代码要能换成装备名。"""
    names = _names(_ICON_DIR)
    assert names, f'{_ICON_DIR} 没有图标'
    assert [n for n in names if n not in EQUIPMENTS and n not in EQUIP_ALIASES] == [], f'{_ICON_DIR} 里有图标不在装备表里'
    assert all(get_equip(n) is not None for n in names), f'{_ICON_DIR} 里有图标对不上装备'


def test_train_mod_family_has_icon_for_every_member() -> None:
    """注册表里类别是列车改件的装备，每件都在图标库里有图——开拓商店按这些图认「是不是列车改件」，少一张那种卡就认不出。"""
    icons = ce.load_equip_icons_by_category(ce.equip_icon_dir(), _TRAIN_MOD_CATEGORY)
    assert sorted(icons) == sorted(n for n, e in EQUIPMENTS.items() if e.category == _TRAIN_MOD_CATEGORY)


def test_basic_names_consistent_with_registry_and_badges() -> None:
    basic_names = {t for e in EQUIPMENTS.values() for t in e.basic_names}
    assert basic_names <= set(EQUIP_BASIC_NAMES)
    assert {e.category for e in EQUIPMENTS.values()} <= set(CATEGORY_BASIC_NAMES)
    # 别名和装备名撞了,按这个名字查就会查到别的装备
    assert not (set(EQUIP_ALIASES) & set(EQUIPMENTS))
    assert get_equip('管理员手套').name == '管理员手⬛？！'
    corner = get_project_root() / _TEMPLATE / 'cw_equip_corner'
    for basic_name in EQUIP_BASIC_NAMES.values():
        if basic_name.badge:
            assert basic_name.badge in ce._EQUIP_CORNER_BADGES, f'识别层的角标表不认「{basic_name.badge}」'
            png = ce._EQUIP_CORNER_BADGES[basic_name.badge]
            assert (corner / png).is_file(), f'基础名称「{basic_name.name}」的角标图 {png} 不存在'


def test_material_categories_follow_official_data() -> None:
    assert [(n, EQUIPMENTS[n].category) for n in ('红钻', '蓝钻', '垃圾袋')] == [
        ('红钻', '钻石'), ('蓝钻', '钻石'), ('垃圾袋', '?')]


def test_basic_names_of_name_and_badge() -> None:
    assert basic_names_of('领航旗帜') == ['列车改件']
    assert basic_names_of('随便骰子', '欢愉') == ['进阶装备', '阿哈装备']
    assert basic_names_of('领航旗帜', '三瓣形') == ['列车改件']
    assert basic_names_of(ce.EQUIP_UNKNOWN, '月牙') == ['骇客改件']
    assert basic_names_of(ce.EQUIP_UNKNOWN) == []
