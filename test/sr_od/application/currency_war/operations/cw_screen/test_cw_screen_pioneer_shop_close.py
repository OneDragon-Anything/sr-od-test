"""CwScreenPioneerShopClose 开拓商店面板收回 op 行为测试(harness 剧本)。

锁设计约定(主循环清理型画面 op:落地复查 → 点左缘徽记〔委托 CwToggleShopPanel〕→ 等一下再看):

- 面板在 → 点徽记;下一帧面板标题不在 → 成功结束,只点一次;
- 进来时面板已不在(派发之后画面切走)→ 不点,直接成功结束;
- 徽记点不到(CwToggleShopPanel 失败,首开空池锁住态的形态)→ 失败,状态文案带对方的状态;
- 点了面板也不走 → 点满 ``MAX_CLICKS`` 次后失败(不在面板上无限点)。

徽记点击的动作本体 ``CwToggleShopPanel`` 在这里换成记录桩:徽记位置随羁绊面板浮动、靠模板
在带内定位,它的定位有自己的用例;本文件锁的是外面这层「复查 + 封顶」。

面板帧 = 测试仓 screens/货币战争-备战-开拓商店/;非面板帧 = 同玩法普通备战画面
(「标识-开拓商店」区域零共命中)。
"""

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.geometry.point import Point
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_pioneer_shop_close as close_mod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_pioneer_shop_close import (
    CwScreenPioneerShopClose,
)

#: 面板帧存档(screen_name, state)。
_PANEL_FRAME: tuple[str, str] = ('货币战争-备战-开拓商店', 'panel_slots_a_r13')
#: 收回面板后的备战帧存档。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_2star')


class _WatchedPioneerShopClose(WatchdogOperationMixin, CwScreenPioneerShopClose):
    """带看门狗的 op(流程测试防无限轮)。"""


class _StubToggle:
    """``CwToggleShopPanel`` 替身:回成功时点一下画面左缘(供剧本推进),回失败时不点。"""

    def __init__(self, ctx, screen_name: str, fail_status: str | None = None) -> None:
        self._ctx = ctx
        self._fail_status = fail_status

    def execute(self):
        if self._fail_status is not None:
            return SimpleNamespace(success=False, status=self._fail_status)
        self._ctx.controller.click(Point(260, 400))
        return SimpleNamespace(success=True, status='已点击开拓商店徽记')


def _run_op(test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch,
            phases: list[dict],
            toggle_fail_status: str | None = None,
            ) -> tuple[FixtureController, OperationResult]:
    """装假控制器 + 跑完整 execute(),返回(控制器, 结果)供断言。"""
    for frame in (_PANEL_FRAME, _PREP_FRAME):
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases(phases)
    monkeypatch.setattr(
        close_mod, 'CwToggleShopPanel',
        lambda ctx, screen_name: _StubToggle(ctx, screen_name, toggle_fail_status))
    op = _WatchedPioneerShopClose(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)
    return ctrl, result


def test_click_badge_once_then_panel_gone_succeeds(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点徽记一次 → 画面推进到备战(面板标题不在)→ 成功,累计只点一次。"""
    phases = [
        {'frame': _PANEL_FRAME, 'exit': ('on_action',)},
        {'frame': _PREP_FRAME},
    ]
    ctrl, result = _run_op(test_context, monkeypatch, phases)

    assert result.success, f'面板收回后应成功,实际 {result.status}'
    assert len(ctrl.recorded_clicks) == 1, f'应只点一次徽记,实际 {ctrl.recorded_clicks}'
    assert ctrl.phase_idx == 1


def test_panel_absent_at_entry_succeeds_without_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """进来时面板已不在 → 不点,直接成功结束。"""
    phases = [{'frame': _PREP_FRAME}]
    ctrl, result = _run_op(test_context, monkeypatch, phases)

    assert result.success, f'面板不在场应直接成功,实际 {result.status}'
    assert ctrl.recorded_clicks == []


def test_badge_not_clickable_fails_with_toggle_status(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """徽记点不到(首开空池锁住态)→ 失败,状态文案带上收面板 op 的原因,零点击。"""
    phases = [{'frame': _PANEL_FRAME}]
    ctrl, result = _run_op(
        test_context, monkeypatch, phases, toggle_fail_status='开拓商店徽记未识别')

    assert not result.success, '徽记点不到应失败交主循环'
    assert ctrl.recorded_clicks == []
    assert '开拓商店徽记未识别' in (result.status or ''), (
        f'状态文案应带收面板 op 的原因,实际 {result.status}')


def test_panel_stuck_fails_after_max_clicks(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点了面板也不走 → 点满上限后失败,状态文案说明关不掉。"""
    phases = [{'frame': _PANEL_FRAME}]
    ctrl, result = _run_op(test_context, monkeypatch, phases)

    assert not result.success, '面板收不回应失败交主循环'
    assert len(ctrl.recorded_clicks) == CwScreenPioneerShopClose.MAX_CLICKS, (
        f'应点到上限 {CwScreenPioneerShopClose.MAX_CLICKS} 次为止,实际 {len(ctrl.recorded_clicks)}')
    assert '关不掉' in (result.status or ''), f'状态文案应说明关不掉,实际 {result.status}'
