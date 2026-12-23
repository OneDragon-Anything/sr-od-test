"""补给节点 op 观察链路测试(CwScreenSupplyNode)。

锁的设计约定:

- 观察 node 过门后调底层函数一次:选项和「剩余次数」写进状态容器,点卡点和刷新钮文字中心记到 op 上;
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
    CwActionRefreshSupplyParam,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_supply_node import (
    CwScreenSupplyNode,
)

#: 本赛季箱卡帧(五列「简易武装箱+装备」+「剩余次数:1」)。
_FRAME: tuple[str, str] = ('货币战争-补给', 'supply_box_combo')


def test_observe_writes_state_and_refresh_clicks_left_of_count_text(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """归档帧(五列 + 「剩余次数:1」),策略建议刷新:状态容器写入五列和剩余 1 次;
    点卡点五列齐;唯一一次点击落在「剩余次数」左边的刷新圆钮上。"""
    if not test_context.has_screen(*_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_FRAME[0]}/{_FRAME[1]}.webp')
    session = SimpleNamespace()
    match = SimpleNamespace(
        session=session, gs=game_state_of(session),
        strategy=SimpleNamespace(decide_supply=lambda: CwActionRefreshSupplyParam()))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _FRAME}])
    op = CwScreenSupplyNode(test_context)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert result.success, f'刷新分支应 success,实际 {result.status!r}'
    assert [(o.kind, o.char) for o in match.gs.supply.value.options] == [('supply_box', '')] * 5
    assert match.gs.supply_refresh_left.value == 1
    # 点卡点随观察上报进状态容器坐标域(动作 op 按 slot 自取),五列齐。
    assert len(match.gs.supply_opts_xy.value or []) == 5
    assert len(ctrl.recorded_clicks) == 1, f'刷新 = 只点圆钮一次,实际点击 {ctrl.recorded_clicks}'
    click = ctrl.recorded_clicks[0]
    assert 1300 <= click.x <= 1330 and 970 <= click.y <= 995, \
        f'点击应落在刷新圆钮上,实际 ({click.x},{click.y})'
