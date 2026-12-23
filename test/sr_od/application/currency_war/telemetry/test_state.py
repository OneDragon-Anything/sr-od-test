"""telemetry.state 的运行记录收尾口 ``close_open_run``。

锁的设计约定:有开了还没收尾的运行记录才收尾(返回 True,缓冲里的流水行写盘
一次);已经收尾过、或者还没有运行记录,什么都不做(返回 False)。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.kernel import cw_state_journal
from sr_od.application.currency_war.telemetry import state as cw_state

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def clean_run_state() -> Iterator[None]:
    """运行记录态是模块级单例:进场先复位,离场再复位(防跨测试串染)。"""
    cw_state.reset_run_state()
    yield
    cw_state.reset_run_state()


def test_close_open_run_only_closes_unclosed_run(
    clean_run_state: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """没有运行记录、已经收尾过 → 不收尾(缓冲不写盘,返回 False);开了没收尾
    → 收尾(缓冲写盘恰一次,返回 True)。"""
    flushes: list[int] = []
    monkeypatch.setattr(cw_state_journal, 'flush_pending',
                        lambda: flushes.append(1) or 1)

    assert cw_state.close_open_run('abandoned', '还没有运行记录') is False
    assert flushes == []

    cw_state.ensure_run_started(owner=object(), difficulty='')
    assert cw_state.close_open_run('abandoned', '开了没收尾') is True
    assert flushes == [1], '收尾要把缓冲里的流水行写盘,且只写一次'

    assert cw_state.close_open_run('abandoned', '已经收尾过') is False
    assert flushes == [1], '已经收尾过的运行记录不重复收尾'
