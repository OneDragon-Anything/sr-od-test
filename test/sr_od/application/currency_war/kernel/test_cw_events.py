"""银狼策划选项卡文的分支判定：卡文写了骇客改件的名字，按「拿到装备」入账。

锁的是换赛季时静默丢失的事故：认装备名字的名单取自有「只能给谁穿」限制的装备名，
那张表换赛季清空时名单跟着空了，所有非升费卡文都落进「没认出来」、拿到的装备不入账。
"""
from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_events import (
    PLANNER_BRANCH_EQUIP,
    PLANNER_LEG_UNKNOWN,
    PLANNER_LEG_UPGRADE,
    classify_planner_branch,
)


def test_planner_card_naming_a_hacker_mod_lands_equip_branch() -> None:
    assert classify_planner_branch('破解芯片') == (PLANNER_BRANCH_EQUIP, '破解芯片')
    assert classify_planner_branch('扑满病毒') == (PLANNER_BRANCH_EQUIP, '扑满病毒')
    assert classify_planner_branch('提升费用至4费,变为1星银狼LV.999') == (PLANNER_LEG_UPGRADE, '')
    assert classify_planner_branch('后续节点弱化') == (PLANNER_LEG_UNKNOWN, '')
