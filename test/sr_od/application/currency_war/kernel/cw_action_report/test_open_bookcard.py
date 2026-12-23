"""开书册卡遇到未知格的记账守卫(``report_action_open_bookcard_param``;规则出处 flow/action-op.md「带强制参数的拒绝」)。

锁的设计约定:目标格是未知格(有东西但认不出)时,记账这一道是最后一道守卫——
- 参数没带 ``force_unknown``:拒单,原因以 ``target_unknown:`` 开头,零写;
- 带了:照常记账,那一格置空、专家邀请函弹窗照常登记,身份旁表里那一格的条目删掉(东西离席)。
"""

from __future__ import annotations

from sr_od.application.currency_war.kernel import cw_reconcile
from sr_od.application.currency_war.kernel.cw_action_report.open_bookcard import (
    report_action_open_bookcard_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    GameState,
    Unit,
    consume_defect_sink,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionOpenBookcardParam,
)

_SIG = ChannelSig(family='logic_action', actor='test')
_OBS = ChannelSig(family='obs', actor='test')
_E = BenchSlot(kind='empty')


def _gs_with_unknown_at(slot: int) -> GameState:
    """备战席第 slot 格是未知格;身份旁表里这一格记着它认不出之前是刃。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = [_E] * 9
    slots[slot - 1] = BenchSlot(kind='unknown')
    gs.observe(gs.bench, BenchView(slots=slots, capacity=9), sig=_OBS)
    cw_reconcile.identity_sidecar_of(gs)[('bench', slot)] = (
        cw_reconcile._IdentitySidecar(prev=Unit(char_id='刃', star=1)))
    consume_defect_sink()
    return gs


def test_unknown_slot_rejects_unless_forced() -> None:
    """没带 ``force_unknown``:拒单 ``target_unknown:`` 开头、零写;
    带了:第 4 格置空、专家邀请函弹窗照常登记,旁表条目删掉。"""
    gs = _gs_with_unknown_at(4)
    outcome = report_action_open_bookcard_param(
        gs, CwActionOpenBookcardParam(slot=4), _SIG)
    assert outcome.applied is False
    assert outcome.reason.startswith('target_unknown:')
    assert gs.bench.value.slots[3].kind == 'unknown'
    assert gs.screen_changes.pending == []

    outcome = report_action_open_bookcard_param(
        gs, CwActionOpenBookcardParam(slot=4, force_unknown=True), _SIG)
    assert outcome.applied is True
    assert gs.bench.value.slots[3].kind == 'empty', '未知条目当没有身份的条目离席'
    assert [p.kind for p in gs.screen_changes.pending] == ['expert_invite']
    assert cw_reconcile.identity_sidecar_of(gs) == {}
