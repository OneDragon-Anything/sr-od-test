"""cw_effect_inventory 到期发放的简易装备池 = 注册表里全部简易装备。

锁的是会出真事故的一处：「随后获得 3 件简易装备」到期时从这个池子里抽，池子空了会抛异常、
被外层吞掉，一件装备都不发、也不报错（换赛季后类别名从「简易」变成「简易装备」，池子曾因此全空）。
"""
from __future__ import annotations

from sr_od.application.currency_war.data.cw_equipment_categories import (
    CAT_SIMPLE_EQUIP,
)
from sr_od.application.currency_war.kernel import cw_effect_inventory as eff


def test_expiry_simple_pool_is_registry_category() -> None:
    """到期发放的简易装备池 = 注册表里全部简易装备（按名字排序），非空。"""
    expected = sorted(name for name, eq in eff.EQUIPMENTS.items()
                      if eq.category == CAT_SIMPLE_EQUIP)
    assert expected
    assert list(eff._EXPIRY_SIMPLE_EQUIP_POOL) == expected
