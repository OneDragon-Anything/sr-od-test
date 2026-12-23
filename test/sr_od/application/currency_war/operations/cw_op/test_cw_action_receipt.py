"""动作 op 回执收尾助手 ``note_receipt`` 的契约测试。

锁的设计约定(出处 = 开发 skill ``flow/action-op.md`` §3「回执契约」):
- 回执的 ``op`` 字段 = 参数类名,渠道来源名 = 动作 op 类名,``screen`` = 入参;
- 取不到对局状态(局外直调)不写;
- 载荷构造(``extra_factory``)抛异常 → 不向上抛,降级写一条不带载荷的最小回执。
"""

from __future__ import annotations

import types

import pytest

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_vocab import CwActionStartBattleParam
from sr_od.application.currency_war.operations.cw_op import cw_action_receipt as mod
from sr_od.application.currency_war.telemetry.journal_query import row_sig


class _Op:
    """最小的动作 op 替身:助手只读它的类名与 ``ctx``。"""

    def __init__(self, ctx) -> None:
        self.ctx = ctx


@pytest.fixture
def state(monkeypatch):
    """接上流水外送口收集行(monkeypatch 自动复位);返回 (挂好局的 ctx, 对局状态, 行表)。"""
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_test_receipt')
    session = types.SimpleNamespace()
    ctx = types.SimpleNamespace(cw_match=types.SimpleNamespace(session=session))
    return ctx, game_state_of(session), journal


def _receipt_rows(journal: list[dict]) -> list[dict]:
    return [r for r in journal if r.get('field') == 'receipts']


def test_receipt_names_come_from_op_and_param(state) -> None:
    """有对局状态:恰写一条;``op`` = 参数类名、来源名 = 动作 op 类名、``screen``
    与载荷按入参。"""
    ctx, gs, journal = state
    mod.note_receipt(_Op(ctx), CwActionStartBattleParam(), detail='已点击出战',
                     screen='货币战争-备战',
                     extra_factory=lambda: {'skip_substate': True})

    assert list(gs.receipts.value or []) == [
        {'op': 'CwActionStartBattleParam', 'reason': '', 'detail': '已点击出战',
         'screen': '货币战争-备战', 'skip_substate': True}]
    rows = _receipt_rows(journal)
    assert len(rows) == 1
    assert row_sig(rows[0])['actor'] == '_Op'
    assert row_sig(rows[0])['family'] == 'logic_action'


def test_skips_without_match_state(state) -> None:
    """取不到对局状态(局外直调):不写。"""
    _, _, journal = state
    mod.note_receipt(_Op(types.SimpleNamespace(cw_match=None)),
                     CwActionStartBattleParam(), screen='货币战争-备战')

    assert _receipt_rows(journal) == []


def test_degrades_to_minimal_receipt_when_payload_fails(state) -> None:
    """载荷构造抛异常:不向上抛,仍写一条不带载荷的最小回执。"""
    ctx, gs, _ = state

    def _boom() -> dict:
        raise RuntimeError('序列化失败')

    mod.note_receipt(_Op(ctx), CwActionStartBattleParam(), detail='买第 5 槽',
                     screen='货币战争-备战-开商店', extra={'不会用到': 1},
                     extra_factory=_boom)

    assert list(gs.receipts.value or []) == [
        {'op': 'CwActionStartBattleParam', 'reason': '', 'detail': '买第 5 槽',
         'screen': '货币战争-备战-开商店'}]
