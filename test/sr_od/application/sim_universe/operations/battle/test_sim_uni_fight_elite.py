"""SimUniFightElite 开战落空状态的跨指令约定(节点级 mock)。

期望表现:「战斗」节点认到怪物头顶的等级(人还在楼层移动画面)时,点一次攻击、
以重试返回,重试用完后的失败状态与路线认的常量同字——改了这边没改那边,
SimUniRunEliteRouteV2 的回边会静默失效。
出处:SimUniRunEliteRouteV2.STATUS_START_FIGHT_MISS 的契约,做法见
docs/develop/sr_od/application/sim_universe.md「精英层、首领层路线」一节。
"""

from unittest.mock import MagicMock, patch

from test.harness.fixture_controller import fast_sleep

from sr_od.application.sim_universe.operations.battle.sim_uni_fight_elite import (
    SimUniFightElite,
)
from sr_od.application.sim_universe.operations.move_v2.sim_uni_run_elite_route_v2 import (
    SimUniRunEliteRouteV2,
)


def test_fight_reports_attack_miss_when_enemy_level_visible() -> None:
    """认到头顶等级:点一次攻击,以重试返回,状态与路线认的落空常量同字。"""
    op = SimUniFightElite(MagicMock())
    op.last_screenshot = object()
    with patch.object(op, 'round_by_find_area',
                      return_value=op.round_success('怪物上方等级')), fast_sleep(op):
        round_result = op._fight()

    assert round_result.result.name == 'RETRY'
    assert round_result.status == SimUniRunEliteRouteV2.STATUS_FIGHT_ATTACK_MISS
    assert op.ctx.controller.initiate_attack.call_count == 1
