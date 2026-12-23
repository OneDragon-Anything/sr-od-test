"""DivUniReturnToSpawn(差分宇宙回到出生点)流程测试。

三个子 op(DivUniTemporarilyLeave / DivUniEnter / DivUniContinueRun)打桩,
fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),起点判定走
真实画面识别。

锁的设计约定:
- 起点只认对局探索或暂停菜单,别的画面失败「起点不对」,不调任何子 op;
- 成功路径按「暂离 → 进入 → 继续进度」顺序各调一次子 op,收场状态是
  「已回出生点」;
- 哪个子 op 失败,本 op 就失败,状态写它的。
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

import sr_od.application.div_uni.operations.run.div_uni_return_to_spawn as mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_return_to_spawn import (
    DivUniReturnToSpawn,
)

_EXPLORE_SPAWN: tuple[str, str] = ('差分宇宙-探索', '首领站出生点')
_OTHER: tuple[str, str] = ('差分宇宙-选择下一站', '未选')


class _WatchedDivUniReturnToSpawn(WatchdogOperationMixin, DivUniReturnToSpawn):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniReturnToSpawn.__init__(self, ctx)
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


def _stub_sub_ops(monkeypatch: pytest.MonkeyPatch, record: list[str],
                  results: dict[str, tuple[bool, str]]) -> None:
    """三个子 op 打桩:按 results 里的 (success, status) 返回,调用顺序记进 record。"""

    def make_stub(name: str):
        success, status = results[name]

        class _StubSubOp:
            def __init__(self, ctx) -> None:
                pass

            def execute(self) -> OperationResult:
                record.append(name)
                return OperationResult(success=success, status=status)

        return _StubSubOp

    monkeypatch.setattr(mod, 'DivUniTemporarilyLeave', make_stub('暂离'))
    monkeypatch.setattr(mod, 'DivUniEnter', make_stub('进入'))
    monkeypatch.setattr(mod, 'DivUniContinueRun', make_stub('继续进度'))


def test_all_sub_ops_succeed_returns_to_spawn(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """三个子 op 依次被调、都成功:以「已回出生点」成功收场,画面留在对局探索。"""
    _require_screens(test_context, [_EXPLORE_SPAWN])
    fixture_controller.set_phases([{'frame': _EXPLORE_SPAWN}])
    record: list[str] = []
    _stub_sub_ops(monkeypatch, record, {
        '暂离': (True, '已回大世界'),
        '进入': (True, '已到差分宇宙入口'),
        '继续进度': (True, '已进对局探索'),
    })
    op = _WatchedDivUniReturnToSpawn(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'三个子 op 都成功应收场成功:status={result.status!r}'
    assert result.status == DivUniReturnToSpawn.STATUS_RETURNED, (
        f'收场状态应为「已回出生点」:status={result.status!r}')
    assert record == ['暂离', '进入', '继续进度'], (
        f'应按暂离→进入→继续进度的顺序各调一次:{record}')
    assert fixture_controller.recorded_moves == [], (
        f'本 op 自己不应走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'本 op 自己不应按键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniReturnToSpawn.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_continue_run_failure_fails_with_its_status(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """「继续进度」失败:本 op 失败、状态写它的;前两个子 op 已被调过。"""
    _require_screens(test_context, [_EXPLORE_SPAWN])
    fixture_controller.set_phases([{'frame': _EXPLORE_SPAWN}])
    record: list[str] = []
    _stub_sub_ops(monkeypatch, record, {
        '暂离': (True, '已回大世界'),
        '进入': (True, '已到差分宇宙入口'),
        '继续进度': (False, '没有进行中的对局'),
    })
    op = _WatchedDivUniReturnToSpawn(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'继续进度失败应失败:status={result.status!r}'
    assert result.status == '没有进行中的对局', (
        f'失败状态应写子 op 的状态:status={result.status!r}')
    assert record == ['暂离', '进入', '继续进度'], (
        f'失败前三个子 op 应已依次被调:{record}')
    assert op._watchdog_round_count <= _WatchedDivUniReturnToSpawn.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_wrong_start_screen_fails_without_sub_ops(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点不是对局探索也不是暂停菜单:失败「起点不对」,一个子 op 都不调。"""
    _require_screens(test_context, [_OTHER])
    fixture_controller.set_phases([{'frame': _OTHER}])
    record: list[str] = []
    _stub_sub_ops(monkeypatch, record, {
        '暂离': (True, '已回大世界'),
        '进入': (True, '已到差分宇宙入口'),
        '继续进度': (True, '已进对局探索'),
    })
    op = _WatchedDivUniReturnToSpawn(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点不对' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert record == [], f'起点不对不应调子 op:{record}'
    assert op._watchdog_round_count <= _WatchedDivUniReturnToSpawn.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
