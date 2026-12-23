"""SimBackend 补给选定落地(``_on_supply_picked``)推进消费测试。

锁的约定:补给选卡确认的声明(trigger = ``pick_supply``)喂给 advance 后,
状态副本进下一节点窗(kernel 先行的选卡确认上报已把指针翻到新节点,本侧
承接窗推进;被离开节点按补给类型入节点经验,补给 = 0 经验显式档),不再
回本节点备战弹店;带钻发放照旧。
直构 SimBackend,先调真实的补给上报函数(节点指针经进窗锚定为观察来源),
再把返回的声明喂给 advance。
"""

from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_action_report.pick_supply import (
    report_action_pick_supply_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchView,
    ChannelSig,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickSupplyParam,
)
from sr_od.application.currency_war.sim import cw_sim_backend
from sr_od.application.currency_war.sim.cw_sim_backend import (
    DECL_SCREEN_DRIFT,
    SCREEN_BRIEFING,
    SCREEN_SHOP,
    install_backend,
    uninstall_backend,
)
from sr_od.application.currency_war.sim.cw_sim_run_config import RunConfig

#: 开局 HP 查表唯一实证档(RunConfig 字段注释;sim 构造期校验按档查表)。
_CFG = RunConfig(selected_difficulty='A8', enemy_difficulty=108)

_SIG_OBS = ChannelSig(family='obs', actor='test', mode='read')
_LOGIC = ChannelSig(family='logic_action', actor='CwActionPickSupplyOp',
                    mode='compute')


def test_supply_pick_decl_advances_state_copy_to_next_window() -> None:
    """补给选卡确认声明消费:指针前进进下一节点窗,落点 = 新窗自动弹店,
    声明预测画面与落点一致(零漂移披露)。"""
    backend = cw_sim_backend.SimBackend(seed=0, cfg=_CFG)
    install_backend(backend)
    try:
        gs = backend.gs
        backend._handle_click_source(SCREEN_BRIEFING, '按钮-下一步')
        backend._enter_node_window((1, 5))
        node = gs.node.value
        assert (node.plane, node.round_num) == (1, 5) and node.kind == 'supply', \
            '前置:进补给节点窗'
        assert gs.supply.value is not None and gs.supply.value.options, \
            '补给窗呈现写出候选名单'
        if gs.bench.value is None:
            gs.observe(gs.bench, BenchView(slots=[None] * 9, capacity=9),
                       sig=_SIG_OBS)

        outcome = report_action_pick_supply_param(
            gs, CwActionPickSupplyParam(slot=1), _LOGIC)

        assert outcome.applied and outcome.world_decl is not None
        backend.advance(outcome.world_decl)

        node = gs.node.value
        assert (node.plane, node.round_num) == (1, 6), '状态副本进下一节点窗'
        assert backend.screen_identity() == SCREEN_SHOP, '新窗 battle 节点自动弹店'
        assert backend.disclosures.get(DECL_SCREEN_DRIFT) is None, \
            '声明预测画面与落点一致'
    finally:
        uninstall_backend()
