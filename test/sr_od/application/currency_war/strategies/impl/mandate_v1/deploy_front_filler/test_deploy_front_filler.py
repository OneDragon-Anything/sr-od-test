"""前排补位(``deploy_front_filler.front_filler_moves``)测试。

锁的真实故障:出战链部署计划为空、前排全空时照发「出战」,游戏弹出「前台区域无角色,
无法出战」拒绝,bot 每帧重复被拒(实机在开局第一个备战帧原地转 21 圈)。

锁的设计约定(契约正文 = ``front_filler_moves`` docstring):

- 计划执行完前排仍全空 → 追加一步补位:备战席里第一个能站前排的角色 → 前排 1 号位;
  只能站后排的角色跳过;
- 计划执行完前排已有人 → 不补(不和差分动作重复上场);
- 团队规模已满 → 不从备战席补,改从后排挪第一个能站前排的角色;后排也没有 → 不补。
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
from sr_od.application.currency_war.kernel.cw_vocab import CwActionMoveUnitParam
from sr_od.application.currency_war.strategies.impl.mandate_v1.deploy_front_filler import (
    FRONT_FILLER_REASON,
    front_filler_moves,
)

_OBS = ChannelSig(family='obs', actor='test')


def _unit(name: str, star: int = 1) -> Unit:
    return Unit(char_id=name, star=star, equips=[])


def _gs(front: list[Unit | None], back: list[Unit | None], bench: list[Unit | None],
        deploy_cap: int | None = None) -> GameState:
    """测试种子(与观察链同写入口 gs.observe):等级 3;deploy_cap None = 不写 = 未观察。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [BenchSlot(kind='unit', unit=u) if u is not None else BenchSlot(kind='empty')
             for u in bench]
    gs.observe(gs.bench, BenchView(slots=slots, capacity=BENCH_CAPACITY_DEFAULT), sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=list(front), back_slots=list(back)), sig=_OBS)
    gs.observe(gs.back_layout, 8, sig=_OBS)
    gs.observe(gs.level, 3, sig=_OBS)
    if deploy_cap is not None:
        gs.observe(gs.deploy_cap, deploy_cap, sig=_OBS)
    return gs


def test_fills_front_from_first_front_capable_bench_unit() -> None:
    """开局形态:后排白露、忘归人,备战席刻律德菈(只能后排)、长夜月、真珠、绯英,
    计划为空 → 补一步「备战席 2 号 → 前排 1 号」。"""
    gs = _gs(front=[None] * 4,
             back=[_unit('白露'), _unit('忘归人')] + [None] * 6,
             bench=[_unit('刻律德菈'), _unit('长夜月'), _unit('真珠'), _unit('绯英')])
    moves = front_filler_moves(gs, [])
    assert len(moves) == 1
    m = moves[0]
    assert (m.src_domain, m.src_slot, m.dst_domain, m.dst_slot) == ('bench', 2, 'front', 1)
    assert m.reason == FRONT_FILLER_REASON
    assert m.back_slot_count == 8


def test_no_fill_when_plan_already_fills_front() -> None:
    """差分动作已把备战席 2 号放上前排 1 号 → 不再补位。"""
    gs = _gs(front=[None] * 4, back=[_unit('白露')] + [None] * 7,
             bench=[_unit('刻律德菈'), _unit('长夜月')])
    plan = [CwActionMoveUnitParam(src_domain='bench', src_slot=2,
                                  dst_domain='front', dst_slot=1, reason='deploy_diff_place',
                                  back_slot_count=8)]
    assert front_filler_moves(gs, plan) == []


def test_full_team_moves_front_capable_unit_from_back_row() -> None:
    """规模已满(上限 3、后排已站 3 个)→ 不从备战席补,把后排的忘归人挪到前排 1 号;
    后排全是只能站后排的角色时不补。"""
    bench = [_unit('长夜月')] + [None] * 8
    gs = _gs(front=[None] * 4,
             back=[_unit('白露'), _unit('忘归人'), _unit('刻律德菈')] + [None] * 5,
             bench=bench, deploy_cap=3)
    moves = front_filler_moves(gs, [])
    assert [(m.src_domain, m.src_slot, m.dst_domain, m.dst_slot) for m in moves] == [
        ('back', 2, 'front', 1)]

    gs2 = _gs(front=[None] * 4,
              back=[_unit('白露'), _unit('刻律德菈'), _unit('真珠')] + [None] * 5,
              bench=bench, deploy_cap=3)
    assert front_filler_moves(gs2, []) == []
