"""CwScreenBlackMarketClose 黑市商店面板关闭 op 行为测试(harness 剧本)。

锁设计约定(主循环清理型画面 op:落地复查 → 点空白 → 等一下再看):

- 面板在 → 点「区域-空白关闭」中心;下一帧面板标题不在 → 成功结束,只点一次;
- 进来时面板已不在(派发之后画面切走)→ 不点,直接成功结束;
- 点满 ``MAX_CLICKS`` 次面板标题还在 → 失败,状态文案带「关不掉」(不在面板上无限点)。

面板帧 = 测试仓 screens/货币战争-备战-黑市商店/;非面板帧 = 同玩法普通备战画面
(「标识-黑市主理人标题」区域零共命中)。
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

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.currency_war.operations.cw_screen.cw_screen_black_market_close import (
    CwScreenBlackMarketClose,
)

#: 面板帧存档(screen_name, state)。
_PANEL_FRAME: tuple[str, str] = ('货币战争-备战-黑市商店', '一星翡翠_轮换好运令牌')
#: 关掉面板后的备战帧存档。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_2star')


class _WatchedBlackMarketClose(WatchdogOperationMixin, CwScreenBlackMarketClose):
    """带看门狗的 op(流程测试防无限轮)。"""


def _run_op(test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch,
            phases: list[dict]) -> tuple[FixtureController, OperationResult]:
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
    op = _WatchedBlackMarketClose(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)
    return ctrl, result


def test_click_blank_once_then_panel_gone_succeeds(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点空白一次 → 画面推进到备战(面板标题不在)→ 成功,累计只点一次。"""
    phases = [
        {'frame': _PANEL_FRAME,
         'exit': ('on_click_in', '货币战争-备战-黑市商店', '区域-空白关闭')},
        {'frame': _PREP_FRAME},
    ]
    ctrl, result = _run_op(test_context, monkeypatch, phases)

    assert result.success, f'面板关掉后应成功,实际 {result.status}'
    assert len(ctrl.recorded_clicks) == 1, f'应只点一次空白,实际 {ctrl.recorded_clicks}'
    assert ctrl.phase_idx == 1


def test_panel_absent_at_entry_succeeds_without_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """进来时面板已不在 → 不点,直接成功结束。"""
    phases = [{'frame': _PREP_FRAME}]
    ctrl, result = _run_op(test_context, monkeypatch, phases)

    assert result.success, f'面板不在场应直接成功,实际 {result.status}'
    assert ctrl.recorded_clicks == []


def test_panel_stuck_fails_after_max_clicks(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点了面板也不走 → 点满上限后失败,状态文案说明关不掉。"""
    phases = [{'frame': _PANEL_FRAME}]
    ctrl, result = _run_op(test_context, monkeypatch, phases)

    assert not result.success, '面板关不掉应失败交主循环'
    assert len(ctrl.recorded_clicks) == CwScreenBlackMarketClose.MAX_CLICKS, (
        f'应点到上限 {CwScreenBlackMarketClose.MAX_CLICKS} 次为止,实际 {len(ctrl.recorded_clicks)}')
    assert '关不掉' in (result.status or ''), f'状态文案应说明关不掉,实际 {result.status}'
