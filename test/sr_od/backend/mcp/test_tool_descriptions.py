"""MCP 工具说明的契约测试：每个注册出来的工具，说明正文里都有 Returns: 段。

各家 agent 客户端默认不把返回结构说明交给模型，调用方必须知道的返回含义只能写在工具说明正文里
（写法见开发 skill od-dev-write-backend 的工具说明一节）。
"""

from unittest.mock import MagicMock

from sr_od.backend.mcp.app import create_mcp_server


def test_every_registered_tool_has_returns_section() -> None:
    """全量工具面下，每个工具的说明正文里都有 Returns: 段。

    期望表现：新写或改写工具说明时漏了 Returns: 段，这条就红。
    故障形态：返回字段的含义只写在返回模型的字段说明里，agent 读不到。
    """
    mcp = create_mcp_server(MagicMock(), mode='dev')
    missing = sorted(
        name for name, tool in mcp._tool_manager._tools.items()
        if 'Returns:' not in (tool.description or '')
    )
    assert missing == []
