"""DivUniApproachDoor(差分宇宙走到随意门前)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
与颜色找门(提示-交互键模板 / 文本-交互对象 / 区域-场景可寻)。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-15.md,
实机验证后修改 S6):
- 起点只认对局探索,其它画面有界失败,不动;
- 「文本-交互对象」读到「随意门」才算到,成功收场;
- 没有提示时按颜色加竖长形状找门板:看不到门按扫描序列转一圈(12 步)失败;
- 门板框宽不小于 400(贴着门)还不出提示:不按门板中心算偏差,直接换站位
  (后退+横移),换满 3 次仍不出提示失败「贴着随意门了但不出交互提示」,
  最后看到的别的提示文字带在状态里;
- 往前走时门板下沿连续 2 步上缩(对准的是高处的东西):放弃这个朝向接着
  扫描,扫描停在与放弃朝向差 20 度以内时认出的门板一律不算。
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


def test_repositions_then_fails_when_no_prompt(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """门板已对准但一直不出交互提示:先连续走 15 步,再换站位(后退+横移),
    换满 3 次仍不出提示,失败「贴着随意门了但不出交互提示」(实机验证后
    修改 S6:只写事实,不猜门没醒)。"""
    _require_screens(test_context, [_EXPLORE_AFTER_FIGHT])
    fixture_controller.set_phases([{'frame': _EXPLORE_AFTER_FIGHT}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'一直不出提示应有界失败:status={result.status!r}'
    assert '贴着随意门了但不出交互提示' in (result.status or ''), (
        f'失败状态应写明贴门无提示:status={result.status!r}')
    assert '门可能没醒' not in (result.status or ''), (
        f'失败状态不应再猜门没醒:status={result.status!r}')
    # 4 轮站位各走 MAX_FORWARD_STEPS-1 步(第 15 步触发换站位、不再走)
    expected_walks = (DivUniApproachDoor.MAX_REPOSITIONS + 1)
    expected_walks *= DivUniApproachDoor.MAX_FORWARD_STEPS - 1
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == expected_walks, (
        f'应走 {expected_walks} 步后换站位:实际 {len(forward_moves)}')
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


def _install_fixture_frames(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    frames: dict[str, str],
) -> None:
    """让 ``load_screen`` 能按 state 名读 fixtures/div_uni 下的第六轮整帧。"""
    from pathlib import Path

    from one_dragon.utils import cv2_utils

    real_load = test_context.load_screen
    base = Path(__file__).resolve().parent
    fixtures_dir: Path | None = None
    for _ in range(8):
        cand = base / 'fixtures' / 'div_uni'
        if cand.is_dir():
            fixtures_dir = cand
            break
        base = base.parent
    if fixtures_dir is None:
        pytest.skip('未找到 fixtures/div_uni 目录')

    def fake_load(screen_name: str, state: str):
        if state in frames:
            path = fixtures_dir / frames[state]
            if not path.exists():
                pytest.skip(f'fixture 缺失:fixtures/div_uni/{frames[state]}')
            return cv2_utils.read_image(str(path))
        return real_load(screen_name, state)

    monkeypatch.setattr(test_context, 'load_screen', fake_load)


def test_right_side_frame_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门右侧站位、提示已出现的实机帧(fixtures door-right-side-prompt,
    实机验证后修改 S6):键帽命中、「文本-交互对象」真读到「随意门」→
    到位成功,零动作。"""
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


def test_wide_pressed_door_repositions_without_turning(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """贴着门(门板框宽不小于 400)还不出「随意门」提示(实机:门板占满画面
    时中心估不准、横跳收敛不了):不转镜头、不往前走,直接换站位;换满
    3 次失败「贴着随意门了但不出交互提示」(实机验证后修改 S6)。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod
    from sr_od.application.div_uni.operations.run.div_uni_run_utils import DoorTarget

    # 事件站贴门的实机形态:宽 567、下沿顶到搜索区域下限附近
    monkeypatch.setattr(mod, 'find_pink_door',
                        lambda ctx, screen: DoorTarget(470, 115, 1037, 715))
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'贴门换满站位应有界失败:status={result.status!r}'
    assert '贴着随意门了但不出交互提示' in (result.status or ''), (
        f'失败状态应写明贴门无提示:status={result.status!r}')
    assert '门可能没醒' not in (result.status or ''), (
        f'失败状态不应再猜门没醒:status={result.status!r}')
    assert fixture_controller.recorded_turns == [], (
        f'贴着门不应转镜头:{fixture_controller.recorded_turns}')
    assert 'w' not in [m[0] for m in fixture_controller.recorded_moves], (
        f'贴着门不应往前走:{fixture_controller.recorded_moves}')
    back_moves = [m for m in fixture_controller.recorded_moves if m[0] == 's']
    side_moves = [m for m in fixture_controller.recorded_moves if m[0] in ('a', 'd')]
    assert len(back_moves) == DivUniApproachDoor.MAX_REPOSITIONS, (
        f'应换满 {DivUniApproachDoor.MAX_REPOSITIONS} 次站位:{back_moves}')
    assert len(side_moves) == DivUniApproachDoor.MAX_REPOSITIONS, (
        f'每次换站位应横移:{side_moves}')


def test_reposition_fail_carries_last_hint_text(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """最后看到的、不是随意门的提示文字记下来,贴门换满失败时带在状态里
    (实机:事件站让开「事件」提示后一直无提示,失败要能分辨门没醒的原因;
    实机验证后修改 S6)。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod
    from sr_od.application.div_uni.operations.run.div_uni_run_utils import DoorTarget

    monkeypatch.setattr(mod, 'find_pink_door',
                        lambda ctx, screen: DoorTarget(470, 115, 1037, 715))
    monkeypatch.setattr(mod, 'read_area_text', lambda ctx, screen, s, a: '调查')
    # 第 1 轮在键帽帧上读到「调查」(记文字、横移让开),推进到无提示帧后
    # 贴门循环换站位;起点判定节点也截一次图,故推进计数含它
    _require_screens(test_context, [_EXPLORE_DOOR_HINT, _EXPLORE_NO_DOOR])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT, 'exit': ('on_polls', 2)},
        {'frame': _EXPLORE_NO_DOOR},
    ])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'贴门换满站位应有界失败:status={result.status!r}'
    assert '贴着随意门了但不出交互提示' in (result.status or ''), (
        f'失败状态应写明贴门无提示:status={result.status!r}')
    assert '(最后看到的提示是「调查」)' in (result.status or ''), (
        f'失败状态应带上最后看到的提示文字:status={result.status!r}')
    sidestep_moves = [m for m in fixture_controller.recorded_moves
                      if m[0] in ('a', 'd')][:1]
    assert sidestep_moves, f'应先横移让开别的交互点:{fixture_controller.recorded_moves}'


def test_abandons_target_when_door_bottom_shrinks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """对准目标往前走时门板下沿连续 2 步上缩(实机:粉紫色广告牌越走越往
    画面顶上跑,实机验证后修改 S6):放弃这个朝向接着扫描;扫描停在与放弃
    朝向差 20 度以内时,认出的门板一律不算。"""
    import math

    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod
    from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
        ANGLE_DEPTH,
        DoorTarget,
    )

    # 偏差 +260 像素 → 对准转角 atan(260/985) ≈ 14.8 度,使扫描第 1 步(+30)
    # 落在放弃朝向的 20 度屏蔽角内;门板框 930~1050 的中心 990(偏差 +30,
    # 在对准容差内),宽 120 竖长、不触发贴门判据
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        n = len(calls)
        if n == 1:
            return DoorTarget(1090, 115, 1350, 600)  # 偏差 +260,未对准 → 转向
        if n == 2:
            return DoorTarget(930, 115, 1050, 600)  # 已对准,下沿 600 → 走 1 步
        if n == 3:
            return DoorTarget(930, 115, 1050, 530)  # 下沿缩 70 → 连缩第 1 步
        if n == 4:
            return DoorTarget(930, 115, 1050, 460)  # 再缩 70 → 放弃朝向
        if n == 5:
            return DoorTarget(930, 115, 1050, 600)  # 扫描 +30 处又见粉色块 → 应被屏蔽
        return None  # 之后扫描再无门板,直到转满一圈

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    align_turn = math.degrees(math.atan(260 / ANGLE_DEPTH))
    turns = fixture_controller.recorded_turns
    # 1 次对准转向 + 12 步扫描转向;第 5 次看到的门板在屏蔽角内,没有引发
    # 对准转向或前进
    assert len(turns) == 1 + DivUniApproachDoor.MAX_SCAN_STEPS, (
        f'应只有对准与扫描转向(第 5 次门板被屏蔽):{turns}')
    assert turns[0] == pytest.approx(align_turn, abs=0.01), f'应对准目标:{turns}'
    assert turns[1] == pytest.approx(30 - align_turn, abs=0.01), (
        f'放弃后应从扫描序列第 1 步继续:{turns}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 2, (
        f'放弃前应只走过 2 步(第 5 次门板不应被追):{forward_moves}')
    assert not any(m[0] == 's' for m in fixture_controller.recorded_moves), (
        f'放弃目标不应触发换站位:{fixture_controller.recorded_moves}')
    assert not result.success, f'扫描封顶应有界失败:status={result.status!r}'
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'放弃后的扫描应走到封顶失败:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
