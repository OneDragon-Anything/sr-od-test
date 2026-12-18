"""DivUniRunCombatRegion(差分宇宙清完一个战斗区域)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),画面判定走
真实 OCR(楼层类型 / 键帽模板 / 交互对象文字),找门板走真实颜色函数;
识别模型、战斗子 op DivUniEnterFight、找入口子 op DivUniApproachDoor、
回出生点子 op DivUniReturnToSpawn、init_for_sim_uni 打桩。

锁的设计约定:
- 出生点认到提示框:先调战斗子 op(technique_first 原样传入)再走,
  不先走;打完后「往前走」步数清零重新数;
- 没有提示框时往前走(每步 1 秒),每走一步都回画面识别重新认;
- 没出交互提示时顺手找门板,看到门板不等走满步数就交给找入口;找入口
  的走到门前 op 带检查回调(认攻击框),路上认到敌人子 op 原地停下,
  先调战斗子 op 打完再回来找门;
- 右下角出「随意门」交互提示:按交互键,「楼层类型」消失(下一站加载
  动画)即以「已进入下一站」成功收场;消失后先认通关结算页,认出
  「分析报告」页签以「已通关,停在结算页」收场,不再按交互键、不点
  结算页上的任何按钮;
- 门前提示是别的字(如实机见过的「调查」):不当失败,继续往前走;
- 走满 12 步还没出提示:交 DivUniApproachDoor 接手找入口;
- 找入口失败:回一次出生点(DivUniReturnToSpawn)再找一遍;再失败本 op
  失败,状态带「回出生点重试过一次」和子 op 的失败状态;
- 进门按交互键最多 3 次,没反应有界失败。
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

import sr_od.application.div_uni.operations.run.div_uni_run_combat_region as region_mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_run_combat_region import (
    DivUniRunCombatRegion,
)

_EXPLORE_SPAWN: tuple[str, str] = ('差分宇宙-探索', '首领站出生点')
_EXPLORE_AFTER_FIGHT: tuple[str, str] = ('差分宇宙-探索', '第二位面战斗站战后')
_EXPLORE_DOOR: tuple[str, str] = ('差分宇宙-探索', '战后')
_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_EXPLORE_NO_DOOR: tuple[str, str] = ('差分宇宙-探索', '事件站')
_NEXT_STATION: tuple[str, str] = ('差分宇宙-选择下一站', '未选')
_SETTLE_PAGE: tuple[str, str] = ('差分宇宙-结算', 'settle-success')


def _load_label_overlap_frame():
    """读测试仓 fixtures/div_uni 下的「立体地名牌压住楼层文字」整帧。"""
    from pathlib import Path

    from one_dragon.utils import cv2_utils

    base = Path(__file__).resolve().parent
    for _ in range(8):
        cand = base / 'fixtures' / 'div_uni' / 'explore-label-overlap.webp'
        if cand.exists():
            return cv2_utils.read_image(str(cand))
        base = base.parent
    pytest.skip('fixture 缺失:fixtures/div_uni/explore-label-overlap.webp')


class _WatchedDivUniRunCombatRegion(WatchdogOperationMixin, DivUniRunCombatRegion):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 200

    def __init__(self, ctx: SrTestContext, **kwargs) -> None:
        DivUniRunCombatRegion.__init__(self, ctx, **kwargs)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


class _StubDetector:
    """识别模型替身:按剧本逐次返回类别,条目用尽后重复最后一条。

    script 每项 = (类别列表, 是否推进剧本画面);推进用于「走到门前才出
    提示」这类位置驱动的画面流转。
    """

    def __init__(self, script: list[tuple[list[str], bool]],
                 ctrl: FixtureController | None = None) -> None:
        self.script: list[tuple[list[str], bool]] = script
        self.ctrl: FixtureController | None = ctrl
        self.calls: list[list[str]] = []

    def sim_uni_combat_detect(self, screen, screenshot_time: float):
        idx = min(len(self.calls), len(self.script) - 1)
        categories, advance = self.script[idx]
        self.calls.append(list(categories))
        if advance and self.ctrl is not None:
            self.ctrl._advance_phase()
        from types import SimpleNamespace
        results = [SimpleNamespace(detect_class=SimpleNamespace(class_category=c))
                   for c in categories]
        return SimpleNamespace(results=results)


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


def _stub_init(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """识别模型加载打桩:记录调用次数,不加载真模型。"""
    calls: list[int] = []
    monkeypatch.setattr(test_context, 'init_for_sim_uni', lambda: calls.append(1))
    return calls


def _stub_fight_op(monkeypatch: pytest.MonkeyPatch, record: list[dict],
                   ctrl: FixtureController, success: bool = True) -> None:
    """战斗子 op 打桩:记录构造参数,execute 推进剧本画面并返回固定结果。"""

    class _StubFight:
        def __init__(self, ctx, technique_first=False, bless_slot=1,
                     curio_slot=1, equation_slot=1) -> None:
            record.append({'technique_first': technique_first,
                           'bless_slot': bless_slot, 'curio_slot': curio_slot,
                           'equation_slot': equation_slot})

        def execute(self) -> OperationResult:
            if success:
                ctrl._advance_phase()
            return OperationResult(success=success,
                                   status='附近没有敌人了' if success else '战斗收尾失败')

    monkeypatch.setattr(region_mod, 'DivUniEnterFight', _StubFight)


def _stub_approach_door(monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
                        results: list[tuple[bool, str]]) -> list[OperationResult]:
    """找入口子 op 打桩:按 results 逐次返回(用尽后重复最后一条),
    成功时推进剧本画面;返回记录列表供断言调用次数与结果。"""
    calls: list[OperationResult] = []

    class _StubApproach:
        def __init__(self, ctx, stop_check=None) -> None:
            pass

        def execute(self) -> OperationResult:
            idx = min(len(calls), len(results) - 1)
            success, status = results[idx]
            result = OperationResult(success=success, status=status)
            calls.append(result)
            if success:
                ctrl._advance_phase()
            return result

    monkeypatch.setattr(region_mod, 'DivUniApproachDoor', _StubApproach)
    return calls


def _stub_approach_door_with_check(monkeypatch: pytest.MonkeyPatch,
                                   ctrl: FixtureController,
                                   max_steps: int) -> list[str | None]:
    """带检查回调的找入口子 op 打桩:execute 每步调一次 stop_check,返回
    非空即以该状态成功收场(原地停下,不推进画面);走满 max_steps 没被拦下
    视为走到门前(推进画面、返回到位)。返回 stop_check 的逐次返回值。"""
    check_results: list[str | None] = []

    class _StubApproachWithCheck:
        def __init__(self, ctx, stop_check=None) -> None:
            self.stop_check = stop_check

        def execute(self) -> OperationResult:
            for _ in range(max_steps):
                status = (self.stop_check(ctrl.current_frame)
                          if self.stop_check is not None else None)
                check_results.append(status)
                if status is not None:
                    return OperationResult(success=True, status=status)
            ctrl._advance_phase()
            return OperationResult(success=True, status='已站在随意门正前方')

    monkeypatch.setattr(region_mod, 'DivUniApproachDoor', _StubApproachWithCheck)
    return check_results


def _stub_return_to_spawn(monkeypatch: pytest.MonkeyPatch,
                          results: list[tuple[bool, str]]) -> list[OperationResult]:
    """回出生点子 op 打桩:按 results 逐次返回(用尽后重复最后一条)。"""
    calls: list[OperationResult] = []

    class _StubReturn:
        def __init__(self, ctx) -> None:
            pass

        def execute(self) -> OperationResult:
            idx = min(len(calls), len(results) - 1)
            success, status = results[idx]
            result = OperationResult(success=success, status=status)
            calls.append(result)
            return result

    monkeypatch.setattr(region_mod, 'DivUniReturnToSpawn', _StubReturn)
    return calls


def test_fight_then_walk_to_door_and_enter_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """出生点认到提示框:先调战斗子 op(不先走)→ 回探索走两步 → 门前出
    「随意门」→ 按一次交互键 →「楼层类型」消失,以「已进入下一站」成功。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_AFTER_FIGHT, _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    init_calls = _stub_init(test_context, monkeypatch)
    detector = _StubDetector(
        [(['界面提示可攻击'], False), ([], False), ([], False), ([], True)],
        fixture_controller)
    monkeypatch.setattr(test_context, 'yolo_detector', detector)
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN},
        {'frame': _EXPLORE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT, 'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'清完区域应成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert init_calls, '起点节点应加载识别模型(init_for_sim_uni)'
    assert len(fight_record) == 1, f'应调一次战斗子 op:{fight_record}'
    assert fight_record[0]['technique_first'] is True, (
        f'technique_first 默认应原样传 True:{fight_record}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == 2, f'打完后应往前走 2 步到门口:{fixture_controller.recorded_moves}'
    assert all(m[1] == DivUniRunCombatRegion.WALK_STEP_SECONDS for m in walk_moves), (
        f'每步应按 1 秒:{walk_moves}')
    assert fixture_controller.recorded_btn_taps == [test_context.game_config.key_interact], (
        f'门前应只按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert detector.calls[0] == ['界面提示可攻击'], f'第一刀应认到提示框:{detector.calls}'
    assert fixture_controller.phase_idx == 3, (
        f'应推进到下一站画面:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_door_seen_hands_over_to_approach_early(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """没出交互提示但画面里有门板(战后帧真认出门板):不等走满 12 步,
    立刻交给找入口对准走过去,门口一步都不走。"""
    _require_screens(test_context, [_EXPLORE_DOOR, _NEXT_STATION])
    _stub_init(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'yolo_detector',
                        _StubDetector([([], False)], fixture_controller))
    approach_calls = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'看到门板应改找入口并成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert len(approach_calls) == 1, f'应调一次找入口子 op:{approach_calls}'
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert walk_moves == [], (
        f'看到门板应立刻交给找入口,一步都不走:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'进门时楼层类型已消失,不应再按交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_other_hint_text_keeps_walking(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门前的交互提示是别的字(实机见过的「调查」,键帽帧上按实机读数打桩):
    不当失败,继续往前走;随后看到门板改找入口,进门成功。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT, _EXPLORE_DOOR, _NEXT_STATION])
    _stub_init(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'yolo_detector',
                        _StubDetector([([], False)], fixture_controller))
    monkeypatch.setattr(region_mod, 'read_area_text',
                        lambda ctx, screen, s, a: '调查')
    approach_calls = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT, 'exit': ('on_polls', 4)},
        {'frame': _EXPLORE_DOOR},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'提示是别的字应继续往前走并成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert '不是随意门' not in (result.status or ''), (
        f'提示是别的字不应判失败:status={result.status!r}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == 1, (
        f'看到「调查」后应先往前走一步再交给找入口:{fixture_controller.recorded_moves}')
    assert len(approach_calls) == 1, f'应调一次找入口子 op:{approach_calls}'
    assert fixture_controller.recorded_btn_taps == [], (
        f'提示是别的字时不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_walk_cap_returns_to_spawn_then_approach_door(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """一直认不到提示框、画面里也没有门板:走满 12 步(每步 1 秒)说明门不在
    走的这条路上,不再就地找门,直接回出生点(DivUniReturnToSpawn),再从
    出发点找入口(DivUniApproachDoor);它到位后进门(「楼层类型」已消失)成功。"""
    _require_screens(test_context, [_EXPLORE_NO_DOOR, _NEXT_STATION])
    _stub_init(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'yolo_detector',
                        _StubDetector([([], False)], fixture_controller))
    approach_calls = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    return_calls = _stub_return_to_spawn(monkeypatch, [(True, '已回出生点')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_NO_DOOR},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'回出生点再找入口后应成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == DivUniRunCombatRegion.MAX_WALK_STEPS, (
        f'应走满 {DivUniRunCombatRegion.MAX_WALK_STEPS} 步再回出生点:'
        f'{len(walk_moves)}')
    assert len(return_calls) == 1, f'走满步数应直接回一次出生点:{return_calls}'
    assert len(approach_calls) == 1, (
        f'走满步数不再就地找门,回出生点以后只找一次入口:{approach_calls}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'进门时楼层类型已消失,不应再按交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_approach_fail_returns_to_spawn_then_succeeds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """看到门板交给找入口,第一次失败(还没回过出生点):回一次出生点
    (DivUniReturnToSpawn)再找一遍;第二次到位后进门成功,全程不走步。"""
    _require_screens(test_context, [_EXPLORE_DOOR, _NEXT_STATION])
    _stub_init(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'yolo_detector',
                        _StubDetector([([], False)], fixture_controller))
    approach_calls = _stub_approach_door(
        monkeypatch, fixture_controller,
        [(False, '转了一圈没看到随意门'), (True, '已站在随意门正前方')])
    return_calls = _stub_return_to_spawn(
        monkeypatch, [(True, '已回出生点')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'回出生点重试后应成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert len(approach_calls) == 2, f'应调两次找入口子 op:{approach_calls}'
    assert approach_calls[0].success is False, (
        f'第一次找入口应失败:{approach_calls}')
    assert len(return_calls) == 1, f'应调一次回出生点子 op:{return_calls}'
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert walk_moves == [], (
        f'看到门板就交给找入口,回出生点前后都不该自己走步:{fixture_controller.recorded_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_second_approach_fail_fails_with_retry_status(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """回过出生点后找入口仍失败:本 op 失败,状态带「回出生点重试过一次」
    和子 op 的失败状态。"""
    _require_screens(test_context, [_EXPLORE_DOOR])
    _stub_init(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'yolo_detector',
                        _StubDetector([([], False)], fixture_controller))
    approach_calls = _stub_approach_door(
        monkeypatch, fixture_controller,
        [(False, '转了一圈没看到随意门')])
    return_calls = _stub_return_to_spawn(
        monkeypatch, [(True, '已回出生点')])
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR}])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'重试仍失败应有界失败:status={result.status!r}'
    assert '回出生点重试过一次仍没走到门前' in (result.status or ''), (
        f'失败状态应写明回出生点重试过一次:status={result.status!r}')
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'失败状态应带上找入口子 op 的失败状态:status={result.status!r}')
    assert len(approach_calls) == 2, f'应调两次找入口子 op:{approach_calls}'
    assert len(return_calls) == 1, f'应调一次回出生点子 op:{return_calls}'
    assert fixture_controller.recorded_moves == [], (
        f'看到门板就交给找入口,本 op 自己不该走步:{fixture_controller.recorded_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_approach_stopped_by_enemy_fights_then_enters(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """出生点没有攻击框、看得到门板:交给走到门前 op(带检查回调),它走到
    第 3 步时出现攻击框原地停下 → 调战斗子 op 打完 → 从原地接着走到门前、
    按门、进下一站(整段路不再遇到敌人)。"""
    frames = [_EXPLORE_DOOR, _EXPLORE_AFTER_FIGHT, _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    _stub_init(test_context, monkeypatch)
    # 识别调用序:出生点 1 次 → 子 op 每步 1 次(第 3 步出攻击框)→
    # 打完仗回探索 3 次(第 3 次顺手推进到门口提示帧)
    detector = _StubDetector(
        [([], False), ([], False), ([], False), (['界面提示可攻击'], False),
         ([], False), ([], False), ([], True)],
        fixture_controller)
    monkeypatch.setattr(test_context, 'yolo_detector', detector)
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller)
    check_results = _stub_approach_door_with_check(
        monkeypatch, fixture_controller, max_steps=5)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR},
        {'frame': _EXPLORE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'路上遇敌打完应继续进门:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert check_results == [None, None, DivUniRunCombatRegion.STATUS_ENEMY_FOUND], (
        f'子 op 应走到第 3 步才被攻击框拦下:{check_results}')
    assert len(fight_record) == 1, (
        f'拦下后应调一次战斗子 op,打完不再遇敌:{fight_record}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == 2, (
        f'打完仗应从原地接着走 2 步到门口:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [test_context.game_config.key_interact], (
        f'门前应按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到下一站画面:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_settle_page_after_door_press_succeeds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第 13 站按完最后一扇门,画面是通关结算页:进门节点认出「分析报告」
    页签,以「已通关,停在结算页」成功收场;不再按交互键、不点结算页上的
    任何按钮。"""
    _require_screens(test_context, [_EXPLORE_DOOR, _SETTLE_PAGE])
    _stub_init(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'yolo_detector',
                        _StubDetector([([], False)], fixture_controller))
    approach_calls = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR},
        {'frame': _SETTLE_PAGE},
    ])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'认出结算页应成功收场:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_SETTLED, (
        f'收场状态应为「已通关,停在结算页」:status={result.status!r}')
    assert len(approach_calls) == 1, f'应调一次找入口子 op:{approach_calls}'
    assert fixture_controller.recorded_btn_taps == [], (
        f'结算页上不应再按交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_moves == [], (
        f'结算页上不应有任何走动:{fixture_controller.recorded_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_check_screen_on_label_overlap_frame_stays_explore(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """铸造站立体地名牌压住左上角楼层文字的实机帧:「楼层类型」认不出,
    画面识别靠左面板两行兜住,仍判在对局探索(不误路由进战斗子 op)。"""
    _stub_init(test_context, monkeypatch)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op.last_screenshot = _load_label_overlap_frame()

    result = op.check_screen()

    assert result.status == DivUniRunCombatRegion.STATUS_ON_EXPLORE, (
        f'左面板两行认得出时应判在对局探索:{result.status!r}')
