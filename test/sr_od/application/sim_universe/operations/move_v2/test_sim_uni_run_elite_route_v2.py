"""SimUniRunEliteRouteV2 开战落空重新走位的行为约定(节点级 mock)。

期望表现:开战以「尝试攻击进入战斗画面」失败时,第一次回「向红点移动」重新走位
(状态「开战失败 重新走位」、落空计数加一、存两张现场图),第二次按上限原样失败;
别的开战结果原样透传、不计数;重新走位那次向红点移动带 enemy_must_exist,首次不带;
「进入战斗」→「向红点移动」的回边按状态声明在节点图里。
出处:SimUniRunEliteRouteV2.STATUS_START_FIGHT_MISS 的契约,做法见
docs/develop/sr_od/application/sim_universe.md「精英层、首领层路线」一节。
"""

from unittest.mock import MagicMock, patch

import pytest
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.sim_universe.operations.move_v1.sim_uni_move_to_enemy_by_mm import (
    SimUniMoveToEnemyByMiniMap,
)
from sr_od.application.sim_universe.operations.move_v2.sim_uni_run_elite_route_v2 import (
    SimUniRunEliteRouteV2,
)
from sr_od.application.sim_universe.operations.sim_uni_enter_fight import (
    SimUniEnterFight,
)
from sr_od.application.sim_universe.sim_uni_data import SimUniLevelTypeEnum

_MODULE = 'sr_od.application.sim_universe.operations.move_v2.sim_uni_run_elite_route_v2'


def _make_op(level_type: object) -> SimUniRunEliteRouteV2:
    """构造被测路线:上下文用替身,替身上下文截不了图。"""
    op = SimUniRunEliteRouteV2(MagicMock(), level_type)
    op.last_screenshot = object()
    return op


def _success(status: str | None = None, data=None) -> OperationResult:
    return OperationResult(success=True, status=status, data=data)


def _fail(status: str) -> OperationResult:
    return OperationResult(success=False, status=status)


@pytest.mark.parametrize('level_type', [SimUniLevelTypeEnum.ELITE.value, SimUniLevelTypeEnum.BOSS.value],
                         ids=['elite', 'boss'])
def test_start_fight_miss_rewalks_once_then_fails(level_type) -> None:
    """开战落空:第一次回「向红点移动」重新走位,第二次按上限失败;每次落空存两张图。"""
    op = _make_op(level_type)
    with patch(f'{_MODULE}.SimUniFightElite') as fight_cls, \
            patch.object(op, 'screenshot', return_value=object()), \
            patch.object(op, 'save_screenshot', side_effect=lambda prefix=None: f'{prefix}_ts') as save_mock, \
            fast_sleep(op):
        fight_cls.return_value.execute.return_value = _fail(SimUniRunEliteRouteV2.STATUS_FIGHT_ATTACK_MISS)

        first = op._enter_fight()

        assert first.is_success
        assert first.status == SimUniRunEliteRouteV2.STATUS_START_FIGHT_MISS
        assert op.fight_retry_times == 1

        second = op._enter_fight()

    assert not second.is_success
    assert second.status == SimUniRunEliteRouteV2.STATUS_FIGHT_ATTACK_MISS
    assert op.fight_retry_times == 2
    assert save_mock.call_count == 4
    assert [call.kwargs['prefix'] for call in save_mock.call_args_list] == [
        'SimUniRunEliteRouteV2_fight_miss_1_arrive',
        'SimUniRunEliteRouteV2_fight_miss_1_fail',
        'SimUniRunEliteRouteV2_fight_miss_2_arrive',
        'SimUniRunEliteRouteV2_fight_miss_2_fail',
    ]


@pytest.mark.parametrize('op_result', [
    _success(),
    _fail(SimUniEnterFight.STATUS_BATTLE_FAIL),
    _fail(SimUniEnterFight.STATUS_STATE_UNKNOWN),
    _fail('异常'),
], ids=['success', 'battle_fail', 'unknown', 'error'])
def test_other_fight_result_passthrough(op_result: OperationResult) -> None:
    """不是攻击落空的开战结果原样透传:成败与状态不变、不计数、不存图。"""
    op = _make_op(SimUniLevelTypeEnum.ELITE.value)
    with patch(f'{_MODULE}.SimUniFightElite') as fight_cls, \
            patch.object(op, 'save_screenshot') as save_mock, fast_sleep(op):
        fight_cls.return_value.execute.return_value = op_result

        round_result = op._enter_fight()

    assert round_result.is_success == op_result.success
    assert round_result.status == op_result.status
    assert op.fight_retry_times == 0
    save_mock.assert_not_called()


def test_move_by_red_requires_enemy_only_on_rewalk() -> None:
    """首次向红点移动不带 enemy_must_exist;重新走位(落空计数大于 0)那次带上。"""
    op = _make_op(SimUniLevelTypeEnum.ELITE.value)
    with patch(f'{_MODULE}.SimUniMoveToEnemyByMiniMap') as move_cls, fast_sleep(op):
        move_cls.return_value.execute.return_value = _success(SimUniMoveToEnemyByMiniMap.STATUS_ARRIVAL)

        op._move_by_red()
        first_kwargs = move_cls.call_args.kwargs

        op.fight_retry_times = 1
        op._move_by_red()
        second_kwargs = move_cls.call_args.kwargs

    assert move_cls.call_count == 2
    assert first_kwargs == {'no_attack': True, 'stop_after_arrival': True, 'enemy_must_exist': False}
    assert second_kwargs == {'no_attack': True, 'stop_after_arrival': True, 'enemy_must_exist': True}


def test_rewalk_edge_declared_in_graph() -> None:
    """「进入战斗」按状态回「向红点移动」的回边声明在节点图里,失败方向没有边。"""
    op = _make_op(SimUniLevelTypeEnum.ELITE.value)
    op._init_network()

    enter_edges = op._node_edges_map['进入战斗']
    assert {(edge.status, edge.node_to.cn) for edge in enter_edges if edge.success} == {
        (SimUniRunEliteRouteV2.STATUS_START_FIGHT_MISS, '向红点移动'),
        (None, '战斗后处理'),
    }
    assert [edge for edge in enter_edges if not edge.success] == []

    move_edges = op._node_edges_map['向红点移动']
    assert {(edge.status, edge.node_to.cn) for edge in move_edges if edge.success} == {
        (SimUniMoveToEnemyByMiniMap.STATUS_ARRIVAL, '进入战斗'),
    }
    assert [edge for edge in move_edges if not edge.success] == []
