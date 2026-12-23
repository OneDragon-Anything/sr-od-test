"""``SrBackendContext.char_base_skills`` 转发的单元测试。

锁的设计约定(方法 docstring = ``backend_context.py::char_base_skills``,
实现 = 同模块内对 ``data_lookup.char_base_skills`` 的一行转发):

- 入参按名字原样转给 ``data_lookup.char_base_skills``,服务取 ctx 上惰性构造的
  ``character_service``;
- 返回值原样返回,不包装;
- 不做就绪校验:ctx 未就绪也能查询,``_ensure_ready`` 不被调用。

ctx 用 MagicMock,搭法同 ``test_lookup_character.py``;查询函数打桩,不真查数据。
"""
from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

import sr_od.backend.data_lookup as data_lookup
from sr_od.backend.backend_context import SrBackendContext


def test_forwards_args_by_name_and_returns_as_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """名字按位置转发,ctx 的角色服务原样传入,返回值不包装。"""
    ctx = MagicMock()
    backend = SrBackendContext(ctx)
    sentinel: tuple = (('战技', '桩技能', '固定内容'),)

    received: dict[str, Any] = {}

    def fake_char_base_skills(character_service: Any, cw_name: str) -> tuple:
        received['character_service'] = character_service
        received['cw_name'] = cw_name
        return sentinel

    monkeypatch.setattr(data_lookup, 'char_base_skills', fake_char_base_skills)

    result = backend.char_base_skills('瓦尔特')

    assert result is sentinel
    assert received['character_service'] is ctx.character_service
    assert received['cw_name'] == '瓦尔特'


def test_no_readiness_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """ctx 未就绪也能查询:``_ensure_ready`` 不被调用,查询照常返回。"""
    ctx = MagicMock()
    ctx.ready_for_application = False
    backend = SrBackendContext(ctx)
    ensure_calls: list[int] = []

    monkeypatch.setattr(backend, '_ensure_ready', lambda: ensure_calls.append(1))
    monkeypatch.setattr(data_lookup, 'char_base_skills',
                        lambda character_service, cw_name: ())

    assert backend.char_base_skills('瓦尔特') == ()
    assert ensure_calls == []
