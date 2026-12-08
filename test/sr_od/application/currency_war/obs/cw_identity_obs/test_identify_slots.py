"""认角色单格(``identify_slots``)的星级标记 ``star_unread``。

锁的设计约定(契约正文 = ``identify_slots`` docstring 的 ``star_unread`` 参数说明):
- 不给集合(None)= 不记,行为和以前完全一样——bot 的其余调用方都不给;
- 给了集合:认出了角色、但没数到星(``read_star_opt`` 给 None)的格子号进集合,
  ``Unit.star`` 照旧记 1(bot 用的保守值);
- 被当成残影剔掉的格子不在集合里(取值时机 = 函数返回)。

识别三件全桩(``identify_character`` / ``resolve_char_name`` / ``read_star_opt``),不跑真的识别。
"""
from __future__ import annotations

import numpy as np
import pytest

import sr_od.application.currency_war.obs.cw_identity_obs as identity_mod
from one_dragon.base.geometry.rectangle import Rect

_SLOTS: list[tuple[int, Rect]] = [(1, Rect(0, 0, 10, 10)), (2, Rect(20, 0, 30, 10))]


def _screen() -> np.ndarray:
    return np.zeros((20, 40, 3), dtype=np.uint8)


def _stub_identify(monkeypatch: pytest.MonkeyPatch, stars: list[int | None],
                   inliers: list[int] | None = None) -> list[str]:
    """识别三件全桩:第 n 格认出「角色n」;``stars`` 第 n 项 = 那一格 ``read_star_opt`` 的返回值。
    返回 ``read_star_opt`` 收到的排标识列表(供透传断言)。"""
    seen: list[int] = []

    def fake_identify_character(_crop, _templates, **_k) -> tuple[str, int]:
        seen.append(1)
        return f'角色{len(seen)}', (inliers or [30, 30])[len(seen) - 1]

    star_seq: list[int] = []
    rows: list[str] = []

    def fake_read_star_opt(_crop, _row: str = '') -> int | None:
        got = stars[len(star_seq)]
        star_seq.append(1)
        rows.append(_row)
        return got

    monkeypatch.setattr(identity_mod, 'identify_character', fake_identify_character)
    monkeypatch.setattr(identity_mod, 'resolve_char_name', lambda aid: aid)
    monkeypatch.setattr(identity_mod, 'read_star_opt', fake_read_star_opt)
    return rows


def test_star_unread_not_given_behaves_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    """不给集合(缺省 None):星级照旧记进 ``Unit.star``(没数到星记 1),行为和以前完全一样。"""
    _stub_identify(monkeypatch, [2, None])
    hits = identity_mod.identify_slots(_screen(), {'t': object()}, _SLOTS, '')
    assert [(s, u.char_id, u.star) for s, u in hits] == [(1, '角色1', 2), (2, '角色2', 1)]


def test_star_unread_collects_and_keeps_unit_star_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """给了集合:没数到星的格子号进集合;``Unit.star`` 没数到星照旧记 1(bot 用的保守值)。"""
    given: set[int] = set()
    _stub_identify(monkeypatch, [None, 3])
    hits = identity_mod.identify_slots(_screen(), {'t': object()}, _SLOTS, '', star_unread=given)
    assert given == {1}, '没数到星的格子号进集合'
    assert [(s, u.star) for s, u in hits] == [(1, 1), (2, 3)], 'Unit.star 没数到星照旧记 1'


def test_star_unread_drops_ghost_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    """同名相邻双命中、低分被剔成残影的那一格:没数到星也不留在集合里(取值时机 = 函数返回)。"""
    given: set[int] = set()
    _stub_identify(monkeypatch, [None, None], inliers=[10, 30])
    monkeypatch.setattr(identity_mod, 'resolve_char_name', lambda _aid: '同一个角色')
    hits = identity_mod.identify_slots(_screen(), {'t': object()}, _SLOTS, '', star_unread=given)
    assert [s for s, _u in hits] == [2], '低分命中被剔成残影'
    assert given == {2}, '被剔掉的那一格不算'


def test_row_passed_through_to_read_star_opt(monkeypatch: pytest.MonkeyPatch) -> None:
    """``identify_slots`` 把排标识原样透传给 ``read_star_opt``('front' / 'back' / '' 各透传一次)。"""
    for row in ('front', 'back', ''):
        rows = _stub_identify(monkeypatch, [2])
        identity_mod.identify_slots(_screen(), {'t': object()}, _SLOTS[:1], row)
        assert rows == [row]
