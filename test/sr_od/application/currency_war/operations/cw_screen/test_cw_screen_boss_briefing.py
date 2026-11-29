"""BOSS 简报 op 全链路测试(CwScreenBossBriefing)。

锁的设计约定:

- 观察 node 用归档帧过横幅门(徽记模板识别标志),过门后调底层函数一次(上报打桩记录);
- 决策 node 点一次「区域-空白点击」的中心就结束本次访问。

演法 = 夹具控制器喂归档帧(真画面档 + 真模板匹配),上报和发放检查打桩。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import (
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_boss_briefing_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_boss_briefing import (
    CwScreenBossBriefing,
)

_SCREEN: str = '货币战争-BOSS简报'
_FRAME: tuple[str, str] = (_SCREEN, 'boss_banner')


def test_full_chain_reports_and_clicks_blank(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """归档帧(强敌来袭横幅):过门 → 上报一次 → 只点一次空白区域中心 → success。"""
    if not test_context.has_screen(*_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_FRAME[0]}/{_FRAME[1]}.webp')
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    reports: list = []
    monkeypatch.setattr(omod, 'report_screen_boss_briefing_obs',
                        lambda gs, obs: reports.append((gs, obs)))
    monkeypatch.setattr(omod, 'check_env_boss_grants', lambda gs, **kw: None)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _FRAME}])
    op = CwScreenBossBriefing(test_context)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert result.success, f'全链路应 success,实际 {result.status!r}'
    assert len(reports) == 1 and reports[0][0] is match.gs and reports[0][1].on_screen, \
        f'应恰上报一次到对局的状态容器,实际 {reports}'
    assert len(ctrl.recorded_clicks) == 1, f'只点一次空白,实际点击 {ctrl.recorded_clicks}'
    click = ctrl.recorded_clicks[0]
    assert (click.x, click.y) == (1525, 950), f'应点「区域-空白点击」中心,实际 ({click.x},{click.y})'
