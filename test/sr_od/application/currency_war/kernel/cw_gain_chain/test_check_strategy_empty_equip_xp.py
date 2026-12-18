"""空仓经验的「消耗品除外」豁免判据(策略卡「物品栏和备战席没有任何装备(消耗品除外)则获得N经验」;
被测单一源 = ``cw_gain_chain.check_strategy_empty_equip_xp``)。

锁的设计约定(判据走统一口 ``is_consumable`` 后的行为):
- 只持消耗品(道具注册表「消耗品」类)→ 条件成立,发经验(旧判据查装备表查不到消耗品,
  恒零发放还误报读链漂移);
- 物品栏里有一件真装备 → 条件不成立,零发放;
- 物品栏里有未登记名(两本注册表都没有)→ 按装备计零发放。

直构 GameState(纯内存),断言依据全部来自测试自造观察值与注册表真值。
"""

from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_gain_chain import (
    check_strategy_empty_equip_xp,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    GameState,
)
from sr_od.application.currency_war.kernel.cw_investments import (
    STRATEGY_EMPTY_EQUIP_XP_GRANTS,
)

_OBS = ChannelSig(family='obs', actor='test')


def _gs(equips: list[str]) -> GameState:
    """直构状态:持「空仓」卡,物品栏为给定名字,备战席全空席。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.active_strategies, ('空仓',), sig=_OBS)
    gs.observe(gs.equips, list(equips), sig=_OBS)
    gs.observe(gs.bench, BenchView(slots=[BenchSlot(kind='empty')] * 9,
                                   capacity=9), sig=_OBS)
    return gs


def test_only_consumables_grants_xp() -> None:
    """只持消耗品:豁免成立,经验发得出(修复点:旧判据恒零并误报漂移)。"""
    assert check_strategy_empty_equip_xp(_gs(['冶金炉', '拆装扳手'])) == \
        STRATEGY_EMPTY_EQUIP_XP_GRANTS['空仓']


def test_any_equipment_blocks_xp() -> None:
    """消耗品之外再有一件真装备:条件不成立,零发放。"""
    assert check_strategy_empty_equip_xp(_gs(['冶金炉', '量产型装甲'])) == 0


def test_unregistered_name_blocks_xp() -> None:
    """两本注册表都没有的名字:按装备计零发放(漂移告警面保留)。"""
    assert check_strategy_empty_equip_xp(_gs(['未登记之物'])) == 0
