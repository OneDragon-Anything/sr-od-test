"""SimBackend ``plane_intel_view`` 单测(位面详情画面的模拟读数;架构正本 =
docs/develop/sr_od/application/currency_war/sim/sim-design.md 观察生成器「生成器从状态副本填结构体」)。

锁的设计约定:读数的形状和实机认一遍是同一种东西,内容全部来自状态副本和点击源——
- 正在看第几个位面跟着位面卡的点击走,详情条节点编号里的位面号和它是同一个数;
- 节点条是这个位面的节点类型真值,槽号从 1 数;
- 详情条类型名和首领名只在点了首领节点以后才有,首领名取对局状态里这个位面那一格;
- 词缀取对局状态里的名单。

直构 SimBackend,走真实点击源分派(简报下一步 → 备战点节点条 → 点位面卡 2 → 点节点条)。
"""

from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_node_schedule import node_sequence_of
from sr_od.application.currency_war.sim import cw_sim_backend
from sr_od.application.currency_war.sim.cw_sim_backend import (
    SCREEN_BRIEFING,
    SCREEN_PLANE_INTEL,
    SCREEN_PREP,
)
from sr_od.application.currency_war.sim.cw_sim_run_config import RunConfig

#: 开局 HP 查表唯一实证档(RunConfig 字段注释;sim 构造期校验按档查表)。
_CFG = RunConfig(selected_difficulty='A8', enemy_difficulty=108)


def test_plane_intel_view_follows_clicks_and_state_copy() -> None:
    backend = cw_sim_backend.SimBackend(seed=0, cfg=_CFG)
    gs = backend.gs
    bosses = list(gs.plane_bosses.value or [])

    backend._handle_click_source(SCREEN_BRIEFING, '按钮-下一步')
    backend._handle_click_source(SCREEN_PREP, '区域-节点条')
    backend._handle_click_source(SCREEN_PLANE_INTEL, '按钮-位面卡2')
    before = backend.plane_intel_view()
    backend._handle_click_source(SCREEN_PLANE_INTEL, '区域-节点条')

    reading = backend.plane_intel_view()

    seq = node_sequence_of(2, gs.node_seq_by_plane.value)
    assert (before.viewing_plane, before.node_type_label, before.boss_icon_name) == (2, None, None), \
        '没点首领节点时:正在看位面 2,没有类型名和首领名'
    assert (reading.viewing_plane, reading.detail_plane) == (2, 2)
    assert [n['slot'] for n in reading.nodes] == list(range(1, len(seq) + 1))
    assert [n['type'] for n in reading.nodes] == list(seq)
    assert (reading.node_type_label, reading.boss_icon_name) == ('首领节点', bosses[1] or None)
    assert reading.affixes == list(gs.enemy_affixes.value)
    # 模拟里状态容器那份就是真值,原样当规范名(op 侧随采吃规范名字段)
    assert reading.affixes_canonical == list(gs.enemy_affixes.value)
