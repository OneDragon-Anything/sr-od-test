"""账号实例 MCP 工具(instance_app)的工具面测试。

业务在 ``SrBackendContext`` 的 ``list_instances`` / ``switch_instance``
(行为测试见 test_backend_context.py 账号实例对齐段);本文件锁工具面:
委托与 Out 转换、注册、annotations 双标。
"""

from unittest.mock import MagicMock

from sr_od.backend.mcp.instance_app import make_list_instances, make_switch_instance
from sr_od.backend.schemas import (
    InstanceInfo,
    InstanceListOut,
    InstanceListResult,
    InstanceOut,
)


def test_list_instances_converts_and_delegates() -> None:
    """list_instances tool 委托 backend 并转 InstanceListOut(嵌套 instances 同步转换)。"""
    backend = MagicMock()
    backend.list_instances.return_value = InstanceListResult(
        current_instance_idx=2,
        instances=[InstanceInfo(idx=1, name='账号01', active=False),
                   InstanceInfo(idx=2, name='账号02', active=True)])
    out = make_list_instances(backend)()
    assert isinstance(out, InstanceListOut)
    assert out.current_instance_idx == 2
    assert [(i.idx, i.active) for i in out.instances] == [(1, False), (2, True)]


def test_switch_instance_converts_and_delegates() -> None:
    """switch_instance tool 委托 backend 并转 InstanceOut。"""
    backend = MagicMock()
    backend.switch_instance.return_value = InstanceInfo(idx=2, name='账号02', active=True)
    out = make_switch_instance(backend)(instance_idx=2)
    assert isinstance(out, InstanceOut)
    assert (out.idx, out.name, out.active) == (2, '账号02', True)
    backend.switch_instance.assert_called_once_with(2)


def test_instance_tools_registered_and_annotated() -> None:
    """两工具注册进玩家面;list_instances 标只读,switch_instance 是操作类(不标只读)。"""
    from sr_od.backend.mcp.app import create_mcp_server

    mcp = create_mcp_server(MagicMock(), mode='player')
    names = set(mcp._tool_manager._tools.keys())
    assert {'list_instances', 'switch_instance'} <= names
    assert mcp._tool_manager._tools['list_instances'].annotations.read_only_hint is True
    switch_ann = mcp._tool_manager._tools['switch_instance'].annotations
    assert switch_ann is None or switch_ann.read_only_hint is None
