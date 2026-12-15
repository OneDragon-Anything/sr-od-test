"""DivUniTemporarilyLeave(暂离差分宇宙)流程测试。

fixture 剧本驱动完整 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR/模板。

只锁「从暂停菜单点暂离」这半段主路径(出处
.debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-6.md,2026-12-16 重写版):
- 起点已是暂停菜单时不点图标、不按 ESC,直接点「菜单-暂离」;
- 点暂离只带一组消失锚(暂离 + 楼层类型都消失),落点由「验落点」节点
  分别判两个条件:大世界标志(右上背包图标模板)出现,且对局探索的
  「楼层类型」不在——对局探索画面上大世界的标志也在,只看一个会误判;
- 全程不按 ESC、不误点「结束并结算」(不可逆)。
前半段(对局探索 → 点「按钮-暂停菜单」图标开菜单)不写:起点画面
「差分宇宙-探索」的样本图未归档进测试仓,无法驱动。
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

from sr_od.application.div_uni.operations.entry.div_uni_temporarily_leave import (
    DivUniTemporarilyLeave,
)

_PAUSE_FRAME: tuple[str, str] = ('差分宇宙-暂停菜单', '默认')
_WORLD_FRAME: tuple[str, str] = ('大世界', '普通')


class _WatchedDivUniLeave(WatchdogOperationMixin, DivUniTemporarilyLeave):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniTemporarilyLeave.__init__(self, ctx)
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


def test_leave_from_pause_menu_back_to_world(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """从暂停菜单暂离:起点判定认出暂停菜单 → 点「菜单-暂离」→ 消失锚满足 →
    验落点:大世界标志出现且「楼层类型」不在 → 成功回大世界;全程不按 ESC。"""
    frames = [_PAUSE_FRAME, _WORLD_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _PAUSE_FRAME, 'exit': ('on_click_in', '差分宇宙-暂停菜单', '菜单-暂离')},
        {'frame': _WORLD_FRAME},
    ])
    op = _WatchedDivUniLeave(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'暂离未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == DivUniTemporarilyLeave.STATUS_AT_WORLD, (
        f'应以验落点的成功状态收尾:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-暂停菜单', '菜单-暂离'), (
        '「暂离」点击缺失')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按任何键(开菜单走图标/起点已在菜单,设计书禁 ESC):'
        f'{fixture_controller.recorded_btn_taps}')
    assert not fixture_controller.click_hit_area('差分宇宙-暂停菜单', '菜单-结束并结算'), (
        '不应误点「结束并结算」(不可逆,进度会清空)')
    assert fixture_controller.phase_idx == 1, (
        f'应推进到大世界帧:phase_idx={fixture_controller.phase_idx}')
