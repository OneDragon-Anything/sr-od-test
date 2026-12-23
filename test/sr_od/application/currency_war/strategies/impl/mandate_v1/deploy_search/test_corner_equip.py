"""上阵搜索面板的单位装配与选件序(``deploy_search``)带左上角件的口径锁。

锁的设计约定(``SearchUnit.corner_equip`` 字段注释、``_unit_sort_key`` 的贡献量
分档):面板装配把上阵角色的卡片左上角件透传进搜索单位;左上角带卡带(授予
羁绊的装备)的单位在选件序里按「卡带双计件」贡献 2 分档,和穿在下面装备位的
同款装备同口径。
"""

from __future__ import annotations

import dataclasses

from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
)
from sr_od.application.currency_war.kernel.cw_strategy_session import (
    StrategySession,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1 import (
    deploy_search as ds,
)

_OBS = ChannelSig(family='obs', actor='test')


def _seed_gs(front_slots: list) -> GameState:
    """测试种子:前排按槽放单位,后排空。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.deployed,
               DeployedView(front_slots=front_slots, back_slots=[None] * 6),
               sig=_OBS)
    return gs


def test_panel_units_carry_corner_equip() -> None:
    """面板装配把上阵角色的左上角件透传进搜索单位;没带的单位该键是 None。"""
    gs = _seed_gs([
        Unit(char_id='银狼LV.999', star=1, equips=[], corner_equip='数据拷贝仪'),
        Unit(char_id='刃', star=1, equips=[]),
        None, None,
    ])
    panel = ds.build_deploy_panel(StrategySession(), gs)
    corner = {u.char_id: u.corner_equip for u in panel.units}
    assert corner == {'银狼LV.999': '数据拷贝仪', '刃': None}


def test_corner_tape_sort_key_counts_double() -> None:
    """左上角带卡带(授予羁绊的装备)的单位,选件序贡献量按卡带双计件 2 分档,
    和穿在下面装备位的同款装备同口径;不带左上角件是普通件 1。"""
    plain = ds.SearchUnit(key='银狼LV.999', char_id='银狼LV.999', star=1,
                          origin='board', row='front', uid=None, raw_star=1,
                          equips=())
    taped = dataclasses.replace(plain, corner_equip='欢愉卡带')
    assert ds._unit_sort_key(taped, None, {})[0] == -2
    assert ds._unit_sort_key(plain, None, {})[0] == -1
