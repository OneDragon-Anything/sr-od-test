from __future__ import annotations

import math

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_approach_door._approach_door_fixtures import (
    _EXPLORE_AFTER_FIGHT,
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
    SCAN_STEP_ANGLE,
    DoorTarget,
)


def test_scan_steps_arrive_when_hint_appears(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """画面里认不出门板(事件站):先往一个方向每步 30 度转镜头扫描,扫描中
    提示一出现就到位成功,不直走(看不到门板先扫描,不再先盲走)。"""
    _require_screens(test_context, [_EXPLORE_NO_DOOR, _EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_NO_DOOR, 'exit': ('on_polls', 4)},
        {'frame': _EXPLORE_DOOR_HINT},
    ])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'扫描后出提示应成功:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_AT_DOOR, (
        f'收场状态应为「已站在随意门正前方」:status={result.status!r}')
    assert fixture_controller.recorded_moves == [], (
        f'扫描期间不应直走:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_facings == [
        SCAN_STEP_ANGLE * step for step in range(1, 4)], (
        f'提示出现前应每步转 30 度扫描 3 步:{fixture_controller.recorded_facings}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_scan_then_blind_walk_fails_and_turns_back(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """画面里一直认不出门板也没出提示(事件站):先往一个方向每步 30 度转一圈
    (11 步),扫满一圈没看到再按当前朝向直走满 10 步,仍没有就回到扫描封顶,
    失败「转了一圈没看到随意门」;失败时就近转回出发朝向(累计朝向归零)。"""
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'转一圈没看到门应失败:status={result.status!r}'
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'失败状态应写明转了一圈:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == DivUniApproachDoor.MAX_BLIND_STEPS, (
        f'扫描前应先直走 {DivUniApproachDoor.MAX_BLIND_STEPS} 步:{forward_moves}')
    assert all(m[1] == DivUniApproachDoor.FORWARD_STEP_SECONDS for m in forward_moves), (
        f'直走每步应按 {DivUniApproachDoor.FORWARD_STEP_SECONDS} 秒:{forward_moves}')
    # 每步实际转的是「目标方向 − 当前朝向」,都是 30 度;累计朝向序列是
    # 30、60、…、330 度,最后一条是从 330 度就近转回出发朝向(+30 度)
    assert fixture_controller.recorded_facings[:DivUniApproachDoor.MAX_SCAN_STEPS] == [
        SCAN_STEP_ANGLE * step for step in range(1, DivUniApproachDoor.MAX_SCAN_STEPS + 1)
    ], (f'扫描应往一个方向每步 30 度转过 {DivUniApproachDoor.MAX_SCAN_STEPS} 步:'
        f'{fixture_controller.recorded_facings}')
    assert fixture_controller.recorded_facings[-1] % 360 == pytest.approx(0.0), (
        f'失败后镜头应转回出发朝向(累计朝向整圈):{fixture_controller.recorded_facings}')
    assert fixture_controller.recorded_turns[-1] == pytest.approx(SCAN_STEP_ANGLE), (
        f'收尾应从 330 度就近转回出发朝向(+30 度):{fixture_controller.recorded_turns}')
    assert all(turn == pytest.approx(SCAN_STEP_ANGLE) for turn in fixture_controller.recorded_turns), (
        f'扫描每步只该转 30 度,不该一次甩很大角度:{fixture_controller.recorded_turns}')
    assert not any(m[0] in ('a', 'd', 's') for m in fixture_controller.recorded_moves), (
        f'找门过程中不应横移后退:{fixture_controller.recorded_moves}')


def test_aligned_door_walks_then_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """看到已对准的门板:一步步朝它走,提示出现即到位成功;不转镜头、
    不横移(以前门板够宽会转去换站位,现在只看 F 提示出没出)。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 已对准的门板:偏差 +30(容差 60 内)、竖长
    monkeypatch.setattr(mod, 'find_pink_door',
                        lambda ctx, screen: DoorTarget(930, 115, 1050, 600))
    _require_screens(test_context, [_EXPLORE_AFTER_FIGHT, _EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_AFTER_FIGHT, 'exit': ('on_polls', 5)},
        {'frame': _EXPLORE_DOOR_HINT},
    ])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'对准门板走到提示出现应成功:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_AT_DOOR, (
        f'收场状态应为「已站在随意门正前方」:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 4, (
        f'提示出现前应朝门板走 4 步:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'门板已对准不应转镜头:{fixture_controller.recorded_turns}')
    assert not any(m[0] in ('a', 'd', 's') for m in fixture_controller.recorded_moves), (
        f'对准门板走路时不应横移后退:{fixture_controller.recorded_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_forward_cap_fails_may_be_back_without_sidestep(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """门板已对准(战后帧真认出门板)但一直不出交互提示:朝它走满 15 步后
    失败「可能在门的背面」;全程不横移、不后退、不转镜头(以前会转去换
    站位,现在贴没贴到只看 F 提示)。"""
    _require_screens(test_context, [_EXPLORE_AFTER_FIGHT])
    fixture_controller.set_phases([{'frame': _EXPLORE_AFTER_FIGHT}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'走满步数没出提示应失败:status={result.status!r}'
    assert '可能在门的背面' in (result.status or ''), (
        f'失败状态应写明可能在门的背面:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == DivUniApproachDoor.MAX_FORWARD_STEPS - 1, (
        f'应走 {DivUniApproachDoor.MAX_FORWARD_STEPS - 1} 步后判失败:'
        f'{len(forward_moves)}')
    assert not any(m[0] in ('a', 'd', 's') for m in fixture_controller.recorded_moves), (
        f'朝门板走时不应横移后退:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'门板已对准不应转镜头:{fixture_controller.recorded_turns}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_sway_guard_walks_instead_of_turning(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门板偏差来回跳(实机:门被窗框竖切两半时取最大块会在两半间摆):
    连续 3 次修正转向与上次相反后不再转,直接往前走一步;偏差恒不对准,
    最终走满 15 步以「可能在门的背面」有界失败。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 左右两半门板:偏差 ±450 像素,永远不对准(|dev| > 60);高度 480 在
    # 贴门线(搜索区高 675 × 0.85 ≈ 574)之下——占满高度的框按贴门判据
    # 直走、不转向,防摆动守的是「高而未满」的门板框
    halves = [DoorTarget(460, 300, 560, 780), DoorTarget(1360, 300, 1460, 780)]
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget:
        calls.append(1)
        return halves[len(calls) % 2]

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_AFTER_FIGHT])
    fixture_controller.set_phases([{'frame': _EXPLORE_AFTER_FIGHT}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 门偏差恒不对准,走路只可能来自「摆动保护不再转」的分支:出现 'w'
    # 即证明防摆动生效;转向条数应少于找门轮次(有被拦)
    assert 'w' in [m[0] for m in fixture_controller.recorded_moves], (
        f'防摆动应改为直接往前走:{fixture_controller.recorded_moves}')
    assert len(fixture_controller.recorded_turns) < len(calls), (
        f'转向条数应少于找门轮次(有被拦):{fixture_controller.recorded_turns}')
    assert not result.success, f'偏差恒不对准应有界失败:status={result.status!r}'
    assert '可能在门的背面' in (result.status or ''), (
        f'失败状态应写明可能在门的背面:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_scan_turn_after_door_lost_capped_per_round(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """扫描计数清零(起点记成当时的累计朝向 120 度)后回到扫描目标要转的
    角超过上限:只转 MAX_SINGLE_TURN_DEG,扫描步数不加,下一轮接着朝同一
    目标转;失败出口就近转回的角也超上限,同样分轮转;全程每次转向都不超上限。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 偏差 -465 的门板 → 对准转角 atan(-465/985) ≈ -25.3 度
    far = DoorTarget(470, 115, 520, 600)
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        n = len(calls)
        return far if n == 5 else None  # 先扫 4 步,第 5 轮看到未对准的门板转过去,之后丢

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'扫满一圈没门应有界失败:status={result.status!r}'
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'分轮转后扫描应走到封顶失败:status={result.status!r}')
    door_turn = math.degrees(math.atan(-465 / ANGLE_DEPTH))
    turns = fixture_controller.recorded_turns
    # 4 步扫描 + 门板转向(累计朝向 120-25.3=94.7,扫描起点 120)+ 清零后回到
    # 目标 150 要转 +55.3,分两轮(+45、+10.3)+ 扫描 2~11 步(10 笔)+ 失败出口
    # 就近要转 -90 度(累计朝向 450≡90),分两轮(-45、-45)
    assert len(turns) == 4 + 1 + 2 + DivUniApproachDoor.MAX_SCAN_STEPS - 1 + 2, (
        f'转向笔数应与分轮转的剧本一致:{turns}')
    assert turns[4] == pytest.approx(door_turn, abs=0.01), (
        f'第 5 笔应是门板对准转向:{turns}')
    assert turns[5] == pytest.approx(DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01), (
        f'要转的角超上限应只转上限({turns[5]:.1f}):{turns}')
    assert turns[6] == pytest.approx(
        SCAN_STEP_ANGLE - door_turn - DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01), (
        f'下一轮应接着朝同一目标转完剩下的角({turns[6]:.1f}):{turns}')
    assert all(abs(t) <= DivUniApproachDoor.MAX_SINGLE_TURN_DEG + 1e-6 for t in turns), (
        f'全程不应有超过上限的转向:{turns}')
    assert turns[-2:] == [pytest.approx(-DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01),
                          pytest.approx(-DivUniApproachDoor.MAX_SINGLE_TURN_DEG, abs=0.01)], (
        f'失败后就近要转 -90 度也超上限,应分两轮转回出发朝向:{turns}')


def test_abandons_target_when_door_bottom_shrinks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """对准目标往前走时门板下沿连续 2 步上缩(实机:粉紫色广告牌越走越往
    画面顶上跑):放弃这个朝向直接接着扫描(不朝它直走),扫描序列从当时的
    朝向起重来;扫描停在任一放弃朝向 20 度以内时,认出的门板一律不算
    (不转向也不追),失败时镜头转回出发朝向。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 偏差 +260 像素 → 对准转角 atan(260/985) ≈ 14.8 度;对准的门板框
    # 930~1050 的中心 990(偏差 +30,在对准容差内),宽 120 竖长。扫描每步
    # 恒转 30 度、屏蔽角 20 度,同一次扫描序列的落点离开放弃朝向至少 30 度:
    # 用两次放弃把扫描起点挪开,后面的扫描步才转得回第一次放弃朝向附近
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        n = len(calls)
        if n == 1:
            return DoorTarget(1090, 115, 1350, 600)  # 偏差 +260,未对准 → 转向
        if n in (2, 3, 4):
            # 已对准,下沿 600 → 530 → 460:连缩 2 步 → 第 1 次放弃朝向(14.8 度)
            return DoorTarget(930, 115, 1050, 600 if n == 2 else (530 if n == 3 else 460))
        if n in (5, 6, 7):
            # 第 1 次放弃后扫描第 1 步落在 44.8 度(离放弃朝向 30 度,屏蔽角
            # 外):对准门板再走,下沿再连缩 2 步 → 第 2 次放弃朝向(44.8 度),
            # 扫描起点挪到 44.8 度
            return DoorTarget(930, 115, 1050, 600 if n == 5 else (530 if n == 6 else 460))
        if n == 18:
            # 扫描第 11 步落在 374.8 度(≡14.8 度,第 1 次放弃朝向):又见
            # 未对准的粉色块,应被屏蔽(不转向、不追,接着扫描到封顶失败)
            return DoorTarget(1090, 115, 1350, 600)
        return None  # 其余轮没看到门板,走扫描

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    align_turn = math.degrees(math.atan(260 / ANGLE_DEPTH))
    turns = fixture_controller.recorded_turns
    # 第 1 次对准转向 + 两次放弃各接一步扫描(+30)+ 第 2 次放弃后的扫描
    # 第 2~11 步(10 笔,每步 +30,最后落在 ≡14.8 度的屏蔽角内)+ 失败时就近
    # 转回出发朝向(-14.8 度);屏蔽角内的门板(n=18)没有引发转向
    assert len(turns) == 1 + 2 + DivUniApproachDoor.MAX_SCAN_STEPS - 1 + 1, (
        f'应只有对准、扫描与收尾转向(屏蔽角内的门板被拦):{turns}')
    assert turns[0] == pytest.approx(align_turn, abs=0.01), f'应对准目标:{turns}'
    assert turns[1] == pytest.approx(SCAN_STEP_ANGLE, abs=0.01), (
        f'第 1 次放弃后应从当时的朝向接着扫描(+30 度):{turns}')
    assert turns[2] == pytest.approx(SCAN_STEP_ANGLE, abs=0.01), (
        f'第 2 次放弃后应从当时的朝向接着扫描(+30 度):{turns}')
    assert turns[-1] == pytest.approx(-align_turn, abs=0.01), (
        f'失败后应从 ≡{align_turn:.1f} 度就近转回出发朝向:{turns}')
    assert fixture_controller.recorded_facings[-1] % 360 == pytest.approx(0.0), (
        f'失败后累计朝向应整圈归零:{fixture_controller.recorded_facings}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 4, (
        f'应只有两次对准门板各走 2 步,放弃以后不朝目标直走:{forward_moves}')
    assert not any(m[0] in ('a', 'd', 's') for m in fixture_controller.recorded_moves), (
        f'放弃目标不应触发横移后退:{fixture_controller.recorded_moves}')
    assert not result.success, f'扫描封顶应有界失败:status={result.status!r}'
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'放弃后的扫描应走到封顶失败:status={result.status!r}')
    assert len(op._abandoned_facings) == 2 and all(
        abs(f - (align_turn + (i * SCAN_STEP_ANGLE))) < 0.1
        for i, f in enumerate(op._abandoned_facings)), (
        f'两次放弃的朝向应记进放弃列表:{op._abandoned_facings}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_same_box_resighted_twice_abandons_facing(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同一个门板框「看到、转过去丢了、又看到」到第 2 遍:不再朝它转,把
    看到它时的朝向记进放弃列表,接着扫描往下走(实机:一个门来回摆了
    30 多遍,每遍的框都是同一个)。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 偏差 +260 的门板 → 对准转角 atan(260/985) ≈ 14.8 度;三次看到的框
    # 四边相差都在容差内,算同一块
    seen = [DoorTarget(1090, 115, 1350, 600),
            DoorTarget(1092, 115, 1352, 600),
            DoorTarget(1091, 116, 1351, 601)]
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        n = len(calls)
        if n in (2, 4, 6):
            return seen[(n // 2) - 1]  # 第 2、4、6 轮看到同一块(中间各丢一轮)
        return None  # 其余轮没看到门板,走扫描

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'放弃后扫满一圈应有界失败:status={result.status!r}'
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'放弃后应接着扫描走到封顶失败:status={result.status!r}')
    door_turn = math.degrees(math.atan(260 / ANGLE_DEPTH))
    door_turn2 = math.degrees(math.atan(262 / ANGLE_DEPTH))
    turns = fixture_controller.recorded_turns
    # 第 1、2 遍照旧朝门转(各 1 笔),放弃后不再朝门转、直接走扫描下一步:
    # 2 笔门板转向 + 2 笔回到扫描目标的补转(各 30-门板转角)+ 放弃后的
    # 扫描第 2 步(+30)+ 第 3~11 步(9 笔)+ 收尾转回(1 笔)
    assert turns[:2] == [pytest.approx(SCAN_STEP_ANGLE, abs=0.01),
                         pytest.approx(door_turn, abs=0.01)], (
        f'第 1 遍应先扫描 30 度、再朝门转:{turns}')
    assert turns[2] == pytest.approx(SCAN_STEP_ANGLE - door_turn, abs=0.01), (
        f'丢以后应从扫描起点(30 度)接着转回扫描目标({SCAN_STEP_ANGLE - door_turn:.1f}):{turns}')
    assert turns[3] == pytest.approx(door_turn2, abs=0.01), (
        f'第 2 遍重见应照旧朝门转:{turns}')
    assert turns[4] == pytest.approx(SCAN_STEP_ANGLE - door_turn2, abs=0.01), (
        f'又丢应再从扫描起点接着转回扫描目标({SCAN_STEP_ANGLE - door_turn2:.1f}):{turns}')
    assert turns[5] == pytest.approx(SCAN_STEP_ANGLE, abs=0.01), (
        f'放弃后应接着扫描(+30 度),不再朝门转({door_turn:.1f}):{turns}')
    assert len(turns) == 6 + (DivUniApproachDoor.MAX_SCAN_STEPS - 2) + 1, (
        f'放弃后应只有扫描步与收尾转回:{turns}')
    # 放弃时的累计朝向:第 2 遍重见的扫描起点(60 度)+门板转向与补转(合计 30 度)
    assert any(abs(f - 3 * SCAN_STEP_ANGLE) < 0.1 for f in op._abandoned_facings), (
        f'放弃的朝向应记进放弃列表:{op._abandoned_facings}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == DivUniApproachDoor.MAX_BLIND_STEPS, (
        f'放弃后不应朝它直走,只有扫满一圈后的盲走 {DivUniApproachDoor.MAX_BLIND_STEPS} 步:'
        f'{fixture_controller.recorded_moves}')


def test_scan_restarts_from_current_facing_after_reset(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """看到门板(有进展)时扫描计数清零、扫描起点记成当时的累计朝向:
    累计朝向已经转过一圈(约 361 度)时,下一步扫描的转向是正的 30 度,
    不是倒转回出发朝向的绝对刻度 30 度(那要倒转三百多度、分七八轮)。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 偏差 +599 的门板 → 对准转角 atan(599/985) ≈ +31.3 度;高 485 不占满搜索区
    far = DoorTarget(1439, 115, 1679, 600)
    # 偏差 +30 的已对准门板(与 far 不同的框),看到它时扫描计数清零
    aligned = DoorTarget(930, 115, 1050, 600)
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        n = len(calls)
        if n == 12:
            return far  # 扫满 11 步(累计朝向 330 度)后看到未对准的门板,转过去
        if n == 13:
            return aligned  # 对准门板:扫描计数清零(起点记 ≈361.3 度),往前走一步
        return None  # 之后没看到门板,从扫描起点接着扫

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'扫满一圈没门应有界失败:status={result.status!r}'
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'重来后的扫描应走到封顶失败:status={result.status!r}')
    door_turn = math.degrees(math.atan(599 / ANGLE_DEPTH))
    turns = fixture_controller.recorded_turns
    # 11 步扫描 + 门板对准转向 + 清零后的 11 步扫描(每步 +30)+ 失败时就近转回
    assert len(turns) == DivUniApproachDoor.MAX_SCAN_STEPS + 1 + DivUniApproachDoor.MAX_SCAN_STEPS + 1, (
        f'转向笔数应与扫描重来的剧本一致:{turns}')
    assert turns[DivUniApproachDoor.MAX_SCAN_STEPS] == pytest.approx(door_turn, abs=0.01), (
        f'第 {DivUniApproachDoor.MAX_SCAN_STEPS + 1} 笔应是门板对准转向:{turns}')
    assert turns[DivUniApproachDoor.MAX_SCAN_STEPS + 1] == pytest.approx(
        SCAN_STEP_ANGLE, abs=0.01), (
        f'扫描计数清零后下一步应朝正方向转 30 度({turns[DivUniApproachDoor.MAX_SCAN_STEPS + 1]:.1f}),'
        f'不倒转回出发朝向的绝对刻度:{turns}')
    assert all(abs(t) <= DivUniApproachDoor.MAX_SINGLE_TURN_DEG + 1e-6 for t in turns), (
        f'全程不应有超过上限的转向:{turns}')
    assert op._scan_origin == pytest.approx(
        DivUniApproachDoor.MAX_SCAN_STEPS * SCAN_STEP_ANGLE + door_turn, abs=0.01), (
        f'扫描起点应记成清零时的累计朝向(≈361.3 度):{op._scan_origin}')
    assert fixture_controller.recorded_facings[-1] % 360 == pytest.approx(0.0), (
        f'失败后累计朝向应整圈归零:{fixture_controller.recorded_facings}')


def test_abandoned_facing_compared_within_one_circle(
    test_context: SrTestContext,
) -> None:
    """放弃过的朝向按一圈以内比(同失败出口就近转回的算法):记的是
    357 度、当前累计朝向 717 度(同一个实际朝向,数值差 360)时判成
    「在放弃过的朝向里」;差超出屏蔽角的照旧不算。"""
    op = _WatchedDivUniApproachDoor(test_context)

    op._abandoned_facings = [357.0]
    assert op._is_facings_abandoned(717.0), (
        '717 度与 357 度是同一个实际朝向,应判在放弃过的朝向里')
    assert not op._is_facings_abandoned(747.0), (
        '747 度(≡27 度)与 357 度差 30 度,超出屏蔽角,不应判在放弃过的朝向里')
    op._abandoned_facings = [3.0]
    assert op._is_facings_abandoned(717.0), (
        '717 度(≡357 度)与 3 度隔 0 度线只差 6 度,应判在放弃过的朝向里')
