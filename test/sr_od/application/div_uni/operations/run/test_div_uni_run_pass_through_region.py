"""DivUniRunPassThroughRegion(差分宇宙 走到门前按门)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),起点判定与
层类型读数走真实画面档与 OCR;走到门前子 op DivUniApproachDoor 打桩,
按门走真实的 DivUniEnterDoor(after_door=floor_type_gone,识别走真实
画面档)。

锁的设计约定:
- 走到门前成功、按门成功:「楼层类型」消失即以「已按门,「楼层类型」
  已消失」成功收场,交互键只按门前那一次;
- 走到门前失败:原样失败(状态带走到门前那一步与子 op 的失败状态、
  写明这一层还没做成别的事),不按门,交互键零动作;
- 起点连等几轮都不是对局探索:失败,状态写明认出的画面名与「这一层
  还没做成别的事」,存一张截图(前缀是起点那一步的名字),走到门前
  子 op 一次都不调,交互键零动作;
- 按门失败:失败状态写明人已走到随意门前、按门没成;两次失败的运行
  结果 data 里都有 DivUniRegionResult(层类型、做成了哪些、没做成的事),
  成功的 data 同样有。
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

import sr_od.application.div_uni.operations.run.div_uni_run_pass_through_region as pass_through_mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_enter_door import (
    DivUniEnterDoor,
)
from sr_od.application.div_uni.operations.run.div_uni_run_pass_through_region import (
    DivUniRunPassThroughRegion,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    DivUniRegionResult,
)

_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_BEACON: tuple[str, str] = ('差分宇宙-信标已部署', '默认')


class _WatchedDivUniRunPassThroughRegion(WatchdogOperationMixin, DivUniRunPassThroughRegion):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 120

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniRunPassThroughRegion.__init__(self, ctx)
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


def _stub_approach_door(monkeypatch: pytest.MonkeyPatch,
                        results: list[tuple[bool, str]]) -> list[OperationResult]:
    """走到门前子 op 打桩:按 results 逐次返回(用尽后重复最后一条)。
    不推进剧本画面:按门那步走真实 DivUniEnterDoor,由交互键的 on_key
    剧本推进。"""
    calls: list[OperationResult] = []

    class _StubApproach:
        def __init__(self, ctx, stop_check=None) -> None:
            pass

        def execute(self) -> OperationResult:
            idx = min(len(calls), len(results) - 1)
            success, status = results[idx]
            result = OperationResult(success=success, status=status)
            calls.append(result)
            return result

    monkeypatch.setattr(pass_through_mod, 'DivUniApproachDoor', _StubApproach)
    return calls


def test_walk_to_door_and_press_success(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """走到门前成功、按门成功:按一次交互键、「楼层类型」消失,以
    「已按门,「楼层类型」已消失」成功收场;data 里是这一层的结果
    (层类型认出、做成了走到门前与按门、没做成的事为空)。"""
    frames = [_EXPLORE_DOOR_HINT, _BEACON]
    _require_screens(test_context, frames)
    interact_key = test_context.game_config.key_interact
    approach_calls = _stub_approach_door(
        monkeypatch, [(True, '已站在随意门正前方')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT, 'exit': ('on_key', interact_key)},
        {'frame': _BEACON},
    ])
    op = _WatchedDivUniRunPassThroughRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'走到门前按门应成功:status={result.status!r}'
    assert result.status == DivUniRunPassThroughRegion.STATUS_DOOR_PRESSED, (
        f'收场状态应为「已按门,「楼层类型」已消失」:status={result.status!r}')
    assert len(approach_calls) == 1, f'应调一次走到门前子 op:{approach_calls}'
    assert fixture_controller.recorded_btn_taps == [interact_key], (
        f'应恰好按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert isinstance(result.data, DivUniRegionResult), (
        f'data 应是 DivUniRegionResult:{type(result.data)}')
    assert result.data.failed == [], f'成功时没做成的事应为空:{result.data.failed}'
    assert result.data.done == ['走到了随意门前', '按了随意门'], (
        f'成功时做成了哪些应写全:{result.data.done}')
    assert result.data.level_type != '', (
        f'门口F提示帧的楼层类型应认出,不应为空串:{result.data.level_type!r}')
    assert op._watchdog_round_count <= _WatchedDivUniRunPassThroughRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_not_explore_fails_without_touching_door(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点连等几轮都不是对局探索(信标已部署页):失败,状态写明认出的
    画面名、这一层还没做成别的事;data 里做成为空、没做成的事一条、
    层类型为空串;走到门前子 op 一次都不调,交互键零动作;失败存一次
    截图,前缀是起点那一步的名字。"""
    _require_screens(test_context, [_BEACON])
    approach_calls = _stub_approach_door(
        monkeypatch, [(True, '已站在随意门正前方')])
    fixture_controller.set_phases([{'frame': _BEACON}])
    op = _WatchedDivUniRunPassThroughRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]
    saved_prefixes: list[str] = []

    def _record_save(prefix: str | None = None) -> str:
        saved_prefixes.append(prefix or '')
        return f'{prefix or ""}_stub.png'

    monkeypatch.setattr(op, 'save_screenshot', _record_save)

    result = _run_execute(test_context, op)

    expected_status = ('起点不对或画面未认出,应在差分宇宙-探索画面'
                       '(认出的是「差分宇宙-信标已部署」);这一层还没做成别的事')
    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert result.status == expected_status, (
        f'失败状态应写明认出的画面名与没做成别的事:status={result.status!r}')
    assert approach_calls == [], f'起点失败不应调走到门前子 op:{approach_calls}'
    assert fixture_controller.recorded_btn_taps == [], (
        f'起点失败不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert isinstance(result.data, DivUniRegionResult), (
        f'data 应是 DivUniRegionResult:{type(result.data)}')
    assert result.data.done == [], f'起点失败做成了哪些应为空:{result.data.done}'
    assert result.data.failed == ['起点不对或画面未认出'], (
        f'没做成的事应写起点不对或画面未认出:{result.data.failed}')
    assert result.data.level_type == '', (
        f'起点失败层类型应为空串:{result.data.level_type!r}')
    assert saved_prefixes == ['起点判定'], (
        f'失败应存一次截图,前缀是起点那一步的名字:{saved_prefixes}')
    assert op._watchdog_round_count <= _WatchedDivUniRunPassThroughRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_approach_failure_fails_without_pressing_door(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """走到门前失败:原样报失败(状态写明停在走到门前那一步、带上子 op
    的失败状态、这一层还没做成别的事),不按门,交互键零动作;data 里
    是失败的结果(做成为空、没做成的事带子 op 失败状态)。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    approach_calls = _stub_approach_door(
        monkeypatch, [(False, '转了一圈没看到随意门')])
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    op = _WatchedDivUniRunPassThroughRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'没走到门前应失败:status={result.status!r}'
    assert '走到随意门前那一步失败' in (result.status or ''), (
        f'失败状态应写明停在哪一步:status={result.status!r}')
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'失败状态应带上子 op 的失败状态:status={result.status!r}')
    assert '还没做成别的事' in (result.status or ''), (
        f'失败状态应写明这一层还没做成别的事:status={result.status!r}')
    assert len(approach_calls) == 1, f'失败后不应再重试:{approach_calls}'
    assert fixture_controller.recorded_btn_taps == [], (
        f'没走到门前不应按门:{fixture_controller.recorded_btn_taps}')
    assert isinstance(result.data, DivUniRegionResult), (
        f'data 应是 DivUniRegionResult:{type(result.data)}')
    assert result.data.done == [], f'失败时做成了哪些应为空:{result.data.done}'
    assert result.data.failed == ['没走到随意门前(转了一圈没看到随意门)'], (
        f'没做成的事应带子 op 失败状态:{result.data.failed}')
    assert op._watchdog_round_count <= _WatchedDivUniRunPassThroughRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_door_press_failure_reports_walk_done(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按门失败(按满 3 次没反应):失败状态写明人已走到随意门前、按门
    那一步没成;data 里做成了「走到了随意门前」、没做成的事带按门失败
    状态。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    interact_key = test_context.game_config.key_interact
    _stub_approach_door(monkeypatch, [(True, '已站在随意门正前方')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT, 'exit': ('on_key', interact_key)},
        {'frame': _EXPLORE_DOOR_HINT},
    ])
    op = _WatchedDivUniRunPassThroughRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'按满没反应应失败:status={result.status!r}'
    assert '按随意门那一步失败' in (result.status or ''), (
        f'失败状态应写明停在哪一步:status={result.status!r}')
    assert '按了 3 次随意门没反应' in (result.status or ''), (
        f'失败状态应带上按门子 op 的失败状态:status={result.status!r}')
    assert '走到随意门前' in (result.status or ''), (
        f'失败状态应写明这一层做成了走到门前:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [interact_key] * DivUniEnterDoor.MAX_REPRESS, (
        f'重按封顶前应恰好按 {DivUniEnterDoor.MAX_REPRESS} 次:{fixture_controller.recorded_btn_taps}')
    assert isinstance(result.data, DivUniRegionResult), (
        f'data 应是 DivUniRegionResult:{type(result.data)}')
    assert result.data.done == ['走到了随意门前'], (
        f'按门失败时做成了哪些应只剩走到门前:{result.data.done}')
    assert result.data.failed == ['按门失败(按了 3 次随意门没反应)'], (
        f'没做成的事应带按门失败状态:{result.data.failed}')
    assert op._watchdog_round_count <= _WatchedDivUniRunPassThroughRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
