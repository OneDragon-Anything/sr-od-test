"""SimUniEnterFight 战后交接:战斗期间按住方向键的秒数按按键累加,结束时登记到上下文。

期望表现:朝攻击方向那一下,打算放秘技的轮按 0.3 秒、不放的轮按 0.5 秒;往攻击方向横移那一下按 1 秒;
结束前的轻点计 0 秒。after_operation_done 把总秒数交给 ContextPosInfo.hand_over_after_fight,
成功、失败都登记;可破坏物指令不按方向键,登记 0 秒。
出处:SimUniEnterFight.walk_seconds 的累加规则与 hand_over_after_fight 交接契约(移动指令读它放大定位范围)。
"""

from unittest.mock import MagicMock, patch

from test.harness.fixture_controller import fast_sleep

from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.yolo.detect_utils import (
    DetectClass,
    DetectFrameResult,
    DetectObjectResult,
)
from sr_od.application.sim_universe.operations.sim_uni_enter_fight import (
    SimUniEnterFight,
)
from sr_od.operations.technique import UseTechniqueResult

_MODULE = 'sr_od.application.sim_universe.operations.sim_uni_enter_fight'


def _make_op(**kwargs) -> SimUniEnterFight:
    """构造被测 op:mock ctx,关掉秘技相关的真值不确定项,人物不在移动中。"""
    op = SimUniEnterFight(MagicMock(), **kwargs)
    op.technique_fight = False
    op.technique_only = False
    op.ctx.controller.is_moving = False
    op.ctx.tech_used_in_lasting = False
    op.ctx.team_info.is_buff_technique = False
    op.ctx.team_info.is_attack_technique = False
    return op


def _press_times(op: SimUniEnterFight) -> list[float]:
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
    """两轮朝攻击方向各按 0.5 秒(不放秘技)、一次横移按 1 秒、结束前轻点计 0 秒,结束时登记总秒数 2.0。"""
    op = _make_op()
    op.ctx.yolo_detector.get_attack_direction.return_value = (True, 'w')
    op.ctx.yolo_detector.last_detect_result = None

    with fast_sleep(op):
        op.handle_init()
        op._try_attack(None)
        op._try_attack(None)
        op._move_to_attack()
        op._exit_with_last_move()
    op.after_operation_done(OperationResult(success=True))

    op.ctx.pos_info.hand_over_after_fight.assert_called_once_with(2.0)
    assert _press_times(op) == [0.5, 0.5, 1.0, 0, 0]


def test_technique_round_counts_03() -> None:
    """打算放秘技的那轮朝攻击方向按 0.3 秒。"""
    op = _make_op()
    op.technique_fight = True
    op.ctx.team_info.is_buff_technique = True
    op.ctx.yolo_detector.get_attack_direction.return_value = (True, 'w')

    with fast_sleep(op), patch(f'{_MODULE}.UseTechnique') as tech_cls:
        tech_cls.return_value.execute.return_value = OperationResult(
            success=True, data=UseTechniqueResult(use_tech=False))
        op.handle_init()
        op._try_attack(None)
    op.after_operation_done(OperationResult(success=True))

    op.ctx.pos_info.hand_over_after_fight.assert_called_once_with(0.3)
    assert _press_times(op) == [0.3]


def test_move_to_attack_counts_one_second_both_directions() -> None:
    """往左、往右横移那一轮都按 1 秒计。"""
    op = _make_op()
    op.handle_init()
    left_locked = DetectFrameResult(
        raw_image=None,
        results=[DetectObjectResult(rect=[100, 0, 120, 10], score=0.9,
                                    detect_class=DetectClass(0, 'locked', '界面提示被锁定'))])
    op.ctx.yolo_detector.last_detect_result = left_locked
    op._move_to_attack()

    op.ctx.yolo_detector.last_detect_result = None
    op._move_to_attack()

    assert _press_times(op) == [1.0, 1.0]
    assert [call.args[0] for call in op.ctx.controller.move.call_args_list] == ['a', 'd']


def test_disposable_registers_zero_even_on_fail() -> None:
    """可破坏物指令不按方向键,登记 0 秒也算登记;失败也登记。"""
    op = _make_op(disposable=True)

    with fast_sleep(op):
        op.handle_init()
        op._try_attack(None)
    op.after_operation_done(OperationResult(success=False, status='战斗失败'))

    op.ctx.pos_info.hand_over_after_fight.assert_called_once_with(0.0)
    assert op.ctx.controller.move.call_args_list == []
