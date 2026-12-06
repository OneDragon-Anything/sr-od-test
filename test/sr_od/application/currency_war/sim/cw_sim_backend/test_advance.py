"""SimBackend ``advance`` 单测:备战席里有一个未知格、上场里有一个未知件时,固定几个备战动作照常推进。

模拟局不经过识别,自己不会产出未知格;备战动作和它们在后端的推进碰到未知格时是什么表现,靠这条盖住。

锁的设计约定:
- 开局序列走到第 1 位面第 1 轮的备战窗口后,放进测试自造的两张视图:备战席第 6 格是未知格,
  前排第 2 格是未知件;
- 只记账、不带声明的备战动作(卖备战席、拖角色上场)照常落账,未知格旁边的格子照常卖、照常拖;
- 带声明的备战动作逐个喂给 advance:开武装箱 → 武装箱选择画面;选装备卡 → 回到备战、
  装备进背包、那一格清空;开典籍 → 那一格清空;出战 → 结算画面、记下一场战斗;
  结算确认 → 下一个节点的备战窗口(自动弹出商店)。全程未知格和未知件原样留着;
- 发出的动作里没有以未知格为目标的:点开消耗品的两个动作取自策略的点开选择
  (``entry._consumable_open_action``)。它扫过带未知格的备战席,选的是武装箱、典籍那一格;
  两件都点完、备战席里只剩未知格时,它不再给出动作。喂给后端的声明里带的槽号也不是未知格。

直构 SimBackend(开局序列纯内存);断言依据全部来自测试自造的备战席视图和上场视图。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.kernel.cw_action_report import (
    report_action_move_unit_param,
    report_action_open_box_param,
    report_action_open_tome_param,
    report_action_pick_box_card_param,
    report_action_sell_bench_param,
    report_action_start_battle_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    Unit,
    bench_slot_is_unknown,
    consume_defect_sink,
    report_node_advance,
    unit_is_unknown,
    unknown_unit,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionMoveUnitParam,
    CwActionOpenBoxParam,
    CwActionOpenTomeParam,
    CwActionPickBoxCardParam,
    CwActionSellBenchParam,
    CwActionStartBattleParam,
)
from sr_od.application.currency_war.sim import cw_sim_backend
from sr_od.application.currency_war.sim.cw_sim_backend import (
    SCREEN_BOX,
    SCREEN_BRIEFING,
    SCREEN_PREP,
    SCREEN_SETTLE,
    SCREEN_SHOP,
    install_backend,
    uninstall_backend,
)
from sr_od.application.currency_war.sim.cw_sim_base import obs_sig
from sr_od.application.currency_war.sim.cw_sim_run_config import RunConfig
from sr_od.application.currency_war.strategies.impl.mandate_v1 import entry

if TYPE_CHECKING:
    from sr_od.application.currency_war.kernel.cw_game_state import LogicOutcome
    from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl

#: 开局 HP 查表唯一实证档(RunConfig 字段注释;sim 构造期校验按档查表)。
_CFG = RunConfig(selected_difficulty='A8', enemy_difficulty=108)

_SIG_OBS = obs_sig(group_id='test')
_SIG_LOGIC = ChannelSig(family='logic_action', actor='test')

#: 未知格的位置(域内 1 基物理槽号):备战席第 6 格、前排第 2 格。
_UNKNOWN_BENCH: int = 6
_UNKNOWN_FRONT: int = 2
#: 被卖的备战席格子;被拖上场的备战席格子和它落下的前排格子(都是域内 1 基物理槽号)。
_SELL_SLOT: int = 1
_MOVE_SLOT: int = 4
_MOVE_DST_SLOT: int = 4
_MOVED_NAME: str = '停云'
#: 武装箱、典籍所在的备战席格子(1 基物理槽号)。
_BOX_SLOT: int = 3
_TOME_SLOT: int = 5
#: 点的装备卡在武装箱选择画面上的建档序(1 基)。
_PICKED_CARD: int = 1


def _unit(name: str) -> BenchSlot:
    return BenchSlot(kind='unit', unit=Unit(char_id=name, star=1))


def _bench_view() -> BenchView:
    """9 格备战席:第 6 格是未知格,第 3 格是武装箱,第 5 格是典籍,第 8 格空着,其余是角色。"""
    return BenchView(slots=[
        _unit('流萤'), _unit('灵砂'), BenchSlot(kind='supply_box'), _unit(_MOVED_NAME),
        BenchSlot(kind='tome'), BenchSlot(kind='unknown'),
        _unit('姬子'), BenchSlot(kind='empty'), _unit('藿藿')], capacity=9)


def _deployed_view() -> DeployedView:
    """上场视图:前排第 2 格是未知件,第 4 格空着,其余照常。"""
    return DeployedView(
        front_slots=[Unit(char_id='流萤', star=1), unknown_unit(),
                     Unit(char_id='灵砂', star=1), None],
        back_slots=[Unit(char_id='托帕&账账', star=1), None, None, None, None, None])


@pytest.fixture(autouse=True)
def _clean_defect_board() -> None:
    """缺陷行缓冲进程级共享:用前取走残留、用后清空,防跨测试串染。"""
    consume_defect_sink()
    yield
    consume_defect_sink()


def test_prep_actions_advance_with_unknown_slot_in_bench_and_deployed() -> None:
    backend = cw_sim_backend.SimBackend(seed=0, cfg=_CFG)
    install_backend(backend)
    try:
        gs = backend.gs
        fed: list[WorldDecl] = []

        def run(label: str, outcome: LogicOutcome, screen: str) -> None:
            """这个动作落账;带声明的喂给 advance;推进以后后端停在 ``screen``。"""
            assert outcome.applied, f'{label}没有落账:{outcome.reason}'
            if outcome.world_decl is not None:
                fed.append(outcome.world_decl)
                backend.advance(outcome.world_decl)
            assert backend.screen_identity() == screen, f'{label}以后画面不对'

        backend._handle_click_source(SCREEN_BRIEFING, '按钮-下一步')
        assert backend.screen_identity() == SCREEN_PREP, '开局序列走到第 1 位面第 1 轮的备战窗口'
        gs.observe(gs.bench, _bench_view(), sig=_SIG_OBS)
        gs.observe(gs.deployed, _deployed_view(), sig=_SIG_OBS)

        gold_before = gs.gold.value
        run('卖备战席第 1 格', report_action_sell_bench_param(
            gs, CwActionSellBenchParam(slot=_SELL_SLOT), _SIG_LOGIC), SCREEN_PREP)
        assert gs.bench.value.slots[_SELL_SLOT - 1].kind == 'empty'
        assert gs.gold.value > gold_before, '卖出的金币照常入账'

        run('拖角色上场', report_action_move_unit_param(
            gs, CwActionMoveUnitParam(src_domain='bench', src_slot=_MOVE_SLOT,
                                      dst_domain='front', dst_slot=_MOVE_DST_SLOT),
            _SIG_LOGIC), SCREEN_PREP)
        assert gs.deployed.value.front_slots[_MOVE_DST_SLOT - 1].char_id == _MOVED_NAME
        assert gs.bench.value.slots[_MOVE_SLOT - 1].kind == 'empty'

        opened = entry._consumable_open_action(gs)
        assert (type(opened.action), opened.action.slot) == (CwActionOpenBoxParam, _BOX_SLOT), \
            '点开选择给出的是武装箱那一格,不是未知格'
        run('开武装箱', report_action_open_box_param(gs, opened.action, _SIG_LOGIC), SCREEN_BOX)
        card = gs.box_card_names.value[0]
        backend._handle_click_source(SCREEN_BOX, f'装备卡-{_PICKED_CARD}')
        run('选装备卡', report_action_pick_box_card_param(
            gs, CwActionPickBoxCardParam(slot=_PICKED_CARD), _SIG_LOGIC), SCREEN_PREP)
        assert card in gs.equips.value, '选中的装备照常进背包'
        assert gs.bench.value.slots[_BOX_SLOT - 1].kind == 'empty'

        opened = entry._consumable_open_action(gs)
        assert (type(opened.action), opened.action.slot) == (CwActionOpenTomeParam, _TOME_SLOT), \
            '点开选择给出的是典籍那一格,不是未知格'
        run('开典籍', report_action_open_tome_param(gs, opened.action, _SIG_LOGIC), SCREEN_PREP)
        assert gs.bench.value.slots[_TOME_SLOT - 1].kind == 'empty'
        assert entry._consumable_open_action(gs) is None, '备战席里只剩未知格时不再给出点开动作'

        fights = len(backend.difficulty_records)
        run('出战', report_action_start_battle_param(
            gs, CwActionStartBattleParam(), _SIG_LOGIC), SCREEN_SETTLE)
        assert len(backend.difficulty_records) == fights + 1, '这一场战斗照常结算'

        run('结算确认', report_node_advance(gs, trigger='settle_confirm', sig=_SIG_LOGIC),
            SCREEN_SHOP)
        node = gs.node.value
        assert (node.plane, node.round_num) == (1, 2), '照常推进到下一个节点'

        assert bench_slot_is_unknown(gs.bench.value.slots[_UNKNOWN_BENCH - 1])
        assert unit_is_unknown(gs.deployed.value.front_slots[_UNKNOWN_FRONT - 1])
        assert all(_UNKNOWN_BENCH not in decl.slots for decl in fed), '喂给后端的声明不带未知格'
        assert [decl.trigger for decl in fed] == [
            'open_box', 'pick_box_card', 'open_tome', 'battle_resolve', 'node_advance']
    finally:
        uninstall_backend()
