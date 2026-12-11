"""``SrBackendContext.lookup_light_cone`` 转发的单元测试。

锁的设计约定(方法 docstring = ``backend_context.py::lookup_light_cone``,
实现 = 同模块内对 ``data_lookup.lookup_light_cone`` 的一行转发):

- 入参按名字原样转给 ``data_lookup.lookup_light_cone``,省略的参数转发方法自己的默认值;
  服务取 ctx 上惰性构造的 ``light_cone_service`` 与 ``material_service``;
- 返回值原样返回,不包装;
- 不做就绪校验:ctx 未就绪也能查询,``_ensure_ready`` 不被调用。

ctx 用 MagicMock,搭法同 ``test_goto_screen.py``;查询函数打桩,不真查数据。
"""
from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

import sr_od.backend.data_lookup as data_lookup
from sr_od.backend.backend_context import SrBackendContext


def _capture_fake(received: dict[str, Any], sentinel: dict) -> Any:
    """造一个和 ``data_lookup.lookup_light_cone`` 同签名的桩:记录收到的实参,返回 sentinel。"""

    def fake_lookup(light_cone_service: Any, material_service: Any, query: str = '',
                    rarity: int | None = None, path_id: str | None = None,
                    list_all: bool = False, with_ascension: bool = False) -> dict:
        received['light_cone_service'] = light_cone_service
        received['material_service'] = material_service
        received['params'] = {
            'query': query, 'rarity': rarity, 'path_id': path_id,
            'list_all': list_all, 'with_ascension': with_ascension,
        }
        return sentinel

    return fake_lookup


def test_forwards_args_by_name_and_returns_as_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """显式入参与省略入参都按名字原样转发,ctx 的两个服务原样传入,返回值不包装。"""
    ctx = MagicMock()
    backend = SrBackendContext(ctx)
    sentinel = {'status': 'success', 'message': None, 'data': {'name': '惊魂夜'}}

    received: dict[str, Any] = {}
    monkeypatch.setattr(data_lookup, 'lookup_light_cone',
                        _capture_fake(received, sentinel))
    result = backend.lookup_light_cone(query='惊魂夜', rarity=5, path_id='destruction',
                                       list_all=False, with_ascension=True)

    assert result is sentinel
    assert received['light_cone_service'] is ctx.light_cone_service
    assert received['material_service'] is ctx.material_service
    assert received['params'] == {'query': '惊魂夜', 'rarity': 5, 'path_id': 'destruction',
                                  'list_all': False, 'with_ascension': True}

    received.clear()
    backend.lookup_light_cone()
    assert received['params'] == {'query': '', 'rarity': None, 'path_id': None,
                                  'list_all': False, 'with_ascension': False}


def test_no_readiness_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """ctx 未就绪也能查询:``_ensure_ready`` 不被调用,查询照常返回。"""
    ctx = MagicMock()
    ctx.ready_for_application = False
    backend = SrBackendContext(ctx)
    ensure_calls: list[int] = []

    def fake_lookup(*args: Any, **kwargs: Any) -> dict:
        return {'status': 'not_found', 'message': '查询词为空', 'data': None}

    monkeypatch.setattr(backend, '_ensure_ready', lambda: ensure_calls.append(1))
    monkeypatch.setattr(data_lookup, 'lookup_light_cone', fake_lookup)

    result = backend.lookup_light_cone(query='')

    assert ensure_calls == []
    assert result == {'status': 'not_found', 'message': '查询词为空', 'data': None}
