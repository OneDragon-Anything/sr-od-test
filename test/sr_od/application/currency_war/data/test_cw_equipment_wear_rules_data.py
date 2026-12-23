"""装备穿戴规则表（只能给谁穿）的查法，和表 ↔ 装备表 ↔ 角色表的互检。

锁的是会出真事故的几处：

- 登记了的限制每条都要满足：超载能源模块既是「列车改件」（开拓银轨的角色能穿）又只给帕姆王，
  同是开拓银轨的三月七不能穿。放松成「满足一条就行」，机器人会把它拖给别的开拓银轨角色，游戏静默拒、装备滞留。
- 带面具（阿哈装备）的装备谁都不能穿，连名单里写得出的那个角色也不能；不带面具的同一件照旧。
- 「谁都不能穿」「谁都能穿」「没查到」名单都是空的，靠「能不能穿」那个值区分：登记了「谁都能穿」的类别是 True，
  两边都没登记的是 None；登记了「只能给谁穿」的以限制为准。
- 名单里写羁绊名时羁绊成员都算满足；写别名、只认出角标认不出名字，也查得到限制。
- 互检：表的键必须是装备名（或别名）、类别名、形态名，名单里必须是角色名或羁绊名。
  键写错这条限制永远查不到（类别改过名，旧名就是这种错）；名单里的名字写错，那个角色永远被拒。
"""
from __future__ import annotations

import pytest

from sr_od.application.currency_war.data import (
    cw_equipment_wear_rules_data as rules_mod,
)
from sr_od.application.currency_war.data.cw_equipment_wear_rules_data import (
    WEAR_BY_ANYONE,
    WEAR_ONLY_BY,
    char_wears,
    check_equipment_wear_rule_coverage,
    equip_names,
    restricted_equipment_names,
    wear_check,
)


def test_every_registered_restriction_must_hold() -> None:
    names = equip_names('超载能源模块')
    assert names == ['超载能源模块', '列车改件']
    assert wear_check('超载能源模块') == (['帕姆王', '开拓银轨'], True)
    assert char_wears('帕姆王', names) is True
    assert char_wears('三月七', names) is False, '三月七是开拓银轨，但这件只给帕姆王'


def test_bond_name_in_list_covers_its_members() -> None:
    assert wear_check('领航旗帜') == (['开拓银轨'], True)
    assert char_wears('三月七', equip_names('领航旗帜')) is True
    assert char_wears('绯英', equip_names('领航旗帜')) is False


def test_alias_and_badge_only_still_find_the_restriction() -> None:
    assert equip_names('管理员手套') == ['管理员手⬛？！', '骇客改件']
    assert wear_check('管理员手套') == (['银狼LV.999'], True)
    assert char_wears('银狼LV.999', equip_names('管理员手套')) is True
    assert char_wears('佩佩', equip_names('管理员手套')) is False, '佩佩是系统单位，没有羁绊'
    assert equip_names('', '月牙') == ['骇客改件']
    assert wear_check('', '月牙') == (['银狼LV.999'], True)


def test_masked_equipment_is_worn_by_nobody() -> None:
    assert wear_check('随便骰子') == ([], True), '进阶装备登记了谁都能穿'
    assert char_wears('帕姆王', equip_names('随便骰子')) is True
    assert wear_check('随便骰子', '欢愉') == ([], False), '登记了「只能给谁穿」的以限制为准'
    assert char_wears('帕姆王', equip_names('随便骰子', '欢愉')) is False
    assert wear_check('翻飞之币', '欢愉') == (['赛飞儿'], False)
    assert char_wears('赛飞儿', equip_names('翻飞之币', '欢愉')) is False, '带面具的连赛飞儿也不能穿'


def test_anyone_can_wear_is_registered_per_category() -> None:
    """简易装备、进阶装备、特权装备、星徽、宝钻、钻石登记了「谁都能穿」，垃圾袋按装备名登记 → 能不能穿是 True；
    什么名字都没有的 → None（没查到）。"""
    assert wear_check('和平手枪') == ([], True)
    assert wear_check('随便骰子·特权') == ([], True)
    assert wear_check('群攻星徽') == ([], True)
    assert wear_check('财富宝钻') == ([], True)
    assert wear_check('红钻') == ([], True)
    assert wear_check('垃圾袋') == ([], True)
    assert wear_check('', '') == ([], None), '什么名字都没有 = 没查到'


def test_restricted_names_come_from_registry_and_categories() -> None:
    restricted = restricted_equipment_names()
    assert {'扑满病毒', '破解芯片', '领航旗帜', '翻飞之币'} <= restricted
    assert '随便骰子' not in restricted and '和平手枪' not in restricted


def test_coverage_check_flags_unknown_key_and_name(monkeypatch: pytest.MonkeyPatch) -> None:
    assert check_equipment_wear_rule_coverage() == []
    monkeypatch.setitem(WEAR_ONLY_BY, '列车专件', frozenset({'开拓银轨'}))
    monkeypatch.setitem(WEAR_ONLY_BY, '领航旗帜', frozenset({'帕姆王子'}))
    monkeypatch.setitem(WEAR_ONLY_BY, '管理员手套', frozenset({'银狼LV.999'}))
    monkeypatch.setattr(rules_mod, 'WEAR_BY_ANYONE', WEAR_BY_ANYONE | {'列车专件', '领航旗帜'})
    warnings = check_equipment_wear_rule_coverage()
    assert any('列车专件' in w and '不是装备名' in w for w in warnings), warnings
    assert any('帕姆王子' in w and '不是角色名' in w for w in warnings), warnings
    assert any('管理员手套' in w and '是别名' in w for w in warnings), '别名当键查表永远对不上,要点名'
    assert any('列车专件' in w and '「谁都能穿」条目' in w for w in warnings), warnings
    assert any('领航旗帜' in w and '写重了' in w for w in warnings), '同一个名字两边都登记要点名'
