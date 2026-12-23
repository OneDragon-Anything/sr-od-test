from __future__ import annotations

import math

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_approach_door._approach_door_fixtures import (
    _EXPLORE_NO_DOOR,
    _require_screens,
    _run_execute,
    _WatchedDivUniApproachDoor,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_approach_door._approach_door_fixtures import (
    fixture_controller as fixture_controller,
)

from sr_od.application.div_uni.operations.run.div_uni_approach_door import (
    DivUniApproachDoor,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    ANGLE_DEPTH,
    DoorTarget,
)


def test_fail_turn_back_capped_per_round(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """失败出口把镜头转回出发朝向:就近要转的角超过一次转向上限时分轮转,
    每一轮调 turn_by_angle 的绝对值都不超过上限;前三轮等待、转完才报最初
    的失败状态;存图只在失败出口做一次;续转的几轮不计入走到门前的总轮数。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 7 个不同的未对准门板(画面中心恒 433、宽各差 70,偏差都是 -527):
    # 每轮对准转 atan(-527/985) ≈ -28.2 度,累计朝向 ≈ -197.1 度;之后同一
    # 个已对准的门板,往前走满 15 步报「可能在门的背面」
    misaligned = [DoorTarget(433 - (240 + 70 * k) // 2, 115,
                             433 + (240 + 70 * k) // 2, 600) for k in range(7)]
    aligned = DoorTarget(930, 115, 1050, 600)
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget:
        calls.append(1)
        n = len(calls)
        return misaligned[n - 1] if n <= 7 else aligned

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]
    save_calls: list[str] = []

    def fake_save(prefix: str | None = None) -> str:
        save_calls.append(prefix or '')
        return '随意门失败_测试'

    monkeypatch.setattr(op, 'save_screenshot', fake_save)

    result = _run_execute(test_context, op)

    assert not result.success, f'走满步数没出提示应失败:status={result.status!r}'
    assert '可能在门的背面' in (result.status or ''), (
        f'失败状态应是最初那条失败状态:status={result.status!r}')
    door_turn = math.degrees(math.atan(-527 / ANGLE_DEPTH))
    expected_facing = 7 * door_turn  # ≈ -197.1 度
    turn_back = -((expected_facing + 180.0) % 360.0 - 180.0)  # ≈ -162.9 度
    turns = fixture_controller.recorded_turns
    # 7 笔对准转向 + 失败出口分 4 轮(-45、-45、-45、-27.9)转回出发朝向
    assert turns[:7] == [pytest.approx(door_turn, abs=0.01)] * 7, (
        f'前 7 笔应是各轮的门板对准转向:{turns}')
    assert turns[7:] == [
        pytest.approx(-DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01),
        pytest.approx(-DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01),
        pytest.approx(-DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01),
        pytest.approx(turn_back + 3 * DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01),
    ], (f'失败出口应分 4 轮转回出发朝向({turn_back:.1f} 度,每轮不超上限):{turns}')
    assert all(abs(t) <= DivUniApproachDoor.MAX_SINGLE_TURN_DEG + 1e-6 for t in turns), (
        f'全程不应有超过上限的转向:{turns}')
    assert len(save_calls) == 1, f'失败出口只应存一次图:{save_calls}'
    # 续转的 3 轮不进总轮数:7 轮对准 + 14 步往前走 + 触发失败的 1 轮
    assert op._walk_rounds == 7 + (DivUniApproachDoor.MAX_FORWARD_STEPS - 1) + 1, (
        f'续转的几轮不应计入走到门前的总轮数:{op._walk_rounds}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == DivUniApproachDoor.MAX_FORWARD_STEPS - 1, (
        f'应走 {DivUniApproachDoor.MAX_FORWARD_STEPS - 1} 步后判失败:{forward_moves}')
