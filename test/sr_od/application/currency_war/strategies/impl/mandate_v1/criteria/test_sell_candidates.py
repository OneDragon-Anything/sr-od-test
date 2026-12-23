"""统一卖出候选评估器不把上场未知格列成可卖对象(``evaluate_sell_candidates``)。

锁的设计约定(``unit_is_unknown``;三个卖出场景共用评估器):
- 上场位有未知格、备战席全空 → 给晶矿腾位 / 溢出自救 / 节点末凑利息三个场景的名单都是空
  (未知格算占着位置、不算角色,不进卖出名单);
- 备战席 9 个角色全满 → 名单里只有备战席的角色,没有名字为空的条目。
"""
from __future__ import annotations

from types import SimpleNamespace

from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    unknown_unit,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1.bridge import (
    MandateV1Strategy,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1.criteria.sell_candidates import (
    SELL_SCENARIOS,
    evaluate_sell_candidates,
)

_BENCH_NAMES: tuple[str, ...] = (
    '流萤', '阮·梅', '灵砂', '刻律德菈', '托帕&账账', '姬子', '藿藿', '停云', '云璃')


def _gs_with_unknown_on_board(bench_names: tuple[str, ...]) -> GameState:
    """前排第 2 格是未知格,场上另有 4 个角色;备战席按给定名单从第 1 格起放角色。"""
    sig = ChannelSig(family='obs', actor='test')

    def _unit(name: str) -> Unit:
        return Unit(char_id=name, star=1)

    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[_unit('流萤'), unknown_unit(), _unit('灵砂'), _unit('刻律德菈')],
        back_slots=[_unit('托帕&账账'), _unit('姬子'), None, None, None, None]),
        sig=sig)
    slots = [BenchSlot(kind='unit', unit=_unit(n)) for n in bench_names]
    slots += [BenchSlot(kind='empty')] * (9 - len(slots))
    gs.observe(gs.bench, BenchView(slots=slots), sig=sig)
    for field_name, value in (('gold', 10), ('level', 6), ('deploy_cap', 6),
                              ('back_layout', 6)):
        gs.observe(getattr(gs, field_name), value, sig=sig)
    MandateV1Strategy(gs, SimpleNamespace())  # type: ignore[arg-type]
    return gs


def test_deployed_unknown_slot_is_not_a_sell_candidate() -> None:
    """上场位有未知格时三个场景的名单里都没有它:备战席全空 → 名单都是空;
    备战席全满 → 名单里没有名字为空的条目。"""
    for scene in sorted(SELL_SCENARIOS):
        empty_bench = _gs_with_unknown_on_board(())
        assert evaluate_sell_candidates(empty_bench, scene)[0] == ()

        full_bench = _gs_with_unknown_on_board(_BENCH_NAMES)
        cands, _why = evaluate_sell_candidates(full_bench, scene)
        assert all(cand.char_id for cand in cands)
