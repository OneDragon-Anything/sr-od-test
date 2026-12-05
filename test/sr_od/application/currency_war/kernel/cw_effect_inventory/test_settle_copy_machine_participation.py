"""数据拷贝仪的战斗参与结算(``cw_effect_inventory.settle_copy_machine_participation``)。

锁的设计约定:穿戴者是上场未知格(``unit_is_unknown``,有东西但认不出)时拷贝仪不从它复制——
未知格没有身份,算不出复制谁;复制出来会往备战席写一个名字为空的角色(备战席把物品记成
「名字为空的 Unit」出过事故,这个形状会被当成角色收进可部署面)。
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

_OBS = ChannelSig(family='obs', actor='test', mode='read')


def test_unknown_wearer_is_not_copied_to_bench() -> None:
    """穿戴者是未知格:打到成熟也不复制,备战席里不出现名字为空的条目;
    同一件装备的已知穿戴者照常复制(跳过的只是未知格,不是整件装备)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    unknown_wearer = Unit(char_id='', star=1, equips=['数据拷贝仪'])
    known_wearer = Unit(char_id='罗刹', star=2, equips=['数据拷贝仪'])
    gs.observe(gs.deployed, DeployedView(front_slots=[unknown_wearer, known_wearer, None, None]),
               sig=_OBS)
    gs.observe(gs.bench, BenchView(slots=[BenchSlot(kind='empty')] * 9), sig=_OBS)

    matured = [spawn for _ in range(eff.COPY_MACHINE_MATURE_BATTLES['数据拷贝仪'])
               for spawn in eff.settle_copy_machine_participation(gs)]

    bench_names = [s.unit.char_id for s in gs.bench.value.slots if s.kind == 'unit']
    assert all(bench_names), f'备战席里出现名字为空的角色:{bench_names!r}'
    assert bench_names == ['罗刹'], '已知的穿戴者打到成熟,照常复制一个 1 星进备战席'
    assert [(m.equip, m.wearer, m.placed) for m in matured] == [('数据拷贝仪', '罗刹', True)]
