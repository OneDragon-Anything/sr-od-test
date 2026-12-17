"""买经验上报(``report_action_level_up_param``)的金币账与血本位帧分支。

锁设计约定:
- 金本位帧:金币按「cost × clicks」直写,金币花费事件置位(存款回报条件输入),
  经验与等级推进照常;
- 血本位帧(奋斗协议等 ``xp_buy_hp_cost`` 策略在场,购经验花血非花金):金币不动、
  花费事件不置位(零金变动不属花费事件),经验与等级推进照常(币种不影响收益)。
"""

from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_action_report.level_up import (
    report_action_level_up_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
    ShopActionExecuted,
)
from sr_od.application.currency_war.kernel.cw_vocab import CwActionLevelUpParam

_SIG = ChannelSig(family='logic_action', actor='test')
_OBS = ChannelSig(family='obs', actor='test')


def _gs(strategies: list[str] | None) -> GameState:
    """种子金 50 / 等级 3 / 经验 (0,4);策略在场表按 ``strategies``。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.gold, 50, sig=_OBS)
    gs.observe(gs.level, 3, sig=_OBS)
    gs.observe(gs.xp, (0, 4), sig=_OBS)
    if strategies is not None:
        gs.observe(gs.active_strategies, list(strategies), sig=_OBS)
    return gs


def test_gold_frame_charges_gold_and_marks_spent() -> None:
    """金本位帧 2 击单价 4:金币 50→42,金币花费事件置位,跨级推进照常。"""
    gs = _gs(None)
    out = report_action_level_up_param(
        gs, CwActionLevelUpParam(cost=4, clicks=2), _SIG,
        executed=ShopActionExecuted(levelup_clicks=2))
    assert out.applied is True
    assert gs.gold.value == 42
    assert gs.prev_node_spent.value is True
    assert gs.level.value == 4


def test_blood_frame_keeps_gold_and_skips_spent_flag() -> None:
    """血本位帧(奋斗协议在场)1 击血价:金币不动、花费事件不置位,经验收益照常。"""
    gs = _gs(['奋斗协议'])
    out = report_action_level_up_param(
        gs, CwActionLevelUpParam(cost=6, clicks=1), _SIG,
        executed=ShopActionExecuted(levelup_clicks=1))
    assert out.applied is True
    assert gs.gold.value == 50, '血本位帧购经验花血非花金,金币不得错扣'
    assert gs.prev_node_spent.value is None, '零金变动不置花费事件'
    assert gs.level.value == 4, '币种不影响经验收益与升级'
