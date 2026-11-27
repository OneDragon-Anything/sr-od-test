"""对局采集器 ``extract_frame`` 的羁绊计数(board)记录测试。

锁的设计约定(契约正文 = ``cw_match_recorder`` 模块 docstring 的「羁绊计数」条与
``extract_frame`` docstring):

- 备战族关键帧(识别标志「备战阶段」「收起」)→ 记录的 board = 用采集器自己读出的
  上阵行算出的值;**不取回执的 board**(采集器是独立进程,没有对局上下文,
  回执里是空表);
- 其余关键帧(结算 / 团灭 / 补给 / 刷新概率 / 简报)→ 空表。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import sr_od.application.currency_war.telemetry.cw_match_recorder as rec_mod
from sr_od.application.currency_war.kernel.cw_bond_equips import (
    _recount_board,
)
from sr_od.application.currency_war.kernel.cw_game_state import Unit

#: 采集器本帧读出的上阵行:前排两人 + 后排一人(含一个三星的千星商会成员,
#: 让「只数三星」的羁绊在期望值里有值)。
_FRONT_HITS: list[tuple[int, Unit]] = [
    (1, Unit(char_id='云璃', star=1)), (2, Unit(char_id='灵砂', star=1))]
_BACK_HITS: list[tuple[int, Unit]] = [
    (1, Unit(char_id='知更鸟·晴歌', star=3))]


def _stub(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """识别依赖全桩:读屏回执的 board 故意给非空值(证明采集器不取它);
    返回不带对局对象的 ctx(独立进程形态)。"""
    monkeypatch.setattr(rec_mod, 'read_phase_round', lambda *a, **k: (1, 1))
    monkeypatch.setattr(rec_mod, 'read_game_state', lambda *a, **k: SimpleNamespace(
        gold=10, hp=None, hp_readable=False, gold_readable=True,
        level=3, level_readable=True, board={'回执里的值': 7}))
    monkeypatch.setattr(rec_mod, 'read_deployed_rows',
                        lambda *a, **k: (_FRONT_HITS, _BACK_HITS))
    monkeypatch.setattr(rec_mod, 'read_bench_view', lambda *a, **k: None)
    return SimpleNamespace(cw_match=None)


@pytest.mark.parametrize('anchor', rec_mod.PREP_ANCHORS)
def test_prep_anchor_board_computed_from_own_rows(
        monkeypatch: pytest.MonkeyPatch, anchor: str) -> None:
    """备战族关键帧 → board = 用读出的上阵行算出的值,不是回执里的值。"""
    ctx = _stub(monkeypatch)
    rec = rec_mod.extract_frame(ctx, object(), templates=None, anchor=anchor)
    units = [u for hits in (_FRONT_HITS, _BACK_HITS) for _s, u in hits]
    assert rec['board'] == _recount_board(units)
    assert rec['board']['仙舟舰队'] == 2 and rec['board']['千星商会'] == 1, \
        '期望值本身应当非空(防等式两边同时算空)'
    assert rec['board'] != {'回执里的值': 7}, '采集器不取回执的 board'


def test_non_prep_anchor_board_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """非备战族关键帧(结算屏)→ 空表,哪怕上阵行读得出来。"""
    ctx = _stub(monkeypatch)
    rec = rec_mod.extract_frame(ctx, object(), templates=None, anchor='挑战结束')
    assert rec['board'] == {}
    assert rec['deployed_n'] == 3, '上阵行照常记录,只有 board 不算'
