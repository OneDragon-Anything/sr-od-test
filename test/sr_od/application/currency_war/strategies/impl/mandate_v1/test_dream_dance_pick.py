"""梦境交织共舞选舞伴判据测试(文件镜像 src mandate_v1/dream_dance_pick.py)。

锁的设计约定(初版启发式):ready → 空选只确认;未选候选按档键 ``(tier, −star, idx)``
取前 need 个(输出位 > 非输出,同档星高优先,注册表查不到落最低档);已选舞伴保留不换人;
上场视图找不到单位 star=0 且 reason 披露 ``|star-unread``。
"""
from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_events import DreamDanceOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
    deployed_view_sequential,
)
from sr_od.application.currency_war.kernel.cw_game_state import Unit
from sr_od.application.currency_war.strategies.impl.mandate_v1 import dream_dance_pick

_SIG = ChannelSig(family='obs', actor='test', mode='read')


def _gs(*, ready: bool = False, deployed: list[str] | None = None) -> GameState:
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.dream_dance_ready, ready, sig=_SIG)
    if deployed is not None:
        gs.observe(gs.deployed, deployed_view_sequential(
            [Unit(char_id=n, star=2) for n in deployed], []), sig=_SIG)
    return gs


def _opts(*names: str, selected: tuple[int, ...] = ()) -> list[DreamDanceOption]:
    return [DreamDanceOption(idx=i, name=n, xy=(i, 0), selected=i in selected)
            for i, n in enumerate(names)]


def test_ready_confirm_only() -> None:
    """ready(已选满)→ idxs 空、reason confirm-only(重弹继承的直接确认)。"""
    d = dream_dance_pick.decide(_opts('花火', '长夜月', selected=(0, 1)), _gs(ready=True))
    assert d.idxs == () and d.reason == 'dream|confirm-only', d


def test_pick_two_damage_first() -> None:
    """未选帧:两个都要;输出位优先于非输出,同档星高优先。"""
    # 花火(辅助)/希儿(输出)都在场:希儿先。
    d = dream_dance_pick.decide(_opts('花火', '希儿'), _gs(deployed=['花火', '希儿']))
    assert d.idxs == (1,) or d.idxs == (0, 1), d
    # 三个候选全输出、星级 2/2/未上场:未上场的 star=0 落后,同档下标小优先。
    d = dream_dance_pick.decide(
        _opts('希儿', '景元', '丹恒'), _gs(deployed=['希儿', '景元']))
    assert d.idxs == (0, 1), d
    assert '|star-unread' in d.reason, d


def test_keep_selected_fill_one() -> None:
    """已选 1 → 从未选里补 1 个(优先级同上);已选的保留进 reason。"""
    d = dream_dance_pick.decide(
        _opts('花火', '希儿', selected=(0,)), _gs(deployed=['花火', '希儿']))
    assert d.idxs == (1,), d
    assert 'keep:花火' in d.reason, d


def test_unknown_name_lowest_tier() -> None:
    """注册表查不到(OCR 异体字/表外)落最低档:压不过任何可识别候选(补 1 案)。"""
    d = dream_dance_pick.decide(
        _opts('花火焰', '丹恒', selected=(0,)), _gs(deployed=['丹恒']))
    assert d.idxs == (1,), d


def test_three_candidates_all_selected_confirm_only() -> None:
    """三候选已选 2(ready)→ 空只确认;黑天鹅(未选)不补。"""
    d = dream_dance_pick.decide(
        _opts('花火', '长夜月', '黑天鹅', selected=(0, 1)), _gs(ready=True))
    assert d.idxs == () and d.reason == 'dream|confirm-only', d


def test_star_unread_disclosed() -> None:
    """上场视图找不到单位:star=0 参与排序,reason 披露 ``|star-unread``。"""
    d = dream_dance_pick.decide(_opts('花火', '希儿'), _gs(deployed=[]))
    assert d.idxs == (0, 1), d
    assert d.reason.endswith('|star-unread'), d
