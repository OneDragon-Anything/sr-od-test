"""机器人分配装备前的「能不能穿」判定：和认装备读数、查询工具查同一张穿戴规则表。

锁的是查法分家的事故：读数说这件只有银狼LV.999 能穿，机器人却按另一份名单放行，拖给别的角色 → 游戏静默拒、装备滞留。
"""
from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_comps import (
    Comp,
    _wearable_gate_ok,
    equip_allocation,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    DeployedView,
    Unit,
)


def test_wearable_gate_follows_the_wear_table() -> None:
    assert _wearable_gate_ok([], '银狼LV.999', '破解芯片') is True
    assert _wearable_gate_ok([], '佩佩', '破解芯片') is False
    assert _wearable_gate_ok([], '帕姆王', '超载能源模块') is True
    assert _wearable_gate_ok([], '三月七', '超载能源模块') is False, '三月七是开拓银轨，但这件只给帕姆王'


# ===== 穿戴分配的骇客改件守卫 =====

def _comp() -> Comp:
    return Comp(name='测试银狼线', core_chars=['银狼LV.999'])


def _view(corner: str | None) -> DeployedView:
    """前排 1 是银狼LV.999,左上角件 = corner;下面的装备位空。"""
    return DeployedView(
        front_slots=[Unit(char_id='银狼LV.999', star=1, corner_equip=corner),
                     None, None, None],
        back_slots=[None] * 6)


def test_allocation_gate_stops_when_worn_list_has_hacker_mod() -> None:
    """她左上角已有件(病毒防火墙):库存里的病毒防火墙、炫酷墨镜都不分给她,留在库存
    (已穿全名单 = 画面已穿 + 左上角件 + 本趟已分配,里面已有骇客改件就不再分;
    两件骇客改件能不能并存没有样本,分配不造两件局面)。"""
    out = equip_allocation(_comp(), _view('病毒防火墙'),
                           ['病毒防火墙', '炫酷墨镜'])
    assert out == [], '两件骇客改件都不分'
    assert equip_allocation(_comp(), _view('炫酷墨镜'), ['数据拷贝仪']) == [], \
        '左上角已是改件,别的改件同样不分'


def test_allocation_gives_one_hacker_mod_per_pass() -> None:
    """她左上角没有件、库存里两件不同名的改件:一趟只分一件(第一件分出去记进已穿
    全名单,第二件被守卫拦下)。"""
    out = equip_allocation(_comp(), _view(None), ['数据拷贝仪', '炫酷墨镜'])
    assert len(out) == 1, f'一趟只分一件,实际 {out}'


def test_allocation_gives_single_hacker_mod() -> None:
    """她左上角没有件、库存里只有一件改件:照分。"""
    out = equip_allocation(_comp(), _view(None), ['炫酷墨镜'])
    assert out == [('银狼LV.999', '炫酷墨镜')]


def test_allocation_capacity_counts_only_below_slots() -> None:
    """她左上角已有件、下面的装备位 0 件:库存一件普通装备照分——容量照旧只数
    卡片下面的装备位(左上角件并进已穿全名单,不并进容量)。"""
    out = equip_allocation(_comp(), _view('病毒防火墙'), ['和平手枪'])
    assert out == [('银狼LV.999', '和平手枪')]
