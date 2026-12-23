"""DivUniEndAndSettle(差分宇宙结束并结算)流程测试。

fixture 剧本驱动完整 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR。

锁的设计约定(后三跳):
- 起点已是暂停菜单时不点探索画面的暂停菜单图标,直接点「菜单-结束并结算」;
- 逐跳推进:确认弹窗 → 结算页 → 差分宇宙入口,每跳都由下一画面的出现锚验证;
- 每次点击只带一组锚(until_find_all 与
  until_not_find_all 禁止同传,框架两组是「任一满足」语义);
- 点确认后等结算页加载不花重试预算(自己数轮数连等);
- 点「返回主界面」以前读一次结算页的奖励读数,成功收尾状态带读到的数,
  形如「已回到差分宇宙入口(结算:拟合值 50,解锁材料 5,宇宙碎片 207)」;
- 通关结算页点「返回主界面」会弹「确认退出」提示,点「确认」后直接回
  大世界-普通,以「已回到大世界」收尾;全程只有该两次点击,
  结算页上的「记录本次存档」永不点击。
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
_SETTLE_SUCCESS_FRAME: tuple[str, str] = ('差分宇宙-结算', 'settle-success')
_CONFIRM_EXIT_FRAME: tuple[str, str] = ('差分宇宙-确认退出', 'confirm-exit-default')
_WORLD_FRAME: tuple[str, str] = ('大世界-普通', '普通')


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
    结算页点「返回主界面」→ 差分宇宙入口标志出现,以「已回到差分宇宙入口」收尾。"""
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
    # 成功状态带结算页读到的奖励数(探索中断样本:积分 900、解锁材料 5、
    # 拟合值 50、宇宙碎片 207,真实 OCR 读出)
    assert (result.status or '').startswith(DivUniEndAndSettle.STATUS_BACK_ENTRY), (
        f'应以「已回到差分宇宙入口」收尾:status={result.status!r}')
    for reading in ('积分 900', '拟合值 50', '解锁材料 5', '宇宙碎片 207'):
        assert reading in (result.status or ''), (
            f'成功状态应带读数「{reading}」:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-暂停菜单', '菜单-结束并结算'), (
        '「结束并结算」点击缺失')
    assert fixture_controller.click_hit_area('差分宇宙-结束并结算确认', '按钮-确认'), (
        '确认弹窗「确认」点击缺失')
    assert fixture_controller.click_hit_area('差分宇宙-结算', '按钮-返回主界面'), (
        '「返回主界面」点击缺失')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到入口帧:phase_idx={fixture_controller.phase_idx}')


def test_settle_page_slow_load_does_not_burn_retries(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点确认后结算页 11 轮才出来:点确认节点确认过点击后自己数轮数连等
    (round_wait,不花重试预算),结算页标志出现后照常点「返回主界面」成功收尾。

    加载帧用「差分宇宙-暂停菜单」顶替(其上没有结算页标志):加载轮数(11)
    超过节点重试上限(10)——靠重试等加载的实现会在等待期耗光重试而失败,
    本用例能区分两种实现;新实现下确认按钮也只点一次(等待期不重复点)。"""
    frames = [_PAUSE_FRAME, _CONFIRM_FRAME, _PAUSE_FRAME, _SETTLE_FRAME, _ENTRY_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _PAUSE_FRAME,
         'exit': ('on_click_in', '差分宇宙-暂停菜单', '菜单-结束并结算')},
        {'frame': _CONFIRM_FRAME,
         'exit': ('on_click_in', '差分宇宙-结束并结算确认', '按钮-确认')},
        {'frame': _PAUSE_FRAME, 'exit': ('on_polls', 11)},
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
        f'结算页慢加载应连等通过而非重试耗尽:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert (result.status or '').startswith(DivUniEndAndSettle.STATUS_BACK_ENTRY), (
        f'应以「已回到差分宇宙入口」收尾:status={result.status!r}')
    assert '结算:' in (result.status or ''), (
        f'成功状态应带结算读数段:status={result.status!r}')
    area = test_context.screen_loader.get_area('差分宇宙-结束并结算确认', '按钮-确认')
    rect = area.pc_rect
    confirm_clicks = sum(
        1 for p in fixture_controller.recorded_clicks
        if rect.x1 <= p.x <= rect.x2 and rect.y1 <= p.y <= rect.y2)
    assert confirm_clicks == 1, (
        f'等待结算页期间不应重复点确认:实际点了 {confirm_clicks} 次')
    assert fixture_controller.click_hit_area('差分宇宙-结算', '按钮-返回主界面'), (
        '「返回主界面」点击缺失')
    assert fixture_controller.phase_idx == 4, (
        f'应推进到入口帧:phase_idx={fixture_controller.phase_idx}')


def test_settle_success_via_confirm_exit_to_world(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """从通关结算页发起:点「返回主界面」→ 弹「确认退出」点「确认」→
    直接回大世界-普通,以「已回到大世界」收尾,全程只有这两次点击。"""
    frames = [_SETTLE_SUCCESS_FRAME, _CONFIRM_EXIT_FRAME, _WORLD_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _SETTLE_SUCCESS_FRAME,
         'exit': ('on_click_in', '差分宇宙-结算', '按钮-返回主界面')},
        {'frame': _CONFIRM_EXIT_FRAME,
         'exit': ('on_click_in', '差分宇宙-确认退出', '按钮-确认')},
        {'frame': _WORLD_FRAME},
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
        f'通关结算未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    # 通关结算页没有积分行,成功状态带读到的奖励(通关样本:拟合值 1000、
    # 解锁材料 100、宇宙碎片 909,真实 OCR 读出)
    assert (result.status or '').startswith(DivUniEndAndSettle.STATUS_BACK_WORLD), (
        f'应以「已回到大世界」收尾:status={result.status!r}')
    for reading in ('拟合值 1000', '解锁材料 100', '宇宙碎片 909'):
        assert reading in (result.status or ''), (
            f'成功状态应带读数「{reading}」:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-结算', '按钮-返回主界面'), (
        '「返回主界面」点击缺失')
    assert fixture_controller.click_hit_area('差分宇宙-确认退出', '按钮-确认'), (
        '确认退出提示「确认」点击缺失')
    assert len(fixture_controller.recorded_clicks) == 2, (
        f'全程应只有两次点击(不碰「记录本次存档」):'
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到大世界帧:phase_idx={fixture_controller.phase_idx}')
