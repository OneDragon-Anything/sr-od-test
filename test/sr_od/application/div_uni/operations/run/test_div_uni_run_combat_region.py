"""DivUniRunCombatRegion(差分宇宙清完一个战斗区域)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),画面判定走
真实 OCR(楼层类型 / 键帽模板 / 交互对象文字),识别模型、战斗子 op
DivUniEnterFight、找入口子 op DivUniApproachDoor、init_for_sim_uni 打桩。

锁的设计约定:
- 出生点认到提示框:先调战斗子 op(technique_first 原样传入)再走,
  不先走;打完后「往前走」步数清零重新数;
- 没有提示框时往前走(每步 1 秒),每走一步都回画面识别重新认;
- 右下角出「随意门」交互提示:按交互键,「楼层类型」消失(下一站加载
  动画)即以「已进入下一站」成功收场;
- 门前提示是别的字:失败并在状态里带上看到的字,零按键;
- 走满 12 步还没出提示:交 DivUniApproachDoor 接手找入口;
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
_EXPLORE_CLEAR: tuple[str, str] = ('差分宇宙-探索', '战后')
_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_NEXT_STATION: tuple[str, str] = ('差分宇宙-选择下一站', '未选')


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


def _stub_approach_door(monkeypatch: pytest.MonkeyPatch, record: list[int],
                        ctrl: FixtureController, success: bool = True) -> None:
    """找入口子 op 打桩:记录调用,execute 推进剧本画面并返回固定结果。"""

    class _StubApproach:
        def __init__(self, ctx) -> None:
            record.append(1)

        def execute(self) -> OperationResult:
            if success:
                ctrl._advance_phase()
            return OperationResult(success=success,
                                   status='已站在随意门正前方' if success else '没找到随意门')

    monkeypatch.setattr(region_mod, 'DivUniApproachDoor', _StubApproach)


def test_fight_then_walk_to_door_and_enter_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """出生点认到提示框:先调战斗子 op(不先走)→ 回探索走两步 → 门前出
    「随意门」→ 按一次交互键 →「楼层类型」消失,以「已进入下一站」成功。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_CLEAR, _EXPLORE_DOOR_HINT, _NEXT_STATION]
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
        {'frame': _EXPLORE_CLEAR},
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


def test_other_door_text_fails_with_seen_text(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门前的交互提示是别的字(这一站没清完,如实机见过的「事件」):失败
    并把看到的字带在状态里,不按交互键、不走路。交互对象文字没有「事件」
    的归档帧,在键帽帧上按实机读数打桩。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    _stub_init(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'yolo_detector',
                        _StubDetector([([], False)], fixture_controller))
    monkeypatch.setattr(region_mod, 'read_area_text',
                        lambda ctx, screen, s, a: '事件')
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller)
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'提示不是随意门应失败:status={result.status!r}'
    assert '「事件」' in (result.status or ''), (
        f'失败状态应带上看到的字:status={result.status!r}')
    assert '不是随意门' in (result.status or ''), (
        f'失败状态应写明不是随意门:status={result.status!r}')
    assert fixture_controller.recorded_moves == [], (
        f'提示是别的字不应走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'提示是别的字不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert fight_record == [], f'没认到提示框不应调战斗子 op:{fight_record}'
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_walk_cap_hands_over_to_approach_door(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """一直认不到提示框也没出交互提示:走满 12 步(每步 1 秒)后交
    DivUniApproachDoor 接手;它到位后直接进门(「楼层类型」已消失)成功。"""
    _require_screens(test_context, [_EXPLORE_CLEAR, _NEXT_STATION])
    _stub_init(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'yolo_detector',
                        _StubDetector([([], False)], fixture_controller))
    approach_record: list[int] = []
    _stub_approach_door(monkeypatch, approach_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_CLEAR},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'找入口接手后应成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert len(approach_record) == 1, f'应调一次找入口子 op:{approach_record}'
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == DivUniRunCombatRegion.MAX_WALK_STEPS, (
        f'应走满 {DivUniRunCombatRegion.MAX_WALK_STEPS} 步再交找入口:'
        f'{len(walk_moves)}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'进门时楼层类型已消失,不应再按交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
