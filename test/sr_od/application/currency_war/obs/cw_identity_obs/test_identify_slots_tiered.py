"""三层漏斗(``identify_slots_tiered``)原样转发 ``star_unread``。

锁的设计约定(契约正文 = ``identify_slots_tiered`` docstring 的 ``star_unread`` 参数说明):
同一格最多四处调 :func:`identify_slots`——没有会话时直接查全库那一处;带会话时
L1 上帧快配、L2 本局已见、L3 全库兜底各一处——每一处收到的 ``star_unread``
都是调用方给的同一个集合。

``identify_slots`` 换成只记参数的假函数,不跑真的识别;漏斗状态里先放好
「上一帧这一格是谁」和「本局见过谁」,假函数前两次返回空、第三次返回命中,
把带会话的 L1/L2/L3 三层各走到一次,再单独走一次没有会话的直查。
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

import sr_od.application.currency_war.obs.cw_identity_obs as identity_mod
from one_dragon.base.geometry.rectangle import Rect
from sr_od.application.currency_war.kernel.cw_game_state import Unit

_LAST = identity_mod._FUNNEL_LAST
_SEEN = identity_mod._FUNNEL_SEEN

_TEMPLATES = {'角色甲': ('t',), '角色乙': ('t',)}
_SLOT: list[tuple[int, Rect]] = [(1, Rect(0, 0, 10, 10))]


def test_star_unread_forwarded_to_every_funnel_call(monkeypatch: pytest.MonkeyPatch) -> None:
    given: set[int] = set()
    received: list[object] = []
    unit = Unit('角色甲', star=2)

    def fake_identify_slots(_screen, _templates, slots, row, **kwargs) -> list:
        assert row == 'front'
        received.append(kwargs.get('star_unread'))
        return [(slots[0][0], unit)] if len(received) == 3 else []

    monkeypatch.setattr(identity_mod, 'identify_slots', fake_identify_slots)
    session = SimpleNamespace(**{_LAST: {('front', 1): '角色甲'}, _SEEN: {'角色甲', '角色乙'}})

    got = identity_mod.identify_slots_tiered(session, np.zeros((10, 10, 3)), _TEMPLATES,
                                             _SLOT, 'front', star_unread=given)
    assert got == [(1, unit)]
    assert len(received) == 3 and all(r is given for r in received), \
        '带会话 L1/L2/L3 三处都拿到同一个集合'

    received.clear()
    identity_mod.identify_slots_tiered(None, np.zeros((10, 10, 3)), _TEMPLATES,
                                       _SLOT, 'front', star_unread=given)
    assert len(received) == 1 and received[0] is given, \
        '没有会话直接查全库那一处也拿到同一个集合'


def test_star_unread_none_keeps_funnel_calls_without_kwarg_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """None = 不记:四处调用照常发生,拿到的 star_unread 都是 None(行为和以前等价)。"""
    received: list[object] = []

    def fake_identify_slots(_screen, _templates, _slots, row, **kwargs) -> list:
        assert row == 'front'
        received.append(kwargs.get('star_unread'))
        return []

    monkeypatch.setattr(identity_mod, 'identify_slots', fake_identify_slots)
    session = SimpleNamespace(**{_LAST: {('front', 1): '角色甲'}, _SEEN: {'角色甲', '角色乙'}})
    got = identity_mod.identify_slots_tiered(session, np.zeros((10, 10, 3)), _TEMPLATES,
                                             _SLOT, 'front')
    assert got == [] and len(received) == 3 and all(r is None for r in received)
