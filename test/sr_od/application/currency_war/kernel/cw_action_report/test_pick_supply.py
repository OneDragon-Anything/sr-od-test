"""补给节点上报函数单测(``report_action_pick_supply_param`` / ``resolve_supply_slot_content``)。

锁的约定:上报函数只接 ``param.slot``(1 基),按 ``gs.supply`` 名单自取角色与
装备并归一;单位入账、装备入账(含附加件)、零装备名列、内容全未知四分支写出
字段值与搬入前逐位一致;名单缺席或槽位越界 → AssertionError。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel.cw_action_report.pick_supply import (
    report_action_pick_supply_param,
    resolve_supply_slot_content,
)
from sr_od.application.currency_war.kernel.cw_events import SupplyOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchView,
    ChannelSig,
    GameState,
    SupplyPayload,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickSupplyParam,
)

_SIG_OBS = ChannelSig(family='obs', actor='test_obs', mode='read')
_SIG_LOGIC = ChannelSig(family='logic_action', actor='CwActionPickSupplyOp', mode='compute')


def _make_gs() -> GameState:
    gs = game_state_of(SimpleNamespace())
    gs.observe(gs.bench, BenchView(slots=[None] * 9, capacity=9), sig=_SIG_OBS)
    gs.observe(gs.equips, [], sig=_SIG_OBS)
    return gs


def test_pick_supply_grants_char_and_normalized_equips_from_state() -> None:
    """只给 slot=2 + 预置 gs.supply → 角色入备战席 + 主/附加装备归一入栏。"""
    gs = _make_gs()
    opts = (
        SupplyOption(slot=1, char='黑塔', equip='蓄能帆'),
        SupplyOption(slot=2, char='青雀', equip='蓄能帆', extra_equips=('反重力皮靴',)),
    )
    gs.observe(gs.supply, SupplyPayload(options=opts), sig=_SIG_OBS)

    char_name, equip_items = resolve_supply_slot_content(gs, 2)
    assert char_name == '青雀'
    assert equip_items == ('蓄能帆', '反重力皮靴')

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=2), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'landing_applied'
    bench_chars = [s.unit.char_id for s in gs.bench.value.slots if s is not None and s.unit is not None]
    assert '青雀' in bench_chars
    assert gs.equips.value == ['蓄能帆', '反重力皮靴']


def test_pick_supply_no_equip_column() -> None:
    """char-only 列 → 角色入账,装备域零写,reason='no_equip_column'。"""
    gs = _make_gs()
    opts = (SupplyOption(slot=1, char='青雀', equip=''),)
    gs.observe(gs.supply, SupplyPayload(options=opts), sig=_SIG_OBS)

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'no_equip_column'
    bench_chars = [s.unit.char_id for s in gs.bench.value.slots if s is not None and s.unit is not None]
    assert '青雀' in bench_chars
    assert gs.equips.value == []


def test_pick_supply_content_unresolved_only_when_option_empty() -> None:
    """名单中该列角色与装备全空 → 走 content_unresolved 出口。"""
    gs = _make_gs()
    opts = (SupplyOption(slot=1, char='', equip=''),)
    gs.observe(gs.supply, SupplyPayload(options=opts), sig=_SIG_OBS)

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'content_unresolved'


@pytest.mark.parametrize('supply,slot', [
    (None, 1),
    (SupplyPayload(options=()), 1),
    (SupplyPayload(options=(SupplyOption(slot=1, char='青雀', equip='蓄能帆'),)), 2),
    (SupplyPayload(options=(SupplyOption(slot=1, char='青雀', equip='蓄能帆'),)), 0),
])
def test_pick_supply_missing_or_oob_asserts(
        supply: SupplyPayload | None, slot: int) -> None:
    """名单缺席或槽位越界 → AssertionError。"""
    gs = _make_gs()
    if supply is not None:
        gs.observe(gs.supply, supply, sig=_SIG_OBS)

    with pytest.raises(AssertionError, match='越界|缺席'):
        report_action_pick_supply_param(
            gs, CwActionPickSupplyParam(slot=slot), _SIG_LOGIC)
