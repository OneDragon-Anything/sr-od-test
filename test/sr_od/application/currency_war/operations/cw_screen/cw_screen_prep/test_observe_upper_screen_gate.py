"""备战决策环入口观察的画面门测试(``CwScreenPrep._observe`` / ``_upper_screen_of``)。

锁的真实故障:打完一场战斗,主循环认出备战画面派出备战决策环;几秒后入口重观察取帧时,
战后延迟弹出的「请选择投资策略」浮层已经盖住备战,在它上面读棋盘读到空板,
对账把场上账清空并触发对账失配停机。

锁的约定:入口 heavy 观察那一帧认出是压在备战上的上层画面 → 不读棋盘、不写状态,
记下画面名交由观察 node 返回外循环;认不出上层画面(含认不出的过渡帧)→ 照旧读。
存档帧 = 测试仓 ``screens/货币战争-投资策略/``。
"""
from __future__ import annotations

import numpy as np
import pytest
from test.conftest import SrTestContext

import sr_od.application.currency_war.operations.cw_screen.cw_screen_prep as mod
from one_dragon.base.screen import screen_utils
from sr_od.application.currency_war.kernel.cw_obs_core import UPPER_SCREENS

_FRAME = np.zeros((10, 10, 3), dtype=np.uint8)
_INVEST = '货币战争-投资策略'


def _observe(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
             matched: str | None) -> tuple[list, mod.CwScreenPrep]:
    """入口 heavy 观察一次;框架画面判定桩成 ``matched``,读棋盘函数换成记录器。
    返回 (读棋盘函数的调用记录, op)。"""
    calls: list = []

    def fake_read(*args, **kwargs):
        calls.append((args, kwargs))
        return mod.PrepObservation(), ['raw']

    monkeypatch.setattr(screen_utils, 'get_match_screen_name', lambda **kw: matched)
    monkeypatch.setattr(mod, 'observe_prep_screen', fake_read)
    op = mod.CwScreenPrep(test_context)
    op._observe(heavy=True, screen=_FRAME)
    return calls, op


def test_frame_on_upper_screen_skips_board_read(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """观察帧认出是投资策略浮层 → 不读棋盘,记下画面名,上一帧晶矿读数不沿用。"""
    assert _INVEST in UPPER_SCREENS
    calls, op = _observe(test_context, monkeypatch, _INVEST)
    assert calls == []
    assert op._observe_upper_screen == _INVEST
    assert op._prev_spheres_raw is None


def test_unrecognized_frame_reads_as_before(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """认不出上层画面的帧 → 照旧读棋盘。"""
    calls, op = _observe(test_context, monkeypatch, None)
    assert len(calls) == 1
    assert op._observe_upper_screen is None
    assert op._prev_spheres_raw == ['raw']


def test_incident_frame_is_recognized_as_upper_screen(test_context: SrTestContext) -> None:
    """停机那一帧(投资策略浮层盖在备战上)用真识别认得出是上层画面。"""
    state = 'bot_prep_race_stop'
    if not test_context.has_screen(_INVEST, state):
        pytest.skip(f'存档截图缺失:screens/{_INVEST}/{state}.webp')
    frame = test_context.load_screen(_INVEST, state).copy()
    assert mod.CwScreenPrep(test_context)._upper_screen_of(frame) == _INVEST
