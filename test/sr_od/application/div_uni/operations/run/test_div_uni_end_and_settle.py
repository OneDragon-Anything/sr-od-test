"""DivUniEndAndSettle(差分宇宙结束并结算)流程测试。

fixture 剧本驱动完整 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR。

只锁「从暂停菜单起步」这条主链(operation-flow-8.md 后三跳):
- 起点已是暂停菜单时不点探索画面的暂停菜单图标,直接点「菜单-结束并结算」;
- 逐跳推进:确认弹窗 → 结算页 → 差分宇宙入口,每跳都由下一画面的出现锚验证;
- 每次点击只带一组锚(编排者 2026-12-16 补充规则:until_find_all 与
  until_not_find_all 禁止同传,框架两组是「任一满足」语义)。
前半段(对局探索 → 打开暂停菜单)不写:起点画面「差分宇宙-探索」的样本图
未归档进测试仓,无法驱动。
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

from sr_od.application.div_uni.operations.run.div_uni_end_and_settle import (
    DivUniEndAndSettle,
)

_PAUSE_FRAME: tuple[str, str] = ('差分宇宙-暂停菜单', '默认')
_CONFIRM_FRAME: tuple[str, str] = ('差分宇宙-结束并结算确认', '有进度奖励')
_SETTLE_FRAME: tuple[str, str] = ('差分宇宙-结算', '探索中断')
_ENTRY_FRAME: tuple[str, str] = ('差分宇宙', '入口')


class _WatchedDivUniEndSettle(WatchdogOperationMixin, DivUniEndAndSettle):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniEndAndSettle.__init__(self, ctx)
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


def test_settle_from_pause_menu_to_entry(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """从暂停菜单结束并结算:点「结束并结算」→ 确认弹窗点「确认」→
    结算页点「返回主界面」→ 差分宇宙入口标志出现,成功收尾。"""
    frames = [_PAUSE_FRAME, _CONFIRM_FRAME, _SETTLE_FRAME, _ENTRY_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _PAUSE_FRAME,
         'exit': ('on_click_in', '差分宇宙-暂停菜单', '菜单-结束并结算')},
        {'frame': _CONFIRM_FRAME,
         'exit': ('on_click_in', '差分宇宙-结束并结算确认', '按钮-确认')},
        {'frame': _SETTLE_FRAME,
         'exit': ('on_click_in', '差分宇宙-结算', '按钮-返回主界面')},
        {'frame': _ENTRY_FRAME},
    ])
    op = _WatchedDivUniEndSettle(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert result.success, (
        f'结束并结算未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == '按钮-返回主界面', (
        f'应以「返回主界面」的 until 命中收尾:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-暂停菜单', '菜单-结束并结算'), (
        '「结束并结算」点击缺失')
    assert fixture_controller.click_hit_area('差分宇宙-结束并结算确认', '按钮-确认'), (
        '确认弹窗「确认」点击缺失')
    assert fixture_controller.click_hit_area('差分宇宙-结算', '按钮-返回主界面'), (
        '「返回主界面」点击缺失')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到入口帧:phase_idx={fixture_controller.phase_idx}')
