"""策略延时发放的消耗品分道(被测单一源 = ``cw_gain_chain.discharge_due_strategy_grants``)。

锁的设计约定(判据走统一口后):到点发放物在道具注册表里是消耗品(登记行
人才激励 → 员工投影仪)→ 走装备栏 ``gain_equipment`` 落账、队列弹除(修复点:
旧判据只查装备表,消耗品落「双域皆非」永不发放)。

直构 GameState(纯内存),登记行名字 = ``STRATEGY_DELAYED_GRANTS`` 注册表真值。
"""

from __future__ import annotations

import random

from sr_od.application.currency_war.kernel.cw_gain_chain import (
    discharge_due_strategy_grants,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
)
from sr_od.application.currency_war.kernel.cw_investments import (
    STRATEGY_DELAYED_GRANTS,
)

_OBS = ChannelSig(family='obs', actor='test')
_LOGIC = ChannelSig(family='logic_action', actor='test')


def test_due_consumable_grant_lands_in_equipment() -> None:
    """到点发放物 = 道具表消耗品:进装备栏、队列弹除、效果串落账。"""
    item = STRATEGY_DELAYED_GRANTS['人才激励'].item
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.equips, [], sig=_OBS)
    gs.observe(gs.pending_strategy_grants, (('人才激励', 0),), sig=_OBS)

    effects = discharge_due_strategy_grants(gs, rand=False,
                                            rng=random.Random(0), sig=_LOGIC)

    assert effects == (f'delayed_grant:{item}(placed=True)',)
    assert gs.equips.value == [item]
    assert gs.pending_strategy_grants.value == ()
