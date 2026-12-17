"""HTTP ``/game/run/operation`` 与 MCP ``run_operation`` 的参数规整同契约测试
(``handle_game_run_operation`` 的镜像文件)。

期望表现(出处 = docs/develop/sr_od/backend/architecture.md「自定义 operation
运行入口」节 + ``src/sr_od/backend/mcp/service_app.py`` ``make_run_operation``):
带联合类型参数的 op(参数字典带 ``__type__`` 选分支),经两个入口拿到的
``op_factory`` 构造出的 operation 持有同一形态的参数对象——都是
``from_dict`` 规整后的参数实例,不是裸 dict;规整可行性失败的调用回
``200 + {started: False, error}``,不变成 500。两条用例都不连真服务:
backend 用 ``MagicMock``,从 ``start_run`` 收到的 ``op_factory`` 手动构造
op(规整发生在 factory 内,与槽内执行同一份代码)。
"""

import asyncio
import json
from concurrent.futures import Future
from unittest.mock import MagicMock

from sr_od.application.currency_war.kernel.cw_vocab import CwActionPickInvestEnvParam
from sr_od.backend.schemas import RunStatusResult

#: 带联合类型参数的真实 op(投资类,CwActionPickInvestStrategyParam | CwActionPickInvestEnvParam)
_PICK_INVEST = ('sr_od.application.currency_war.operations.cw_op'
                '.cw_pick_invest_action.CwActionPickInvestOp')


class _FakeRequest:
    """query 走 dict、body 走给定 dict 的假 request(够 handle_game_run_operation 用)。"""

    def __init__(self, query: dict, body: dict | None) -> None:
        self.query_params = query
        self._body = body

    async def json(self) -> dict:
        return self._body if self._body is not None else {}


def _start_ok_backend() -> MagicMock:
    backend = MagicMock(name='SrBackendContext')
    backend.start_run.return_value = (True, Future())
    # query_status 返回真 dataclass:MCP 侧 block=False 出口 asdict 深拷贝字段,MagicMock 不可拷
    backend.query_status.return_value = RunStatusResult(
        state='running', source='http',
        started_at='2026-07-02T00:00:00', duration_seconds=1.0)
    return backend


def test_union_param_args_are_coerced_same_as_mcp_entry(mock_ctx: MagicMock) -> None:
    """同一个带 ``__type__`` 的联合类型参数调用,经 MCP 收敛层入口和经 HTTP
    处理函数,构造出的 operation 持有的参数一致:都是按 ``__type__`` 选出的
    参数类实例(不是裸 dict),字段值相同。"""
    from sr_od.backend.http.service_routes import handle_game_run_operation
    from sr_od.backend.mcp.service_app import make_run_operation

    payload = {'param': {'__type__': 'CwActionPickInvestEnvParam', 'slot': 2}}

    mcp_backend = _start_ok_backend()
    asyncio.run(make_run_operation(mcp_backend)(
        op_id=_PICK_INVEST, block=False, args=payload))
    mcp_factory = mcp_backend.start_run.call_args.args[1]
    op_mcp = mcp_factory(mock_ctx)

    http_backend = _start_ok_backend()
    request = _FakeRequest({'op_id': _PICK_INVEST, 'block': 'false'}, payload)
    resp = asyncio.run(handle_game_run_operation(http_backend, request))
    assert resp.status_code == 200
    assert json.loads(resp.body.decode('utf-8'))['started'] is True
    http_factory = http_backend.start_run.call_args.args[1]
    op_http = http_factory(mock_ctx)

    assert type(op_http.param) is type(op_mcp.param) is CwActionPickInvestEnvParam
    assert op_http.param.slot == op_mcp.param.slot == 2


def test_coerce_failure_returns_error_not_500() -> None:
    """联合类型参数的字典没带 ``__type__`` → 规整可行性失败,校验层拦下,
    回 ``200 + {started: False, error}``(error 带可选类名),不占跑道。"""
    from sr_od.backend.http.service_routes import handle_game_run_operation

    backend = _start_ok_backend()
    request = _FakeRequest({'op_id': _PICK_INVEST, 'block': 'false'},
                           {'param': {'slot': 2}})
    resp = asyncio.run(handle_game_run_operation(backend, request))
    assert resp.status_code == 200
    data = json.loads(resp.body.decode('utf-8'))
    assert data['started'] is False
    assert '__type__' in data['error']
    backend.start_run.assert_not_called()
