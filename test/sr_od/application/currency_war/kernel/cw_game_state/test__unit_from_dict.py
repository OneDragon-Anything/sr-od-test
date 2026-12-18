"""Unit 快照 dict 重建(``_unit_from_dict``)带左上角件(``corner_equip``)。

锁的设计约定(kernel/cw_game_state.py):快照重建读新键;旧快照 dict 缺
``corner_equip`` 键 → 重建为 None(不迁移:恢复是离线回放面,旧快照是旧模型的
历史记录)。
"""

from sr_od.application.currency_war.kernel.cw_game_state import (
    Unit,
    _unit_from_dict,
)


def test_full_dict_round_trips_corner_equip() -> None:
    """带新键的快照 dict 重建带得上左上角件。"""
    u = _unit_from_dict({'char_id': '银狼LV.999', 'star': 2,
                         'equips': ['和平手枪'], 'uid': 3,
                         'corner_equip': '病毒防火墙'})
    assert u == Unit(char_id='银狼LV.999', star=2, equips=['和平手枪'], uid=3,
                     corner_equip='病毒防火墙')


def test_legacy_dict_without_key_rebuilds_none() -> None:
    """旧快照 dict 缺键:uid 与 corner_equip 都重建为 None。"""
    u = _unit_from_dict({'char_id': '刃', 'star': 1})
    assert u == Unit(char_id='刃', star=1, equips=[], uid=None,
                     corner_equip=None)
