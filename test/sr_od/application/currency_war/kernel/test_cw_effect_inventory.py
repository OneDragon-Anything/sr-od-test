"""cw_effect_inventory：到期发放的简易装备池 = 注册表里全部简易装备；拷贝仪不复制未知格。

锁的是会出真事故的两处：
- 「随后获得 3 件简易装备」到期时从这个池子里抽，池子空了会抛异常、被外层吞掉，一件装备都不发、
  也不报错（换赛季后类别名从「简易」变成「简易装备」，池子曾因此全空）。
- 拷贝仪（``settle_copy_machine_participation``）不从上场未知格复制：未知格没有身份，算不出复制谁；
  复制出来会往备战席写一个名字为空的角色，这个形状会被当成角色收进可部署面（备战席把物品记成
  「名字为空的 Unit」出过事故）。
"""
from __future__ import annotations

from sr_od.application.currency_war.kernel import cw_effect_inventory as eff
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
)
from sr_od.services.currency_war.currency_war_def import CAT_SIMPLE_EQUIP
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_OBS = ChannelSig(family='obs', actor='test', mode='read')


_CW = CurrencyWarService()


def test_expiry_simple_pool_is_registry_category() -> None:
    """到期发放的简易装备池 = 注册表里全部简易装备（按名字排序），非空。"""
    expected = sorted(name for name, eq in _CW.equipments.items()
                      if eq.category == CAT_SIMPLE_EQUIP)
    assert expected
    assert list(eff._EXPIRY_SIMPLE_EQUIP_POOL) == expected


def test_copy_machine_does_not_copy_unknown_wearer() -> None:
    """上场位有一个未知格，名下带着拷贝仪，参与进度离成熟差一场：再结算一场 → 进度不推进、
    备战席不多出条目、返回的名单是空。
    对照：同一个穿戴者位置换成认得出的角色，打到成熟照常复制一个 1 星进备战席（跳过的只是未知格）。"""
    equip = '数据拷贝仪'
    threshold = eff.COPY_MACHINE_MATURE_BATTLES[equip]
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    unknown_wearer = Unit(char_id='', star=1, equips=[equip])
    gs.observe(gs.deployed, DeployedView(front_slots=[unknown_wearer, None, None, None]), sig=_OBS)
    empty_bench = [BenchSlot(kind='empty')] * 9
    gs.observe(gs.bench, BenchView(slots=list(empty_bench)), sig=_OBS)

    matured = [spawn for _ in range(threshold) for spawn in eff.settle_copy_machine_participation(gs)]

    assert matured == [], '未知格没有身份，不算穿戴者：不推进计数，也就不会成熟'
    assert gs.effects.equip_progress == {}, '未知格的参与进度不推进'
    assert [s.kind for s in gs.bench.value.slots] == ['empty'] * 9, '备战席不多出条目'

    known_wearer = Unit(char_id='罗刹', star=2, equips=[equip])
    gs.observe(gs.deployed, DeployedView(front_slots=[known_wearer, None, None, None]), sig=_OBS)
    matured = [spawn for _ in range(threshold) for spawn in eff.settle_copy_machine_participation(gs)]

    assert [(m.equip, m.wearer, m.placed) for m in matured] == [(equip, '罗刹', True)]
    assert [s.unit.char_id for s in gs.bench.value.slots if s.kind == 'unit'] == ['罗刹']


def test_corner_equip_counts_as_held_worn_and_participates() -> None:
    """左上角带数据拷贝仪(``corner_equip``,不占下面的装备位):持有件数、已穿件数
    各 1;拷贝仪参战计数按它推进,打到成熟照常复制。"""
    equip = '数据拷贝仪'
    threshold = eff.COPY_MACHINE_MATURE_BATTLES[equip]
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[Unit(char_id='罗刹', star=2, corner_equip=equip),
                     None, None, None]), sig=_OBS)
    gs.observe(gs.bench, BenchView(slots=[BenchSlot(kind='empty')] * 9), sig=_OBS)

    assert eff.held_equip_count(gs, equip) == 1, '持有件数 1(库存 0 + 左上角 1)'
    assert eff.worn_equip_count(gs, equip) == 1, '已穿件数 1'
    matured = [spawn for _ in range(threshold)
               for spawn in eff.settle_copy_machine_participation(gs)]

    assert [(m.equip, m.wearer, m.placed) for m in matured] == [
        (equip, '罗刹', True)], '参战计数按左上角件推进'
    assert [s.unit.char_id for s in gs.bench.value.slots if s.kind == 'unit'] == ['罗刹']
