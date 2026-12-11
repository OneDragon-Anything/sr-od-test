"""节点推进声明推算(report_node_advance 与出战两出口)的档位值契约测试。

锁的设计约定(出处 = 迭代 2026-12-11-cw-receipt-next-screen design §2.7/§2.10;
推算规则本线不改,这里锁「以后改推算不会只改一处漂移」的两条):
- 各档后继窗的推算值按节点类型表(默认序列)给出:菱形窗(序列表记 battle)
  回开商店是已知边界——推算里没有「进窗先弹投资策略」,补菱形那条线落地以后改这里;
- 结算确认路径(report_node_advance 经 window_stable_screen_now)与免战跳过路径
  (report_action_start_battle_param skip_substate=True 经 _skip_next_screen)是
  同一套分支抄两份:对同一批后继序位两条路必须同值,以后改推算只改一处这条会红;
- 补给节点点出战(gs.node.kind='supply' 分支转 report_node_advance,supply_finish)
  与结算确认路径同值。
全部跑真实上报函数与真实推算,不打桩;生效序位用观察来源写入(动作推进的
观察态门要求 node_pos 在场且 source=observation)。
"""

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel.cw_action_report.start_battle import (
    report_action_start_battle_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    NodeKey,
    advance_node_effective,
    game_state_of,
    report_node_advance,
)
from sr_od.application.currency_war.kernel.cw_vocab import CwActionStartBattleParam

_OBS = ChannelSig(family='obs', actor='test')
_LOGIC = ChannelSig(family='logic_action', actor='test')
_SHOP = '货币战争-备战-开商店'


def _gs_at(prev: tuple[int, int]):
    """对局状态:生效序位 = prev,来源 = 观察(观察态门要求)。"""
    gs = game_state_of(SimpleNamespace())
    advance_node_effective(gs, prev, actor='test', sig=_OBS, source='observation')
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
