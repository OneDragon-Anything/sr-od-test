"""逻辑动作族写入与金币边界收入窗口的作废契约(``GameState._swap`` 写入口)。

锁的设计约定:节点推进落账后开的金币边界收入窗口,只认「推进落账之后、
还没有别的上报」这一段——之后状态容器再收到一次逻辑动作族的字段写入
(判定看渠道签名的 family,不看来源名),窗口作废,退回金币对账的既有
证据行;唯一例外 = 回执字段 ``receipts``(同一动作的簿记,写在动作上报
之后,不作废窗口——否则补给选卡自己开的窗口会被自己的回执清掉)。

只在内核层调真实的写入函数与 ``note_action_receipt``,零打桩、零读屏。
"""
from types import SimpleNamespace

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    advance_node_effective,
    game_state_of,
    note_action_receipt,
    report_node_advance,
)

_OBS = ChannelSig(family='obs', actor='test')
_LOGIC = ChannelSig(family='logic_action', actor='test')


def _gs_with_window():
    """窗口开着的对局状态:生效序位观察锚定 → 结算确认推进一格 → 窗口在。"""
    gs = game_state_of(SimpleNamespace())
    advance_node_effective(gs, (1, 2), actor='test', sig=_OBS,
                           source='observation')
    out = report_node_advance(gs, trigger='settle_confirm')
    assert out.applied, '前提:推进落账'
    assert gs.gold_boundary_due, '前提:窗口已开'
    return gs


def test_logic_action_write_after_advance_invalidates_window() -> None:
    """推进落账后收到逻辑动作族字段写入:窗口作废(取走 = False)。"""
    gs = _gs_with_window()
    gs.write_logic(gs.level, 2, produced_by='test', sig=_LOGIC)
    assert gs.take_boundary_income_due() is False, '逻辑动作族写入作废窗口'


def test_receipt_write_after_advance_keeps_window() -> None:
    """推进落账后只写回执字段(``note_action_receipt``):窗口保留。"""
    gs = _gs_with_window()
    note_action_receipt(gs, op='CwOpSettleConfirm', actor='CwOpSettleConfirm')
    assert gs.take_boundary_income_due() is True, '回执写入不作废窗口'
