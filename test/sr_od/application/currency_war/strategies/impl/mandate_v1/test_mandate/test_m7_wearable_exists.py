"""M7 装备穿戴放行判定①:持有面只有消耗品时不算可穿,加一件装备才放行。

锁面出处:货币战争装备/道具统一查询口设计 §6.2 批 2(判据迁统一口后防穿戴计划去拖工具);
消耗品登记在道具注册表、不在装备注册表,判据走统一口的装备侧投影 ``get_equip``。
「冶金炉 → 道具注册表消耗品」由 test_currency_war_service 的统一口契约锁锁着。
"""
from __future__ import annotations

from sr_od.application.currency_war.strategies.impl.mandate_v1.mandate import (
    m7_wearable_exists,
)
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_SVC = CurrencyWarService()

# 「冶金炉」是道具注册表的消耗品;装备名从装备注册表现取,不手抄数据
_CONSUMABLE = '冶金炉'
_EQUIP = next(iter(_SVC.equipments))


def test_m7_wearable_exists_ignores_consumables() -> None:
    """owned 只有消耗品 → False;加一件装备 → True;空表 → False。"""
    assert m7_wearable_exists([]) is False
    assert m7_wearable_exists([_CONSUMABLE]) is False, \
        '只有消耗品 = 没有可穿件,放行判定①不得放行'
    assert m7_wearable_exists([_CONSUMABLE, _EQUIP]) is True, \
        f'装备注册表登记了 {_EQUIP} 才算可穿件'
