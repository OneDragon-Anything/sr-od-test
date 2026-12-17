"""``nodes_of_plane`` 测试(镜像 kernel/cw_plane_table.py 的这个函数)。

锁的设计约定(契约正文 = 函数 docstring):

- 真值源 = ``gs.node_books.plane_node_table``,表在场直接取表长(写端保证表在场即完整);
- 表缺 → 回退节点序列表按**当前位面**取长(场字段在就用它,否则用默认表;当前位面从
  状态容器节点读口取);当前位面取不到、或序列表缺该位面,才退第 1 位面长,告警写明
  答的是哪一位面、用的是哪一位面的长度。

零文件 IO;回退告警的一次性指纹表用 monkeypatch 换成本用例自己的(不打桩 logger,
用指纹表空不空锁「回退路径有没有走」)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel import cw_plane_table
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    NodeKey,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_plane_table import nodes_of_plane

_SIG = ChannelSig(family='obs', actor='test', screen='货币战争-备战', mode='read')


def test_missing_table_falls_back_to_current_plane_length(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """第 2 位面、没有表 → 回退**当前位面**的模型表长 7(按位面回退错成第 1 位面长 9)。"""
    monkeypatch.setattr(cw_plane_table, '_NODES_OF_PLANE_WARNED', set())
    session = SimpleNamespace()
    gs = game_state_of(session)
    gs.observe(gs.node, NodeKey(plane=2, round_num=4), sig=_SIG)

    assert nodes_of_plane(session) == 7


def test_table_present_returns_table_length_without_fallback(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """有表(9 项)→ 得表长 9,不记回退告警(一次性指纹表保持空 = 回退路径没走)。"""
    monkeypatch.setattr(cw_plane_table, '_NODES_OF_PLANE_WARNED', set())
    session = SimpleNamespace()
    gs = game_state_of(session)
    gs.node_books.plane_node_table = ['reward', 'reward', 'battle', 'battle',
                                      'supply', 'battle', 'encounter', 'reward', 'boss']

    assert nodes_of_plane(session) == 9
    assert set() == cw_plane_table._NODES_OF_PLANE_WARNED
