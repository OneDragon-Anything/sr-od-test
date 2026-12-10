"""开拓商店面板收回:外层 op 的「复查 + 封顶」(harness 剧本)与点击段函数(存档帧)。

锁设计约定(主循环清理型画面 op:落地复查 → 点左缘徽记〔模块级函数
``toggle_pioneer_shop_panel``〕→ 等一下再看):

- 面板在 → 点徽记;下一帧面板标题不在 → 成功结束,只点一次;
- 进来时面板已不在(派发之后画面切走)→ 不点,直接成功结束;
- 徽记点不到(点击段交回失败,首开空池锁住态的形态)→ 失败,状态文案带点击段的原因;
- 点了面板也不走 → 点满 ``MAX_CLICKS`` 次后失败(不在面板上无限点)。

外层 op 的用例把点击段换成记录桩:徽记位置随羁绊面板浮动、靠模板在搜索带内定位,
它有自己的用例(本文件后半)——「命中才拖、拖在命中位、没命中不拖也不重试」。
**期望坐标 = 存档帧真值标注**:``商店展开.webp`` 徽记中心 = (267, 262),搜索带中心
(270, 400),两者可区分;期望值不现算(复刻被测逻辑是禁项)。

面板帧 = 测试仓 screens/货币战争-备战-开拓商店/;非面板帧 = 同玩法普通备战画面
(「标识-开拓商店」区域零共命中)。
"""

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
from sr_od.application.currency_war.kernel.cw_obs_core import PIONEER_SHOP_SCREEN_NAME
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
#: 徽记在场的开拓商店展开帧 / 徽记不在场的备战帧(开拓银轨不足 2,搜索带内无命中)。
_BADGE_FRAME: tuple[str, str] = ('货币战争-备战-开拓商店', '商店展开')
_BADGE_ABSENT_FRAME: tuple[str, str] = ('货币战争-备战', 'rail_badge_absent_r2')
#: 徽记在展开帧里的中心(存档帧真值标注,见模块 docstring)。
_BADGE_TRUTH_XY: tuple[int, int] = (267, 262)


class _WatchedPioneerShopClose(WatchdogOperationMixin, CwScreenPioneerShopClose):
    """带看门狗的 op(流程测试防无限轮)。"""


class _CountingFixtureController(FixtureController):
    """计数截图次数 + 拖拽单独记账:点击段没命中徽记时不该在函数里反复截图重试。

    框架每轮经 ``controller.screenshot()`` 取帧,节点内兜底 ``get_screenshot()``
    一并计数。
    拖拽记进 ``recorded_drags``(起点、终点、耗时)、不调基类的 ``drag_to``:
    基类会把拖拽终点记进 ``recorded_clicks``,调了它「没有静态点击」断不出来。
    """

    def __init__(self, ctx: SrTestContext) -> None:
        FixtureController.__init__(self, ctx)
        self.screenshot_calls: int = 0
        self.recorded_drags: list[tuple[Point, Point, float]] = []

    def screenshot(self, independent: bool = False):
        self.screenshot_calls += 1
        return FixtureController.screenshot(self, independent)

    def get_screenshot(self, independent: bool = False):
        self.screenshot_calls += 1
        return FixtureController.get_screenshot(self, independent)

    def drag_to(self, end, start=None, duration: float = 0.5,
                *, timing=None) -> None:
        self.recorded_drags.append((start, end, duration))


def _stub_toggle(fail_detail: str | None = None):
    """``toggle_pioneer_shop_panel`` 替身:回成功时点一下画面左缘(供剧本推进),回失败时不点。"""

    def _toggle(ctx, screen_name: str) -> tuple[bool, str]:
        if fail_detail is not None:
            return False, fail_detail
        ctx.controller.click(Point(260, 400))
        return True, '已点击开拓商店徽记'

    return _toggle


def _require_screens(test_context: SrTestContext,
                     frames: list[tuple[str, str]]) -> None:
    """存档缺失 skip(采到后自动恢复),不 error。"""
    for screen_name, state in frames:
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _run_op(test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch,
            phases: list[dict],
            toggle_fail_detail: str | None = None,
            ) -> tuple[FixtureController, OperationResult]:
    """装假控制器 + 跑完整 execute(),返回(控制器, 结果)供断言。"""
    _require_screens(test_context, [_PANEL_FRAME, _PREP_FRAME])
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases(phases)
    monkeypatch.setattr(close_mod, 'toggle_pioneer_shop_panel',
                        _stub_toggle(toggle_fail_detail))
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


def test_badge_not_clickable_fails_with_toggle_detail(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """徽记点不到(首开空池锁住态)→ 失败,状态文案带上点击段的原因,零点击。"""
    phases = [{'frame': _PANEL_FRAME}]
    ctrl, result = _run_op(
        test_context, monkeypatch, phases, toggle_fail_detail='开拓商店徽记未识别')

    assert not result.success, '徽记点不到应失败交主循环'
    assert ctrl.recorded_clicks == []
    assert '开拓商店徽记未识别' in (result.status or ''), (
        f'状态文案应带点击段的原因,实际 {result.status}')


def test_panel_stuck_fails_after_max_clicks(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点了面板也不走 → 点满上限后失败,状态文案说明关不掉。"""
    phases = [{'frame': _PANEL_FRAME}]
    ctrl, result = _run_op(test_context, monkeypatch, phases)

    assert not result.success, '面板收不回应失败交主循环'
    assert len(ctrl.recorded_clicks) == CwScreenPioneerShopClose.MAX_CLICKS, (
        f'应点到上限 {CwScreenPioneerShopClose.MAX_CLICKS} 次为止,实际 {len(ctrl.recorded_clicks)}')
    assert '关不掉' in (result.status or ''), f'状态文案应说明关不掉,实际 {result.status}'


def _run_toggle(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                frame: tuple[str, str]) -> tuple[_CountingFixtureController, bool, str]:
    _require_screens(test_context, [frame])
    ctrl = _CountingFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])
    clicked, detail = close_mod.toggle_pioneer_shop_panel(
        test_context, PIONEER_SHOP_SCREEN_NAME)
    return ctrl, clicked, detail


@pytest.mark.parametrize(('frame', 'truth_xy'), [
    (_BADGE_FRAME, _BADGE_TRUTH_XY),
    (('货币战争-备战-开拓商店', 'panel_slots_badge_y514'), (267, 514)),
    (('货币战争-备战-开拓商店', 'panel_slots_badge_y598'), (267, 598)),
])
def test_toggle_drags_badge_from_matched_center(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        frame: tuple[str, str], truth_xy: tuple[int, int]) -> None:
    """徽记在场帧:恰好一次微距拖拽、拖在搜索带内的徽记命中位(不是搜索带中心)。

    起点 = 命中位真值;终点 = 真值 x + ``BADGE_DRAG_MOVE_PX``、y 不变;耗时 = ``BADGE_DRAG_DURATION_S``
    (从常量取,不手写数字);拖拽与点击两本账:没有静态点击。
    真值出处:y514/y598 = 服务日志里收店 op 实际点的位置(迭代 design §2.3)。
    """
    ctrl, clicked, detail = _run_toggle(test_context, monkeypatch, frame)

    assert clicked, f'徽记命中应发出拖拽:{detail}'
    assert len(ctrl.recorded_drags) == 1, f'应恰好拖拽一次,实际 {ctrl.recorded_drags}'
    start, end, duration = ctrl.recorded_drags[0]
    assert (start.x, start.y) == truth_xy, f'拖拽起点应为命中位 {truth_xy},实际 {(start.x, start.y)}'
    assert (end.x, end.y) == (truth_xy[0] + close_mod.BADGE_DRAG_MOVE_PX, truth_xy[1]), (
        f'拖拽终点应为起点右移 {close_mod.BADGE_DRAG_MOVE_PX}px,实际 {(end.x, end.y)}')
    assert duration == close_mod.BADGE_DRAG_DURATION_S, (
        f'拖拽耗时应为 {close_mod.BADGE_DRAG_DURATION_S},实际 {duration}')
    assert ctrl.recorded_clicks == [], f'不应有静态点击,实际 {ctrl.recorded_clicks}'


def test_toggle_badge_miss_reports_failure_without_retry(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """徽记不在场帧:不点也不拖,交回失败且文案带可操作提示;只截一次图(函数内不重试)。"""
    ctrl, clicked, detail = _run_toggle(test_context, monkeypatch, _BADGE_ABSENT_FRAME)

    assert not clicked, '徽记没命中不该发出拖拽'
    assert '徽记未识别' in detail, f'失败文案应带可操作提示:{detail}'
    assert ctrl.recorded_clicks == []
    assert ctrl.recorded_drags == []
    assert ctrl.screenshot_calls == 1, (
        f'没命中应一次截图就交回失败,实际截图 {ctrl.screenshot_calls} 次')
