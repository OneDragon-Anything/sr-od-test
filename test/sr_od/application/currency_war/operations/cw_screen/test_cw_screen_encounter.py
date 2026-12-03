"""遭遇节点 op 观察链路测试(CwScreenEncounter)。

锁的设计约定:

- 观察 node 过门后调底层函数一次:候选和「剩余次数」写进状态容器,刷新用的文字识别标志交给决策 node;
- 决策 node 建议刷新时,点的是「剩余次数」文字中心左移固定偏移的位置(和给 agent 的刷新点同一个算法);
  点完就结束这次访问,不点卡。

演法 = 夹具控制器喂归档帧(真画面档门 + 真文字识别,conftest 内容哈希 memo),策略器桩固定回刷新建议。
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
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionRefreshNodeOptionsParam,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_encounter import (
    CwScreenEncounter,
)

_FRAME: tuple[str, str] = ('货币战争-遭遇节点', 'default')


def test_observe_writes_state_and_refresh_clicks_left_of_count_text(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """归档帧(两张卡 + 「剩余次数:1」),策略建议刷新:状态容器写入候选和剩余 1 次;
    唯一一次点击落在「剩余次数」左边的刷新圆钮上。"""
    if not test_context.has_screen(*_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_FRAME[0]}/{_FRAME[1]}.webp')
    session = SimpleNamespace()
    match = SimpleNamespace(
        session=session, gs=game_state_of(session),
        strategy=SimpleNamespace(decide_encounter=lambda: CwActionRefreshNodeOptionsParam()))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _FRAME}])
    op = CwScreenEncounter(test_context)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert result.success, f'刷新分支应 success,实际 {result.status!r}'
    payload = match.gs.encounter.value
    assert [(o.slot, o.difficulty, o.rewards) for o in payload.options] == [
        (1, 1, ['金币']), (2, 2, ['员工投影仪'])]
    assert match.gs.encounter_refresh_left.value == 1
    assert len(ctrl.recorded_clicks) == 1, f'刷新 = 只点圆钮一次,实际点击 {ctrl.recorded_clicks}'
    click = ctrl.recorded_clicks[0]
    assert 655 <= click.x <= 690 and 880 <= click.y <= 915, \
        f'点击应落在刷新圆钮上,实际 ({click.x},{click.y})'
