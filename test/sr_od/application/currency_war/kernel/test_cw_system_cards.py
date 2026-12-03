"""体系卡的羁绊计数(``cw_system_cards._faction_count``)读激活计数的口径锁。

设计约定 = 判「羁绊激活了没」一律拿激活计数对照注册表档位(单一源 =
``cw_bond_equips.recount_activation``),不取面板人数与身份计数的最大值。

锁的故障形态:只数三星的千星商会,场上只有 1 个单位、它是 3 星时,按身份计数会被
当成已到第 1 档;上场 2 个单位、没有 3 星时,按人数会被当成到了第 2 档。
"""
from __future__ import annotations

import pytest

from sr_od.application.currency_war.kernel import cw_system_cards
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
)

_GUILD = '千星商会'
_OBS_SIG = ChannelSig(family='obs', actor='test', mode='read')


def _state(*units) -> GameState:
    """上阵行观察过一次的状态容器(单位全在前排)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.deployed, DeployedView(front_slots=list(units), back_slots=[]),
               sig=_OBS_SIG)
    return gs


@pytest.mark.parametrize(('units', 'expected'), [
    ([Unit('托帕&账账', star=3)], 0),                        # 只有 1 个单位:是 3 星也没激活
    ([Unit('托帕&账账', star=1), Unit('真珠', star=1)], 0),   # 2 个单位、没有 3 星:激活了,没到档
    ([Unit('托帕&账账', star=3), Unit('真珠', star=1)], 1),
])
def test_star3_bond_count_is_activation_count(units: list, expected: int) -> None:
    """只数三星的羁绊:计数 = 3 星的单位数,上场不到 2 个单位记 0。"""
    assert cw_system_cards._faction_count(_state(*units), _GUILD) == expected


def test_count_is_zero_before_deployed_row_observed() -> None:
    """上阵行没观察过时计数是 0(不拿别的字段造数)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    assert cw_system_cards._faction_count(gs, '持续伤害') == 0
