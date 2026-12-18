"""统一拖动遇到未知格的记账守卫(``report_action_move_unit_param``;规则出处 flow/action-op.md「带强制参数的拒绝」)。

锁的设计约定:起点或终点是未知格(有东西但认不出)时,记账这一道是最后一道守卫,守卫只看被指到的那一格——
- 参数没带 ``force_unknown``:拒单,原因以 ``target_unknown:`` 开头,零写;
  场上拖到场上、终点是未知格的也拒(守卫不带「起点在备战席」的条件);
- 带了:未知条目当没有身份的条目跟着动作走(上场和备战席之间换形状),身份旁表的条目跟着搬;
  带着装备的上场未知条目回到备战席时,装备转存进身份旁表里终点那一条。
"""

from __future__ import annotations

import pytest

from sr_od.application.currency_war.kernel import cw_reconcile
from sr_od.application.currency_war.kernel.cw_action_report.move_unit import (
    report_action_move_unit_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    bench_slot_is_unknown,
    consume_defect_sink,
    unit_is_unknown,
)
from sr_od.application.currency_war.kernel.cw_vocab import CwActionMoveUnitParam

_SIG = ChannelSig(family='logic_action', actor='test')
_OBS = ChannelSig(family='obs', actor='test')
_E = BenchSlot(kind='empty')


def _move(**kw) -> CwActionMoveUnitParam:
    return CwActionMoveUnitParam(**kw)


def test_unknown_entry_moves_and_sidecar_follows() -> None:
    """备战席第 3 格是未知格,拖到前排第 1 格:没带 ``force_unknown`` → 拒单 ``target_unknown:`` 开头、零写;
    带了 → 未知条目搬到前排第 1 格(换成上场的未知形状),第 3 格置空,旁表条目跟着搬到前排第 1 格。"""
    def _gs() -> GameState:
        gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
        slots = [_E] * 9
        slots[2] = BenchSlot(kind='unknown')
        gs.observe(gs.bench, BenchView(slots=slots, capacity=9), sig=_OBS)
        gs.observe(gs.deployed, DeployedView(front_slots=[None] * 4,
                                             back_slots=[None] * 6), sig=_OBS)
        cw_reconcile.identity_sidecar_of(gs)[('bench', 3)] = (
            cw_reconcile._IdentitySidecar(prev=Unit(char_id='刃', star=1)))
        consume_defect_sink()
        return gs

    kw = {'src_domain': 'bench', 'src_slot': 3,
          'dst_domain': 'front', 'dst_slot': 1}
    gs = _gs()
    outcome = report_action_move_unit_param(gs, _move(**kw), _SIG)
    assert outcome.applied is False
    assert outcome.reason.startswith('target_unknown:')
    assert gs.bench.value.slots[2].kind == 'unknown'
    assert gs.deployed.value.front_slots[0] is None

    gs = _gs()
    outcome = report_action_move_unit_param(
        gs, _move(force_unknown=True, **kw), _SIG)
    assert outcome.applied is True
    assert unit_is_unknown(gs.deployed.value.front_slots[0]), '未知条目搬到终点'
    assert gs.bench.value.slots[2].kind == 'empty'
    assert cw_reconcile.identity_sidecar_of(gs) == {
        ('front', 1): cw_reconcile._IdentitySidecar(prev=Unit(char_id='刃', star=1))}


def test_field_to_field_onto_unknown_swaps_only_when_forced() -> None:
    """场上拖到场上、终点是未知格(前排刃★2 拖到前排第 2 格的未知条目上):没带 ``force_unknown`` →
    拒单 ``target_unknown:front2``、零写;带了 → 照换位记,未知条目(连同名下的装备)搬到起点那一格,
    刃换到第 2 格,旁表条目跟着搬。"""
    def _gs() -> GameState:
        gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
        gs.observe(gs.deployed, DeployedView(
            front_slots=[Unit(char_id='刃', star=2),
                         Unit(char_id='', star=1, equips=['蓄能帆']),
                         None, None],
            back_slots=[None] * 6), sig=_OBS)
        cw_reconcile.identity_sidecar_of(gs)[('front', 2)] = (
            cw_reconcile._IdentitySidecar(prev=Unit(char_id='姬子', star=1)))
        consume_defect_sink()
        return gs

    kw = {'src_domain': 'front', 'src_slot': 1,
          'dst_domain': 'front', 'dst_slot': 2}
    gs = _gs()
    outcome = report_action_move_unit_param(gs, _move(**kw), _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'target_unknown:front2'
    assert gs.deployed.value.front_slots[0].char_id == '刃'
    assert gs.deployed.value.front_slots[1].equips == ['蓄能帆']

    gs = _gs()
    outcome = report_action_move_unit_param(
        gs, _move(force_unknown=True, **kw), _SIG)
    assert outcome.applied is True
    front = gs.deployed.value.front_slots
    assert front[1] == Unit(char_id='刃', star=2)
    assert front[0] == Unit(char_id='', star=1, equips=['蓄能帆']), \
        '未知条目搬到起点那一格'
    assert cw_reconcile.identity_sidecar_of(gs) == {
        ('front', 1): cw_reconcile._IdentitySidecar(prev=Unit(char_id='姬子', star=1))}


@pytest.mark.parametrize('src_domain', ['front', 'bench'])
def test_move_onto_bench_unknown_swaps_only_when_forced(
        src_domain: str) -> None:
    """刃★2 拖到备战席第 3 格的未知格上(起点在场上、在备战席各一例):没带 ``force_unknown`` →
    拒单 ``target_unknown:bench3``、零写;带了 → 照换位记,刃落到第 3 格,未知条目搬到起点那一格
    (起点在场上就换成上场的未知形状),旁表条目跟着搬。"""
    blade = Unit(char_id='刃', star=2)

    def _gs() -> GameState:
        gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
        gs.observe(gs.bench, BenchView(slots=[
            BenchSlot(kind='unit', unit=blade), _E, BenchSlot(kind='unknown')]
            + [_E] * 6, capacity=9), sig=_OBS)
        gs.observe(gs.deployed, DeployedView(front_slots=[blade, None, None, None],
                                             back_slots=[None] * 6), sig=_OBS)
        cw_reconcile.identity_sidecar_of(gs)[('bench', 3)] = (
            cw_reconcile._IdentitySidecar(prev=Unit(char_id='姬子', star=1)))
        consume_defect_sink()
        return gs

    kw = {'src_domain': src_domain, 'src_slot': 1,
          'dst_domain': 'bench', 'dst_slot': 3}
    gs = _gs()
    outcome = report_action_move_unit_param(gs, _move(**kw), _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'target_unknown:bench3'
    assert gs.bench.value.slots[2].kind == 'unknown'
    assert gs.bench.value.slots[0].unit == blade
    assert gs.deployed.value.front_slots[0] == blade

    gs = _gs()
    outcome = report_action_move_unit_param(
        gs, _move(force_unknown=True, **kw), _SIG)
    assert outcome.applied is True
    assert gs.bench.value.slots[2] == BenchSlot(kind='unit', unit=blade)
    src_after = (gs.bench.value.slots[0] if src_domain == 'bench'
                 else gs.deployed.value.front_slots[0])
    is_unknown = (bench_slot_is_unknown if src_domain == 'bench'
                  else unit_is_unknown)
    assert is_unknown(src_after), '未知条目搬到起点那一格'
    assert cw_reconcile.identity_sidecar_of(gs) == {
        (src_domain, 1): cw_reconcile._IdentitySidecar(
            prev=Unit(char_id='姬子', star=1))}


def test_unknown_entry_with_equips_returns_to_bench_stashing_them() -> None:
    """带着装备的上场未知条目被拖回备战席(前排第 1 格 → 备战席第 3 格,带了强制参数):
    前排第 1 格置空、备战席第 3 格是未知格;备战席未知格的形状里没有放装备的地方,
    那件装备转存进身份旁表里第 3 格那一条,条目本身从第 1 格搬到第 3 格。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.bench, BenchView(slots=[_E] * 9, capacity=9), sig=_OBS)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[Unit(char_id='', star=1, equips=['蓄能帆']),
                     None, None, None],
        back_slots=[None] * 6), sig=_OBS)
    cw_reconcile.identity_sidecar_of(gs)[('front', 1)] = (
        cw_reconcile._IdentitySidecar(prev=Unit(char_id='姬子', star=1)))

    outcome = report_action_move_unit_param(gs, _move(
        src_domain='front', src_slot=1, dst_domain='bench', dst_slot=3,
        force_unknown=True), _SIG)

    assert outcome.applied is True
    assert gs.deployed.value.front_slots[0] is None
    assert gs.bench.value.slots[2].kind == 'unknown'
    assert cw_reconcile.identity_sidecar_of(gs) == {
        ('bench', 3): cw_reconcile._IdentitySidecar(
            prev=Unit(char_id='姬子', star=1), extra_equips=('蓄能帆',))}


# ===== 带左上角件(``corner_equip``)的拖动 =====

def test_field_to_bench_strips_corner_equip() -> None:
    """带左上角件的角色离开上场位,下场与被换下两形:备战席那只的 ``corner_equip``
    清空(左上角件脱下;写回装备库存的记账随后续段落,本段只清空)。"""
    wearer = Unit(char_id='银狼LV.999', star=1, equips=['和平手枪'],
                  corner_equip='病毒防火墙')

    def _gs() -> GameState:
        gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
        gs.observe(gs.bench, BenchView(
            slots=[_E] * 9, capacity=9), sig=_OBS)
        gs.observe(gs.deployed, DeployedView(
            front_slots=[wearer, None, None, None],
            back_slots=[None] * 6), sig=_OBS)
        consume_defect_sink()
        return gs

    # 下场:前排 1 → 备战席空槽 3
    gs = _gs()
    outcome = report_action_move_unit_param(gs, _move(
        src_domain='front', src_slot=1, dst_domain='bench', dst_slot=3), _SIG)
    assert outcome.applied is True
    bench_unit = gs.bench.value.slots[2].unit
    assert bench_unit is not None and bench_unit.char_id == '银狼LV.999'
    assert bench_unit.corner_equip is None, '下场:左上角件清空'
    assert bench_unit.equips == ['和平手枪'], '下面的装备跟着角色走'

    # 被换下:前排 1 拖到备战席被占槽 1,原备战席角色被挤上场
    gs = _gs()
    occupier = Unit(char_id='刃', star=2)
    gs.observe(gs.bench, BenchView(
        slots=[BenchSlot(kind='unit', unit=occupier)] + [_E] * 8,
        capacity=9), sig=_OBS)
    outcome = report_action_move_unit_param(gs, _move(
        src_domain='front', src_slot=1, dst_domain='bench', dst_slot=1), _SIG)
    assert outcome.applied is True
    assert gs.deployed.value.front_slots[0] == occupier, '被挤上场的备战席件上 field'
    bench_unit = gs.bench.value.slots[0].unit
    assert bench_unit is not None and bench_unit.char_id == '银狼LV.999'
    assert bench_unit.corner_equip is None, '被换下:左上角件清空'
    assert gs.equips.value is None, \
        '装备库存不动(只清空,不写库存;本测试未观察库存域,有写就会现值)'


def test_bench_to_field_swap_strips_displaced_corner_equip() -> None:
    """备战席角色拖到场上被占槽(交换换人):被挤下场的场上角色写回备战席源槽时
    ``corner_equip`` 清空(离开上场位的第三形,同下场/被换下两形;装备库存不动);
    银狼变换窗同分支共存:上场那只照变换,下场那只照清空,互不覆盖。"""
    wearer = Unit(char_id='姬子', star=2, equips=['和平手枪'],
                  corner_equip='病毒防火墙')

    def _gs(front_occupant: Unit) -> GameState:
        gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
        gs.observe(gs.bench, BenchView(
            slots=[BenchSlot(kind='unit', unit=front_occupant)] + [_E] * 8,
            capacity=9), sig=_OBS)
        gs.observe(gs.deployed, DeployedView(
            front_slots=[wearer, None, None, None],
            back_slots=[None] * 6), sig=_OBS)
        consume_defect_sink()
        return gs

    # 普通换人:备战席刃★2 拖到前排 1(姬子带着左上角件站着),姬子被挤回备战席 1
    gs = _gs(Unit(char_id='刃', star=2))
    outcome = report_action_move_unit_param(gs, _move(
        src_domain='bench', src_slot=1, dst_domain='front', dst_slot=1), _SIG)
    assert outcome.applied is True
    up = gs.deployed.value.front_slots[0]
    assert up is not None and up.char_id == '刃', '备战席角色上场'
    bench_unit = gs.bench.value.slots[0].unit
    assert bench_unit is not None and bench_unit.char_id == '姬子'
    assert bench_unit.corner_equip is None, '被挤下场:左上角件清空'
    assert bench_unit.equips == ['和平手枪'], '下面的装备跟着角色走'
    assert gs.equips.value is None, \
        '装备库存不动(只清空,不写库存;本测试未观察库存域,有写就会现值)'

    # 变换共存:备战席银狼LV.999★3 拖到前排 1,上场后落下一档★1,姬子左上角件照样清空
    gs = _gs(Unit(char_id='银狼LV.999', star=3))
    outcome = report_action_move_unit_param(gs, _move(
        src_domain='bench', src_slot=1, dst_domain='front', dst_slot=1), _SIG)
    assert outcome.applied is True
    transformed = gs.deployed.value.front_slots[0]
    assert transformed is not None and transformed.star == 1, \
        '上场变换照常(不被下场清空写覆盖)'
    bench_unit = gs.bench.value.slots[0].unit
    assert bench_unit is not None and bench_unit.char_id == '姬子'
    assert bench_unit.corner_equip is None, '下场清空照常(不覆盖上场变换)'


def test_field_to_field_keeps_corner_equip() -> None:
    """场上换排/换位:左上角件跟着角色走(她还在上场位,不清空)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.bench, BenchView(slots=[_E] * 9, capacity=9), sig=_OBS)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[Unit(char_id='银狼LV.999', star=1,
                          corner_equip='病毒防火墙'),
                     None, None, None],
        back_slots=[None] * 6), sig=_OBS)
    consume_defect_sink()

    outcome = report_action_move_unit_param(gs, _move(
        src_domain='front', src_slot=1, dst_domain='back', dst_slot=2), _SIG)

    assert outcome.applied is True
    moved = gs.deployed.value.back_slots[1]
    assert moved is not None and moved.corner_equip == '病毒防火墙', \
        '换排不清空,左上角件跟着角色走'
    assert gs.deployed.value.front_slots[0] is None


def test_bench_to_field_has_no_corner_equip() -> None:
    """备战席角色拖上场:备战席那只恒不带左上角件,上场后 ``corner_equip`` 是
    None(要穿再走穿戴动作)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.bench, BenchView(
        slots=[BenchSlot(kind='unit',
                         unit=Unit(char_id='银狼LV.999', star=1))]
        + [_E] * 8, capacity=9), sig=_OBS)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[None] * 4, back_slots=[None] * 6), sig=_OBS)
    consume_defect_sink()

    outcome = report_action_move_unit_param(gs, _move(
        src_domain='bench', src_slot=1, dst_domain='front', dst_slot=1), _SIG)

    assert outcome.applied is True
    up = gs.deployed.value.front_slots[0]
    assert up is not None and up.corner_equip is None
