"""机心巧匠改装弹窗选模组策略测试(文件镜像 src machinist_module_pick.py)。

锁的设计约定(初版启发式 = 价格优先,漏读视 0):
- 价格 0/1 混合 → 选 0 价;全 0 → 最左(确定性);
- ``cost=None``(角标漏读)视同 0 价,与真 0 价同档、按 slot 决胜;
- ready ∧ selected == best → reason ``confirm-only``;ready ∧ selected != best →
  reason 带 ``switch-from``(只披露,换选动作由流程侧按 need_select 落)。
"""
from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_events import MachinistModuleOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1 import (
    machinist_module_pick,
)

_SIG = ChannelSig(family='logic_action', actor='test', mode='compute')


def _opt(slot: int, name: str, cost: int | None) -> MachinistModuleOption:
    return MachinistModuleOption(slot=slot, name=name, cost=cost, xy=(slot, 1))


def _gs(*, ready: bool = False, selected: int | None = None) -> GameState:
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.write_logic(gs.machinist_module_ready, ready, produced_by='test', sig=_SIG)
    if selected is not None:
        gs.write_logic(gs.machinist_module_selected_slot, selected,
                       produced_by='test', sig=_SIG)
    return gs


def test_price_first_zero_wins() -> None:
    """价格 0/1 混合 → 选 0 价(角标 1 的卡再好也不选,收益与选哪张无关)。"""
    d = machinist_module_pick.decide(
        [_opt(1, '精英杀手', 1), _opt(2, '导弹模组', 0), _opt(3, '响指模组', None)],
        _gs())
    assert d.slot == 2
    assert 'pick:导弹模组:cost=0' in d.reason


def test_all_zero_leftmost() -> None:
    """全 0 价 → 同价取最左(确定性)。"""
    d = machinist_module_pick.decide(
        [_opt(1, '甲', 0), _opt(2, '乙', 0), _opt(3, '丙', 0)], _gs())
    assert d.slot == 1


def test_unread_cost_treated_as_zero() -> None:
    """漏读视 0:cost=None 与真 0 同档,按 slot 决胜(0 价卡在前时漏读卡落选)。"""
    d = machinist_module_pick.decide(
        [_opt(1, '甲', None), _opt(2, '乙', 1)], _gs())
    assert d.slot == 1 and 'cost=unread' in d.reason
    d = machinist_module_pick.decide(
        [_opt(1, '甲', 1), _opt(2, '乙', None)], _gs())
    assert d.slot == 2


def test_confirm_only_when_best_already_selected() -> None:
    """ready ∧ selected == best → confirm-only(重弹继承帧只确认)。"""
    d = machinist_module_pick.decide(
        [_opt(1, '甲', 0), _opt(2, '乙', 1)], _gs(ready=True, selected=1))
    assert d.slot == 1 and 'confirm-only:甲' in d.reason


def test_switch_from_disclosed() -> None:
    """ready ∧ selected != best → reason 带 switch-from(只披露,不改变决策)。"""
    d = machinist_module_pick.decide(
        [_opt(1, '甲', 1), _opt(2, '乙', 0)], _gs(ready=True, selected=1))
    assert d.slot == 2 and 'switch-from:1' in d.reason


def test_empty_options_fallback() -> None:
    """候选空(画面 op 守卫不可达)→ slot=1 纯防崩兜底,reason 披露。"""
    d = machinist_module_pick.decide([], _gs())
    assert d.slot == 1 and 'empty-fallback' in d.reason
