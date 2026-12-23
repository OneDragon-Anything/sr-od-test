from __future__ import annotations

import math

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
    ANGLE_DEPTH,
    DoorTarget,
)


def test_against_door_walks_cap_steps_then_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门板框高到占满搜索区(桩门:上下沿贴住搜索区边界,同实机门前正视帧
    door16-at-door-front 的框,框被上下边界截断),画面中心在门板框里:
    不转镜头只往前走,走满 2 步仍无提示就报「门还睡着,或站在门的背面」,
    不再直走、不扫描(门挡人,贴着门板再往前走人不动)。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    monkeypatch.setattr(
        mod, 'find_pink_door',
        lambda ctx, screen: DoorTarget(930, 115, 1050, 790))
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'贴门走满步数应失败:status={result.status!r}'
    assert '贴到门板上' in (result.status or ''), (
        f'失败状态应写明贴到门板上:status={result.status!r}')
    assert '门还睡着' in (result.status or ''), (
        f'失败状态应写明门还睡着或站在背面:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == DivUniApproachDoor.MAX_AGAINST_DOOR_STEPS, (
        f'贴门后应往前走满 {DivUniApproachDoor.MAX_AGAINST_DOOR_STEPS} 步就报失败'
        f'(没有直走):{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'偏差对准时贴门不应转镜头(也没有扫描):{fixture_controller.recorded_turns}')
    assert not any(m[0] in ('a', 'd', 's') for m in fixture_controller.recorded_moves), (
        f'贴门往前走时不应横移后退:{fixture_controller.recorded_moves}')


def test_against_door_cut_frame_far_from_center_turns_to_recenter(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """贴门的框被搜索区边界截住、画面中心离框远(实机同形框:人贴在门板
    侧面,框左截、近边离画面中心超过 120 像素):判人偏在门板侧面,按没被
    截住的边减半个门宽算偏差纠偏转向;转完靠回框近处就只往前走,贴门往前
    走仍以 2 步封顶报失败,失败后镜头转回出发朝向。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    cut_left = DoorTarget(470, 115, 752, 790, cut_left=True)  # 左截:偏差 -495,离框 208
    aligned = DoorTarget(930, 115, 1050, 790)  # 高 675 占满,画面中心在框里
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget:
        calls.append(1)
        return cut_left if len(calls) == 1 else aligned

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'贴门走满步数应失败:status={result.status!r}'
    assert '门还睡着' in (result.status or ''), (
        f'失败状态应写明门还睡着或站在背面:status={result.status!r}')
    expected_turn = math.degrees(math.atan(-495 / ANGLE_DEPTH))
    assert len(fixture_controller.recorded_turns) == 2, (
        f'应只有贴门纠偏转向与收尾转回两笔:{fixture_controller.recorded_turns}')
    assert fixture_controller.recorded_turns[0] == pytest.approx(expected_turn, abs=0.01), (
        f'左截且离框远的框应按右边缘减半宽纠偏转 {expected_turn:.1f} 度:'
        f'{fixture_controller.recorded_turns}')
    assert fixture_controller.recorded_turns[1] == pytest.approx(-expected_turn, abs=0.01), (
        f'失败后镜头应转回出发朝向:{fixture_controller.recorded_turns}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == DivUniApproachDoor.MAX_AGAINST_DOOR_STEPS, (
        f'转向不数贴门步数,之后应走满 {DivUniApproachDoor.MAX_AGAINST_DOOR_STEPS} 步:'
        f'{fixture_controller.recorded_moves}')


def test_walked_past_door_fails_without_blind_or_scan(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """上一轮贴门往前走、之后门板出了画面(找不到门板;门挡人,人没正对门
    时才从门旁边走过去):连续 2 轮报「人走过了门」,不再直走、不扫描,贴门
    步数也不清零。门板还在画面里、画面中心在框近处时不报这一条——那路
    撤贴门标记重新对准走过去(另条测试锁)。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    full = DoorTarget(930, 115, 1050, 790)  # 高 675,占满搜索区(贴门线 574 之上)
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        return full if len(calls) == 1 else None  # 贴门走 1 步,之后门板出画面

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'走过了门应失败:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_PAST_DOOR, (
        f'上一轮往前走,失败状态应为「人走过了门」那条:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 1, (
        f'只有贴门那 1 步,走过头以后不应再直走:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'走过头以后不应扫描转镜头:{fixture_controller.recorded_turns}')
    assert not any(m[0] in ('a', 'd', 's') for m in fixture_controller.recorded_moves), (
        f'走过头以后不应横移后退:{fixture_controller.recorded_moves}')


def test_against_door_half_box_walks_without_turning(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """人物挡住门板、只认到半块:框高占满搜索区、画面中心在框外但离框
    不超过 120 像素(实机醒门贴门帧的同形框,偏差已过对齐容差)——
    不转镜头只往前走,走满 2 步报「门还睡着,或站在门的背面」。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 同实机醒门贴门第一帧的半块框:高 623 占满,画面中心离框近边 42 像素,
    # 框中心偏差 +154(超过对齐容差 60,按偏差就该转;改后不转)
    half = DoorTarget(1002, 115, 1226, 738)
    monkeypatch.setattr(mod, 'find_pink_door', lambda ctx, screen: half)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'贴门走满步数应失败:status={result.status!r}'
    assert '门还睡着' in (result.status or ''), (
        f'失败状态应写明门还睡着或站在背面:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == DivUniApproachDoor.MAX_AGAINST_DOOR_STEPS, (
        f'离框近应只往前走 {DivUniApproachDoor.MAX_AGAINST_DOOR_STEPS} 步:'
        f'{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'画面中心贴着门板框时不应转镜头(贴门转不动门板):'
        f'{fixture_controller.recorded_turns}')


def test_beside_door_turn_lost_reports_beside_not_past(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """上一轮纠偏转的是镜头、之后看不到门板:人没走,门板不会自己出画面,
    报「人偏在门板侧面,没停在门板正面」,不是「人走过了门」。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 同实机第二次失败贴门第一帧的框:高 675 占满,画面中心离框左缘
    # 201 像素(偏在门板侧面),偏差 +331 → 纠偏转 18.6 度
    far = DoorTarget(1161, 115, 1421, 790)
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        return far if len(calls) == 1 else None

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'人偏在门板侧面应有界失败:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_BESIDE_DOOR, (
        f'上一轮转的是镜头,应报「人偏在门板侧面」:status={result.status!r}')
    expected_turn = math.degrees(math.atan(331 / ANGLE_DEPTH))
    assert fixture_controller.recorded_turns[0] == pytest.approx(expected_turn, abs=0.01), (
        f'离框远应先纠偏转 {expected_turn:.1f} 度:{fixture_controller.recorded_turns}')
    assert fixture_controller.recorded_turns[-1] == pytest.approx(-expected_turn, abs=0.01), (
        f'失败后镜头应转回出发朝向:{fixture_controller.recorded_turns}')
    assert not any(m[0] == 'w' for m in fixture_controller.recorded_moves), (
        f'纠偏转向以后人不应再走动:{fixture_controller.recorded_moves}')


def test_beside_door_stops_when_turns_not_closing(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """人偏在门板侧面、纠偏转向转不近(画面中心到框的距离连续 2 轮没缩短
    到两成以上):停手报「人偏在门板侧面」,不让它一直转下去(实机第二次
    失败的同形序列:转 18.6 度后距离 201→302,反而更远);失败出口就近要转
    的角超过一次转向上限,分两轮转回出发朝向。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    far1 = DoorTarget(1161, 115, 1421, 790)  # 离框 201,偏差 +331 → 转 18.6 度
    far2 = DoorTarget(1262, 115, 1640, 790, cut_right=True)  # 离框 302,偏差 +589
    boxes = [far1, far2, far2]
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        return boxes[min(len(calls), len(boxes)) - 1]

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'转不近应有界失败:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_BESIDE_DOOR, (
        f'转不近应报「人偏在门板侧面」:status={result.status!r}')
    turn1 = math.degrees(math.atan(331 / ANGLE_DEPTH))
    turn2 = math.degrees(math.atan(589 / ANGLE_DEPTH))
    assert fixture_controller.recorded_turns[:2] == [
        pytest.approx(turn1, abs=0.01), pytest.approx(turn2, abs=0.01)], (
        f'应按偏差纠偏转两轮后停手:{fixture_controller.recorded_turns}')
    # 失败出口就近转回出发朝向要转 -(turn1+turn2) ≈ -49.5 度,超过一次转向
    # 上限,分两轮(-45、剩下的角)转完才报失败
    assert len(fixture_controller.recorded_turns) == 4, (
        f'第 3、4 笔应是失败出口分两轮转回出发朝向:{fixture_controller.recorded_turns}')
    assert fixture_controller.recorded_turns[2] == pytest.approx(
        -DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01), (
        f'要转的角超上限应只转上限:{fixture_controller.recorded_turns}')
    assert fixture_controller.recorded_turns[3] == pytest.approx(
        -(turn1 + turn2) + DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01), (
        f'下一轮应接着转完剩下的角:{fixture_controller.recorded_turns}')
    assert not any(m[0] == 'w' for m in fixture_controller.recorded_moves), (
        f'转不近的全程人不应走动:{fixture_controller.recorded_moves}')


def test_near_door_box_short_with_center_inside_releases_marker(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """贴过门、纠偏转一下以后门板框不占满高度、但画面中心在框里:不是走过
    了门(走过了门门板不可能还在画面正中),撤贴门标记按没贴过门的走法
    重新对准走过去,不报「人偏在门板侧面」也不报「人走过了门」
    (实机:纠偏转完框正对画面中心,往前一两步提示就该出)。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    full = DoorTarget(930, 115, 1050, 790)  # 高 675,占满搜索区(贴门线 574 之上)
    short = DoorTarget(930, 115, 1050, 600)  # 高 485,不占满;画面中心 960 在框里
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        return full if len(calls) == 1 else short  # 贴门 1 步,之后框不再占满

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR, _EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_NO_DOOR, 'exit': ('on_polls', 4)},
        {'frame': _EXPLORE_DOOR_HINT},
    ])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'撤标记重新对准应走到提示出现:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_AT_DOOR, (
        f'收场状态应为「已站在随意门正前方」:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 2, (
        f'应是贴门 1 步加撤标记后重新对准走 1 步:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'画面中心在框里,不应转镜头(撤标记后按没贴过门的走法直接走):'
        f'{fixture_controller.recorded_turns}')
    assert not any(m[0] in ('a', 'd', 's') for m in fixture_controller.recorded_moves), (
        f'重新对准走过去不应横移后退:{fixture_controller.recorded_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_released_marker_steps_capped_fail_asleep(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """贴门→撤标记→走一步→又贴上门:撤标记后的往前走也计入贴门步数,
    重新贴上门走满 2 步仍无提示,按「门还睡着,或站在门的背面」封顶失败,
    不让「贴门→撤标记→走一步」一直切下去。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    full = DoorTarget(930, 115, 1050, 790)  # 高 675,占满搜索区
    short = DoorTarget(930, 115, 1050, 600)  # 高 485,不占满;画面中心在框里
    boxes = [full, short, short, full]  # 贴门走 1 步 → 撤标记 → 走 1 步 → 又贴上
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget:
        calls.append(1)
        return boxes[min(len(calls), len(boxes)) - 1]

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'贴门步数封顶应失败:status={result.status!r}'
    assert '贴到门板上' in (result.status or ''), (
        f'失败状态应写明贴到门板上:status={result.status!r}')
    assert '门还睡着' in (result.status or ''), (
        f'失败状态应写明门还睡着或站在背面:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 2, (
        f'应只有贴门 1 步加撤标记后的 1 步就封顶:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'画面中心一直在框里,不应转镜头:{fixture_controller.recorded_turns}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
