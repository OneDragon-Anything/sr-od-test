"""对账只告警测试:MCP 这条路上的真失配不停机。

锁的设计约定(kernel/cw_game_state.py 的缺陷行发出口 ``_emit_defect``):

- 来源标记的判定式为真(在 ``mcp_write_path`` 的范围里,或现在的容器是手动局的)且行
  类别是真失配 → 类别改成 ``mcp_mismatch``;行照常进台账、照常外送;另打一条
  ``[cw!][mcp]`` 告警;不调停机钩子;
- 判定在发出口:不经路由层、直接调发出口的写入点同样被盖住;
- 豁免行、随机态行(开局预填值被首次观察覆盖)的类别不变、照旧无告警无停机;
- 判定式为假时与现状一致:真失配类别不变、``[cw!][gs]`` 告警、调停机钩子、来源名不带
  后缀。

缺陷行缓冲是进程级共享的,每条用例开头取走残留;停机钩子与缺陷行外送出口都换成
收集列表;框架日志不传到 pytest 的日志捕获,告警另挂采集器。
"""

from __future__ import annotations

import contextlib
import logging
import types
from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.kernel import cw_game_state, cw_mismatch_policy
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
    consume_defect_sink,
    mcp_write_path,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from contextlib import AbstractContextManager

    OnMcpPath = Callable[[pytest.MonkeyPatch], AbstractContextManager]

_SUFFIX = cw_game_state.MCP_ACTOR_SUFFIX
_SIG_LOGIC = ChannelSig(family='logic_action', actor='test')
_SIG_OBS = ChannelSig(family='obs', actor='test', screen='货币战争-备战',
                      mode='read')
_SIG_OBS_SHOP = ChannelSig(family='obs', actor='test', screen='货币战争-备战-开商店',
                           mode='read')

_MCP_WARN = '[cw!][mcp] 观察覆盖 logic 失配:gold 预期[50] 实读[49](MCP 路径:只告警不停机)'
_GS_WARN = '[cw!][gs] 观察覆盖 logic 失配:gold 预期[50] 实读[49](§2.3 观察赢)'


class _WarningCollector(logging.Handler):
    """框架日志采集器(框架 logger 不往外传,pytest 的日志捕获收不到)。"""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.fixture
def board(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.SimpleNamespace]:
    """停机钩子、缺陷行外送出口换成收集列表;手动局供给槽清空;告警日志挂采集器。"""
    andon_rows: list[dict] = []
    sink_rows: list[dict] = []
    monkeypatch.setattr(cw_mismatch_policy, '_ANDON_HOOK', andon_rows.append)
    monkeypatch.setattr(cw_game_state, '_DEFECT_SINK', sink_rows.append)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', None)
    consume_defect_sink()
    collector = _WarningCollector()
    log = cw_game_state.log
    log.addHandler(collector)
    level_before = log.level
    log.setLevel(logging.WARNING)
    yield types.SimpleNamespace(andon=andon_rows, sink=sink_rows, log=collector)
    log.removeHandler(collector)
    log.setLevel(level_before)
    consume_defect_sink()


def _gs_with_logic_gold_50() -> GameState:
    """金币现值来源是逻辑态、值 50:之后观察到 49 就是真失配(推算被实读证伪)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.gold, 50, sig=_SIG_OBS)
    gs.write_logic(gs.gold, 50, produced_by='test', evidence='proj_test',
                   sig=_SIG_LOGIC)
    return gs


def _observe_gold_49(gs: GameState) -> None:
    gs.observe(gs.gold, 49, sig=_SIG_OBS)


def _via_write_path(monkeypatch: pytest.MonkeyPatch) -> contextlib.AbstractContextManager:
    """判定式置真的第一种方式:调用方自己设的 MCP 路径范围(观察器、开局原语)。"""
    return mcp_write_path()


def _via_manual_container(monkeypatch: pytest.MonkeyPatch) -> contextlib.AbstractContextManager:
    """判定式置真的第二种方式:现在的容器是手动局的(动作 op 上报走这一项)。"""
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    return contextlib.nullcontext()


@pytest.mark.parametrize('mark_mcp_path', [_via_write_path, _via_manual_container],
                         ids=['write-path', 'manual-container'])
def test_true_mismatch_on_mcp_path_only_warns(
        board: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
        mark_mcp_path: OnMcpPath) -> None:
    """MCP 这条路上的真失配(经路由层):类别改成告警行、照常进台账与外送、打告警、
    不停机;观察照常覆盖。

    期望表现(对账与失配处置):这条路上的调用方不一定按设想去观察、去调动作 op,
    失配在这条路上是常态而不是推算 bug。"""
    gs = _gs_with_logic_gold_50()

    with mark_mcp_path(monkeypatch):
        _observe_gold_49(gs)

    assert [(r['kind'], r['actor']) for r in consume_defect_sink()] == [
        ('mcp_mismatch', f'test{_SUFFIX}')]
    assert [r['kind'] for r in board.sink] == ['mcp_mismatch'], '行照常外送'
    assert board.log.messages == [_MCP_WARN]
    assert board.andon == [], '不调停机钩子'
    assert gs.gold.value == 49, '观察照常覆盖'


def test_direct_emit_points_downgraded_too(board: types.SimpleNamespace) -> None:
    """不经路由层、直接调发出口的写入点(缺省类别 = 真失配):同样改成告警行、不停机。"""
    with mcp_write_path():
        cw_game_state._emit_defect(field_name='equips', expected=1, actual=2,
                                   evidence=None, sig=_SIG_OBS)

    assert [(r['kind'], r['actor']) for r in consume_defect_sink()] == [
        ('mcp_mismatch', f'test{_SUFFIX}')]
    assert board.andon == []
    assert board.log.messages, '告警照打'
    assert all(m.startswith('[cw!][mcp]') for m in board.log.messages)


def test_exempt_and_rand_rows_untouched_on_mcp_path(
        board: types.SimpleNamespace) -> None:
    """判定式为真时的豁免行、随机态行照旧:类别不变、照常落行、无告警无停机;
    只有来源名按来源标记带后缀。"""
    exempted = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    exempted.observe(exempted.free_refresh_left, 5, sig=_SIG_OBS_SHOP)
    exempted.write_logic(exempted.free_refresh_left, 5, produced_by='test',
                         evidence='effect_node', sig=_SIG_LOGIC)
    random_seeded = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    random_seeded.write_logic_rand(random_seeded.gold, 50, produced_by='test',
                                   evidence='proj_test', sig=_SIG_LOGIC)

    with mcp_write_path():
        exempted.observe(exempted.free_refresh_left, 0, sig=_SIG_OBS_SHOP)   # 命中豁免注册表
        random_seeded.observe(random_seeded.gold, 49, sig=_SIG_OBS)   # 覆盖随机态

    assert sorted((r['kind'], r['actor']) for r in consume_defect_sink()) == sorted([
        ('exempt_mismatch', f'test{_SUFFIX}'),
        ('logic_rand_outcome', f'test{_SUFFIX}'),
    ])
    assert board.log.messages == []
    assert board.andon == []


def test_off_mcp_path_true_mismatch_still_stops(
        board: types.SimpleNamespace) -> None:
    """判定式为假(bot 的画面 op、bot 的动作上报):真失配照旧停机,来源名不带后缀。"""
    gs = _gs_with_logic_gold_50()

    _observe_gold_49(gs)
    cw_game_state._emit_defect(field_name='equips', expected=1, actual=2,
                               evidence=None, sig=_SIG_OBS)

    assert [(r['kind'], r['actor']) for r in consume_defect_sink()] == [
        ('observe_vs_logic_mismatch', 'test'),
        ('observe_vs_logic_mismatch', 'test'),
    ]
    assert len(board.andon) == 2, '两处真失配各触发一次停机钩子'
    assert all(r['kind'] == 'observe_vs_logic_mismatch' for r in board.andon)
    assert _GS_WARN in board.log.messages
    assert not any(m.startswith('[cw!][mcp]') for m in board.log.messages)
