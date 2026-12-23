from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_approach_door._approach_door_fixtures import (
    _EXPLORE_DOOR_HINT,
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
    SCAN_STEP_ANGLE,
)


def test_sidestep_capped_fails_with_seen_text(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """交互提示是别的字(实机见过的「调查」,键帽帧上按实机读数打桩):
    每次先后退、再横移(前两次同方向、第三次换方向,时长随次数加大,
    让开后不再前进),3 次让不开后失败,状态带上看到的字。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    monkeypatch.setattr(mod, 'read_area_text', lambda ctx, screen, s, a: '调查')
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'让不开应失败:status={result.status!r}'
    assert '站到了别的交互点上' in (result.status or ''), (
        f'失败状态应写明站到了别的交互点:status={result.status!r}')
    assert '「调查」' in (result.status or ''), (
        f'失败状态应带上看到的字:status={result.status!r}')
    assert '让不开' in (result.status or ''), (
        f'失败状态应写明让不开:status={result.status!r}')
    back_moves = [m for m in fixture_controller.recorded_moves if m[0] == 's']
    side_moves = [m for m in fixture_controller.recorded_moves if m[0] in ('a', 'd')]
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(back_moves) == DivUniApproachDoor.MAX_SIDESTEPS, (
        f'每次让开应先后退,共 {DivUniApproachDoor.MAX_SIDESTEPS} 次:{back_moves}')
    assert all(m[1] == DivUniApproachDoor.SIDESTEP_BACK_SECONDS for m in back_moves), (
        f'后退应按 {DivUniApproachDoor.SIDESTEP_BACK_SECONDS} 秒:{back_moves}')
    assert [m[0] for m in side_moves] == ['a', 'a', 'd'], (
        f'横移应前两次同方向、第三次换方向:{side_moves}')
    assert ([m[1] for m in side_moves]
            == list(DivUniApproachDoor.SIDESTEP_SIDE_SECONDS)), (
        f'横移应依次按 {DivUniApproachDoor.SIDESTEP_SIDE_SECONDS} 秒:{side_moves}')
    assert forward_moves == [], (
        f'让开以后不应再前进(主循环重新对准门板再走):{forward_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_sidestep_twice_then_door_hint_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """踩到别的交互点两次(「调查」)、第三次让开以后出「随意门」提示:
    以「已站在随意门正前方」成功收场,不再有任何走动。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    readings: list[str] = ['调查', '调查', '随意门']
    calls: list[int] = []

    def stub_read(ctx, screen, s, a) -> str:
        idx = min(len(readings) - 1, len(calls))
        calls.append(1)
        return readings[idx]

    monkeypatch.setattr(mod, 'read_area_text', stub_read)
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'第三次出随意门提示应成功:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_AT_DOOR, (
        f'收场状态应为「已站在随意门正前方」:status={result.status!r}')
    side_moves = [m for m in fixture_controller.recorded_moves if m[0] in ('a', 'd')]
    assert [m[0] for m in side_moves] == ['a', 'a'], (
        f'两次让开应都往同一方向横移:{side_moves}')
    assert ([m[1] for m in side_moves]
            == list(DivUniApproachDoor.SIDESTEP_SIDE_SECONDS[:2])), (
        f'前两次横移应按 {DivUniApproachDoor.SIDESTEP_SIDE_SECONDS[:2]} 秒:{side_moves}')
    assert not any(m[0] == 'w' for m in fixture_controller.recorded_moves), (
        f'让开以后不应前进:{fixture_controller.recorded_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_sidestep_then_scans_without_blind_walk(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """让开别的交互点以后看不到门板:直接进扫描(不再按当前朝向直走)——
    让开后人退到门的侧面,「朝向正对门」的直走前提不成立
    (实机:让开后连走 10 步没一步看到门板)。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    calls: list[int] = []

    def stub_read(ctx, screen, s, a) -> str:
        calls.append(1)
        return '普通战利品' if len(calls) == 1 else ''

    monkeypatch.setattr(mod, 'read_area_text', stub_read)
    monkeypatch.setattr(mod, 'find_pink_door', lambda ctx, screen: None)
    _require_screens(test_context, [_EXPLORE_DOOR_HINT, _EXPLORE_NO_DOOR])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT, 'exit': ('on_polls', 2)},
        {'frame': _EXPLORE_NO_DOOR},
    ])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'扫描一圈没门应有界失败:status={result.status!r}'
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'让开后应直接扫描并走到封顶失败:status={result.status!r}')
    assert not any(m[0] == 'w' for m in fixture_controller.recorded_moves), (
        f'让开以后不应再直走(直接扫描):{fixture_controller.recorded_moves}')
    back_moves = [m for m in fixture_controller.recorded_moves if m[0] == 's']
    side_moves = [m for m in fixture_controller.recorded_moves if m[0] in ('a', 'd')]
    assert len(back_moves) == 1 and len(side_moves) == 1, (
        f'应只有一次让开(后退+横移):{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_facings[:DivUniApproachDoor.MAX_SCAN_STEPS] == [
        SCAN_STEP_ANGLE * step for step in range(1, DivUniApproachDoor.MAX_SCAN_STEPS + 1)
    ], (f'让开后的下一轮应直接从扫描第 1 步(+30 度)开始:'
        f'{fixture_controller.recorded_facings}')
