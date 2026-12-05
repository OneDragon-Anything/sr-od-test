"""未知格双帧确认门的纯逻辑(``cw_identity_obs.confirm_unknown_slots``)。

锁的设计约定(规则出处 flow/guards.md「认不出的格子如实上报」):第二次的结果只用来定要复核的格子怎么写,
不新增候选格;没有第二帧(历史帧、截图失败)= 没有复核,候选格直接是未知格、读成空的格子照首读写空格。
"""
from __future__ import annotations

import numpy as np
from cv2.typing import MatLike

from sr_od.application.currency_war.kernel.cw_game_state import Unit
from sr_od.application.currency_war.obs.cw_identity_obs import (
    confirm_unknown_slots,
)

_RECOGNIZED = Unit(char_id='刃', star=2)
_FRAME2: MatLike = np.zeros((2, 2, 3), dtype=np.uint8)


def _never_recheck(frame2: MatLike) -> dict[int, tuple[str, Unit | None]]:
    raise AssertionError('没有第二帧时不该调重认')


def test_without_second_frame_candidates_stay_unknown() -> None:
    """第二帧为空(历史帧、截图失败)= 没有复核:候选格全是 unknown,重认不被调用。"""
    out = confirm_unknown_slots(frozenset({2, 5}), frozenset(), _never_recheck, None)

    assert out == {2: ('unknown', None), 5: ('unknown', None)}


def test_without_second_frame_slots_read_empty_stay_empty() -> None:
    """第二帧为空时,表里这一帧读成空的格子是 empty(照首读写空格)。"""
    out = confirm_unknown_slots(frozenset(), frozenset({3}), _never_recheck, None)

    assert out == {3: ('empty', None)}


def test_second_frame_results_pass_through_unchanged() -> None:
    """有第二帧:重认给的结果原样返回,含第二次认出的那个角色对象。"""
    seen: list[MatLike] = []

    def _recheck(frame: MatLike) -> dict[int, tuple[str, Unit | None]]:
        seen.append(frame)
        return {2: ('unit', _RECOGNIZED), 5: ('unknown', None),
                3: ('empty', None)}

    out = confirm_unknown_slots(frozenset({2, 5}), frozenset({3}), _recheck,
                                _FRAME2)

    assert seen[0] is _FRAME2, '重认用的应是调用方传的同一个第二帧'
    assert out == {2: ('unit', _RECOGNIZED), 5: ('unknown', None),
                   3: ('empty', None)}
    assert out[2][1] is _RECOGNIZED


def test_only_requested_slots_are_returned() -> None:
    """只返回要复核的格子:重认多给的格子不进结果(第二次的结果不用来新增候选格)。"""
    def _recheck(_frame: MatLike) -> dict[int, tuple[str, Unit | None]]:
        return {2: ('unknown', None), 7: ('unit', _RECOGNIZED)}

    out = confirm_unknown_slots(frozenset({2}), frozenset(), _recheck, _FRAME2)

    assert out == {2: ('unknown', None)}
