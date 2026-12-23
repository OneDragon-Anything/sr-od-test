"""character_lookup 角色静态信息查询工具的注册冒烟与转发测试。

匹配与装配的查询断言（数字 id 命中、精确/模糊/多候选、过滤与列清单、
with_ascension 链路）在被测函数搬进 ``sr_od.backend.data_lookup`` 后随迁，
住在 test/sr_od/backend/test_data_lookup.py；这里锁：

- 注册冒烟：MCPServer 含 character_lookup 只读工具，首句「观察类」且不再有
  「零 IO」（查询改为用到时才取数），query 参数带 Field 描述；
- 转发：工具函数把入参按位置转给收敛层 ``backend.lookup_character``，
  省略参数转发默认值，收敛层的结果原样返回。
"""

import asyncio
from unittest.mock import MagicMock

from mcp.server import MCPServer

from sr_od.backend.mcp.character_tools import register_character_tools


class _CapturingMcp:
    """假的 mcp 对象:``tool`` 装饰器原样放行并按函数名记录,供直接调用工具函数。"""

    def __init__(self) -> None:
        self.registered: dict[str, object] = {}

    def tool(self, **kwargs: object):
        def _decorator(fn):
            self.registered[fn.__name__] = fn
            return fn
        return _decorator


def test_register_character_tools_smoke() -> None:
    """注册冒烟：MCPServer 含 character_lookup 只读工具；首句「观察类」、
    说明里没有「零 IO」；query 参数带 Field 描述（od-dev-write-backend §2.3/§2.4/§2.6 规范）。"""
    mcp = MCPServer('test')
    register_character_tools(mcp, backend=None)
    tool_list = asyncio.run(mcp.list_tools())
    assert 'character_lookup' in {t.name for t in tool_list}
    char_tool = next(t for t in tool_list if t.name == 'character_lookup')
    assert char_tool.annotations.read_only_hint is True
    assert char_tool.description.startswith('观察类')
    assert '零 IO' not in char_tool.description
    query_schema = char_tool.input_schema['properties']['query']
    assert '查询词' in query_schema['description']


def test_character_lookup_forwards_to_backend_and_returns_as_is() -> None:
    """入参按位置转给收敛层,收敛层返回值原样返回;省略参数转发默认值。"""
    fake_mcp = _CapturingMcp()
    backend = MagicMock()
    sentinel = {'status': 'success', 'message': None, 'data': {'cn': '黄泉'}}
    backend.lookup_character.return_value = sentinel
    register_character_tools(fake_mcp, backend=backend)
    tool_fn = fake_mcp.registered['character_lookup']

    result = tool_fn('黄泉', 5, '虚无', '雷', False, True)

    assert result is sentinel
    backend.lookup_character.assert_called_once_with('黄泉', 5, '虚无', '雷', False, True)

    backend.lookup_character.reset_mock()
    tool_fn()
    backend.lookup_character.assert_called_once_with('', None, None, None, False, False)
