"""战斗等待状态机的结算观测回路测试(镜像 cw_screen_battle_wait.py 的 ``_record_round_outcome``)。

锁的设计约定:
- 读画面只走「认一遍」(``read_settlement_frame``)一次:遥测行从这份读数拼出来,位面轮次也取它;
- 写状态容器只走上报函数 ``report_settlement_frame``:生命值和连胜取读数,胜负和进度取遥测行
  (第一页暂存的进度并进去以后、按进度符号定过胜负的),金币取带稳定门的读法;
- 遥测记一行,内容和并完以后的遥测行一致。

只锁接线和写进去的值:读法自己的用例在 ``obs/test_cw_settlement_obs.py``;结算后的条件发放不在这次
改动的路径上,这里不断言。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

import sr_od.application.currency_war.obs.cw_settlement_obs as settle_mod
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_settlement_obs import SettlementFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_battle_wait as bmod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_battle_wait import (
    CwScreenBattleWait,
    SettlementState,
)


def test_record_round_outcome_reads_once_and_reports_the_merged_row(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """败局页那一帧:画面只读一遍;遥测行上并进第一页暂存的进度 -22、按符号定成没杀光;位面轮次取画面上的
    「2-1」。状态容器里写的是这一次的结果(生命值 75、连胜 -1、没杀光、进度 -22、金币 30),遥测记一行。"""
    shot = object()
    session = SimpleNamespace(strategy_state=None)
    gs = game_state_of(session)
    recorded: list = []
    session.performance = SimpleNamespace(record=recorded.append)
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session, gs=gs), raising=False)
    reads: list = []
    monkeypatch.setattr(bmod, 'read_settlement_frame',
                        lambda ctx, screen, round_caps=None: reads.append(screen)
                        or SettlementFrameReading(
                            hp_after=75, hp_confidence=1.0, verdict='ended', killed=None,
                            streak=-1, progress_delta=None, node_type='普通战斗',
                            plane_round=(2, 1), assets={}))
    monkeypatch.setattr(bmod, 'read_phase_round',
                        lambda ctx, screen, round_caps=None: (1, 9))
    monkeypatch.setattr(settle_mod, 'read_settle_gold_opt', lambda ctx, screen: 30)
    monkeypatch.setattr(bmod, 'read_settle_interest_panel', lambda ctx, screen: [])
    monkeypatch.setattr(CwScreenBattleWait, 'round_by_find_area',
                        lambda self, *a, **k: SimpleNamespace(is_success=False))
    op = CwScreenBattleWait.__new__(CwScreenBattleWait)
    op.ctx = test_context
    op._st = SettlementState(settle_page1_progress=-22, settle_p1_battle_ts=1.0, battle_ts=1.0)

    op._record_round_outcome(shot)

    assert reads == [shot]
    assert gs.hp.value == 75 and gs.streak.value == -1 and gs.gold.value == 30
    settled = gs.settlement.value
    assert (settled.hp_after, settled.streak_after, settled.killed, settled.progress_delta,
            settled.gold) == (75, -1, False, -22, 30)
    assert len(recorded) == 1
    assert (recorded[0].plane, recorded[0].round_num, recorded[0].killed,
            recorded[0].progress_delta) == (2, 1, False, -22)
