"""补给节点上报函数单测(``report_action_pick_supply_param`` / ``resolve_supply_slot_content``)。

锁的约定:上报函数只接 ``param.slot``(1 基),按 ``gs.supply`` 名单自取角色与
装备并归一;单位入账、装备入账(含附加件)、零装备名列、内容全未知四分支写出
字段值与搬入前逐位一致;名单缺席或槽位越界 → AssertionError。
补给选卡确认 = 节点收尾:三个落账出口尾部转报 ``report_node_advance``
(trigger = ``pick_supply``),指针前进一格并跑节点边界效果尾段;声明的
next_screen 按三态现算(推进落账 / 被观察态门挡且指针停在补给节点 /
其余被挡与生效序位缺位);选完补给后 0 帧、1 帧旧位面轮次都零 node 失配行。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import sr_od.application.currency_war.obs.cw_observation as obs_mod
from sr_od.application.currency_war.kernel.cw_action_report.pick_supply import (
    report_action_pick_supply_param,
    resolve_supply_slot_content,
)
from sr_od.application.currency_war.kernel.cw_events import SupplyOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchView,
    ChannelSig,
    GameState,
    NodeChain,
    NodeKey,
    SupplyPayload,
    TokenCell,
    advance_node_effective,
    consume_defect_sink,
    effective_node_pos,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_node_schedule import (
    resolve_plane_node_seqs,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickSupplyParam,
)

_SIG_OBS = ChannelSig(family='obs', actor='test_obs', mode='read')
_SIG_LOGIC = ChannelSig(family='logic_action', actor='CwActionPickSupplyOp', mode='compute')

_SHOP = '货币战争-备战-开商店'
_BRIEFING = '货币战争-BOSS简报'


def _make_gs() -> GameState:
    gs = game_state_of(SimpleNamespace())
    gs.observe(gs.bench, BenchView(slots=[None] * 9, capacity=9), sig=_SIG_OBS)
    gs.observe(gs.equips, [], sig=_SIG_OBS)
    return gs


def _gs_at(prev: tuple[int, int], *, source: str = 'observation') -> GameState:
    """对局状态:生效序位 = prev,来源由 ``source`` 定(动作推进的观察态门
    要求观察来源才放行;logic 来源 = 门挡形态;写入签名按写入通道配族)。"""
    gs = _make_gs()
    sig = _SIG_LOGIC if source == 'logic' else _SIG_OBS
    advance_node_effective(gs, prev, actor='test', sig=sig, source=source)
    return gs


def _observe_supply(gs: GameState, opts: tuple[SupplyOption, ...]) -> None:
    gs.observe(gs.supply, SupplyPayload(options=opts), sig=_SIG_OBS)


#: 修饰局(P1 第 9 格 = 补给,后继第 10 格 = 首领)的序列表。
_ACCIDENT_SEQS: dict[int, tuple[str, ...]] = resolve_plane_node_seqs('人身意外险')


def test_pick_supply_grants_char_and_normalized_equips_from_state() -> None:
    """只给 slot=2 + 预置 gs.supply → 角色入备战席 + 主/附加装备归一入栏。"""
    gs = _make_gs()
    opts = (
        SupplyOption(slot=1, char='黑塔', equip='蓄能帆'),
        SupplyOption(slot=2, char='青雀', equip='蓄能帆', extra_equips=('反重力皮靴',)),
    )
    gs.observe(gs.supply, SupplyPayload(options=opts), sig=_SIG_OBS)

    char_name, equip_items = resolve_supply_slot_content(gs, 2)
    assert char_name == '青雀'
    assert equip_items == ('蓄能帆', '反重力皮靴')

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=2), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'landing_applied'
    bench_chars = [s.unit.char_id for s in gs.bench.value.slots if s is not None and s.unit is not None]
    assert '青雀' in bench_chars
    assert gs.equips.value == ['蓄能帆', '反重力皮靴']


def test_pick_supply_no_equip_column() -> None:
    """char-only 列 → 角色入账,装备域零写,reason='no_equip_column'。"""
    gs = _make_gs()
    opts = (SupplyOption(slot=1, char='青雀', equip=''),)
    gs.observe(gs.supply, SupplyPayload(options=opts), sig=_SIG_OBS)

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'no_equip_column'
    bench_chars = [s.unit.char_id for s in gs.bench.value.slots if s is not None and s.unit is not None]
    assert '青雀' in bench_chars
    assert gs.equips.value == []


def test_pick_supply_content_unresolved_only_when_option_empty() -> None:
    """名单中该列角色与装备全空 → 走 content_unresolved 出口。"""
    gs = _make_gs()
    opts = (SupplyOption(slot=1, char='', equip=''),)
    gs.observe(gs.supply, SupplyPayload(options=opts), sig=_SIG_OBS)

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == 'content_unresolved'


def test_pick_supply_forced_unresolved_marks_char_not_recorded() -> None:
    """带 force_unknown 选内容未解析的列 → reason = forced_unknown:char_not_recorded
    (动作 op 把这笔没记的账穿进状态文案,下一帧读备战席补上);同一出口不带
    强制参数仍是 content_unresolved(自动局策略兜底路径)。"""
    gs = _make_gs()
    opts = (SupplyOption(slot=1, char='', equip=''),)
    gs.observe(gs.supply, SupplyPayload(options=opts), sig=_SIG_OBS)

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1, force_unknown=True), _SIG_LOGIC)

    assert outcome.applied
    assert outcome.reason == 'forced_unknown:char_not_recorded'


@pytest.mark.parametrize('supply,slot', [
    (None, 1),
    (SupplyPayload(options=()), 1),
    (SupplyPayload(options=(SupplyOption(slot=1, char='青雀', equip='蓄能帆'),)), 2),
    (SupplyPayload(options=(SupplyOption(slot=1, char='青雀', equip='蓄能帆'),)), 0),
])
def test_pick_supply_missing_or_oob_asserts(
        supply: SupplyPayload | None, slot: int) -> None:
    """名单缺席或槽位越界 → AssertionError。"""
    gs = _make_gs()
    if supply is not None:
        gs.observe(gs.supply, supply, sig=_SIG_OBS)

    with pytest.raises(AssertionError, match='越界|缺席'):
        report_action_pick_supply_param(
            gs, CwActionPickSupplyParam(slot=slot), _SIG_LOGIC)


@pytest.mark.parametrize('opts, reason', [
    (SupplyOption(slot=1, char='青雀', equip='蓄能帆'), 'landing_applied'),
    (SupplyOption(slot=1, char='青雀', equip=''), 'no_equip_column'),
    (SupplyOption(slot=1, char='', equip=''), 'content_unresolved'),
], ids=['landing', 'no_equip', 'unresolved'])
def test_pick_supply_three_exits_advance_node_and_run_effect_tail(
        opts: SupplyOption, reason: str) -> None:
    """补给上报三个落账出口各推进一格并跑节点边界效果尾段:
    指针前进一格(逻辑落账),效果尾段的滚位(上一节点花费位翻 False)已执行。"""
    gs = _gs_at((1, 5))
    _observe_supply(gs, (opts,))
    gs.write_logic(gs.prev_node_spent, True, produced_by='test',
                   sig=_SIG_LOGIC)

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    assert outcome.applied and outcome.reason == reason
    assert effective_node_pos(gs) == (1, 6), '补给确认推进一格'
    assert gs.prev_node_spent.value is False, '效果尾段滚位已执行'


def test_pick_supply_decl_next_screen_settled_default_seq() -> None:
    """声明三态·推进落账(默认序列):后继战斗节点窗稳态 = 开商店。"""
    gs = _gs_at((1, 5))
    _observe_supply(gs, (SupplyOption(slot=1, char='青雀', equip='蓄能帆'),))

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    assert outcome.world_decl is not None
    assert outcome.world_decl.trigger == 'pick_supply'
    assert outcome.world_decl.next_screen == _SHOP


def test_pick_supply_decl_next_screen_settled_accident_env_boss() -> None:
    """声明三态·推进落账(人身意外险局):补给后继 = 首领简报。"""
    gs = _gs_at((1, 9))
    gs.write_logic(gs.node_seq_by_plane, _ACCIDENT_SEQS,
                   produced_by='test', sig=_SIG_LOGIC)
    _observe_supply(gs, (SupplyOption(slot=1, char='青雀', equip='蓄能帆'),))

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    assert outcome.world_decl is not None
    assert outcome.world_decl.next_screen == _BRIEFING


def test_pick_supply_decl_next_screen_blocked_at_supply_node() -> None:
    """声明三态·被观察态门挡且指针停在补给节点:取生效序位后继的画面,
    不是指针节点的补给屏。"""
    gs = _gs_at((1, 9), source='logic')
    gs.write_logic(gs.node_seq_by_plane, _ACCIDENT_SEQS,
                   produced_by='test', sig=_SIG_LOGIC)
    gs.observe(gs.node, NodeKey(plane=1, round_num=9, kind='supply'),
               sig=_SIG_OBS)
    _observe_supply(gs, (SupplyOption(slot=1, char='青雀', equip='蓄能帆'),))

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    assert outcome.applied, '门挡只挡推进,动作本身照常受理'
    assert effective_node_pos(gs) == (1, 9), '门挡零推进'
    assert outcome.world_decl is not None
    assert outcome.world_decl.next_screen == _BRIEFING


def test_pick_supply_decl_next_screen_without_effective_pos() -> None:
    """声明三态·生效序位缺位:回退商店档(补给选完自动弹店的落点)。"""
    gs = _make_gs()
    _observe_supply(gs, (SupplyOption(slot=1, char='青雀', equip='蓄能帆'),))

    outcome = report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    assert outcome.applied
    assert outcome.world_decl is not None
    assert outcome.world_decl.next_screen == _SHOP


_UNRELATED_READERS: tuple[str, ...] = (
    'read_gold_settled', 'read_hp_opt', 'read_node_type', 'read_xp_progress',
    'read_level_raw_opt', 'read_enemy_difficulty', 'read_level_up_cost',
    'read_streak', 'read_shop_cards', 'read_refresh_probs', 'obs_conflict',
)


def _stub_funnel_readers(monkeypatch: pytest.MonkeyPatch,
                         phase_round: tuple[tuple[int, int], bool],
                         node_type: str | None = None) -> None:
    """桩掉与本断言无关的读数函数,位面轮次与节点类型按入参给(驱动真实漏斗)。"""
    for name in _UNRELATED_READERS:
        monkeypatch.setattr(obs_mod, name, lambda *a, **k: None)
    monkeypatch.setattr(obs_mod, 'resolve_paddle_pair',
                        lambda *a, **k: (None, None))
    monkeypatch.setattr(obs_mod, 'read_phase_round_detailed',
                        lambda *a, **k: phase_round)
    if node_type is not None:
        monkeypatch.setattr(obs_mod, 'read_node_type',
                            lambda *a, **k: node_type)


def _chain_gs(session: object) -> GameState:
    """对局状态:指针 (1,5) 观察 + 节点镜像 + 现行链在位(类型派生的前提)。"""
    gs = game_state_of(session)
    advance_node_effective(gs, (1, 5), actor='test', sig=_SIG_OBS,
                           source='observation')
    gs.observe(gs.bench, BenchView(slots=[None] * 9, capacity=9), sig=_SIG_OBS)
    gs.observe(gs.equips, [], sig=_SIG_OBS)
    gs.observe(gs.node, NodeKey(plane=1, round_num=5, kind='supply'),
               sig=_SIG_OBS)
    seq = ('reward', 'reward', 'battle', 'battle', 'supply', 'battle',
           'encounter', 'reward', 'boss')
    gs.observe(gs.node_path,
               NodeChain(plane=1, seq=[TokenCell(k, 'icon', 0.1) for k in seq]),
               sig=_SIG_OBS)
    _observe_supply(gs, (SupplyOption(slot=1, char='青雀', equip='蓄能帆'),))
    return gs


def _mismatch_rows() -> list[dict]:
    return [r for r in consume_defect_sink()
            if r.get('field') == 'node'
            and r.get('kind') in ('observe_vs_logic_mismatch', 'mcp_mismatch')]


@pytest.mark.parametrize('stale_shop_frame', [False, True],
                         ids=['fresh-read', 'stale-shop-frame'])
def test_pick_supply_frames_after_confirm_have_no_node_mismatch(
        monkeypatch: pytest.MonkeyPatch, stale_shop_frame: bool) -> None:
    """内核帧序:选完补给后 0 帧(下一帧直接读出新序号)、1 帧旧位面轮次
    (商店面板帧沿用旧值,类型派生写新节点,下一帧读出新序号)都零 node 失配行。
    商店面板帧走真实漏斗(prep_shop_open 阶段,位面轮次失读沿用旧值)。"""
    consume_defect_sink()
    session: object = SimpleNamespace()
    gs = _chain_gs(session)
    ctx = SimpleNamespace(
        cw_match=SimpleNamespace(session=session),
        ocr_service=SimpleNamespace(get_ocr_result_list=lambda **k: []))
    report_action_pick_supply_param(
        gs, CwActionPickSupplyParam(slot=1), _SIG_LOGIC)

    if stale_shop_frame:
        _stub_funnel_readers(monkeypatch, ((1, 5), False))
        obs_mod.read_game_state(ctx, object(),
                                phase=obs_mod.PHASE_PREP_SHOP_OPEN,
                                screen_name=_SHOP)

    _stub_funnel_readers(monkeypatch, ((1, 6), True), node_type='battle')
    obs_mod.read_game_state(ctx, object(), phase=obs_mod.PHASE_PREP_CLEAN,
                            screen_name='货币战争-备战')

    assert _mismatch_rows() == [], '选完补给后的帧序零 node 失配行'
