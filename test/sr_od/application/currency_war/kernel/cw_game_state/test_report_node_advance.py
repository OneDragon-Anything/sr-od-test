"""节点推进声明推算(report_node_advance 与出战两出口)的档位值契约测试。

锁的设计约定(出处 = 迭代 2026-12-11-cw-receipt-next-screen design §2.7/§2.10;
推算规则本线不改,这里锁「以后改推算不会只改一处漂移」的两条):
- 各档后继窗的推算值按节点类型表(默认序列)给出:菱形窗(序列表记 battle)
  回开商店是已知边界——推算里没有「进窗先弹投资策略」,补菱形那条线落地以后改这里;
- 结算确认路径(report_node_advance 经 window_stable_screen_now)与免战跳过路径
  (report_action_start_battle_param skip_substate=True 经
  cw_game_state.successor_window_stable_screen)共用同一推算:对同一批后继序位
  两条路必须同值,以后改推算只改一处这条会红;
- 补给节点点出战(gs.node.kind='supply' 分支转 report_node_advance,supply_finish)
  与结算确认路径同值。
全部跑真实上报函数与真实推算,不打桩;生效序位用观察来源写入(动作推进的
观察态门要求 node_pos 在场且 source=observation)。
"""

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_action_report.pick_supply import (
    report_action_pick_supply_param,
)
from sr_od.application.currency_war.kernel.cw_action_report.start_battle import (
    report_action_start_battle_param,
)
from sr_od.application.currency_war.kernel.cw_events import SupplyOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchView,
    ChannelSig,
    NodeKey,
    SupplyPayload,
    advance_node_effective,
    effective_node_pos,
    game_state_of,
    report_node_advance,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickSupplyParam,
    CwActionStartBattleParam,
)

_OBS = ChannelSig(family='obs', actor='test')
_LOGIC = ChannelSig(family='logic_action', actor='test')
_SHOP = '货币战争-备战-开商店'


def _gs_at(prev: tuple[int, int], *, source: str = 'observation'):
    """对局状态:生效序位 = prev,来源由 ``source`` 定(观察态门要求观察来源;
    写入签名按写入通道配族)。"""
    gs = game_state_of(SimpleNamespace())
    sig = _LOGIC if source == 'logic' else _OBS
    advance_node_effective(gs, prev, actor='test', sig=sig, source=source)
    return gs


@pytest.mark.parametrize('prev, expected', [
    pytest.param((3, 1), _SHOP,
                 id='diamond-3-1'),   # 菱形窗(位面3第2格,序列表记 battle):已知边界
    pytest.param((1, 3), _SHOP, id='battle-1-4'),
    pytest.param((1, 1), _SHOP, id='reward-1-2'),
    pytest.param((3, 2), '货币战争-补给', id='supply-3-3'),
    pytest.param((3, 4), '货币战争-遭遇节点', id='encounter-3-5'),
    pytest.param((3, 6), '货币战争-BOSS简报', id='boss-3-7'),
    pytest.param((1, 9), '货币战争-位面过渡', id='plane-transition-2-1'),
])
def test_settle_and_skip_paths_agree_per_successor_window(
        prev: tuple[int, int], expected: str) -> None:
    """各档推算值;结算确认与免战跳过两条路同值。

    菱形窗参数(id='diamond-3-1')期望开商店是已知边界:推算里没有「进窗先弹
    投资策略」,实际先弹「货币战争-投资策略」;补菱形那条线落地以后改这里。
    """
    out_settle = report_node_advance(_gs_at(prev), trigger='settle_confirm')
    out_skip = report_action_start_battle_param(
        _gs_at(prev), CwActionStartBattleParam(), _LOGIC,
        session=None, skip_substate=True)
    d_settle = out_settle.world_decl
    d_skip = out_skip.world_decl
    assert d_settle is not None and d_settle.trigger == 'node_advance'
    assert d_skip is not None and d_skip.trigger == 'battle_skip'
    assert d_settle.next_screen == expected
    assert d_skip.next_screen == d_settle.next_screen


def test_supply_finish_matches_settle_path() -> None:
    """补给节点点出战出口:真实 report_action_start_battle_param(不传 skip_substate)
    走补给分支转 report_node_advance(supply_finish),trigger 是 node_advance、
    next_screen 是开商店,与结算确认路径同值。"""
    gs = _gs_at((1, 5))
    gs.observe(gs.node, NodeKey(plane=1, round_num=5, kind='supply'), sig=_OBS)
    out_supply = report_action_start_battle_param(
        gs, CwActionStartBattleParam(), _LOGIC)
    out_settle = report_node_advance(_gs_at((1, 5)), trigger='settle_confirm')
    d_supply = out_supply.world_decl
    d_settle = out_settle.world_decl
    assert d_supply is not None and d_supply.trigger == 'node_advance'
    assert d_supply.next_screen == _SHOP
    assert d_settle is not None and d_settle.next_screen == d_supply.next_screen


def test_pick_supply_trigger_advances_pointer() -> None:
    """pick_supply 在推进触发器封闭集内:观察态指针 → 推进一格,声明
    trigger = node_advance、下一画面按推导(后继战斗节点 = 开商店)。"""
    gs = _gs_at((1, 5))
    gs.observe(gs.node, NodeKey(plane=1, round_num=5, kind='supply'), sig=_OBS)

    out = report_node_advance(gs, trigger='pick_supply')

    assert out.applied and out.reason.startswith('node_pos→')
    assert effective_node_pos(gs) == (1, 6)
    d = out.world_decl
    assert d is not None and d.trigger == 'node_advance'
    assert d.next_screen == _SHOP


def test_pick_supply_report_blocked_keeps_content_booking(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """指针是逻辑态时:选卡内容照常入账,推进被观察态门挡,留证据行。"""
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER',
                        lambda: 'run_pick_supply_gate')
    gs = _gs_at((1, 5), source='logic')
    gs.observe(gs.node, NodeKey(plane=1, round_num=5, kind='supply'), sig=_OBS)
    gs.observe(gs.bench, BenchView(slots=[None] * 9, capacity=9), sig=_OBS)
    gs.observe(gs.equips, [], sig=_OBS)
    gs.observe(gs.supply, SupplyPayload(options=(
        SupplyOption(slot=1, char='青雀', equip='蓄能帆'),)), sig=_OBS)

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _LOGIC)

    assert outcome.applied, '门挡只挡推进,动作本身照常受理'
    assert gs.equips.value == ['蓄能帆'], '内容照常入账'
    assert effective_node_pos(gs) == (1, 5), '门挡零推进'
    gate_rows = [r for r in journal if r.get('row') == 'obs_event'
                 and r.get('field') == 'node_pos'
                 and (r.get('observed') or {}).get('trigger') == 'pick_supply']
    assert gate_rows, '门挡留证据行'


def test_advance_success_opens_boundary_window_read_once() -> None:
    """推进落账出口开金币边界收入窗口:窗口在;取走即清(第二次取 = False)。"""
    gs = _gs_at((1, 2))
    assert not gs.gold_boundary_due, '前提:未推进无窗口'
    out = report_node_advance(gs, trigger='settle_confirm')
    assert out.applied
    assert gs.gold_boundary_due, '推进落账后窗口在'
    assert gs.take_boundary_income_due() is True
    assert gs.take_boundary_income_due() is False, '窗口读一次即清'


def test_gate_blocked_exit_does_not_open_window() -> None:
    """指针是逻辑态(观察态门挡出口):零推进、不开窗。"""
    gs = _gs_at((1, 2), source='logic')
    out = report_node_advance(gs, trigger='settle_confirm')
    assert not out.applied and out.reason == 'observation_gate_blocked'
    assert not gs.gold_boundary_due, '门挡出口不开窗'


def test_second_advance_blocked_does_not_reopen_window() -> None:
    """supply_finish 先推开后:第二次推进被挡(同序去重形态)不再开窗——
    全程至多一次推进一个窗口。"""
    gs = _gs_at((1, 5))
    gs.observe(gs.node, NodeKey(plane=1, round_num=5, kind='supply'), sig=_OBS)
    out_first = report_node_advance(gs, trigger='supply_finish')
    assert out_first.applied
    assert gs.gold_boundary_due, '首推照常开窗'
    gs.take_boundary_income_due()

    out_second = report_node_advance(gs, trigger='pick_supply')
    assert not out_second.applied
    assert not gs.gold_boundary_due, '被挡的第二次推进不开窗'


def test_match_end_exit_does_not_open_window() -> None:
    """局终出口(match_end):零写入、不开窗。"""
    gs = _gs_at((3, 7))
    out = report_node_advance(gs, trigger='settle_confirm')
    assert out.applied and out.reason == 'match_end'
    assert not gs.gold_boundary_due, '局终出口不开窗'


def test_supply_finish_then_pick_supply_advances_once(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """supply_finish 先发生后:补给选卡确认的内容照常入账,推进被挡只留证据行,
    指针不第二次推进。"""
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER',
                        lambda: 'run_pick_supply_dedup')
    gs = _gs_at((1, 5))
    gs.observe(gs.node, NodeKey(plane=1, round_num=5, kind='supply'), sig=_OBS)
    out_battle = report_action_start_battle_param(
        gs, CwActionStartBattleParam(), _LOGIC)
    assert out_battle.applied and effective_node_pos(gs) == (1, 6)
    gs.observe(gs.bench, BenchView(slots=[None] * 9, capacity=9), sig=_OBS)
    gs.observe(gs.equips, [], sig=_OBS)
    gs.observe(gs.supply, SupplyPayload(options=(
        SupplyOption(slot=1, char='青雀', equip='蓄能帆'),)), sig=_OBS)
    journal.clear()

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _LOGIC)

    assert outcome.applied
    assert gs.equips.value == ['蓄能帆'], '内容照常入账'
    assert effective_node_pos(gs) == (1, 6), '不推进两次'
    gate_rows = [r for r in journal if r.get('row') == 'obs_event'
                 and r.get('field') == 'node_pos'
                 and (r.get('observed') or {}).get('trigger') == 'pick_supply']
    assert gate_rows, '被挡留证据行'
