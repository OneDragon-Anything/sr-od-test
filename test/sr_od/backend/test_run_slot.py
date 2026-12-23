import threading
import time
from concurrent.futures import Future
from unittest.mock import MagicMock

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import enter_running_state, reset_running_state

from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunResult,
    RunFinishReason,
)
from one_dragon.base.operation.operation import Operation
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.operation.operation_node import OperationNode, operation_node
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from sr_od.backend.backend_context import RunSlot, RunState, RunType
from sr_od.backend.schemas import RunStatusResult


def _make_op(result=None, raises=None, node_cn='进入游戏', op_name=''):
    """构造 mock op factory;execute 阻塞到 event(若传)或立即返回 result/抛 raises。

    op_name 默认 ''(与 Operation 默认一致),使 _run 内 app fallback 到类名。
    """
    def factory(ctx):
        op = MagicMock(name='Operation')
        op.__class__ = type('OpenAndEnterGame', (), {})  # 让 __class__.__name__ == 'OpenAndEnterGame'
        op.op_name = op_name
        node = MagicMock()
        node.cn = node_cn
        op._current_node = node
        op.node_retry_times = 2
        if raises is not None:
            op.execute.side_effect = raises
        else:
            op.execute.return_value = result
        return op
    return factory


def _make_blocking_op(event, result):
    """execute 阻塞到 event.set() 的 factory(用于并发拒绝 / running 查询测试)。

    假 execute 照真 execute() 的契约进出调用栈:进去先 push,finally 里 pop。
    """
    def factory(ctx):
        op = MagicMock(name='Operation')
        op.__class__ = type('OpenAndEnterGame', (), {})
        op.op_name = ''
        op._current_node = OperationNode(cn='等待游戏打开')
        op.node_retry_times = 0
        def _execute():
            ctx.op_stack.push(op)
            try:
                event.wait(timeout=10)
                return result
            finally:
                ctx.op_stack.pop(op)
        op.execute.side_effect = _execute
        return op
    return factory


# ============ op 路径:_start / _run ============

def test_start_rejects_when_running(slot):
    """单跑道:第一个运行阻塞中时,第二次 _start 必须被拒。"""
    event = threading.Event()
    slot._start('mcp', op_factory=_make_blocking_op(event, OperationResult(success=True)))
    try:
        ok, fut = slot._start('http', op_factory=_make_blocking_op(event, OperationResult(success=True)))
        assert ok is False and fut is None
    finally:
        event.set()  # 释放后台线程


def test_start_requires_exactly_one_of_op_factory_or_app_id(slot):
    """op_factory 与 app_id 必须二选一:都缺或都传 → ValueError。"""
    with pytest.raises(ValueError):
        slot._start('mcp')                                   # 都缺
    with pytest.raises(ValueError):
        slot._start('mcp', op_factory=_make_op(), app_id='x')  # 都传


def test_op_path_stops_with_finish_running(slot, mock_ctx):
    """op 路径:运行中 op 在调用栈上、run_type=OPERATION;结束后 finish_running
    被调(自然完成收尾不置停机中断一次性标志位)。"""
    event = threading.Event()
    _, fut = slot._start('mcp', op_factory=_make_blocking_op(event, OperationResult(success=True)))
    try:
        deadline = time.time() + 5
        while not mock_ctx.op_stack.snapshot() and time.time() < deadline:
            time.sleep(0.01)
        assert mock_ctx.op_stack.snapshot()                  # 运行中 op 在栈上
        assert slot.run_type == RunType.OPERATION
    finally:
        event.set()
    fut.result(timeout=5)
    assert mock_ctx.run_context.finish_running.called        # op 路径 finally 调 finish_running(自然完成收尾)
    assert not mock_ctx.run_context.stop_running.called      # 自然完成不走停止路径


@pytest.mark.parametrize('op_status, expect_success, expect_state, expect_failed_node', [
    ('成功打开并进入游戏', True, RunState.SUCCESS, None),
    ('打开游戏失败', False, RunState.FAILED, '进入游戏'),
    ('已停止[mcp:stop_run]', False, RunState.STOPPED, None),
], ids=['success', 'failed', 'stopped'])
def test_run_terminal_states(slot, op_status, expect_success, expect_state, expect_failed_node):
    """op 结果 → 终态映射:FAILED 记失败节点,
    SUCCESS/STOPPED 不记;停止判据 = 「已停止[来源]」前缀。"""
    _, fut = slot._start('mcp', op_factory=_make_op(
        OperationResult(success=expect_success, status=op_status)))
    fut.result(timeout=5)
    assert slot.terminal_state == expect_state
    assert slot.failed_node == expect_failed_node
    assert slot.last_status == op_status
    if expect_state is RunState.SUCCESS:
        assert slot.app == 'OpenAndEnterGame'                 # op_name='' → fallback 类名
        assert slot.finished_at is not None


def test_run_init_failed(slot, mock_ctx):
    """start_running 返 False(有其它运行)→ FAILED,不卡 RUNNING。"""
    mock_ctx.run_context.start_running.return_value = False
    _, fut = slot._start('mcp', op_factory=_make_op(OperationResult(success=True)))
    fut.result(timeout=5)
    assert slot.terminal_state == RunState.FAILED
    assert slot.last_status == 'start_running 失败(有其它运行)'


def test_run_exception_fixates_failed(slot):
    """op.execute 抛异常 → 顶层 except 兜住、terminal_state=FAILED,不卡 RUNNING。"""
    _, fut = slot._start('mcp', op_factory=_make_op(raises=RuntimeError('boom')))
    result = fut.result(timeout=5)
    assert slot.terminal_state == RunState.FAILED
    assert slot.last_status == '执行异常: boom'
    assert result is not None and result.success is False     # future 解析值非 None,适配器 block=True 取 .success 不崩


def test_run_syncs_current_instance_idx(slot, mock_ctx):
    """op 路径:_run 把 ctx.current_instance_idx 同步到 run_context。"""
    mock_ctx.current_instance_idx = 7
    _, fut = slot._start('mcp', op_factory=_make_op(OperationResult(success=True)))
    fut.result(timeout=5)
    assert mock_ctx.run_context.current_instance_idx == 7


def test_op_path_uses_display_name_as_op_id(slot):
    """op 路径传 display_name → op_id 固化为 display_name。"""
    _, fut = slot._start('mcp', op_factory=_make_op(OperationResult(success=True)),
                         display_name='sr_od.operations.enter_game.OpenAndEnterGame')
    fut.result(timeout=5)
    assert slot.op_id == 'sr_od.operations.enter_game.OpenAndEnterGame'


# ============ app 路径:_start(app_id) 委托 run_application ============

def test_app_path_delegates_run_application(slot, mock_ctx):
    """app 路径:run_application 被调、last_application_result 固化、app=展示名、run_type=APPLICATION。"""
    mock_ctx.run_context.run_application.return_value = ApplicationRunResult(
        finish_reason=RunFinishReason.COMPLETED, app_id='one_dragon', instance_idx=0, group_id='default',
    )
    mock_ctx.run_context.last_application_result = OperationResult(success=True, status='一条龙完成')
    mock_ctx.run_context.get_application_name.return_value = '一条龙'

    _, fut = slot._start('mcp', app_id='one_dragon', instance_idx=0, group_id='default',
                         refresh_config=lambda: None)
    fut.result(timeout=5)

    mock_ctx.run_context.run_application.assert_called_once()
    assert slot.terminal_state == RunState.SUCCESS
    assert slot.app == '一条龙'                               # get_application_name 固化
    assert slot.run_type == RunType.APPLICATION
    assert slot.op_id == 'one_dragon'                         # app_id 即唯一标识
    assert slot.last_status == '一条龙完成'


def test_app_path_refresh_config_called(slot, mock_ctx):
    """app 路径:refresh_config 在 run_application 前被调。"""
    mock_ctx.run_context.run_application.return_value = ApplicationRunResult(
        finish_reason=RunFinishReason.COMPLETED, app_id='one_dragon', instance_idx=0, group_id='default',
    )
    mock_ctx.run_context.last_application_result = OperationResult(success=True, status='ok')
    mock_ctx.run_context.get_application_name.return_value = '一条龙'
    called = []
    def refresh():
        called.append(True)
    _, fut = slot._start('mcp', app_id='one_dragon', group_id='default', refresh_config=refresh)
    fut.result(timeout=5)
    assert called == [True]


def test_refresh_config_not_called_when_rejected(slot):
    """槽在跑时第二个 _start 返 (False, None) 且 refresh_config 未被调。"""
    event = threading.Event()
    refresh_calls = []
    def refresh():
        refresh_calls.append(True)
    slot._start('mcp', op_factory=_make_blocking_op(event, OperationResult(success=True)))
    try:
        ok, fut = slot._start('mcp', app_id='one_dragon', group_id='default', refresh_config=refresh)
        assert ok is False and fut is None
        assert refresh_calls == []                            # 拒绝路径不刷新
    finally:
        event.set()


def test_app_path_exception_fixates_failed(slot, mock_ctx):
    """app 路径 run_application 抛异常 → 顶层 except 兜住、terminal_state=FAILED。"""
    mock_ctx.run_context.run_application.side_effect = RuntimeError('app boom')
    mock_ctx.run_context.get_application_name.return_value = '一条龙'
    _, fut = slot._start('mcp', app_id='one_dragon', group_id='default')
    fut.result(timeout=5)
    assert slot.terminal_state == RunState.FAILED
    assert slot.last_status == '执行异常: app boom'


def test_app_path_not_started_fixates_failed(slot, mock_ctx):
    """app 路径 run_application 返回 NOT_STARTED(初始化失败/未取得运行权)→ FAILED,不卡 RUNNING。

    run_application 返回 ApplicationRunResult(finish_reason=NOT_STARTED)时,即便
    last_application_result 为 None 也固化 FAILED(对齐上游 #3a96adec 前的 run 状态修正)。
    """
    mock_ctx.run_context.run_application.return_value = ApplicationRunResult(
        finish_reason=RunFinishReason.NOT_STARTED, app_id='one_dragon', instance_idx=0, group_id='default',
    )
    mock_ctx.run_context.last_application_result = None
    mock_ctx.run_context.get_application_name.return_value = '一条龙'
    _, fut = slot._start('mcp', app_id='one_dragon', group_id='default')
    fut.result(timeout=5)
    assert slot.terminal_state == RunState.FAILED
    assert slot.last_status is not None and 'NOT_STARTED' in slot.last_status


def test_app_path_finish_error_keeps_failed_node(slot, mock_ctx):
    """应用路径 run_application 收尾时自己出错:failed_node 仍是节点名。

    run_application 的 finally 里清 current_application 前自己抛异常时句柄清不掉,
    _node_name() 读到应用最后所在的节点——这条活路是 _node_name() 留着不删的理由。
    """
    fake_app = MagicMock(name='Application')
    fake_app.__class__ = type('OneDragonApp', (), {})
    fake_app._current_node = OperationNode(cn='匹配对局')

    def _set_app_then_raise(app_id, instance_idx, group_id):
        mock_ctx.run_context.current_application = fake_app
        raise RuntimeError('finish error')

    mock_ctx.run_context.run_application.side_effect = _set_app_then_raise
    mock_ctx.run_context.get_application_name.return_value = '一条龙'
    _, fut = slot._start('mcp', app_id='one_dragon', group_id='default')
    fut.result(timeout=5)
    assert slot.terminal_state == RunState.FAILED
    assert slot.last_status.startswith('执行异常: ')
    assert slot.failed_node == '匹配对局'


# ============ _query_status / _stop ============

def test_query_status_idle(slot):
    r = slot._query_status()
    assert isinstance(r, RunStatusResult)
    assert r.state == 'idle' and r.source is None


def test_query_status_running(slot, mock_ctx):
    event = threading.Event()
    slot._start('mcp', op_factory=_make_blocking_op(event, OperationResult(success=True)))
    try:
        # 等后台线程进入 blocking op(进栈后才阻塞在 event.wait)。
        deadline = time.time() + 5
        while not mock_ctx.op_stack.snapshot() and time.time() < deadline:
            time.sleep(0.01)
        r = slot._query_status()
        assert r.state == 'running'
        assert r.source == 'mcp'
        assert len(r.op_stack) == 1 and r.op_stack[0].op == 'OpenAndEnterGame'
        assert r.current_node == '等待游戏打开'
        assert r.retry_count == 0
        assert r.started_at is not None and r.duration_seconds is not None
    finally:
        event.set()


class _BlockSecondVisitOp(Operation):
    """内层:第一次返回重试,第二次进来堵在事件上等放行。"""

    def __init__(self, ctx: SrTestContext, release: threading.Event) -> None:
        Operation.__init__(self, ctx, need_check_game_win=False)
        self._release: threading.Event = release
        self._visited: bool = False

    @operation_node(name='堵住等放行', screenshot_before_round=False)
    def block(self) -> OperationRoundResult:
        if not self._visited:
            self._visited = True
            return self.round_retry('等下一次', wait=0)
        self._release.wait(timeout=10)
        return self.round_success(wait=0)


class _RunInnerOp(Operation):
    """外层:一个节点里调内层的 execute()。"""

    def __init__(self, ctx: SrTestContext, inner: Operation) -> None:
        Operation.__init__(self, ctx, need_check_game_win=False)
        self._inner: Operation = inner

    @operation_node(name='跑内层', screenshot_before_round=False)
    def run_inner(self) -> OperationRoundResult:
        inner_result = self._inner.execute()
        if inner_result is not None and inner_result.success:
            return self.round_success(wait=0)
        return self.round_fail('内层失败', wait=0)


def test_query_status_running_reports_op_stack(test_context, monkeypatch):
    """运行中查状态给整条链:op_stack 两层外层在前,current_op/current_node/retry_count
    与最里层一致;运行结束后链清空。

    出处:docs/develop/sr_od/backend/architecture.md「运行槽」一节。
    """
    release = threading.Event()
    inner = _BlockSecondVisitOp(test_context, release)
    outer = _RunInnerOp(test_context, inner)
    slot = RunSlot(test_context)
    # 共用的 test_context 从不真开运行门(start_running 因假控制器初始化不过而失败):
    # 运行槽的 op 路径只要「受理成功」语义,桩成恒真/空实现。
    monkeypatch.setattr(test_context.run_context, 'start_running', lambda *args, **kwargs: True)
    monkeypatch.setattr(test_context.run_context, 'finish_running', lambda *args, **kwargs: None)

    fut: Future | None = None
    try:
        enter_running_state(test_context)
        ok, fut = slot._start('mcp', op_factory=lambda ctx: outer)
        assert ok is True
        # 等内层重试一次后堵住:栈两层、内层 retry_count==1、节点名对上
        deadline = time.time() + 5
        while (len(test_context.op_stack.snapshot()) < 2
               or test_context.op_stack.snapshot()[1].retry_count != 1
               or test_context.op_stack.snapshot()[1].node != '堵住等放行') and time.time() < deadline:
            time.sleep(0.01)
        r = slot._query_status()
        assert r.state == 'running'
        assert [layer.op for layer in r.op_stack] == ['_RunInnerOp', '_BlockSecondVisitOp']
        assert r.op_stack[1].node == '堵住等放行'
        assert r.op_stack[1].retry_count == 1
        assert r.current_op == r.op_stack[-1].op
        assert r.current_node == r.op_stack[-1].node
        assert r.retry_count == r.op_stack[-1].retry_count
    finally:
        release.set()
        if fut is not None:
            fut.result(timeout=5)
        reset_running_state(test_context, outer)

    r = slot._query_status()
    assert r.state == 'success'
    assert r.op_stack == []


def test_query_status_terminal_failed(slot):
    _, fut = slot._start('mcp', op_factory=_make_op(OperationResult(success=False, status='打开游戏失败')))
    fut.result(timeout=5)
    r = slot._query_status()
    assert r.state == 'failed'
    assert r.last_status == '打开游戏失败'
    assert r.failed_node == '进入游戏'
    assert r.app == 'OpenAndEnterGame'
    assert r.op_stack == []
    assert r.current_node is None


def test_stop_idle_returns_false(slot):
    """无运行时 _stop 返回 (False, None),不调 stop_running。"""
    assert slot._stop() == (False, None)


def test_stop_running_signals_stop(slot, mock_ctx):
    """运行中 _stop 读出 source、锁外调 stop_running,返回 (True, source)。"""
    event = threading.Event()
    slot._start('http', op_factory=_make_blocking_op(event, OperationResult(success=True)))
    try:
        stopped, source = slot._stop()
        assert stopped is True and source == 'http'
        assert mock_ctx.run_context.stop_running.called
    finally:
        event.set()


# ============ SrBackendContext 委托(单槽:start_run/query_status/stop 都走 run_slot) ============

def test_context_start_run_delegates(slot, mock_ctx):
    """SrBackendContext.start_run 转发 run_slot._start,返回 (ok, future)。"""
    from sr_od.backend.backend_context import SrBackendContext

    backend = SrBackendContext(mock_ctx)
    backend.run_slot = slot
    ok, fut = backend.start_run('mcp', _make_op(OperationResult(success=True)))
    assert ok is True and fut is not None
    fut.result(timeout=5)


def test_context_start_run_rejected_when_slot_running(slot, mock_ctx):
    """单槽:run_slot 已在跑时,start_run 返 (False, None)。"""
    from sr_od.backend.backend_context import SrBackendContext

    backend = SrBackendContext(mock_ctx)
    backend.run_slot = slot
    # 先占住单跑道(blocking op),再 start_run 应被拒。
    event = threading.Event()
    slot._start('mcp', op_factory=_make_blocking_op(event, OperationResult(success=True)))
    try:
        ok, fut = backend.start_run('mcp', _make_op(OperationResult(success=True)))
        assert ok is False and fut is None
    finally:
        event.set()  # 释放后台线程


def test_context_start_run_display_name_passthrough(slot, mock_ctx):
    """start_run 的 display_name 透传到 _start 的 op_id。"""
    from sr_od.backend.backend_context import SrBackendContext

    backend = SrBackendContext(mock_ctx)
    backend.run_slot = slot
    _, fut = backend.start_run('mcp', _make_op(OperationResult(success=True)),
                               display_name='pkg.Cls')
    fut.result(timeout=5)
    assert slot.op_id == 'pkg.Cls'


def test_context_query_status_delegates(slot, mock_ctx):
    """SrBackendContext.query_status 单槽转发(idle 可达)。"""
    from sr_od.backend.backend_context import SrBackendContext

    backend = SrBackendContext(mock_ctx)
    backend.run_slot = slot
    assert backend.query_status().state == 'idle'


def test_context_stop_delegates(slot, mock_ctx):
    """SrBackendContext.stop 单槽封装(无运行时返 RunStopResult(stopped=False, source=None))。"""
    from sr_od.backend.backend_context import SrBackendContext
    from sr_od.backend.schemas import RunStopResult

    backend = SrBackendContext(mock_ctx)
    backend.run_slot = slot
    assert backend.stop() == RunStopResult(stopped=False, source=None)
