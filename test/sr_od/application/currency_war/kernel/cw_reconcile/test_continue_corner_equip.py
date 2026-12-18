"""左上角件(``corner_equip``)的对账续接(kernel/cw_reconcile.py;规则出处 game-state.md
「读不到就不写」的例外——卡片左上角的件)。

锁的设计约定:
- 上场位左上角件续接与下面装备位的装备同一条纪律、同样三个来源,按序试:身份旁表按格子
  给的 → 现值未知条目名下按格子接的 → 按角色名的池;新读那一格已认出(有值)就不接;
- 新读认出的值和现账对不上 = 照「读屏赢」走现有失配分流(observe_vs_logic_mismatch),
  不另开吸收;
- 备战席不接(角色离开上场位时左上角件脱下,备战席恒没有)。

失配钩子与缺陷行缓冲进程级共享,用前用后清场。
"""

from __future__ import annotations

import pytest

from sr_od.application.currency_war.kernel import cw_reconcile
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    consume_defect_sink,
    game_state_of,
    unit_is_unknown,
    unknown_unit,
)
from sr_od.application.currency_war.kernel.cw_mismatch_policy import (
    set_reconcile_andon_hook,
)

_SIG_OBS = ChannelSig(family='obs', actor='CwScreenPrep',
                      screen='货币战争-备战', mode='read')
_SIG_LOGIC = ChannelSig(family='logic_action', actor='test')


class _Sess:
    """局身份(普通类实例,可弱引用)。"""


@pytest.fixture(autouse=True)
def _clean_defect_board() -> None:
    """缺陷行缓冲进程级共享:用前取走残留、用后清空,防跨测试串染。"""
    consume_defect_sink()
    yield
    consume_defect_sink()


def _seed_logic_deployed(gs: GameState, front: list[Unit | None]) -> None:
    """现账 logic 基线(穿戴上报同通道的产物形态;deployed 前排补齐定长 4)。
    先观察再确定写:开局种子的 logic_rand 基座会把确定写升格随机态(污染继承),
    观察先翻基座,逻辑态基线才立得住。"""
    slots = list(front) + [None] * (4 - len(front))
    view = DeployedView(front_slots=slots, back_slots=[None] * 6)
    gs.observe(gs.deployed, view, sig=_SIG_OBS)
    gs.write_logic(gs.deployed, view,
                   produced_by='test', evidence='proj_test', sig=_SIG_LOGIC)
    consume_defect_sink()


def test_corner_continued_when_read_misses() -> None:
    """(a) 现账她带左上角件、这一帧没认出:续接后还在;写回与现账相等,零失配行。"""
    session = _Sess()
    gs = game_state_of(session)
    _seed_logic_deployed(gs, [Unit(char_id='银狼LV.999', star=1,
                                   corner_equip='病毒防火墙')])
    andon: list[dict] = []
    set_reconcile_andon_hook(andon.append)
    try:
        _, _, d1 = cw_reconcile.reconcile_tracking(
            session, None,
            DeployedView(front_slots=[Unit(char_id='银狼LV.999', star=1),
                                      None, None, None],
                         back_slots=[None] * 6),
            screen=None, source='director')
        assert d1.front_slots[0].corner_equip == '病毒防火墙', \
            '新读没认出 → 沿用现账名下的值'
        gs.observe(gs.deployed, d1, sig=_SIG_OBS)
        assert consume_defect_sink() == [], '写回与现账相等,零失配行'
        assert andon == []
    finally:
        set_reconcile_andon_hook(None)


def test_corner_read_same_value_no_mismatch() -> None:
    """(b) 新读认出同名(同件):写进观察值,和现账相等,零失配行(新读有值就不接)。"""
    session = _Sess()
    gs = game_state_of(session)
    _seed_logic_deployed(gs, [Unit(char_id='银狼LV.999', star=1,
                                   corner_equip='病毒防火墙')])
    _, _, d1 = cw_reconcile.reconcile_tracking(
        session, None,
        DeployedView(front_slots=[Unit(char_id='银狼LV.999', star=1,
                                       corner_equip='病毒防火墙'),
                                  None, None, None],
                     back_slots=[None] * 6),
        screen=None, source='director')
    assert d1.front_slots[0].corner_equip == '病毒防火墙'
    gs.observe(gs.deployed, d1, sig=_SIG_OBS)
    assert consume_defect_sink() == []


def test_corner_read_other_value_is_true_mismatch() -> None:
    """(c) 新读认出另一件:观察值和现账对不上 → 一行 observe_vs_logic_mismatch
    (deployed),不另开吸收(读屏赢)。"""
    session = _Sess()
    gs = game_state_of(session)
    _seed_logic_deployed(gs, [Unit(char_id='银狼LV.999', star=1,
                                   corner_equip='病毒防火墙')])
    andon: list[dict] = []
    set_reconcile_andon_hook(andon.append)
    try:
        _, _, d1 = cw_reconcile.reconcile_tracking(
            session, None,
            DeployedView(front_slots=[Unit(char_id='银狼LV.999', star=1,
                                           corner_equip='炫酷墨镜'),
                                      None, None, None],
                         back_slots=[None] * 6),
            screen=None, source='director')
        assert d1.front_slots[0].corner_equip == '炫酷墨镜', '新读有值不接,照读数走'
        gs.observe(gs.deployed, d1, sig=_SIG_OBS)
        rows = consume_defect_sink()
        assert [r['kind'] for r in rows] == ['observe_vs_logic_mismatch']
        assert rows[0]['field'] == 'deployed'
        assert len(andon) == 1, '真失配触发停机钩子'
    finally:
        set_reconcile_andon_hook(None)


def test_corner_restored_with_equips_from_sidecar() -> None:
    """(d) 现值未知格名下记着她(旁表 prev 带装备与左上角件),同一格认出同名:
    左上角件和装备一起接回。"""
    session = _Sess()
    gs = game_state_of(session)
    _seed_logic_deployed(gs, [Unit(char_id='银狼LV.999', star=1,
                                   equips=['和平手枪'],
                                   corner_equip='病毒防火墙')])
    # 帧2:新读未知格 → 现值已知、新读未知 = 身份读不出,旁表记下现值(含左上角件),
    # 未知格写回(观察值未知格按推算值填上后相等,unknown_slot_masked 留证)
    _, _, d_unk = cw_reconcile.reconcile_tracking(
        session, None,
        DeployedView(front_slots=[unknown_unit(), None, None, None],
                     back_slots=[None] * 6),
        screen=None, source='director')
    entry = cw_reconcile.identity_sidecar_of(gs).get(('front', 1))
    assert entry is not None and entry.prev is not None
    assert entry.prev.corner_equip == '病毒防火墙', '旁表记下认不出之前名下的左上角件'
    gs.observe(gs.deployed, d_unk, sig=_SIG_OBS)
    consume_defect_sink()
    # 帧3:同一格认出同名 → 身份恢复,装备和左上角件一起接回
    _, _, d1 = cw_reconcile.reconcile_tracking(
        session, None,
        DeployedView(front_slots=[Unit(char_id='银狼LV.999', star=1),
                                  None, None, None],
                     back_slots=[None] * 6),
        screen=None, source='director')
    u = d1.front_slots[0]
    assert u.equips == ['和平手枪'], '装备接回'
    assert u.corner_equip == '病毒防火墙', '左上角件一起接回'
    gs.observe(gs.deployed, d1, sig=_SIG_OBS)


def test_bench_never_continues_corner() -> None:
    """(e) 备战席角色不接左上角件:现账备战席条目名下带着(构造态),新读同名不带 →
    续接后仍是 None(左上角件不进备战席)。"""
    session = _Sess()
    gs = game_state_of(session)
    view = BenchView(slots=[BenchSlot(kind='unit', unit=Unit(
        char_id='银狼LV.999', star=1,
        corner_equip='病毒防火墙'))] + [BenchSlot(kind='empty')] * 8,
        capacity=9)
    gs.observe(gs.bench, view, sig=_SIG_OBS)
    gs.write_logic(gs.bench, view,
                   produced_by='test', evidence='proj_test', sig=_SIG_LOGIC)
    consume_defect_sink()
    _, b1, _ = cw_reconcile.reconcile_tracking(
        session,
        BenchView(slots=[BenchSlot(kind='unit', unit=Unit(
            char_id='银狼LV.999', star=1))] + [BenchSlot(kind='empty')] * 8,
            capacity=9),
        DeployedView(), screen=None, source='director')
    assert b1.slots[0].unit is not None
    assert b1.slots[0].unit.corner_equip is None, '备战席不接左上角件'


def test_unknown_entry_corner_follows_slot() -> None:
    """(f) 带强制参数把骇客改件穿到未知格(现值未知条目名下带着左上角件),下一帧:
    那格认出角色 → 接到它名下;仍未知 → 照抄;空了 → 丢掉。"""
    session = _Sess()
    gs = game_state_of(session)

    def _seed_unknown() -> None:
        _seed_logic_deployed(gs, [Unit(char_id='', star=1,
                                       corner_equip='病毒防火墙')])

    # 认出 → 接到它名下(未知条目名下的件跟着格子走、不认角色名)
    _seed_unknown()
    _, _, d1 = cw_reconcile.reconcile_tracking(
        session, None,
        DeployedView(front_slots=[Unit(char_id='罗刹', star=2),
                                  None, None, None],
                     back_slots=[None] * 6),
        screen=None, source='director')
    u = d1.front_slots[0]
    assert u.char_id == '罗刹'
    assert u.corner_equip == '病毒防火墙', '认出的格子接到它名下'
    gs.observe(gs.deployed, d1, sig=_SIG_OBS)

    # 仍未知 → 照抄(接回未知条目名下)
    _seed_unknown()
    _, _, d2 = cw_reconcile.reconcile_tracking(
        session, None,
        DeployedView(front_slots=[Unit(char_id='', star=1),
                                  None, None, None],
                     back_slots=[None] * 6),
        screen=None, source='director')
    assert unit_is_unknown(d2.front_slots[0])
    assert d2.front_slots[0].corner_equip == '病毒防火墙'
    gs.observe(gs.deployed, d2, sig=_SIG_OBS)

    # 空了 → 丢掉
    _seed_unknown()
    _, _, d3 = cw_reconcile.reconcile_tracking(
        session, None,
        DeployedView(front_slots=[None] * 4, back_slots=[None] * 6),
        screen=None, source='director')
    assert d3.front_slots[0] is None, '东西离席,左上角件丢掉'
    gs.observe(gs.deployed, d3, sig=_SIG_OBS)
