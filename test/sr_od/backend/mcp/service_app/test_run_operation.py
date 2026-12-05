"""MCP 工具 run_operation 把动作 op 的拒绝交回调用方的链路。"""

import asyncio
from unittest.mock import MagicMock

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
