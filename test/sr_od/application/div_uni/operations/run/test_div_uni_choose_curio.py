"""DivUniChooseCurio(差分宇宙选择奇物)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实
OCR 与「按钮-确认-可点」的颜色筛选。

锁的设计约定(出处 .debug/temp/autonomous/2026-12-15-div-uni/任务书/
实现-第四轮后修改.md S1):
- 起点应是「差分宇宙-选择奇物」画面,别的画面直接失败「起点不对」;
- 灰色确认(未选)时先点「奇物卡-N」;点卡后亮色「确认」出现才算选中,
  推进到确认节点点确认,确认后回对局探索成功收场;
- slot 只支持 1~3,越界构造时抛 ValueError。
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

from sr_od.application.div_uni.operations.run.div_uni_choose_curio import (
    DivUniChooseCurio,
)

_CURIO_UNSELECTED: tuple[str, str] = ('差分宇宙-选择奇物', '未选')
_CURIO_SELECTED: tuple[str, str] = ('差分宇宙-选择奇物', '已选')
_EXPLORE: tuple[str, str] = ('差分宇宙-探索', '默认')
_OTHER: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')


class _WatchedDivUniChooseCurio(WatchdogOperationMixin, DivUniChooseCurio):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext, slot: int = 1) -> None:
        DivUniChooseCurio.__init__(self, ctx, slot=slot)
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


def test_select_curio_confirm_back_to_explore(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """灰色确认页选第 1 张奇物卡:点卡 → 亮色确认出现才算选中 → 点确认 →
    回对局探索成功收场。"""
    frames = [_CURIO_UNSELECTED, _CURIO_SELECTED, _EXPLORE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _CURIO_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择奇物', '奇物卡-1')},
        {'frame': _CURIO_SELECTED,
         'exit': ('on_click_in', '差分宇宙-选择奇物', '按钮-确认')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniChooseCurio(test_context, slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area('差分宇宙-选择奇物', '奇物卡-1'), (
        '未点奇物卡-1')
    assert fixture_controller.click_hit_area('差分宇宙-选择奇物', '按钮-确认'), (
        '亮色确认未被识别,流程没走到确认节点')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'选完奇物回对局探索应成功:status={result.status!r}'
    assert result.status == DivUniChooseCurio.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseCurio.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_slot_out_of_range_raises() -> None:
    """slot 只支持 1~3:越界构造时抛 ValueError,不进流程。"""

    class _StubCtx:
        pass

    with pytest.raises(ValueError):
        DivUniChooseCurio(_StubCtx(), slot=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        DivUniChooseCurio(_StubCtx(), slot=4)  # type: ignore[arg-type]


def test_wrong_start_screen_fails_bounded(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点不是选择奇物画面:直接失败「起点不对」,不点任何东西。"""
    _require_screens(test_context, [_OTHER])
    fixture_controller.set_phases([{'frame': _OTHER}])
    op = _WatchedDivUniChooseCurio(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点不对' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'起点不对不应有点击:{fixture_controller.recorded_clicks}')
