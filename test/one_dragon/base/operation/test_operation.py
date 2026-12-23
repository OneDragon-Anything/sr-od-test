"""操作单元 execute() 的调用栈进出:6 种出口都出栈;套层链从外到里、刚进栈的一层不带旧值。

出处:docs/develop/one_dragon/modules/operation.md 调用栈一节。
"""
from __future__ import annotations

from collections.abc import Callable

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.controller.stop_guard import StopRunInterrupted
from one_dragon.base.operation.operation import Operation, OperationResult
from one_dragon.base.operation.operation_node import OperationNode, operation_node
from one_dragon.base.operation.operation_round_result import OperationRoundResult


class _InitFailOp(Operation):
    """handle_init 抛异常"""

    def __init__(self, ctx: SrTestContext) -> None:
        Operation.__init__(self, ctx, need_check_game_win=False)

    def handle_init(self) -> None:
        raise ValueError('init fail')


class _TimeoutOp(Operation):
    """零超时:第一轮循环即超时,节点不会被执行"""

    def __init__(self, ctx: SrTestContext) -> None:
        Operation.__init__(self, ctx, timeout_seconds=0, need_check_game_win=False)

    @operation_node(name='完成', screenshot_before_round=False)
    def done(self) -> OperationRoundResult:
        return self.round_success()


class _SuccessOp(Operation):
    """单节点直接成功"""

    def __init__(self, ctx: SrTestContext,
                 op_callback: Callable[[OperationResult], None] | None = None) -> None:
        Operation.__init__(self, ctx, op_callback=op_callback, need_check_game_win=False)

    @operation_node(name='完成', screenshot_before_round=False)
    def done(self) -> OperationRoundResult:
        return self.round_success()


class _GuardInterruptOp(Operation):
    """节点抛停机守卫中断"""

    def __init__(self, ctx: SrTestContext) -> None:
        Operation.__init__(self, ctx, need_check_game_win=False)

    @operation_node(name='中断', screenshot_before_round=False)
    def interrupt(self) -> OperationRoundResult:
        raise StopRunInterrupted()


@pytest.mark.parametrize('case_id', [
    'init_fail',
    'timeout',
    'stopped',
    'success',
    'guard_interrupt',
    'callback_error',
])
def test_execute_pops_on_every_exit(test_context: SrTestContext, case_id: str) -> None:
    """六种出口都会出栈:execute 结束后栈是空的,失败结果与异常行为不变。"""
    op: Operation
    if case_id == 'init_fail':
        op = _InitFailOp(test_context)
    elif case_id == 'timeout':
        op = _TimeoutOp(test_context)
    elif case_id == 'guard_interrupt':
        op = _GuardInterruptOp(test_context)
    elif case_id == 'callback_error':
        def _boom(_result: OperationResult) -> None:
            raise RuntimeError('callback error')
        op = _SuccessOp(test_context, op_callback=_boom)
    else:
        op = _SuccessOp(test_context)

    if case_id != 'stopped':  # 被停止信号停掉:默认就是停着的状态,不进运行态
        enter_running_state(test_context)

    result: OperationResult | None = None
    raised: BaseException | None = None
    try:
        with fast_sleep(op):
            result = op.execute()
    except (StopRunInterrupted, RuntimeError) as exc:
        raised = exc
    finally:
        reset_running_state(test_context, op)

    assert test_context.op_stack.snapshot() == []

    if case_id == 'init_fail':
        assert result is not None and not result.success
        assert result.status == '初始化失败'
    elif case_id == 'timeout':
        assert result is not None and not result.success
        assert result.status == Operation.STATUS_TIMEOUT
    elif case_id == 'stopped':
        assert result is not None and not result.success
        assert result.status.startswith('已停止')
    elif case_id == 'success':
        assert result is not None and result.success
    elif case_id == 'guard_interrupt':
        assert isinstance(raised, StopRunInterrupted)
    elif case_id == 'callback_error':
        assert isinstance(raised, RuntimeError)


class _InnerProbeOp(Operation):
    """在 _init_before_execute 开头先取样整条链,再建节点网络。

    取样点在进栈之后、建节点网络之前,正是「刚进栈、节点还没建好」的那一小段。
    """

    def __init__(self, ctx: SrTestContext, samples: list[list[tuple]]) -> None:
        Operation.__init__(self, ctx, need_check_game_win=False)
        self._samples: list[list[tuple]] = samples

    def _init_before_execute(self) -> None:
        chain = self.ctx.op_stack.snapshot()
        # frame 的节点名和重试次数是现读属性,要当场固化,否则读到的是执行结束后的值
        self._samples.append(
            [(frame.op, frame.op_class, frame.node, frame.retry_count) for frame in chain]
        )
        Operation._init_before_execute(self)

    @operation_node(name='完成', screenshot_before_round=False)
    def done(self) -> OperationRoundResult:
        return self.round_success()


class _OuterOp(Operation):
    """一个节点里调内层 execute()"""

    def __init__(self, ctx: SrTestContext, inner: Operation) -> None:
        Operation.__init__(self, ctx, need_check_game_win=False)
        self._inner: Operation = inner

    @operation_node(name='套层', screenshot_before_round=False)
    def nest(self) -> OperationRoundResult:
        self._inner.execute()
        return self.round_success()


def test_nested_chain_and_layer_not_yet_in_node(test_context: SrTestContext) -> None:
    """套层时链从外到里;内层刚进栈的那一层,节点是空、重试是零,不带它上一次执行留下的值。"""
    samples: list[list[tuple]] = []
    inner = _InnerProbeOp(test_context, samples)
    dirty_node = OperationNode(cn='上次停下的节点', op_method=None)
    inner._current_node = dirty_node  # noqa: SLF001  弄脏,模拟上一次执行停下的节点
    inner.node_retry_times = 7
    outer = _OuterOp(test_context, inner)

    enter_running_state(test_context)
    try:
        with fast_sleep(outer):
            result = outer.execute()
    finally:
        reset_running_state(test_context, outer)

    assert result.success
    assert len(samples) == 1
    chain = samples[0]
    assert len(chain) == 2
    assert chain[0][0] is outer
    assert chain[1][0] is inner
    assert chain[1][1] == _InnerProbeOp.__name__
    assert chain[1][2] is None
    assert chain[1][3] == 0
    assert test_context.op_stack.snapshot() == []
