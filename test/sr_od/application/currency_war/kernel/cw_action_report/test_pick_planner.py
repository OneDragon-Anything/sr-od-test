"""银狼策划上报函数单测(``report_action_pick_planner_param``)。

锁的约定:上报函数只接 ``param.slot``(1 基),自己按 ``gs.planner_opts`` 调
``classify_planner_branch`` 判定分支类型与归一件名;升费、装备、未知三分支
写出字段值与搬入前逐位一致;名单缺席或槽位越界 → AssertionError。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel.cw_action_report.pick_planner import (
    report_action_pick_planner_param,
)
from sr_od.application.currency_war.kernel.cw_events import PlannerOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickPlannerParam,
)

_SIG_OBS = ChannelSig(family='obs', actor='test_obs', mode='read')
_SIG_LOGIC = ChannelSig(family='logic_action', actor='CwActionPickPlannerOp', mode='compute')


def _make_gs() -> GameState:
    return game_state_of(SimpleNamespace())


def _bench_with_wolf(star: int = 2) -> BenchView:
    slots: list[BenchSlot | None] = [
        BenchSlot(kind='unit', unit=Unit(char_id='银狼LV.999', star=star)),
    ] + [None] * 8
    return BenchView(slots=slots, capacity=9)


def test_pick_planner_upgrade_from_state_slot() -> None:
    """只给 slot=2 + 预置 planner_opts → 升费分支: 档 +1、2★ 变 1★。"""
    gs = _make_gs()
    gs.observe(gs.bench, _bench_with_wolf(2), sig=_SIG_OBS)
    gs.observe(gs.planner_opts, [
        PlannerOption(slot=1, text='扑满病毒'),
        PlannerOption(slot=2, text='提升费用至4费,变为1星银狼LV.999'),
    ], sig=_SIG_OBS)

    outcome = report_action_pick_planner_param(
        gs, CwActionPickPlannerParam(slot=2), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'upgrade_transformed'
    assert gs.lv999_cost_tier.value == 4
    assert gs.bench.value.slots[0].unit.star == 1


def test_pick_planner_equip_from_state_slot() -> None:
    """只给 slot=1 + 预置 planner_opts → 装备分支: 归一件名入栏。"""
    gs = _make_gs()
    gs.observe(gs.equips, [], sig=_SIG_OBS)
    gs.observe(gs.planner_opts, [
        PlannerOption(slot=1, text='扑满病毒'),
        PlannerOption(slot=2, text='某种未知效果'),
    ], sig=_SIG_OBS)

    outcome = report_action_pick_planner_param(
        gs, CwActionPickPlannerParam(slot=1), _SIG_LOGIC)

    assert outcome.applied and outcome.reason.startswith('equip_applied')
    assert gs.equips.value == ['扑满病毒']


def test_pick_planner_equip_branch_clears_corner_equip() -> None:
    """骇入再选卡选到装备卡(她左上角带着数据拷贝仪,选到炫酷墨镜):左上角件清空、新卡入栏。"""
    gs = _make_gs()
    gs.observe(gs.equips, [], sig=_SIG_OBS)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[Unit(char_id='银狼LV.999', star=2,
                          corner_equip='数据拷贝仪')] + [None] * 3,
        back_slots=[None] * 6,
    ), sig=_SIG_OBS)
    gs.observe(gs.planner_opts, [
        PlannerOption(slot=1, text='数据拷贝仪LV.3'),
        PlannerOption(slot=2, text='炫酷墨镜LV.3'),
    ], sig=_SIG_OBS)

    outcome = report_action_pick_planner_param(
        gs, CwActionPickPlannerParam(slot=2), _SIG_LOGIC)

    assert outcome.applied and outcome.reason.startswith('equip_applied')
    assert gs.equips.value == ['炫酷墨镜']
    wolf = gs.deployed.value.front_slots[0]
    assert wolf.char_id == '银狼LV.999' and wolf.star == 2
    assert wolf.corner_equip is None


def test_pick_planner_unknown_leg_evidenced() -> None:
    """未识别卡文 → unknown_leg_evidenced,不改装备栏。"""
    gs = _make_gs()
    gs.observe(gs.equips, [], sig=_SIG_OBS)
    gs.observe(gs.planner_opts, [
        PlannerOption(slot=1, text='扑满病毒'),
        PlannerOption(slot=2, text='某种未知效果'),
    ], sig=_SIG_OBS)

    outcome = report_action_pick_planner_param(
        gs, CwActionPickPlannerParam(slot=2), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'unknown_leg_evidenced'
    assert gs.equips.value == []


@pytest.mark.parametrize('opts,slot', [
    (None, 1),
    ([], 1),
    ([PlannerOption(slot=1, text='扑满病毒')], 2),
    ([PlannerOption(slot=1, text='扑满病毒')], 0),
])
def test_pick_planner_missing_or_oob_asserts(
        opts: list[PlannerOption] | None, slot: int) -> None:
    """名单缺席或槽位越界 → AssertionError。"""
    gs = _make_gs()
    if opts is not None:
        gs.observe(gs.planner_opts, opts, sig=_SIG_OBS)

    with pytest.raises(AssertionError, match='越界|缺席'):
        report_action_pick_planner_param(
            gs, CwActionPickPlannerParam(slot=slot), _SIG_LOGIC)
