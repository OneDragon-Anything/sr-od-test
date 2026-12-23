from unittest.mock import MagicMock

import pytest

from one_dragon.base.operation.op_stack import OpStack
from sr_od.backend.backend_context import RunSlot


@pytest.fixture
def mock_ctx():
    """mock SrContext:run_context 可控,不依赖真实游戏/模型;op_stack 用真的调用栈。"""
    ctx = MagicMock(name='SrContext')
    ctx.run_context.start_running.return_value = True
    ctx.run_context.stop_running.return_value = None
    ctx.run_context.current_application = None     # 无运行时 current_application 为 None
    ctx.current_instance_idx = 0
    ctx.op_stack = OpStack()
    return ctx


@pytest.fixture
def slot(mock_ctx):
    return RunSlot(mock_ctx)
