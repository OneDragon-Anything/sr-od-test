from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_approach_door._approach_door_fixtures import (
    _EXPLORE_DOOR_HINT,
    _EXPLORE_NO_DOOR,
    _OTHER,
    _install_fixture_frames,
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


def test_wrong_start_screen_fails_without_moving(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点不是对局探索:有界失败「起点不对」,不动不转。"""
    _require_screens(test_context, [_OTHER])
    fixture_controller.set_phases([{'frame': _OTHER}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点不对' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert fixture_controller.recorded_moves == [], (
        f'起点不对不应走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'起点不对不应转镜头:{fixture_controller.recorded_turns}')


def test_arrives_when_interact_hint_says_door(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """右下角出现交互提示且文字是「随意门」:直接成功收场,不再走动转镜头。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'门口有随意门提示应成功:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_AT_DOOR, (
        f'收场状态应为「已站在随意门正前方」:status={result.status!r}')
    assert fixture_controller.recorded_moves == [], (
        f'已到门口不应再走:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'已到门口不应再转镜头:{fixture_controller.recorded_turns}')


def test_text_only_door_hint_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """键帽模板认不出(后面是深色景物)、但「文本-交互对象」读到「随意门」
    时直接到位成功,不再走路、转镜头。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    monkeypatch.setattr(mod, 'read_area_text', lambda ctx, screen, s, a: '随意门')
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'文字读到随意门应到位成功:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_AT_DOOR, (
        f'收场状态应为「已站在随意门正前方」:status={result.status!r}')
    assert fixture_controller.recorded_moves == [], (
        f'到位后不应走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'到位后不应转镜头:{fixture_controller.recorded_turns}')


def test_right_side_frame_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门右侧站位、提示已出现的实机帧(fixtures door-right-side-prompt):
    键帽命中、「文本-交互对象」真读到「随意门」→ 到位成功,零动作。"""
    _install_fixture_frames(
        test_context, monkeypatch, {'门右侧': 'door-right-side-prompt.webp'})
    fixture_controller.set_phases([{'frame': ('差分宇宙-探索', '门右侧')}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'门右侧帧应到位成功:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_AT_DOOR, (
        f'收场状态应为「已站在随意门正前方」:status={result.status!r}')
    assert fixture_controller.recorded_moves == [], (
        f'到位后不应走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'到位后不应转镜头:{fixture_controller.recorded_turns}')
