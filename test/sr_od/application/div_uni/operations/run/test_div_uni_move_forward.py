"""DivUniMoveForward(差分宇宙往前走)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-13.md):
- 起点只认差分宇宙-探索,其它画面直接失败「起点不对」,不走路;
- 走路按方向键走参数秒数,不带转移验证(走一步不产生画面流转)。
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

from sr_od.application.div_uni.operations.run.div_uni_move_forward import (
    DivUniMoveForward,
)

_EXPLORE: tuple[str, str] = ('差分宇宙-探索', '默认')
_OTHER: tuple[str, str] = ('差分宇宙-选择下一站', '未选')


class _WatchedDivUniMoveForward(WatchdogOperationMixin, DivUniMoveForward):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 30

    def __init__(self, ctx: SrTestContext, seconds: float = 0.5) -> None:
        DivUniMoveForward.__init__(self, ctx, seconds=seconds)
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
    """起点不是对局探索:直接失败「起点不对」,不按任何移动键。"""
    _require_screens(test_context, [_OTHER])
    fixture_controller.set_phases([{'frame': _OTHER}])
    op = _WatchedDivUniMoveForward(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点不对' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert fixture_controller.recorded_moves == [], (
        f'起点不对不应走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'起点不对不应转镜头:{fixture_controller.recorded_turns}')


def test_moves_forward_for_given_seconds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """在对局探索:按住前进键走 0.7 秒,画面留在对局探索,成功收场。"""
    _require_screens(test_context, [_EXPLORE])
    fixture_controller.set_phases([{'frame': _EXPLORE}])
    op = _WatchedDivUniMoveForward(test_context, seconds=0.7)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'走一步应成功:status={result.status!r}'
    # 最终状态说人话:写清走了几秒(实机验证后修改 R5)
    assert result.status == '已往前走 0.7 秒', (
        f'收场状态应写明走了几秒:status={result.status!r}')
    assert fixture_controller.recorded_moves == [('w', 0.7)], (
        f'应只按一次前进键、走参数秒数:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'不应转镜头:{fixture_controller.recorded_turns}')
    assert fixture_controller.attack_count == 0, '走路不应攻击'
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按交互键:{fixture_controller.recorded_btn_taps}')


def test_construction_rejects_invalid_seconds(test_context: SrTestContext) -> None:
    """seconds 超出 0.1~3.0 构造抛 ValueError(调用方改参即可过)。"""
    for bad in (0.0, 3.5, -1.0):
        with pytest.raises(ValueError, match='0.1'):
            DivUniMoveForward(test_context, seconds=bad)
