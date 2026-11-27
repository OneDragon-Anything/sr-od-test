"""``read_game_state`` 回执里的羁绊计数(board)取值测试。

锁的设计约定(契约正文 = ``cw_observation.GameStateReadReceipt`` docstring 与
``read_game_state`` 内 board 取值处的注释):

- 回执的 board **不是本帧读数**:等于状态容器按它现有上阵行算出的值;读屏入口
  不读羁绊面板、不做仲裁;
- 没有对局上下文(局外 / 离线 / 独立进程)= 空表。

读屏入口是个大漏斗,本文件只桩掉与本断言无关的读数函数(金/血量/等级/商店等),
驱动它走生产 heavy 观察走的全量路径。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import sr_od.application.currency_war.obs.cw_observation as mod
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    DeployedView,
    Unit,
    game_state_of,
)

#: 与 board 无关的读数函数 → 固定返回「读不到」(签名各异,统一吃掉全部入参)。
_UNRELATED_READERS: tuple[str, ...] = (
    'read_gold_settled', 'read_hp_opt', 'read_node_type', 'read_xp_progress',
    'read_level_raw_opt', 'read_enemy_difficulty', 'read_level_up_cost',
    'read_streak', 'read_shop_cards', 'read_refresh_probs',
)

_OBS_SIG = ChannelSig(family='obs', actor='test', mode='read')


def _stub_unrelated_readers(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """桩掉无关读数(留证函数一并静音,防落截图);返回面板读数的调用轨迹。"""
    for name in _UNRELATED_READERS:
        monkeypatch.setattr(mod, name, lambda *a, **k: None)
    monkeypatch.setattr(mod, 'read_phase_round', lambda *a, **k: (1, 1))
    monkeypatch.setattr(mod, 'resolve_paddle_pair', lambda *a, **k: (None, None))
    monkeypatch.setattr(mod, 'obs_conflict', lambda *a, **k: None)
    board_reads: list[str] = []
    monkeypatch.setattr(
        mod, '_board_pairs',
        lambda *a, **k: board_reads.append('panel') or ({}, False))
    return board_reads


def _ctx(match: SimpleNamespace | None) -> SimpleNamespace:
    """最小 ctx:带/不带对局对象;OCR 服务给空结果。"""
    return SimpleNamespace(
        cw_match=match,
        ocr_service=SimpleNamespace(get_ocr_result_list=lambda **k: []))


def test_receipt_board_is_computed_value_not_panel_read(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """备战帧全量读:回执 board = 状态容器现算值(面板读数函数没被调用),
    本漏斗不改上阵行。"""
    board_reads = _stub_unrelated_readers(monkeypatch)
    session = SimpleNamespace()
    ctx = _ctx(SimpleNamespace(session=session))
    gs = game_state_of(session)
    view = DeployedView(
        front_slots=[Unit(char_id='云璃', star=1), Unit(char_id='灵砂', star=1),
                     None, None],
        back_slots=[Unit(char_id='知更鸟·晴歌', star=3)])
    gs.observe(gs.deployed, view, sig=_OBS_SIG)

    receipt = mod.read_game_state(ctx, object(), screen_name='货币战争-备战')

    assert board_reads == [], '读屏入口不应再读羁绊面板'
    assert gs.deployed.value == view, '读屏入口不改上阵行'
    assert receipt.board == gs.board.value, '回执 board 应等于状态容器的现算值'
    assert receipt.board['仙舟舰队'] == 2 and receipt.board['千星商会'] == 1, \
        '期望值本身应当非空且含三星成员的只数三星羁绊(防两边同时为空)'


def test_receipt_board_empty_without_match_context(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(局外 / 采集器独立进程)= 空表。"""
    _stub_unrelated_readers(monkeypatch)
    receipt = mod.read_game_state(_ctx(None), object(),
                                  screen_name='货币战争-备战')
    assert receipt.board == {}
