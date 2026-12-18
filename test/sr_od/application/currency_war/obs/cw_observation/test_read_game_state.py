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
from sr_od.application.currency_war.kernel import cw_game_state, cw_telemetry_exit
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    DeployedView,
    GameState,
    NodeChain,
    NodeKey,
    TokenCell,
    Unit,
    game_state_of,
    report_node_advance,
)
from sr_od.application.currency_war.kernel.cw_screen_report.boss_briefing import (
    CwScreenBossBriefingObs,
    report_screen_boss_briefing_obs,
)
from sr_od.context.frame_source import offline_frame

#: 与 board 无关的读数函数 → 固定返回「读不到」(签名各异,统一吃掉全部入参)。
_UNRELATED_READERS: tuple[str, ...] = (
    'read_gold_settled', 'read_hp_opt', 'read_node_type', 'read_xp_progress',
    'read_level_raw_opt', 'read_enemy_difficulty', 'read_level_up_cost',
    'read_streak', 'read_shop_cards', 'read_refresh_probs',
)

_OBS_SIG = ChannelSig(family='obs', actor='test', mode='read')


def _stub_unrelated_readers(monkeypatch: pytest.MonkeyPatch) -> None:
    """桩掉无关读数(留证函数一并静音,防落截图)。"""
    for name in _UNRELATED_READERS:
        monkeypatch.setattr(mod, name, lambda *a, **k: None)
    monkeypatch.setattr(mod, 'read_phase_round_detailed', lambda *a, **k: ((1, 1), True))
    monkeypatch.setattr(mod, 'resolve_paddle_pair', lambda *a, **k: (None, None))
    monkeypatch.setattr(mod, 'obs_conflict', lambda *a, **k: None)


def _ctx(match: SimpleNamespace | None) -> SimpleNamespace:
    """最小 ctx:带/不带对局对象;OCR 服务给空结果。"""
    return SimpleNamespace(
        cw_match=match,
        ocr_service=SimpleNamespace(get_ocr_result_list=lambda **k: []))


def test_receipt_board_is_computed_value_not_panel_read(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """备战帧全量读:回执 board = 状态容器现算值,本漏斗不改上阵行。"""
    _stub_unrelated_readers(monkeypatch)
    session = SimpleNamespace()
    ctx = _ctx(SimpleNamespace(session=session))
    gs = game_state_of(session)
    view = DeployedView(
        front_slots=[Unit(char_id='云璃', star=1), Unit(char_id='灵砂', star=1),
                     None, None],
        back_slots=[Unit(char_id='知更鸟·晴歌', star=3)])
    gs.observe(gs.deployed, view, sig=_OBS_SIG)

    receipt = mod.read_game_state(ctx, object(), screen_name='货币战争-备战')

    assert gs.deployed.value == view, '读屏入口不改上阵行'
    assert receipt.board == gs.board.value, '回执 board 应等于状态容器的现算值'
    assert receipt.board['仙舟舰队'] == 2 and receipt.board['千星商会'] == 1, \
        '期望值本身应当非空(防两边同时为空)'


def test_receipt_board_empty_without_match_context(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(局外 / 采集器独立进程)= 空表。"""
    _stub_unrelated_readers(monkeypatch)
    receipt = mod.read_game_state(_ctx(None), object(),
                                  screen_name='货币战争-备战')
    assert receipt.board == {}


def test_receipt_carries_scalar_fields_and_refresh_button(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """回执带上同一帧读到的几个数(连胜连败 / 上场人数和上限 / 经验 / 升级花费 / 刷新概率);
    刷新钮只在开店动作期、或全量路径且画面是开商店画面时读,读在写段之前。"""
    from sr_od.application.currency_war.kernel.cw_obs_core import SHOP_SCREEN_NAME

    _stub_unrelated_readers(monkeypatch)
    monkeypatch.setattr(mod, 'read_streak', lambda *a, **k: 3)
    monkeypatch.setattr(mod, 'resolve_paddle_pair', lambda *a, **k: (5, 7))
    monkeypatch.setattr(mod, 'read_xp_progress', lambda *a, **k: (2, 6))
    monkeypatch.setattr(mod, 'read_level_up_cost', lambda *a, **k: 4)
    monkeypatch.setattr(mod, 'read_refresh_probs', lambda *a, **k: {1: 30.0})

    def _fake_read_cards(ctx, screen, full_ocr=None, *, badge_costs=None,
                         gold=None, affordable=None) -> None:
        if affordable is not None:
            affordable.update({1: False, 2: True})
        return None   # 与原桩同形:店没开,shop 域空载荷

    monkeypatch.setattr(mod, 'read_shop_cards', _fake_read_cards)
    button_calls: list = []
    sentinel = object()
    monkeypatch.setattr(
        'sr_od.application.currency_war.obs.cw_shop_refresh_obs.read_shop_refresh_button',
        lambda *a, **k: button_calls.append((a, k)) or sentinel)

    closed = mod.read_game_state(_ctx(None), object(), screen_name='货币战争-备战')
    assert (closed.streak, closed.deploy_count, closed.deploy_cap) == (3, 5, 7)
    assert (closed.xp_progress, closed.levelup_cost, closed.refresh_probs) == ((2, 6), 4, {1: 30.0})
    assert closed.refresh_btn is None and button_calls == [], '关店备战帧不读刷新钮'
    assert closed.streak_on_screen == 3 and closed.phase_readable, \
        '读到了的画面连胜数在 streak_on_screen 上;位面这一帧读到 → phase_readable 为真'

    monkeypatch.setattr(mod, 'read_streak', lambda *a, **k: None)
    missed = mod.read_game_state(_ctx(None), object(), screen_name='货币战争-备战')
    assert missed.streak == 0, 'bot 用的值照旧:画面没读到连胜是 0'
    assert missed.streak_on_screen is None, '画面没读到连胜 → streak_on_screen 为空'

    monkeypatch.setattr(mod, 'read_phase_round_detailed',
                        lambda *a, **k: ((1, 1), False))
    unreadable = mod.read_game_state(_ctx(None), object(), screen_name='货币战争-备战')
    assert (unreadable.plane, unreadable.round_num) == (1, 1)
    assert unreadable.phase_readable is False, '位面没读到 → phase_readable 为假,bot 的 (1,1) 兜底不变'

    opened = mod.read_game_state(_ctx(None), object(), screen_name=SHOP_SCREEN_NAME)
    assert opened.refresh_btn is sentinel and len(button_calls) == 1, '全量路径 + 开商店画面:读一次'
    assert opened.shop_affordable == {1: False, 2: True}, \
        '读牌那一步记下什么,回执的 shop_affordable 就是什么(全量路径)'

    button_calls.clear()
    phase_read = mod.read_game_state(_ctx(None), object(), phase=mod.PHASE_PREP_SHOP_OPEN,
                                     screen_name='货币战争-备战')
    assert phase_read.refresh_btn is sentinel and len(button_calls) == 1, '开店动作期:读一次'
    assert phase_read.shop_affordable == {1: False, 2: True}, \
        '开店动作期回执同样带 shop_affordable'

    clean = mod.read_game_state(_ctx(None), object(), phase=mod.PHASE_PREP_CLEAN,
                                screen_name='货币战争-备战')
    assert clean.shop_affordable is None and clean.shop_badges is None, \
        '不读商店牌的阶段:两个出参字段都是 None'

    monkeypatch.setattr(mod, 'read_shop_cards', lambda *a, **k: None)
    shut = mod.read_game_state(_ctx(None), object(), screen_name=SHOP_SCREEN_NAME)
    assert shut.shop_affordable == {} and shut.shop_badges == {}, \
        '读商店牌的阶段但店没开:空字典,不是 None'


def test_gold_probe_is_handed_to_settle_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """调用方传了探针:原样交给稳定门,读屏入口自己不另读首帧。"""
    _stub_unrelated_readers(monkeypatch)
    seen: list = []
    monkeypatch.setattr(mod, 'read_gold_settled',
                        lambda *a, **k: seen.append(k) or 9)
    probe = mod.GoldProbe(value=9, at=0.0)
    receipt = mod.read_game_state(_ctx(None), object(), gold_probe=probe)
    assert receipt.gold == 9 and receipt.gold_readable
    assert seen == [{'probe': probe}]


def test_historical_image_reads_but_writes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """历史图(调用方传图片路径读的图)只读:有对局上下文也不写状态容器,读数照样进回执;
    同一张图当实时帧读就写(对照)。"""
    _stub_unrelated_readers(monkeypatch)
    monkeypatch.setattr(mod, 'resolve_paddle_pair', lambda *a, **k: (5, 7))
    session = SimpleNamespace()
    ctx = _ctx(SimpleNamespace(session=session))
    gs = game_state_of(session)
    before = (gs.gold.value, gs.team_size_used.value, gs.deploy_cap.value)

    with offline_frame():
        receipt = mod.read_game_state(ctx, object(), screen_name='货币战争-备战')

    assert (receipt.deploy_count, receipt.deploy_cap) == (5, 7), '读数照样给'
    assert (gs.gold.value, gs.team_size_used.value, gs.deploy_cap.value) == before, '历史图不写'

    mod.read_game_state(ctx, object(), screen_name='货币战争-备战')
    assert (gs.team_size_used.value, gs.deploy_cap.value) == (5, 7), '实时帧照常写'


#: 节点镜像用例里与断言无关的读数函数(位面轮次与节点标签由用例自控,不在此列)。
_MIRROR_UNRELATED_READERS: tuple[str, ...] = (
    'read_gold_settled', 'read_hp_opt', 'read_xp_progress',
    'read_level_raw_opt', 'read_enemy_difficulty', 'read_level_up_cost',
    'read_streak', 'read_shop_cards', 'read_refresh_probs',
)


def _stub_mirror_readers(monkeypatch: pytest.MonkeyPatch) -> None:
    """桩掉节点镜像用例的无关读数;冲突截图桩成不存(证据行照落账本)。"""
    for name in _MIRROR_UNRELATED_READERS:
        monkeypatch.setattr(mod, name, lambda *a, **k: None)
    monkeypatch.setattr(mod, 'resolve_paddle_pair', lambda *a, **k: (None, None))
    from sr_od.application.currency_war.kernel import cw_observe
    monkeypatch.setattr(cw_observe, 'cw_shot_unique', lambda *a, **k: None)


def _journal_harness(monkeypatch: pytest.MonkeyPatch,
                     gs: GameState) -> list[dict]:
    """接住观察事件行(状态流水 sink + run 归属 + 冲突行账本供给)并清空缺陷缓冲。"""
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER',
                        lambda: 'run_node_mirror_gate')
    monkeypatch.setattr(cw_telemetry_exit, '_obs_event_board_provider',
                        lambda: gs)
    cw_game_state.consume_defect_sink()
    return journal


def _mirror_gs(prev: tuple[int, int], kind: str) -> tuple[GameState,
                                                           SimpleNamespace]:
    """对局状态起点:生效序位 = prev(观察态,推进的观察态门要求)+ 镜像同键同类型。
    返回 (对局状态, session 对象)——漏斗 ctx 必须用同一 session 才写进同一容器。"""
    session = SimpleNamespace()
    gs = game_state_of(session)
    sig = ChannelSig(family='obs', actor='test')
    from sr_od.application.currency_war.kernel.cw_game_state import (
        advance_node_effective,
    )
    advance_node_effective(gs, prev, actor='test', sig=sig, source='observation')
    gs.observe(gs.node, NodeKey(plane=prev[0], round_num=prev[1], kind=kind),
               sig=sig)
    return gs, session


def _node_defects() -> list[dict]:
    """取走缺陷缓冲里的 node 行(观察覆盖 logic 失配)。"""
    return [d for d in cw_game_state.consume_defect_sink()
            if d.get('field') == 'node']


def _node_gate_rows(journal: list[dict]) -> list[dict]:
    return [r for r in journal if r.get('row') == 'obs_event'
            and r.get('field') == 'node']


def test_node_mirror_skipped_when_carried_behind_on_shop_frames(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """补给推进落账后连续两帧商店面板、位面轮次没读出:漏斗不把镜像写回旧节点
    (镜像已是类型派生写的新节点时,沿用值会造「预期新节点、实读旧节点」反向失配),
    每帧留一条观察事件行;类型派生照常落新节点。"""
    _stub_mirror_readers(monkeypatch)
    gs, session = _mirror_gs((1, 5), 'supply')
    journal = _journal_harness(monkeypatch, gs)
    gs.observe(gs.node_path, NodeChain(
        plane=1, seq=[TokenCell(None, 'none')] * 5
        + [TokenCell('battle', 'icon', 0.0)]
        + [TokenCell(None, 'none')] * 3), sig=ChannelSig(family='obs', actor='test'))
    out = report_node_advance(gs, trigger='pick_supply')
    assert out.applied and cw_game_state.effective_node_pos(gs) == (1, 6)
    journal.clear()
    monkeypatch.setattr(mod, 'read_phase_round_detailed',
                        lambda *a, **k: ((1, 5), False))
    ctx = _ctx(SimpleNamespace(session=session))

    mod.read_game_state(ctx, object(), phase=mod.PHASE_PREP_SHOP_OPEN,
                        screen_name='货币战争-备战-开商店')
    assert _node_defects() == [], '第一帧零失配'
    first_rows = _node_gate_rows(journal)
    assert len(first_rows) == 1, '第一帧留一条观察事件行'

    mod.read_game_state(ctx, object(), phase=mod.PHASE_PREP_SHOP_OPEN,
                        screen_name='货币战争-备战-开商店')
    assert _node_defects() == [], '第二帧不再把镜像写回旧节点(反向失配零行)'
    assert len(_node_gate_rows(journal)) == 2, '两帧各留一条观察事件行'
    observed = _node_gate_rows(journal)[0].get('observed') or {}
    assert observed.get('old') == '1-5' and observed.get('new') == '1-6', \
        '行里写清沿用值与生效序位'
    assert gs.node.value == NodeKey(plane=1, round_num=6, kind='battle'), \
        '类型派生照常写新节点'


def test_node_mirror_skipped_when_carried_behind_on_prep_frame(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """奖励节点结算确认、首领简报直定之后,再来一帧位面轮次没读出、节点标签读出的
    干净备战帧:镜像不写(读到的类型分支同样过门),留观察事件行;镜像保持简报直定值。"""
    _stub_mirror_readers(monkeypatch)
    gs, session = _mirror_gs((1, 8), 'reward')
    journal = _journal_harness(monkeypatch, gs)
    out = report_node_advance(gs, trigger='settle_confirm')
    assert out.applied and cw_game_state.effective_node_pos(gs) == (1, 9)
    report_screen_boss_briefing_obs(gs, CwScreenBossBriefingObs(on_screen=True))
    assert gs.node.value == NodeKey(plane=1, round_num=9, kind='boss')
    assert _node_gate_rows(journal) == [], '前置写入不留门行'
    journal.clear()
    monkeypatch.setattr(mod, 'read_phase_round_detailed',
                        lambda *a, **k: ((1, 8), False))
    monkeypatch.setattr(mod, 'read_node_type', lambda *a, **k: 'reward')

    mod.read_game_state(_ctx(SimpleNamespace(session=session)), object(),
                        screen_name='货币战争-备战')

    assert _node_defects() == [], '不再把镜像写回旧节点(反向失配零行)'
    gate_rows = _node_gate_rows(journal)
    assert len(gate_rows) == 1, '留一条观察事件行'
    observed = gate_rows[0].get('observed') or {}
    assert observed.get('old') == '1-8' and observed.get('new') == '1-9', \
        '行里写清沿用值与生效序位'
    assert gs.node.value == NodeKey(plane=1, round_num=9, kind='boss'), \
        '镜像保持简报直定的逻辑值'
    assert gs.node.source == 'logic'


def test_node_mirror_still_written_when_gate_not_met(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """门的边界外照旧写镜像:位面轮次读出的帧、沿用值不小于生效序位的帧、
    生效序位缺位的帧(接局第一拍),且三档都零失配行、零门行。"""
    _stub_mirror_readers(monkeypatch)

    def _run(gs: GameState, session: SimpleNamespace,
             phase_round: tuple[tuple[int, int], bool],
             node_label: str, *, expect_write: bool = True) -> None:
        journal = _journal_harness(monkeypatch, gs)
        monkeypatch.setattr(mod, 'read_phase_round_detailed',
                            lambda *a, **k: phase_round)
        monkeypatch.setattr(mod, 'read_node_type', lambda *a, **k: node_label)
        mod.read_game_state(_ctx(SimpleNamespace(session=session)), object(),
                            screen_name='货币战争-备战')
        assert _node_defects() == [], '零失配行'
        assert _node_gate_rows(journal) == [], '零门行'
        assert (gs.node.value is not None) == expect_write

    gs_a, session_a = _mirror_gs((1, 8), 'reward')
    report_node_advance(gs_a, trigger='settle_confirm')
    report_screen_boss_briefing_obs(gs_a, CwScreenBossBriefingObs(on_screen=True))
    _run(gs_a, session_a, ((1, 9), True), 'boss')
    assert gs_a.node.value == NodeKey(plane=1, round_num=9, kind='boss'), \
        '位面轮次读出的帧照旧写'
    assert gs_a.node.source == 'observation', '漏斗观察写覆盖简报直定值'

    gs_b, session_b = _mirror_gs((1, 8), 'reward')
    report_node_advance(gs_b, trigger='settle_confirm')
    report_screen_boss_briefing_obs(gs_b, CwScreenBossBriefingObs(on_screen=True))
    _run(gs_b, session_b, ((1, 9), False), 'boss')
    assert gs_b.node.value == NodeKey(plane=1, round_num=9, kind='boss'), \
        '沿用值不小于生效序位的帧照旧写'
    assert gs_b.node.source == 'observation', '漏斗观察写照常落镜像'

    session_c = SimpleNamespace()
    gs_c = game_state_of(session_c)
    _run(gs_c, session_c, ((1, 1), False), 'reward')
    assert gs_c.node.value == NodeKey(plane=1, round_num=1, kind='reward'), \
        '生效序位缺位的帧(接局第一拍)照旧写'
