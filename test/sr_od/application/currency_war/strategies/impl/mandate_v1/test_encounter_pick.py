"""遭遇画面策略判据测试(文件镜像 src mandate_v1/encounter_pick.py)。

锁的设计约定:分支刷新每个遭遇节点至多建议一次——闸 = 屏显剩余次数读数
(``gs.encounter_refresh_left`` ≥ 1;None = 未观察拒刷)∧ 本节点未建议过
(``StrategyState.encounter_refreshed_nodes`` 节点键集);节点推进落账
(节点键换新)后可再建议;剩余刷尽/读缺直接落最低档。
"""
from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_events import EncounterOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1 import (
    encounter_pick,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1.mandate_state import (
    StrategyState,
)

_SIG = ChannelSig(family='obs', actor='test', mode='read')


def _gs(refresh_left: int | None = None,
        node: tuple[int, int] = (1, 4)) -> GameState:
    """空结算窗的对局状态(窗口 <2 行 = 窗口不足独立态 = 刷新阀触发面)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.node_pos, node, sig=_SIG)
    if refresh_left is not None:
        gs.observe(gs.encounter_refresh_left, refresh_left, sig=_SIG)
    return gs


def _opts() -> list[EncounterOption]:
    return [EncounterOption(slot=1, difficulty=2),
            EncounterOption(slot=2, difficulty=3)]


def test_refresh_once_per_node_and_next_node_refreshable() -> None:
    """同一遭遇节点至多建议一次刷新(即使剩余读数仍 ≥1);节点推进落账(节点键换新)后可再建议。"""
    st = StrategyState()
    gs = _gs(refresh_left=1)
    out = encounter_pick.decide(_opts(), gs, st)
    assert isinstance(out, encounter_pick.EncounterRefreshSuggestion), out
    assert st.encounter_refreshed_nodes == {(1, 4)}
    # 同节点第二次:剩余读数仍 ≥1 也不再建议,落最低档保底。
    out2 = encounter_pick.decide(_opts(), gs, st)
    assert isinstance(out2, encounter_pick.EncounterPickDecision), out2
    assert out2.slot == 1 and 'dark-fallback' in out2.reason, out2
    # 节点推进落账(1-4 → 1-5)后可再刷一次。
    out3 = encounter_pick.decide(_opts(), _gs(refresh_left=1, node=(1, 5)), st)
    assert isinstance(out3, encounter_pick.EncounterRefreshSuggestion), out3
    assert st.encounter_refreshed_nodes == {(1, 4), (1, 5)}


def test_no_refresh_when_left_null_or_zero() -> None:
    """剩余读数 None(未观察 = 本局无该布局)/0(本节点已刷尽)→ 不建议刷新,落最低档。"""
    out = encounter_pick.decide(_opts(), _gs(refresh_left=None), StrategyState())
    assert isinstance(out, encounter_pick.EncounterPickDecision), out
    assert out.slot == 1
    out0 = encounter_pick.decide(_opts(), _gs(refresh_left=0), StrategyState())
    assert isinstance(out0, encounter_pick.EncounterPickDecision), out0
    assert out0.slot == 1


def test_reward_tier_consumables_and_bench_items_stay_last_tier() -> None:
    """消耗品名与占席道具名都落末档,和没映射的文字同一档:装备档只含装备注册表的
    条目(道具不在装备注册表),防有人按旧说明的「含工具」把消耗品划进装备档。"""
    baseline = encounter_pick.reward_tier('随便一段没映射的奖励文字')
    assert baseline == encounter_pick._REWARD_TIER_UNMAPPED
    consumables = ('冶金炉', '员工投影仪', '特权赋予卡')
    bench_items = ('简易武装箱', '专家邀请函', '聘用书', '星徽秘典')
    for name in (*consumables, *bench_items):
        assert encounter_pick.reward_tier(name) == baseline, name
