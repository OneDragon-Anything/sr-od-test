"""装备库存多重集纯重排吸收测试(``GameState.observe`` 的 ``_absorb_inventory_reorder``)。

锁的设计约定(kernel/cw_game_state.py;病灶 = 第 8 局续段实机「观察覆盖 logic 失配:equips」
4 条告警里 3 条假警,4 对名单原样取自服务日志):
- equips 账面序 = 动作 append/remove 发生序、实读序 = 模板置信降序,天然不同源;
  多重集严格相等、仅排列不同的覆盖 = 序抖动不是推算 bug:落 ``equip_inventory_reorder``
  台账行、不告警不停机、覆盖采新,吸收行注记「多重集=相等(仅序差)」;
- 数量差(同名多件)/名字差/缺件多件照真失配分流,真警不漏:4 对名单里的真差对
  (预期 4 件实读 7 件)MCP 路径落 ``mcp_mismatch`` 告警行、bot 路径落
  ``observe_vs_logic_mismatch`` 并触发停机钩子;失配告警行尾注 = 多重集判定
  「多重集=不等(多出/缺)」,前缀保持 ``观察覆盖 logic 失配`` 不动。
失配告警钩子与日志换成收集列表;缺陷行缓冲进程级共享,用前用后清场。
"""

from __future__ import annotations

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
    from collections.abc import Iterator

_SIG_LOGIC = ChannelSig(family='logic_action', actor='test')
_SIG_OBS = ChannelSig(family='obs', actor='test', screen='货币战争-备战',
                      mode='read')

# 4 对名单(服务日志原样,第 8 局续段 00:43~00:44):三对多重集相等(修前假警),一对真差(真警)。
_FAKE_0043_13 = (['生命之花', '拆装扳手', '冶金炉', '电磁弹射器'],
                 ['生命之花', '电磁弹射器', '拆装扳手', '冶金炉'])
_TRUE_0043_57 = (['生命之花', '电磁弹射器', '冶金炉', '虫洞掘进钻头'],
                 ['生命之花', '电磁弹射器', '战场进化手册', '拆装扳手',
                  '虫洞掘进钻头', '冶金炉', '动能激发剑'])
_FAKE_0044_21 = (['生命之花', '电磁弹射器', '战场进化手册', '拆装扳手',
                  '虫洞掘进钻头', '冶金炉'],
                 ['生命之花', '战场进化手册', '电磁弹射器', '拆装扳手',
                  '冶金炉', '虫洞掘进钻头'])
_FAKE_0044_36 = (['生命之花', '电磁弹射器', '拆装扳手', '冶金炉', '虫洞掘进钻头'],
                 ['生命之花', '电磁弹射器', '拆装扳手', '虫洞掘进钻头', '冶金炉'])


class _LogCollector(logging.Handler):
    """框架日志采集器(框架 logger 不往外传,pytest 的日志捕获收不到)。"""

    def __init__(self, level: int) -> None:
        super().__init__(level=level)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.fixture
def board(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.SimpleNamespace]:
    """停机钩子换成收集列表;告警与 info 日志各挂采集器;缺陷行缓冲用前用后清场。"""
    andon_rows: list[dict] = []
    monkeypatch.setattr(cw_mismatch_policy, '_ANDON_HOOK', andon_rows.append)
    consume_defect_sink()
    warn = _LogCollector(logging.WARNING)
    info = _LogCollector(logging.INFO)
    log = cw_game_state.log
    for handler in (warn, info):
        log.addHandler(handler)
    level_before = log.level
    log.setLevel(logging.INFO)
    yield types.SimpleNamespace(andon=andon_rows, warn=warn, info=info)
    for handler in (warn, info):
        log.removeHandler(handler)
    log.setLevel(level_before)
    consume_defect_sink()


def _gs_with_logic_equips(names: list[str]) -> GameState:
    """装备库存现值来源是逻辑态、名单 = names:之后观察到别的排列/名单就走失配比对链。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.equips, list(names), sig=_SIG_OBS)
    gs.write_logic(gs.equips, list(names), produced_by='test',
                   evidence='proj_test', sig=_SIG_LOGIC)
    consume_defect_sink()
    return gs


@pytest.mark.parametrize('pair', [_FAKE_0043_13, _FAKE_0044_21, _FAKE_0044_36],
                         ids=['0043-13', '0044-21', '0044-36'])
def test_multiset_equal_reorder_absorbed(
        board: types.SimpleNamespace, pair: tuple[list[str], list[str]]) -> None:
    """多重集相等、仅排列不同的覆盖(MCP 路径实况):落 ``equip_inventory_reorder``
    台账行、不告警不停机、覆盖采新,吸收行注记「多重集=相等(仅序差)」。

    期望表现(game-state.md §6 白名单机制性差异第三条):账面序 = 动作序、
    实读序 = 置信降序,天然不同源,序抖动不是推算 bug。"""
    expected, actual = pair
    gs = _gs_with_logic_equips(expected)

    with mcp_write_path():
        gs.observe(gs.equips, list(actual), sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == [
        'equip_inventory_reorder']
    assert board.andon == [], '序抖动不算真失配,不停机'
    assert gs.equips.value == list(actual), '覆盖照常 = 采新'
    assert gs.equips.source == 'observation'
    assert any('equip_inventory_reorder' in m and '多重集=相等(仅序差)' in m
               for m in board.info.messages), board.info.messages
    assert board.warn.messages == [], '无告警行'


def test_true_diff_still_mismatch_on_mcp_path(
        board: types.SimpleNamespace) -> None:
    """真差对(预期 4 件实读 7 件,MCP 路径实况):落 ``mcp_mismatch`` 告警行、
    不停机;告警行尾注 = 多重集判定(多出:实读多出的三件,缺:无),前缀保持不动。"""
    expected, actual = _TRUE_0043_57
    gs = _gs_with_logic_equips(expected)

    with mcp_write_path():
        gs.observe(gs.equips, list(actual), sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == ['mcp_mismatch']
    assert board.andon == [], 'MCP 路径只告警不停机'
    assert gs.equips.value == list(actual)
    assert len(board.warn.messages) == 1, board.warn.messages
    line = board.warn.messages[0]
    assert line.startswith('[cw!][mcp] 观察覆盖 logic 失配:equips'), line
    assert '多重集=不等' in line, line
    assert '多出:[\'动能激发剑\', \'战场进化手册\', \'拆装扳手\']' in line, line
    assert '缺:[]' in line, line


def test_true_diff_still_mismatch_off_mcp_path(
        board: types.SimpleNamespace) -> None:
    """真差对(bot 路径):照旧真失配停机 —— 真警不漏。"""
    expected, actual = _TRUE_0043_57
    gs = _gs_with_logic_equips(expected)

    gs.observe(gs.equips, list(actual), sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == [
        'observe_vs_logic_mismatch']
    assert len(board.andon) == 1, '真失配触发停机钩子'
    assert gs.equips.value == list(actual)


def test_duplicate_count_diff_not_absorbed(
        board: types.SimpleNamespace) -> None:
    """同名多件的数量差(修前同形假警的将来形态:工具数量进账后 4 把报 3 把):
    多重集不等,照真失配分流 —— 吸收器只吃排列差异,数量真差不吸收。"""
    gs = _gs_with_logic_equips(['拆装扳手', '拆装扳手', '冶金炉'])

    gs.observe(gs.equips, ['拆装扳手', '冶金炉'], sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == [
        'observe_vs_logic_mismatch']
    assert len(board.andon) == 1
    assert any('多重集=不等' in m and '缺' in m for m in board.warn.messages)


def test_duplicate_reorder_with_same_counts_absorbed(
        board: types.SimpleNamespace) -> None:
    """同名多件的纯重排(两把扳手对调位置):Counter 相等,吸收 —— 数量语义在键内。"""
    gs = _gs_with_logic_equips(['拆装扳手', '冶金炉', '拆装扳手'])

    gs.observe(gs.equips, ['拆装扳手', '拆装扳手', '冶金炉'], sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == [
        'equip_inventory_reorder']
    assert board.andon == []
    assert gs.equips.value == ['拆装扳手', '拆装扳手', '冶金炉']
