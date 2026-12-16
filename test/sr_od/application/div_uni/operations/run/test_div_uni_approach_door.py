"""DivUniApproachDoor(差分宇宙走到随意门前)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
与颜色找门(提示-交互键模板 / 文本-交互对象 / 区域-场景可寻)。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-15.md):
- 起点只认对局探索,其它画面有界失败,不动;
- 右下角出现交互提示且文字是「随意门」才算到,成功收场;
- 没有提示时按颜色找门板:看不到门按扫描序列转一圈(12 步)失败;
- 门已对准、连续走了 15 步还不出提示:换站位(后退+横移),换满 3 次
  仍不出提示失败「门可能没醒」。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.div_uni.operations.run.div_uni_approach_door import (
    DivUniApproachDoor,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    scan_turn_angle,
)

_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_EXPLORE_AFTER_FIGHT: tuple[str, str] = ('差分宇宙-探索', '战后')
_EXPLORE_NO_DOOR: tuple[str, str] = ('差分宇宙-探索', '事件站')
_OTHER: tuple[str, str] = ('差分宇宙-选择下一站', '未选')


class _WatchedDivUniApproachDoor(WatchdogOperationMixin, DivUniApproachDoor):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 160

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniApproachDoor.__init__(self, ctx)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


@pytest.fixture()
def fixture_controller(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> FixtureController:
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(ctrl, 'mouse_move', lambda pos: None, raising=False)
    return ctrl


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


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


def test_scan_full_circle_fails_when_no_door_seen(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """画面里没有门板(事件站):按扫描序列转一圈(12 步、12 个方向都看过)
    失败「转了一圈没看到随意门」,全程不走路。"""
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'转一圈没看到门应失败:status={result.status!r}'
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'失败状态应写明转了一圈:status={result.status!r}')
    # 每步实际转的是「目标方向 − 当前朝向」,累计朝向序列应正好扫过左右
    # 各 180 度的 12 个方向(实机验证后修改 R1)
    assert fixture_controller.recorded_facings == [
        scan_turn_angle(step) for step in range(1, DivUniApproachDoor.MAX_SCAN_STEPS + 1)
    ], (f'扫描应按序列转到 {DivUniApproachDoor.MAX_SCAN_STEPS} 个方向:'
        f'{fixture_controller.recorded_facings}')
    assert fixture_controller.recorded_moves == [], (
        f'没看到门时不应走路:{fixture_controller.recorded_moves}')


def test_sway_guard_walks_instead_of_turning(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门板偏差来回跳(实机:门被窗框竖切两半时取最大块会在两半间摆):
    连续 3 次修正转向与上次相反后不再转,直接往前走一步;偏差恒不对准,
    最终有界失败。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod
    from sr_od.application.div_uni.operations.run.div_uni_run_utils import DoorTarget

    # 左右两半门板:偏差 ±450 像素,永远不对准(|dev| > 60)
    halves = [DoorTarget(460, 300, 560, 900), DoorTarget(1360, 300, 1460, 900)]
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
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_repositions_then_fails_when_door_not_awake(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """门板已对准但一直不出交互提示:先连续走 15 步,再换站位(后退+横移),
    换满 3 次仍不出提示,失败「门可能没醒」(敌人没打完时门不醒,先回去打)。"""
    _require_screens(test_context, [_EXPLORE_AFTER_FIGHT])
    fixture_controller.set_phases([{'frame': _EXPLORE_AFTER_FIGHT}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'门没醒应有界失败:status={result.status!r}'
    assert '门可能没醒' in (result.status or ''), (
        f'失败状态应写明门没醒:status={result.status!r}')
    # 4 轮站位各走 MAX_FORWARD_STEPS-1 步(第 15 步触发换站位、不再走)
    expected_walks = (DivUniApproachDoor.MAX_REPOSITIONS + 1)
    expected_walks *= DivUniApproachDoor.MAX_FORWARD_STEPS - 1
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == expected_walks, (
        f'应走 {expected_walks} 步后判门没醒:实际 {len(forward_moves)}')
    # 每次换站位 = 后退一步 + 横移一步,共换满 MAX_REPOSITIONS 次
    back_moves = [m for m in fixture_controller.recorded_moves if m[0] == 's']
    side_moves = [m for m in fixture_controller.recorded_moves if m[0] in ('a', 'd')]
    assert len(back_moves) == DivUniApproachDoor.MAX_REPOSITIONS, (
        f'应后退 {DivUniApproachDoor.MAX_REPOSITIONS} 次:{back_moves}')
    assert len(side_moves) == DivUniApproachDoor.MAX_REPOSITIONS, (
        f'应横移 {DivUniApproachDoor.MAX_REPOSITIONS} 次:{side_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_text_only_door_hint_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """键帽模板认不出(后面是深色景物)、但「文本-交互对象」读到「随意门」
    (实机验证后修改 S3):直接到位成功,不再走路、转镜头。"""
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
