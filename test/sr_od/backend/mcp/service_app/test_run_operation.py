"""MCP 工具 run_operation 把动作 op 的拒绝交回调用方的链路;货币战争 op 交回
后果声明时,运行结果 data 在 block=True 出口经 run_result_data_of 整形(字段改名、
附登记簿待处理弹窗;出处 = 迭代 2026-12-11-cw-receipt-next-screen design §2.4)。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from one_dragon.base.operation.operation_base import OperationBase, OperationResult
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_overlay_register import (
    KIND_SCREEN_NAMES,
    register_screen_change,
)
from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl
from sr_od.backend import operation_registry
from sr_od.backend.backend_context import SrBackendContext
from sr_od.backend.mcp.service_app import make_run_operation


def test_constructor_rejection_returns_reason_to_caller(mock_ctx: MagicMock) -> None:
    """动作 op 在构造那一步拒绝调用方(拖角色 op 收到非法的域):op 没有被执行,
    两种读法都拿到带原因的文案——block=True 的返回 status 以「operation 运行失败: 执行异常: 」开头,
    之后 get_run_status 的 last_status 以「执行异常: 」开头;全程零点击零拖拽
    (出处:skills/sr-od-dev-currency-war/references/flow/action-op.md §1「校验落点契约」)。"""
    backend = SrBackendContext(mock_ctx)

    res = asyncio.run(make_run_operation(backend)(
        op_id='CwActionMoveUnitOp', block=True,
        args={'param': {'src_domain': 'mid', 'src_slot': 1,
                        'dst_domain': 'front', 'dst_slot': 1}}))

    reason = "CwActionMoveUnitParam domain='mid' 非法(front/back/bench)"
    assert res.success is False
    assert res.status == f'operation 运行失败: 执行异常: {reason}'
    st = backend.query_status()
    assert st.state == 'failed' and st.last_status == f'执行异常: {reason}'
    mock_ctx.controller.click.assert_not_called()
    mock_ctx.controller.drag_to.assert_not_called()


def test_world_decl_data_is_shaped_at_exit(
        mock_ctx: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    """运行结果是货币战争的后果声明(WorldDecl)时,block=True 出口经
    run_result_data_of 整形:next_screen 改名 predicted_next_screen、附登记簿里
    待处理的弹窗,键集恰为四个。假 op 用 OperationBase 最简框架(execute 直接
    交回声明;带节点的 Operation 在此框架下节点不执行,data 是空);对局会话
    挂在 mock_ctx 上、登记簿条目手工登记——生成端(开件/选卡上报的登记与消费)
    由 cw_op 侧 test_cw_run_result.py 跑真实上报函数盖住。只替换
    resolve_unique_op 一个函数:真的 validate_args/coerce_params 对构造只收
    ctx 的假 op 类本来就能过。"""
    class _DeclOp(OperationBase):
        """最简框架假 op:execute 直接交回带声明的结果,不碰 ctx。"""

        def __init__(self, ctx) -> None:
            OperationBase.__init__(self)
            self.ctx = ctx
            self.op_name = '_DeclOp'

        def execute(self) -> OperationResult:
            return self.op_success('ok', data=WorldDecl(
                next_screen='货币战争-备战', trigger='open_box', slots=(3,)))

    session = SimpleNamespace()
    mock_ctx.cw_match = SimpleNamespace(session=session)
    gs = game_state_of(session)
    register_screen_change(gs, 'box_card', KIND_SCREEN_NAMES['box_card'],
                           source='test', slot=3)

    monkeypatch.setattr(operation_registry, 'resolve_unique_op',
                        lambda op_id: _DeclOp)
    backend = SrBackendContext(mock_ctx)
    res = asyncio.run(make_run_operation(backend)(op_id='X', block=True))

    assert res.success is True
    assert res.data == {
        'predicted_next_screen': '货币战争-备战',
        'trigger': 'open_box',
        'slots': [3],
        'pending_overlays': [{'kind': 'box_card',
                              'screen_name': '货币战争-备战-武装箱选择', 'slot': 3}]}
