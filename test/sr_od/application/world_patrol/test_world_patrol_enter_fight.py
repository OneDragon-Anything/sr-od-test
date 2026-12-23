"""WorldPatrolEnterFight 战后交接:战斗期间按住方向键的秒数按按键累加,结束时登记到上下文。

期望表现:朝攻击方向那一下,打算放秘技的轮按 0.3 秒、不放的轮按 0.5 秒;结束前那一下按 0.25 秒计。
after_operation_done 调基类收尾后把总秒数交给 ContextPosInfo.hand_over_after_fight,成功、失败都登记;
可破坏物指令不按方向键,登记 0 秒。
出处:WorldPatrolEnterFight.walk_seconds 的累加规则与 hand_over_after_fight 交接契约(移动指令读它放大定位范围)。
"""

from unittest.mock import MagicMock, patch

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.world_patrol.world_patrol_enter_fight import (
    WorldPatrolEnterFight,
)
from sr_od.operations.technique import UseTechniqueResult

_MODULE = 'sr_od.application.world_patrol.world_patrol_enter_fight'


def _make_op(**kwargs) -> WorldPatrolEnterFight:
    """构造被测 op:mock ctx,关掉秘技相关的真值不确定项,人物不在移动中。"""
    op = WorldPatrolEnterFight(MagicMock(), **kwargs)
    op.ctx.controller.is_moving = False
    op.ctx.tech_used_in_lasting = False
    op.ctx.is_fx_world_patrol_tech = False
    op.ctx.team_info.is_buff_technique = False
    op.ctx.team_info.is_attack_technique = False
    return op


def _press_times(op: WorldPatrolEnterFight) -> list[float]:
    """按调用顺序取每次 controller.move 的按键时长(位置调用取第 2 个参数,默认 0)。"""
    result: list[float] = []
    for call in op.ctx.controller.move.call_args_list:
        if 'press_time' in call.kwargs:
            result.append(call.kwargs['press_time'])
        elif len(call.args) >= 2:
            result.append(call.args[1])
        else:
            result.append(0)
    return result


def test_walk_seconds_sum_is_registered() -> None:
    """一轮朝攻击方向按 0.5 秒(不放秘技)加结束前那一下按 0.25 秒,结束时登记总秒数 0.75。"""
    op = _make_op()
    op.ctx.yolo_detector.get_attack_direction.return_value = (True, 'w')

    op.handle_init()
    op._try_attack(None)
    op._exit_with_last_move()
    op.after_operation_done(OperationResult(success=True))

    op.ctx.pos_info.hand_over_after_fight.assert_called_once_with(0.75)
    assert _press_times(op) == [0.5, 0.25]


def test_technique_round_counts_03() -> None:
    """打算放秘技的那轮朝攻击方向按 0.3 秒。"""
    op = _make_op(technique_fight=True)
    op.ctx.team_info.is_buff_technique = True
    op.ctx.yolo_detector.get_attack_direction.return_value = (True, 'w')

    with patch(f'{_MODULE}.UseTechnique') as tech_cls:
        tech_cls.return_value.execute.return_value = OperationResult(
            success=True, data=UseTechniqueResult(use_tech=False))
        op.handle_init()
        op._try_attack(None)
    op.after_operation_done(OperationResult(success=True))

    op.ctx.pos_info.hand_over_after_fight.assert_called_once_with(0.3)
    assert _press_times(op) == [0.3]


def test_disposable_registers_zero_even_on_fail() -> None:
    """可破坏物指令不按方向键,登记 0 秒也算登记;失败也登记。"""
    op = _make_op(disposable=True)

    op.handle_init()
    op._try_attack(None)
    op.after_operation_done(OperationResult(success=False, status='战斗失败'))

    op.ctx.pos_info.hand_over_after_fight.assert_called_once_with(0.0)
    assert op.ctx.controller.move.call_args_list == []
