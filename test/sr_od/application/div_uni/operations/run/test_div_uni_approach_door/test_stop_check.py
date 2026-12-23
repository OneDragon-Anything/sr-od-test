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
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    SCAN_STEP_ANGLE,
)


def test_stop_check_returns_status_op_stops_without_action(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """带 stop_check 回调、第 2 次被调返回一句状态:op 以那句状态成功收场,
    收场那一轮不再有任何动作(只有第 1 轮扫描转的一步镜头),不再走动。"""
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    stop_calls: list[str | None] = []

    def stop_check(screen) -> str | None:
        stop_calls.append(1)
        return '认到攻击框' if len(stop_calls) >= 2 else None

    op = _WatchedDivUniApproachDoor(test_context, stop_check=stop_check)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'回调拦下应成功收场:status={result.status!r}'
    assert result.status == '认到攻击框', (
        f'收场状态应为回调返回的那句:status={result.status!r}')
    assert len(stop_calls) == 2, (
        f'回调应在第 2 轮拦下,之后不再有轮次:{len(stop_calls)}')
    assert fixture_controller.recorded_moves == [], (
        f'拦下前只有第 1 轮的扫描,拦下那轮不应有任何走动:'
        f'{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_facings == [SCAN_STEP_ANGLE], (
        f'拦下前应只有第 1 轮扫描的 30 度转向:{fixture_controller.recorded_facings}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_stop_check_always_none_walks_same_as_without(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """带 stop_check 回调、一直返回 None:与不带回调走完全一样的路——
    扫描每轮被问一次,提示一出现就到位成功。"""
    _require_screens(test_context, [_EXPLORE_NO_DOOR, _EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_NO_DOOR, 'exit': ('on_polls', 4)},
        {'frame': _EXPLORE_DOOR_HINT},
    ])
    stop_calls: list[str | None] = []

    def stop_check(screen) -> str | None:
        stop_calls.append(None)
        return None

    op = _WatchedDivUniApproachDoor(test_context, stop_check=stop_check)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'回调放行应照常到位:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_AT_DOOR, (
        f'收场状态应为「已站在随意门正前方」:status={result.status!r}')
    # 3 轮扫描各被问一次;到位那一轮(键帽判断命中)不再动身、不再被问
    assert len(stop_calls) == 3, f'回调应只在动身前被调:{len(stop_calls)}'
    assert fixture_controller.recorded_moves == [], (
        f'应与不带回调一样不直走:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_facings == [
        SCAN_STEP_ANGLE * step for step in range(1, 4)], (
        f'应与不带回调一样只扫描 3 步:{fixture_controller.recorded_facings}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_label_overlap_frame_keeps_loop_alive(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """铸造站立体地名牌压住左上角楼层文字的实机帧(fixtures
    explore-label-overlap):左面板两行兜住,is_in_explore 仍判在对局探索,
    循环继续走(动身前回调照常被问),不走「不在对局探索画面」的失败路。"""
    _install_fixture_frames(
        test_context, monkeypatch, {'飘字压楼层': 'explore-label-overlap.webp'})
    fixture_controller.set_phases([
        {'frame': _EXPLORE_NO_DOOR, 'exit': ('on_polls', 2)},
        {'frame': ('差分宇宙-探索', '飘字压楼层')},
    ])
    stop_calls: list[str | None] = []

    def stop_check(screen) -> str | None:
        stop_calls.append('认到攻击框' if len(stop_calls) >= 1 else None)
        return stop_calls[-1]

    op = _WatchedDivUniApproachDoor(test_context, stop_check=stop_check)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'楼层文字被压住时循环应继续:status={result.status!r}'
    assert result.status == '认到攻击框', (
        f'收场状态应为回调返回的那句:status={result.status!r}')
    assert len(stop_calls) == 2, (
        f'回调应在被压帧的那一轮动身前被问(画面判定已通过):{stop_calls}')
    assert fixture_controller.recorded_moves == [], (
        f'被压住前只有第 1 轮扫描,不应有走动:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_facings == [SCAN_STEP_ANGLE], (
        f'被压住前只应有第 1 轮扫描的 30 度转向:{fixture_controller.recorded_facings}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_foreign_screen_fails_after_two_miss_rounds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """画面被非对局探索的窗口盖住(选择下一站帧):楼层文字与左面板两行
    都认不出,照旧连等 2 轮后失败「不在对局探索画面」。"""
    _require_screens(test_context, [_EXPLORE_NO_DOOR, _OTHER])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_NO_DOOR, 'exit': ('on_polls', 2)},
        {'frame': _OTHER},
    ])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'对局外画面应有界失败:status={result.status!r}'
    assert '不在对局探索画面' in (result.status or ''), (
        f'失败状态应写明不在对局探索画面:status={result.status!r}')
    assert fixture_controller.recorded_moves == [], (
        f'盖上前只有第 1 轮扫描,不应有走动:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_facings == [SCAN_STEP_ANGLE, 0.0], (
        f'盖上前只应有第 1 轮扫描的 30 度转向,失败时转回出发朝向:'
        f'{fixture_controller.recorded_facings}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
