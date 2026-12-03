"""战斗等待状态机的结算观测回路测试(镜像 cw_screen_battle_wait.py 的 ``_record_round_outcome``)
和完成判据(``hit_settle_completion_anchor``)。

锁的设计约定:
- 读画面只走「认一遍」(``read_settlement_frame``)一次:遥测行从这份读数拼出来,位面轮次也取它;
- 写状态容器只走上报函数 ``report_settlement_frame``:生命值和连胜取读数,胜负和进度取遥测行
  (第一页暂存的进度并进去以后、按进度符号定过胜负的),金币取带稳定门的读法;
- 遥测记一行,内容和并完以后的遥测行一致;
- 「已回到备战」的完成判据 = 框架认出备战家族画面,或压在备战上的奇遇介绍浮层 / 商店面板
  (战后商店自动展开、进新节点时黑市商店自动弹出);不看「购买经验」那块文字(满级时显示「满级」)。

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
    hit_settle_completion_anchor,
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


#: (存档帧, 完成判据应为)。满级备战帧左下角显示「满级」;开商店帧 = 战后回到备战时商店
#: 自动展开的形态;黑市商店 / 奇遇介绍 = 进节点时自动弹出、压在备战上的面板和浮层。
_COMPLETION_FRAMES: list[tuple[tuple[str, str], bool]] = [
    (('货币战争-备战', 'deployed_2star'), True),
    (('货币战争-备战', '奇兽花园横幅-后台9格满编'), True),
    (('货币战争-备战-开商店', 'shop_open'), True),
    (('货币战争-备战-黑市商店', '一星翡翠_轮换好运令牌'), True),
    (('货币战争-备战-奇遇介绍', '介绍浮层'), True),
    (('货币战争-结算', 'ended'), False),
    (('货币战争-战斗', 'in_progress'), False),
]
_COMPLETION_IDS: list[str] = [
    '干净备战', '满级备战', '战后商店展开', '黑市商店面板', '奇遇介绍浮层', '结算屏', '战斗屏']


@pytest.mark.parametrize(('frame', 'expected'), _COMPLETION_FRAMES, ids=_COMPLETION_IDS)
def test_completion_anchor_by_framework_identity(
        test_context: SrTestContext,
        frame: tuple[str, str], expected: bool) -> None:
    """完成判据在存档真帧上的表现:回到备战(含压在上面的面板 / 浮层、含满级)→ 判完成;
    还在战斗 / 结算屏 → 不判完成。

    期望表现:满级帧左下角没有「购买经验」四个字,按文字判会漏——漏了战斗等待就回不到
    主循环。"""
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    op = CwScreenBattleWait.__new__(CwScreenBattleWait)
    op.ctx = test_context
    image = test_context.load_screen(*frame)

    assert hit_settle_completion_anchor(op, image) is expected


#: 测试里的结算帧替身:桩按「帧是不是它」答「继续挑战」在不在。
_SETTLE = object()


def _settle_host(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch):
    """战斗等待 op + 一套桩,用来跑结算分支的进入序列。

    帧是 ``_SETTLE`` = 结算屏(有「继续挑战」);别的对象 = 非结算帧(其余查找一律不命中,
    落到战斗宽限分支返回)。记录口:委托结算确认 op 时的长按标志、读结算数据的次数、
    存帧次数、等待时长。结算确认 op 换成记录型替身,阈值沿用真类的常量。
    """
    from sr_od.application.currency_war.operations import settle_collect_hooks
    from sr_od.application.currency_war.operations.cw_op import cw_op_settle_confirm

    rec = SimpleNamespace(long_press=[], reads=[], collects=[], sleeps=[])

    def _sleep(seconds: float) -> None:
        # 等待轮自带的 0.5 秒节拍也走 time.sleep,不记——只记读段自己的等待。
        if seconds != 0.5:
            rec.sleeps.append(seconds)

    def _find(self, screen, screen_name, area_name, **kwargs):
        hit = (screen is _SETTLE
               and (screen_name, area_name) == ('货币战争-结算', '按钮-继续挑战'))
        return SimpleNamespace(is_success=hit)

    class _Confirm(cw_op_settle_confirm.CwOpSettleConfirm):

        def __init__(self, ctx, long_press: bool = False) -> None:
            rec.long_press.append(long_press)

        def execute(self):
            return SimpleNamespace(success=True, status='')

    monkeypatch.setattr(CwScreenBattleWait, 'round_by_find_area', _find)
    monkeypatch.setattr(CwScreenBattleWait, 'round_by_ocr',
                        lambda self, *a, **k: SimpleNamespace(is_success=False))
    monkeypatch.setattr(CwScreenBattleWait, '_record_round_outcome',
                        lambda self, screen, telemetry_only=False: rec.reads.append(screen))
    monkeypatch.setattr(settle_collect_hooks, 'settle_frame_collect',
                        lambda screen: rec.collects.append(screen))
    monkeypatch.setattr(bmod.time, 'sleep', _sleep)
    monkeypatch.setattr(test_context.ocr_service, 'get_ocr_result_list',
                        lambda **kwargs: [])
    monkeypatch.setattr(cw_op_settle_confirm, 'CwOpSettleConfirm', _Confirm)
    op = CwScreenBattleWait.__new__(CwScreenBattleWait)
    op.ctx = test_context
    op._st = SettlementState(battle_ts=bmod.time.monotonic())
    op._unknown_streak = 0
    monkeypatch.setattr(op, 'screenshot', lambda: 'shot')
    return op, rec


def test_settle_stay_reads_once_then_delegates_with_long_press(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """同一次停留连续进入结算分支 4 次:第 1 次读结算数据(存帧、等 1.5 秒重截、记一行,结算观察
    记录与残留首见标志都在这一步里,所以只做一次);之后每次只委托点击、不再等不再读;第 3 次
    起都以长按委托,计数不归零。"""
    op, rec = _settle_host(test_context, monkeypatch)

    for _ in range(4):
        # 结算分支点完交回等待轮(回 wait() 顶重判),不是成功轮也不是失败轮。
        assert not op._dispatch_frame(_SETTLE).is_fail

    assert rec.reads == ['shot']
    assert rec.collects == [_SETTLE]
    assert rec.sleeps == [1.5, 0.2]
    assert rec.long_press == [False, False, True, True]
    assert op._st.settle_stay_rounds == 4
    assert op._st.rounds_done == 1


def test_settle_stay_resets_after_settle_screen_left(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """中间出现非结算帧:计数归零,下一次进结算分支算新的一次停留(重新读结算数据、短点击委托)。
    经出口判定离开(认出完成判据)也归零——这条路不经过分支链,不归零的话下一场战斗的第一次
    进入会被当成重入、漏读结算数据。"""
    op, rec = _settle_host(test_context, monkeypatch)
    for _ in range(3):
        op._dispatch_frame(_SETTLE)
    assert rec.long_press == [False, False, True]

    assert not op._dispatch_frame(object()).is_fail
    assert op._st.settle_stay_rounds == 0
    assert len(rec.long_press) == 3

    op._dispatch_frame(_SETTLE)
    assert rec.long_press[-1] is False
    assert len(rec.reads) == 2
    assert rec.sleeps == [1.5, 0.2, 1.5, 0.2]
    assert op._st.settle_stay_rounds == 1

    monkeypatch.setattr(CwScreenBattleWait, '_hit_completion_anchor',
                        lambda self, screen: True)
    op.last_screenshot = _SETTLE
    assert op.wait().status == 'back_to_loop'
    assert op._st.settle_stay_rounds == 0
