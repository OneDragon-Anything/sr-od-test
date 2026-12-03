"""机器人分配装备前的「能不能穿」判定：和认装备读数、查询工具查同一张穿戴规则表。

锁的是查法分家的事故：读数说这件只有银狼LV.999 能穿，机器人却按另一份名单放行，拖给别的角色 → 游戏静默拒、装备滞留。
"""
from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_comps import _wearable_gate_ok


def test_wearable_gate_follows_the_wear_table() -> None:
    assert _wearable_gate_ok([], '银狼LV.999', '破解芯片') is True
    assert _wearable_gate_ok([], '佩佩', '破解芯片') is False
    assert _wearable_gate_ok([], '帕姆王', '超载能源模块') is True
    assert _wearable_gate_ok([], '三月七', '超载能源模块') is False, '三月七是开拓银轨，但这件只给帕姆王'
