"""动作发出帧预算闸的判定核测试(文件镜像 kernel/cw_launch_arbitrage.py)。

锁的设计约定:
- 买牌的费用按槽位从对局状态商店牌面取真值;费用读成 0 按 3 费保守估
  (闸对 cost ≤ 0 直接放行,不估就会零成本恒放行);
- 预算闸:花后金位低于利息饱和线就拦下,否则放行;零成本动作(卖出)恒放行;
- 商店牌面不在场时取不到牌 = 断言,不静默按 3 费估。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel.cw_economy import (
    cap_resolved_of_session,
    saturation_line,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    ShopCard,
    ShopPayload,
    ShopSlot,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_launch_arbitrage import (
    GATE_BLOCKED_REASON,
    launch_arbitration_gate,
    launch_spend_cost,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionBuyCardParam,
    CwActionSellBenchParam,
)

_OBS = ChannelSig(family='obs', actor='test')


def _gs_with_shop(cost_by_slot: dict[int, int]):
    """新对局状态,商店牌面按 {槽号: 费用} 放牌(其余槽空)。"""
    gs = game_state_of(SimpleNamespace())
    cards = []
    for slot in range(1, 6):
        cost = cost_by_slot.get(slot)
        cards.append(ShopSlot(kind='content', card=ShopCard(name='牌', cost=cost))
                     if cost is not None else ShopSlot(kind='empty'))
    gs.observe(gs.shop, ShopPayload(cards=cards), sig=_OBS)
    return gs


def test_buy_cost_comes_from_the_slot_in_game_state() -> None:
    """买牌费用 = 对局状态里被买那一槽的牌的费用;读成 0 的牌按 3 费估。"""
    gs = _gs_with_shop({3: 4, 5: 0})
    assert launch_spend_cost(CwActionBuyCardParam(slot=3), gs) == 4
    assert launch_spend_cost(CwActionBuyCardParam(slot=5), gs) == 3


def test_gate_blocks_buy_that_crosses_interest_line_and_passes_otherwise() -> None:
    """花后金位 < 利息饱和线 → 拦下;≥ 饱和线 → 放行;费用读成 0 的牌按 3 费过闸。"""
    gs = _gs_with_shop({3: 4, 5: 0})
    line = saturation_line(cap_resolved_of_session(gs))
    buy4 = CwActionBuyCardParam(slot=3)
    buy_cost_unread = CwActionBuyCardParam(slot=5)

    assert launch_arbitration_gate(buy4, line + 3, gs) == (False, GATE_BLOCKED_REASON)
    assert launch_arbitration_gate(buy4, line + 4, gs) == (True, '')
    assert launch_arbitration_gate(
        buy_cost_unread, line + 2, gs) == (False, GATE_BLOCKED_REASON)
    assert launch_arbitration_gate(buy_cost_unread, line + 3, gs) == (True, '')


def test_zero_cost_action_always_passes() -> None:
    """卖出不花金:恒放行。"""
    gs = _gs_with_shop({})
    assert launch_arbitration_gate(CwActionSellBenchParam(slot=1), 0, gs) == (True, '')


def test_shop_face_off_screen_asserts_instead_of_guessing() -> None:
    """商店牌面不在场(离屏):取不到牌 = 断言,不静默按 3 费估。"""
    gs = game_state_of(SimpleNamespace())
    assert gs.shop.value is None
    with pytest.raises(AssertionError, match='没有可买的牌'):
        launch_spend_cost(CwActionBuyCardParam(slot=3), gs)
