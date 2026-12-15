"""DivUniContinueRun(继续差分宇宙对局)流程测试。

fixture 剧本驱动完整 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR。

只锁失败分支:模式选择页没有「进行中」标签时,op 以
``status=没有进行中的对局`` 显式失败(出处
.debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-2.md「判断有无对局」)。
主路径(继续进度 → 对局探索)不写:终点画面「差分宇宙-探索」的样本图
未归档进测试仓,后半段无法驱动。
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

from sr_od.application.div_uni.operations.entry.div_uni_continue_run import (
    DivUniContinueRun,
)

_ENTRY_FRAME: tuple[str, str] = ('差分宇宙', '入口')
_MODE_DEFAULT_FRAME: tuple[str, str] = ('差分宇宙-模式选择', '默认')


class _WatchedDivUniContinueRun(WatchdogOperationMixin, DivUniContinueRun):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniContinueRun.__init__(self, ctx)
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


def test_no_running_run_fails_explicitly(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """没有进行中的对局:入口 → 开始游戏 → 模式选择页无「进行中」标签
    → 以「没有进行中的对局」失败,不点「继续进度」。"""
    frames = [_ENTRY_FRAME, _MODE_DEFAULT_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _ENTRY_FRAME, 'exit': ('on_click_in', '差分宇宙', '按钮-开始游戏')},
        {'frame': _MODE_DEFAULT_FRAME},
    ])
    op = _WatchedDivUniContinueRun(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, (
        f'无进行中对局应显式失败:status={result.status!r}')
    assert result.status == DivUniContinueRun.STATUS_NO_RUNNING, (
        f'失败 status 应为没有进行中的对局:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙', '按钮-开始游戏'), (
        '应先点「开始游戏」进入模式选择页')
    assert not fixture_controller.click_hit_area('差分宇宙-模式选择', '按钮-继续进度'), (
        '无进行中对局不应点「继续进度」')
