"""补给、投资环境、投资策略三屏的观察上报函数里「选项坐标伴随域」的写入
(镜像 kernel/cw_screen_report/supply_node.py、invest_env.py、invest_strategy.py)。

锁的设计约定(选择坐标观察上报;这三屏的候选点击位置没在画面档里建档,坐标只能随观察上报):
- 写名单的同一次调用里一并写坐标,与名单同长同序——动作 op 按槽位从对局状态取点;
- 载荷里没有点击点(模拟局不读画面)、或点的个数与名单对不上 → 写 None(把上一帧的旧坐标清掉),
  不报错;
- 名单为空时照旧整函数早退,坐标也不动。
"""
from __future__ import annotations

from types import SimpleNamespace

from sr_od.application.currency_war.kernel.cw_events import SupplyOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_screen_report.invest_env import (
    CwScreenInvestEnvObs,
    report_screen_invest_env_obs,
)
from sr_od.application.currency_war.kernel.cw_screen_report.invest_strategy import (
    CwScreenInvestStrategyObs,
    report_screen_invest_strategy_obs,
)
from sr_od.application.currency_war.kernel.cw_screen_report.supply_node import (
    CwScreenSupplyNodeObs,
    report_screen_supply_node_obs,
)

_SIG = ChannelSig(family='logic_action', actor='test', mode='compute')


def test_supply_report_writes_points_with_names() -> None:
    """补给:坐标随名单一并写、同长同序;没有点击点 → 写 None 清掉旧值;名单空 → 坐标不动。"""
    gs = game_state_of(SimpleNamespace())
    options = [SupplyOption(slot=1, char='灵砂'), SupplyOption(slot=2, char='万敌')]
    report_screen_supply_node_obs(
        gs, CwScreenSupplyNodeObs(in_node=True, options=options,
                                  points=[(256, 550), (1673, 550)]), sig=_SIG)
    assert gs.supply_opts_xy.value == [(256, 550), (1673, 550)]

    report_screen_supply_node_obs(
        gs, CwScreenSupplyNodeObs(in_node=True, options=options, points=None), sig=_SIG)
    assert gs.supply_opts_xy.value is None

    report_screen_supply_node_obs(
        gs, CwScreenSupplyNodeObs(in_node=True, options=options, points=[(256, 550)]),
        sig=_SIG)
    assert gs.supply_opts_xy.value is None

    report_screen_supply_node_obs(
        gs, CwScreenSupplyNodeObs(in_node=True, options=options,
                                  points=[(256, 550), (1673, 550)]), sig=_SIG)
    # 名单空 = 读缺,整函数早退:名单和坐标都不动(清场归离屏清点,不归这里)。
    report_screen_supply_node_obs(gs, CwScreenSupplyNodeObs(in_node=True), sig=_SIG)
    assert gs.supply_opts_xy.value == [(256, 550), (1673, 550)]
    assert gs.supply.value is not None


def test_invest_env_report_writes_points_with_names() -> None:
    """投资环境:坐标随卡名一并写、同长同序;没有点击点 → 写 None 清掉旧值。"""
    gs = game_state_of(SimpleNamespace())
    envs = CwScreenInvestEnvObs(hit=True, options=[('小小巨人邀请', 438), ('二手市场', 960)],
                                points=[(438, 700), (960, 700)])
    report_screen_invest_env_obs(gs, envs, sig=_SIG)
    assert gs.invest_env_opts_xy.value == [(438, 700), (960, 700)]

    report_screen_invest_env_obs(
        gs, CwScreenInvestEnvObs(hit=True, options=envs.options), sig=_SIG)
    assert gs.invest_env_opts_xy.value is None and gs.invest_env_opts.value == [
        '小小巨人邀请', '二手市场']


def test_invest_strategy_report_writes_points_with_names() -> None:
    """投资策略:坐标随卡名一并写、同长同序;没有点击点 → 写 None 清掉旧值。"""
    gs = game_state_of(SimpleNamespace())
    cards = [('固定理财', 460, 489), ('退化', 960, 489)]
    report_screen_invest_strategy_obs(
        gs, CwScreenInvestStrategyObs(entry_ok=True, options=cards,
                                      points=[(460, 700), (960, 700)]), sig=_SIG)
    assert gs.invest_strategy_opts_xy.value == [(460, 700), (960, 700)]

    report_screen_invest_strategy_obs(
        gs, CwScreenInvestStrategyObs(entry_ok=True, options=cards), sig=_SIG)
    assert gs.invest_strategy_opts_xy.value is None and gs.invest_strategy_opts.value == [
        '固定理财', '退化']
