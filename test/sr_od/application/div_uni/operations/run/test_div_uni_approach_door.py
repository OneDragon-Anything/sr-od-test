"""DivUniApproachDoor(差分宇宙走到随意门前)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
与颜色找门(提示-交互键模板 / 文本-交互对象 / 区域-场景可寻),个别用例按
现有做法给 ``find_pink_door`` 喂替身。

锁的设计约定:
- 起点只认对局探索,其它画面有界失败,不动;
- 「文本-交互对象」读到「随意门」才算到,成功收场;
- 没有提示时先按当前朝向直走(最多 10 步,每步都看 F 提示),直走满才转镜头
  找门板(往一个方向每步 30 度,11 步转满一圈;每步只转 30 度,不跨过正前方
  甩到另一侧),转满失败「转了一圈没看到随意门」,失败时就近转回出发朝向;
- 看到门板:没对准只转镜头(修正转向连摆 3 次不再转、直接走一步),对准了
  往前走,走满 15 步仍无提示失败「可能在门的背面」,全程不横移;
- 往前走时门板下沿连续 2 步上缩(对准的是高处的东西):放弃这个朝向直接
  接着扫描(不朝它直走),扫描停在与放弃朝向差 20 度以内时认出的门板一律不算;
- 门板框高到占满搜索区(上下被边界截断,中心不能信):不转向只往前走,
  走满 5 步仍无提示失败「门还睡着,或站在门的背面」;没看到门板的轮次
  把贴门步数清零(人离开门又回来时从头数,不让旧计数提前报失败);
- 后退横移让开别的交互点以后不再按当前朝向直走,直接扫描找门板;
- 提示是别的字(如实机见过的「调查」):后退+横移让开(横移时长随次数
  加大,前两次同方向、第三次换方向,让开后不再前进),满 3 次让不开失败;
- 每轮动身前认「还在对局探索」:楼层文字被压住时左面板两行兜住
  (is_in_explore),两样都认不出连等 2 轮失败。
- 传入 stop_check 检查回调:每轮动身(转向/走步/扫描)前调一次(键帽与
  文字判断之后),返回非空即以该状态成功收场、那一轮不再有任何动作;
  一直返回 None 与不传走完全一样的路。
"""

from __future__ import annotations

import math
from collections.abc import Callable

import pytest
from cv2.typing import MatLike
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
    ANGLE_DEPTH,
    SCAN_STEP_ANGLE,
    DoorTarget,
)

_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_EXPLORE_AFTER_FIGHT: tuple[str, str] = ('差分宇宙-探索', '战后')
_EXPLORE_NO_DOOR: tuple[str, str] = ('差分宇宙-探索', '事件站')
_OTHER: tuple[str, str] = ('差分宇宙-选择下一站', '未选')


class _WatchedDivUniApproachDoor(WatchdogOperationMixin, DivUniApproachDoor):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 160

    def __init__(self, ctx: SrTestContext,
                 stop_check: Callable[[MatLike], str | None] | None = None) -> None:
        DivUniApproachDoor.__init__(self, ctx, stop_check=stop_check)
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


def test_blind_walk_arrives_when_hint_appears(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """画面里认不出门板(事件站):先按当前朝向直走,每步都看 F 提示,
    提示一出现就到位成功(从出生点出发的新主路),全程不转镜头。"""
    _require_screens(test_context, [_EXPLORE_NO_DOOR, _EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_NO_DOOR, 'exit': ('on_polls', 4)},
        {'frame': _EXPLORE_DOOR_HINT},
    ])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'直走后出提示应成功:status={result.status!r}'
    assert result.status == DivUniApproachDoor.STATUS_AT_DOOR, (
        f'收场状态应为「已站在随意门正前方」:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 3, (
        f'提示出现前应只直走 3 步:{fixture_controller.recorded_moves}')
    assert all(m[1] == DivUniApproachDoor.FORWARD_STEP_SECONDS for m in forward_moves), (
        f'直走每步应按 {DivUniApproachDoor.FORWARD_STEP_SECONDS} 秒:{forward_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'直走主路不应转镜头:{fixture_controller.recorded_turns}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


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


def test_scan_after_blind_steps_fails_and_turns_back(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """画面里一直认不出门板也没出提示(事件站):先直走满 10 步,再往一个方向
    每步 30 度转一圈(11 步),仍没有就失败「转了一圈没看到随意门」;
    失败时就近转回出发朝向(累计朝向归零)。"""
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


def test_abandons_target_when_door_bottom_shrinks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """对准目标往前走时门板下沿连续 2 步上缩(实机:粉紫色广告牌越走越往
    画面顶上跑):放弃这个朝向直接接着扫描(不朝它直走);扫描停在与放弃
    朝向差 20 度以内时,认出的门板一律不算(不转向也不追),失败时镜头转回
    出发朝向。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    # 偏差 +260 像素 → 对准转角 atan(260/985) ≈ 14.8 度,使扫描第 1 步(+30)
    # 落在放弃朝向的 20 度屏蔽角内;门板框 930~1050 的中心 990(偏差 +30,
    # 在对准容差内),宽 120 竖长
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
            # 第 1 次扫描后的朝向(+30 附近)在放弃朝向的屏蔽角内:
            # 又见未对准的粉色块,应被屏蔽(不转向、不追,继续直走)
            return DoorTarget(1090, 115, 1350, 600)
        return None  # 之后直走满步再扫描,再无门板,直到转满一圈

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    align_turn = math.degrees(math.atan(260 / ANGLE_DEPTH))
    turns = fixture_controller.recorded_turns
    # 第 1 次对准转向 + 放弃后从扫描第 1 步(转到 +30)接着转满一圈的 11 步 +
    # 失败时就近转回出发朝向;第 5 次看到的门板在屏蔽角内,没有引发转向
    assert len(turns) == 2 + DivUniApproachDoor.MAX_SCAN_STEPS, (
        f'应只有对准、扫描与收尾转向(第 5 次门板被屏蔽):{turns}')
    assert turns[0] == pytest.approx(align_turn, abs=0.01), f'应对准目标:{turns}'
    assert turns[1] == pytest.approx(SCAN_STEP_ANGLE - align_turn, abs=0.01), (
        f'放弃后应从扫描第 1 步(转到 +30)继续:{turns}')
    assert turns[2] == pytest.approx(SCAN_STEP_ANGLE, abs=0.01), (
        f'屏蔽角内的门板不应引发转向(第 3 条应是扫描第 2 步的 +30):{turns}')
    assert turns[-1] == pytest.approx(SCAN_STEP_ANGLE, abs=0.01), (
        f'失败后应从 330 度就近转回出发朝向:{turns}')
    assert fixture_controller.recorded_facings[-1] % 360 == pytest.approx(0.0), (
        f'失败后累计朝向应整圈归零:{fixture_controller.recorded_facings}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 2, (
        f'应只有对准目标的 2 步,放弃以后不朝它直走:{forward_moves}')
    assert not any(m[0] in ('a', 'd', 's') for m in fixture_controller.recorded_moves), (
        f'放弃目标不应触发横移后退:{fixture_controller.recorded_moves}')
    assert not result.success, f'扫描封顶应有界失败:status={result.status!r}'
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'放弃后的扫描应走到封顶失败:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_stop_check_returns_status_op_stops_without_action(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """带 stop_check 回调、第 2 次被调返回一句状态:op 以那句状态成功收场,
    收场那一轮不再有任何动作(只有第 1 轮直走的一步),也不转镜头。"""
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
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 1, (
        f'拦下前只应有第 1 轮的 1 步,拦下那轮不再有任何动作:'
        f'{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'拦下后不应转镜头:{fixture_controller.recorded_turns}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_stop_check_always_none_walks_same_as_without(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """带 stop_check 回调、一直返回 None:与不带回调走完全一样的路——
    直走每轮被问一次,提示一出现就到位成功,全程不转镜头。"""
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
    # 3 轮直走各被问一次;到位那一轮(键帽判断命中)不再动身、不再被问
    assert len(stop_calls) == 3, f'回调应只在动身前被调:{len(stop_calls)}'
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 3, (
        f'应与不带回调一样只直走 3 步:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'直走主路不应转镜头:{fixture_controller.recorded_turns}')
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
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 1, (
        f'被压住前只应有第 1 轮直走的一步:{fixture_controller.recorded_moves}')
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
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(forward_moves) == 1, (
        f'盖上前只应有第 1 轮直走的一步:{fixture_controller.recorded_moves}')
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


def test_against_door_walks_cap_steps_then_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门板框高到占满搜索区(桩门:上下沿贴住搜索区边界,同实机门前正视帧
    door16-at-door-front 的框,框被上下边界截断、中心不能信):不转向,只
    往前走,走满 5 步仍无提示失败「门还睡着,或站在门的背面」(不再原地
    打转 80 轮)。"""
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
        f'贴门后应往前走满 {DivUniApproachDoor.MAX_AGAINST_DOOR_STEPS} 步再报失败:'
        f'{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'门板框占满高度时不应转向:{fixture_controller.recorded_turns}')
    assert not any(m[0] in ('a', 'd', 's') for m in fixture_controller.recorded_moves), (
        f'贴门往前走时不应横移后退:{fixture_controller.recorded_moves}')


def test_against_door_counter_resets_when_door_lost(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """贴门走了一步后有一轮没看到门板(投影不再算门板后这类轮次更多):
    贴门步数清零,再次贴门时 5 步从头数——总共贴门走 6 步才报「贴到门板上」;
    若不清零,旧计数会让它走 5 步就报,说的步数和实际不符。"""
    from sr_od.application.div_uni.operations.run import div_uni_approach_door as mod

    tall = DoorTarget(930, 115, 1050, 790)  # 高 675,占满搜索区(贴门线 574 之上)
    calls: list[int] = []

    def fake_find_pink_door(ctx, screen) -> DoorTarget | None:
        calls.append(1)
        return tall if len(calls) != 2 else None  # 第 2 轮有一轮没看到门板

    monkeypatch.setattr(mod, 'find_pink_door', fake_find_pink_door)
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    op = _WatchedDivUniApproachDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'贴门走满步数应失败:status={result.status!r}'
    assert '贴到门板上' in (result.status or ''), (
        f'失败状态应写明贴到门板上:status={result.status!r}')
    forward_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    # 第 1 轮贴门走 1 步 + 没看到门板那轮的 1 步直走 + 清零后重新贴门走满 5 步
    assert len(forward_moves) == 1 + 1 + DivUniApproachDoor.MAX_AGAINST_DOOR_STEPS, (
        f'清零后应重新走满 5 步(共贴门 6 步):{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'贴门与直走都不该转镜头:{fixture_controller.recorded_turns}')
