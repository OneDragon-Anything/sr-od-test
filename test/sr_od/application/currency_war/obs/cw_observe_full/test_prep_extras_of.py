"""把一帧读数拼成给 agent 看的结果 ``prep_extras_of``:金币读数 ``gold``。

锁的设计约定(契约正文 = ``cw_observe_full.PREP_EXTRAS_DOC`` 的 ``gold`` 一条;规范出处 flow/screen-op.md
「观察事实双面同集」里的「MCP 侧零推算」):读得到,给这一帧读到的整数;这一帧没读到,给 None。不补 0,也不给
上一次读到的值——0 是合法的金币数,补了 0,agent 分不出「没钱」和「没读到」。

出过的事故:备战画面上金币是 1,金币图标没找到、这一帧没读到,给 agent 的 ``gold`` 却是 0,agent 以为自己没钱。
对局状态那一侧不受影响(没读到就沿用上一次的值),这里只管给 agent 的那一份。
"""
from __future__ import annotations

import pytest

from sr_od.application.currency_war.obs import cw_observe_full as mod
from sr_od.application.currency_war.obs.cw_observation import GameStateReadReceipt


@pytest.mark.parametrize(('receipt', 'expected'), [
    pytest.param(GameStateReadReceipt(), None, id='unreadable'),
    pytest.param(GameStateReadReceipt(gold=73, gold_readable=True), 73, id='readable'),
])
def test_prep_extras_of_gold_follows_readable_flag(
    receipt: GameStateReadReceipt, expected: int | None,
) -> None:
    """回执是「金币没读到」(缺省回执:gold=0、gold_readable=False)→ None;回执读到了 73 → 73。
    商店关着(full_read 真)和开着(假)两种画面给的一样。"""
    reading = mod.PrepFrameReading(light=mod.PrepFrameLight(), read_receipt=receipt)

    for full_read in (True, False):
        got = mod.prep_extras_of(reading, full_read=full_read)['gold']
        assert got == expected, f'full_read={full_read}: 期望 {expected},实际 {got}'
