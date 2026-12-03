"""装备类别名常量：常量集合 = 装备注册表里出现过的全部类别，也 = 名录里的全部类别。

锁的是会出真事故的一处：策略代码按类别名取装备（「简易装备各发一件」这类卡、冶金炉能作用在哪些类别上、
「获得随机骇客改件」的名单）。换赛季官方改了类别名、常量没跟着改，这些地方就一件装备都找不到，
发不出装备也不报错。常量和注册表对不上时这里先红。
"""
from __future__ import annotations

from sr_od.application.currency_war.data import cw_equipment_categories as cc
from sr_od.application.currency_war.data.cw_equipment_basic_names_data import (
    BASIC_NAME_CATEGORY,
    EQUIP_BASIC_NAMES,
)
from sr_od.application.currency_war.data.cw_equipment_data import EQUIPMENTS


def test_category_constants_equal_registry_categories() -> None:
    """注册表里出现过的类别和这里的常量一一对应：换赛季类别名变了、常量漏改或多改都红。"""
    registry = {e.category for e in EQUIPMENTS.values()}
    assert registry == cc.EQUIP_CATEGORIES


def test_category_constants_equal_basic_name_catalog() -> None:
    """名录里种类是「类别」的基础名称和这里的常量一一对应（两处写的是同一批名字，只改一处会红）。"""
    catalog = {name for name, item in EQUIP_BASIC_NAMES.items()
               if item.kind == BASIC_NAME_CATEGORY}
    assert catalog == cc.EQUIP_CATEGORIES
