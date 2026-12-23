"""未知格复核窗口的查表规则(``cw_identity_obs.plan_unknown_recheck`` / ``settle_unknown_slots``)。

锁的设计约定(规则出处 flow/guards.md「认不出的格子如实上报」):
- 某一格确认是未知格以后,窗口(``UNKNOWN_SLOT_RECHECK_INTERVAL``)内再成为候选格不进复核,窗口过了才复核;
- 表里的格子这一帧读成空要复核一次;第二次仍空 → 写空格,表项删掉。
时钟取 ``identity_mod.time`` 的 ``monotonic``,本文件换成可以拨的替身。
"""
from __future__ import annotations

import types

import numpy as np
import pytest

import sr_od.application.currency_war.obs.cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs.cw_identity_obs import (
    UNKNOWN_SLOT_RECHECK_INTERVAL,
    confirm_unknown_slots,
    plan_unknown_recheck,
    settle_unknown_slots,
)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """可拨的单调时钟:只含一个元素的列表,改它就是拨时间。"""
    now = [1000.0]
    monkeypatch.setattr(identity_mod, 'time',
                        types.SimpleNamespace(monotonic=lambda: now[0]))
    return now


def test_confirmed_unknown_slot_is_not_rechecked_within_window(clock: list[float]) -> None:
    """同一格确认是未知格以后,窗口内再成为候选格不进复核;窗口过了才复核一次。"""
    session = object()
    settle_unknown_slots(session, 'front', {2: ('unknown', None)})

    clock[0] += UNKNOWN_SLOT_RECHECK_INTERVAL / 2
    assert plan_unknown_recheck(session, 'front', frozenset({2}), frozenset()) == frozenset()

    clock[0] += UNKNOWN_SLOT_RECHECK_INTERVAL / 2
    assert plan_unknown_recheck(session, 'front', frozenset({2}), frozenset()) == frozenset({2})


def test_table_slot_that_reads_empty_is_rechecked_then_cleared(clock: list[float]) -> None:
    """表里的格子这一帧读成空要复核;第二帧仍空 → 写空格,表项删掉。

    表项删没删,看它再成为候选格时的反应:删了就是「不在表里的候选格」,马上要复核;
    没删则还在窗口内,不进复核。"""
    session = object()
    settle_unknown_slots(session, 'bench', {6: ('unknown', None)})

    to_recheck = plan_unknown_recheck(session, 'bench', frozenset(), frozenset({6}))
    assert to_recheck == frozenset({6})

    confirmed = confirm_unknown_slots(
        frozenset(), to_recheck, lambda _frame2: {6: ('empty', None)},
        np.zeros((2, 2, 3), dtype=np.uint8))
    assert confirmed == {6: ('empty', None)}

    settle_unknown_slots(session, 'bench', confirmed)
    assert plan_unknown_recheck(session, 'bench', frozenset({6}), frozenset()) == frozenset({6})
