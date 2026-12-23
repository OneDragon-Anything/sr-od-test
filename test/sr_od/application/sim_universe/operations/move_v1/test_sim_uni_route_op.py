"""SimUniRunRouteOp 巡逻后量位置的行为约定(节点级 mock)。

期望表现:巡逻指令成功时,「执行路线指令」这一轮以「巡逻完成」状态返回,接着
「巡逻后量位置」调「原地量位置」,量到后 current_pos 换成量到的位置、这一轮成功;
量不到时这一轮以「无法识别坐标」失败,current_pos 保持巡逻前的;这一条是移动时,
不产生「巡逻完成」、不调「原地量位置」。
出处:SimUniRunRouteOp.STATUS_PATROL_DONE 与 _cal_pos_after_patrol 的契约
(巡逻跑完先量位置，做法见 skills/sr-od-dev-sim-universe/references/pathfinding.md §1.2)。
"""

from unittest.mock import MagicMock, patch

from test.harness.fixture_controller import fast_sleep

from one_dragon.base.geometry.point import Point
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.sim_universe.operations.move_v1.sim_uni_route_op import (
    SimUniRunRouteOp,
)
from sr_od.application.world_patrol.world_patrol_route import WorldPatrolRouteOperation
from sr_od.config import operation_const
from sr_od.operations.move.move_directly import MoveDirectly

_MODULE = 'sr_od.application.sim_universe.operations.move_v1.sim_uni_route_op'

START = Point(500, 500)  # 巡逻前的位置
MEASURED = Point(560, 530)  # 原地量位置量到的点


def _make_op(op_list: list[WorldPatrolRouteOperation]) -> SimUniRunRouteOp:
    """构造被测指令:路线对象用替身,指令清单由测试给。"""
    route = MagicMock()
    route.start_pos = START
    route.no_battle_op = False
    route.region = MagicMock()
    route.display_name = '测试路线'
    route.op_list = op_list
    return SimUniRunRouteOp(MagicMock(), route)


def _success(status: str | None = None, data=None) -> OperationResult:
    return OperationResult(success=True, status=status, data=data)


def _fail(status: str) -> OperationResult:
    return OperationResult(success=False, status=status)


def _pt_eq(a: Point | None, b: Point | None) -> bool:
    return a is not None and b is not None and a.x == b.x and a.y == b.y


def test_patrol_success_then_cal_pos_updates_current_pos() -> None:
    """巡逻成功:这一轮以「巡逻完成」返回;接着量位置成功后,current_pos 换成量到的。"""
    op = _make_op([WorldPatrolRouteOperation(op=operation_const.OP_PATROL)])
    with patch(f'{_MODULE}.SimUniEnterFight') as fight_cls, \
            patch(f'{_MODULE}.CalibratePosInSimUni') as cal_cls, fast_sleep(op):
        fight_cls.return_value.execute.return_value = _success('成功')
        cal_cls.return_value.execute.return_value = _success(data=MEASURED)

        round_result = op._next_op()
        assert round_result.is_success
        assert round_result.status == SimUniRunRouteOp.STATUS_PATROL_DONE
        fight_cls.assert_called_once()
        cal_cls.assert_not_called()  # 巡逻这一轮还没量

        assert _pt_eq(op.current_pos, START)  # 巡逻不更新位置 还是巡逻前的
        cal_result = op._cal_pos_after_patrol()

    assert cal_result.is_success
    assert cal_cls.return_value.execute.call_count == 1
    assert cal_cls.call_args.args[2] == START  # 以巡逻前的位置为中心量
    assert _pt_eq(op.current_pos, MEASURED)  # current_pos 换成量到的位置


def test_cal_pos_fail_keeps_current_pos_and_fails() -> None:
    """巡逻后量不到:这一轮以「无法识别坐标」失败,current_pos 保持巡逻前的。"""
    op = _make_op([WorldPatrolRouteOperation(op=operation_const.OP_PATROL)])
    with patch(f'{_MODULE}.SimUniEnterFight') as fight_cls, \
            patch(f'{_MODULE}.CalibratePosInSimUni') as cal_cls, fast_sleep(op):
        fight_cls.return_value.execute.return_value = _success('成功')
        cal_cls.return_value.execute.return_value = _fail(MoveDirectly.STATUS_NO_POS)

        op._next_op()
        cal_result = op._cal_pos_after_patrol()

    assert not cal_result.is_success
    assert cal_result.status == MoveDirectly.STATUS_NO_POS
    assert _pt_eq(op.current_pos, START)  # 没量到 不换


def test_move_does_not_trigger_patrol_done_nor_cal_pos() -> None:
    """这一条是移动:成功时不返回「巡逻完成」,也不调「原地量位置」。"""
    op = _make_op([WorldPatrolRouteOperation(op=operation_const.OP_MOVE, data=[600, 500])])
    with patch(f'{_MODULE}.MoveDirectlyInSimUni') as move_cls, \
            patch(f'{_MODULE}.CalibratePosInSimUni') as cal_cls, fast_sleep(op):
        move_cls.return_value.execute.return_value = _success('成功')

        result = op._next_op()

    assert result.is_success
    assert result.status != SimUniRunRouteOp.STATUS_PATROL_DONE
    cal_cls.assert_not_called()
