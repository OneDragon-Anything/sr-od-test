"""_emit_deploy_moves_scoped(m0 自救态 1 上阵安置发射器)上阵规模前置测试。

锁的设计约定(上阵已满时往场上空格拖会被统一拖动 op 构造期拒绝,发出去 =
每次访问失败、连败停机;发射器只在「规模占用 < 上限」的余量内产上场帧,
判据与 op 闸一致 = deployed 与 cap/level 都有观察读数才拦):
- 板满(占用 = 上限,有观察读数)→ 零上场帧,自救序落到点开消耗品/卖出;
- 余量不足时按余量截断:余 1 → 只发 1 帧,不发第二帧满员拖;
- cap/level 没有观察读数 → 不拦,照常产帧。
"""

from sr_od.application.currency_war.kernel.cw_game_state import (
    BENCH_CAPACITY_DEFAULT,
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
)
from sr_od.application.currency_war.kernel.cw_strategy_session import (
    StrategySession,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionMoveUnitParam,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1 import (
    entry,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1.mandate import (
    MandateFrame,
)

_OBS = ChannelSig(family='obs', actor='test')


def _unit(name: str) -> Unit:
    return Unit(char_id=name, star=1, equips=[])


def _seed_gs(bench_units: list[str], front_slots: list,
             back_slots: list, deploy_cap: int | None) -> GameState:
    """测试种子:备战席按名序放单位、板面两排按槽放单位;
    ``deploy_cap`` None = 不观察(读数未就绪形态)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [BenchSlot(kind='unit', unit=_unit(n)) for n in bench_units]
    slots += [BenchSlot(kind='empty')] * (9 - len(slots))
    gs.observe(gs.bench, BenchView(slots=slots,
                                   capacity=BENCH_CAPACITY_DEFAULT),
               sig=_OBS)
    gs.observe(gs.deployed, DeployedView(front_slots=front_slots,
                                         back_slots=back_slots), sig=_OBS)
    if deploy_cap is not None:
        gs.observe(gs.deploy_cap, deploy_cap, sig=_OBS)
    return gs


def _frame(gs: GameState, deploy_cap: int, used: int) -> MandateFrame:
    """帧输入:deployed = 板面现读紧缩序;bench = 占席条目紧缩序。"""
    view = gs.deployed.value
    deployed = [u for u in (*view.front_slots, *view.back_slots)
                if u is not None]
    bench = [s for s in gs.bench.value.slots if s is not None
             and s.kind != 'empty']
    return MandateFrame(gold=0, level=3, bench=bench, deployed=deployed,
                        deploy_cap=deploy_cap, node_type=None,
                        stop_flag=False, k_members=(), team_size_used=used)


def test_emit_scoped_zero_when_deploy_full() -> None:
    """板满(占用 = 上限,有观察读数)且备战席有可上阵角色:零上场帧
    (空格放不进,余下腾位交点开消耗品/卖出)。"""
    gs = _seed_gs(['三月七'],
                  [_unit('银狼'), _unit('刃'), None, None],
                  [_unit('克拉拉')] + [None] * 5, deploy_cap=3)
    out: list = []
    entry._emit_deploy_moves_scoped(out, _frame(gs, 3, 3),
                                    StrategySession(), gs,
                                    'm0_self_rescue_deploy')
    assert out == []


def test_emit_scoped_limited_by_vacancy() -> None:
    """余 1 个空位而备战席有两名可上阵角色:只发 1 帧,不发第二帧满员拖。"""
    gs = _seed_gs(['克拉拉', '三月七'],
                  [_unit('银狼'), _unit('刃'), None, None],
                  [None] * 6, deploy_cap=3)
    out: list = []
    entry._emit_deploy_moves_scoped(out, _frame(gs, 3, 2),
                                    StrategySession(), gs,
                                    'm0_self_rescue_deploy')
    assert len(out) == 1
    a = out[0].action
    assert isinstance(a, CwActionMoveUnitParam)
    assert a.src_domain == 'bench' and a.src_slot == 1
    assert a.dst_domain == 'back' and a.dst_slot == 1
    assert out[0].reason == 'm0_self_rescue_deploy'


def test_emit_scoped_emits_when_cap_unread() -> None:
    """上限读数没就绪(deploy_cap 无观察读数,板面占用已达种子推算上限):
    不拦,照常产帧——判据与统一拖动 op 的上阵已满闸一致。"""
    gs = _seed_gs(['三月七'],
                  [_unit('银狼'), _unit('刃'), None, None],
                  [_unit('克拉拉')] + [None] * 5, deploy_cap=None)
    out: list = []
    entry._emit_deploy_moves_scoped(out, _frame(gs, 3, 3),
                                    StrategySession(), gs,
                                    'm0_self_rescue_deploy')
    assert len(out) == 1
    a = out[0].action
    assert a.src_domain == 'bench' and a.dst_domain == 'back'
