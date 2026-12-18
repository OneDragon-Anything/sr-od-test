"""星级抖动门辖区锁面(kernel/cw_reconcile.py ``_gate_star_jitter``):门只对
logic_rand 以外的基线保旧,随机态基线星差直采。

锁的设计约定(cw_reconcile.py 门注释块第 3 层;病灶 = run_20261124_030405
位面 1 第 3 轮停机,死因链 = 随机态基线幻影 ★2 被门保旧 → observe 整表写回
洗成 observation → 确定写落观察态基座不再升格 → 第二次实读真失配 andon):
1. 随机态基线星差:门后副本 = 实读星、候选表空、observe 落 logic_rand_outcome
   (零真失配、零 andon),披露行 verdict 前缀 = STAR_ADOPT_RAND_BASELINE_PREFIX
   且 char / slot / domain / source 透传;两域(bench / deployed)同构;
2. 观察态基线同名多星抖动:保旧 + 连续两帧采新不变(披露行前缀 =
   STAR_HOLD_JITTER_PREFIX;采新不产行);
3. 逻辑态基线星差:仍保旧一帧;保旧窗内落确定写者第二帧真失配照报
   (检出网原样);
4. 合成特效窗优先于来源判定:窗内随机态基线仍保旧(前缀 =
   STAR_HOLD_WINDOW_PREFIX,零采新行),撤窗后直采;
5. 合成特效窗的连续时长有上限(``is_merge_effect_window``):门恒真时窗内只到上限
   ``MERGE_EFFECT_FREEZE_MAX_S``,到了上限算超限、门放行;门变假一帧清计时,下一段从零再计;
   星级门问读口时带对局会话——超限的帧不再保旧,回到两帧确认。

披露行契约锁:test 1 / 2 / 4 / 5 以 monkeypatch 捕手 ``_conflict``(门内以 4 位置
参数 + kwargs 调用,捕手须收 ``*a, **k``);测试环境 obs_event_board 为 None
本就不落 journal 行,监控脚本筛选键在此处锁。搭建口径:session = 可弱引用的
普通类实例(候选旁表 WeakKeyDictionary 随对象回收);局状态容器建立即带
开局种子(logic_rand 空视图),断言前先 ``consume_defect_sink()`` 清场。
"""

from __future__ import annotations

import logging
import types
import weakref
from collections.abc import Iterator

import numpy
import pytest

from sr_od.application.currency_war.kernel import cw_observe, cw_reconcile
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    Unit,
    consume_defect_sink,
    game_state_of,
    is_opening_seed,
    unit_is_unknown,
    unknown_unit,
)
from sr_od.application.currency_war.kernel.cw_mismatch_policy import (
    set_reconcile_andon_hook,
)


class _Sess:
    """局身份(普通类实例,可弱引用 → 候选旁表走 WeakKeyDictionary 主路)。"""


_SIG_LOGIC = ChannelSig(family='logic_action', actor='test')
_SIG_OBS = ChannelSig(family='obs', actor='CwScreenPrep',
                      screen='货币战争-备战', mode='read')


def _u(char_id: str, star: int = 1,
       equips: list[str] | None = None) -> BenchSlot:
    return BenchSlot(kind='unit', unit=Unit(char_id=char_id, star=star,
                                            equips=equips or []))


_E = BenchSlot(kind='empty')
_UNK = BenchSlot(kind='unknown')


def _slot(view: BenchView, slot: int) -> str:
    """bench 视图某物理槽(1 基)的 ``角色★星`` 文案(断言用)。"""
    u = view.slots[slot - 1].unit
    return f'{u.char_id}★{u.star}'


# journal run_20261124_030405 v301:采样落位后模型账面(槽 5 幻影 ★2、槽 6 长夜月)。
_V301 = BenchView(slots=[_u('波提欧'), _u('灵砂'), _u('火花'), _u('景元'),
                         _u('黑天鹅', 2), _u('长夜月'), _E,
                         _u('真珠'), _u('瓦尔特')], capacity=9)
# v333 heavy 实读:槽 5 黑天鹅 ★1(星差)、槽 6 黑天鹅 ★1(身份差)。
_TRUTH1 = BenchView(slots=[_u('波提欧'), _u('灵砂'), _u('火花'), _u('景元'),
                           _u('黑天鹅'), _u('黑天鹅'), _E,
                           _u('真珠'), _u('瓦尔特')], capacity=9)


@pytest.fixture(autouse=True)
def _clean_defect_board() -> None:
    """缺陷行缓冲进程级共享:用前取走残留、用后清空,防跨测试串染。"""
    consume_defect_sink()
    yield
    consume_defect_sink()


@pytest.fixture
def conflict_log(monkeypatch: pytest.MonkeyPatch) -> list[tuple[tuple, dict]]:
    """``_conflict`` 捕手:每项 = (位置参数元组 ``(field, old, new, screen)``,
    kwargs 字典)。门内无 try 包裹、按模块全局名查得,改模块属性即截获。"""
    rec: list[tuple[tuple, dict]] = []
    monkeypatch.setattr(cw_reconcile, '_conflict',
                        lambda *a, **k: rec.append((a, k)))
    return rec


def _star_calls(rec: list[tuple[tuple, dict]]) -> list[tuple[tuple, dict]]:
    """只取星级门披露行(``field == 'star'``;tracking 纠漂行另算)。"""
    return [r for r in rec if r[0][0] == 'star']


def test_rand_baseline_star_diff_adopts_read_and_closes_as_rand_outcome(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """随机态基线链剧本复放(v301 → v333/v337 → v407-v421 → v440/v442):
    首帧门后槽 5 = 实读 ★1、候选表空;observe 落 logic_rand_outcome、来源翻
    observation 且槽 5 = ★1;确定写链来源 logic 且槽 5 仍 ★1;第二次实读与
    逻辑态同值 → 零失配行、零 andon。deployed 域一段同构。披露行契约:首帧
    恰一条 star 行,verdict 前缀 = 采新-随机态基线 且含「字段来源 logic_rand」,
    source / char / slot / domain 透传;全程零条「保旧-星级抖动门」。"""
    session = _Sess()
    gs = game_state_of(session)
    andon: list[dict] = []
    set_reconcile_andon_hook(andon.append)
    try:
        gs.write_logic_rand(gs.bench, _V301, produced_by='CwActionCollectOreParam',
                            evidence='proj_ore_reward_char#ore3', sig=_SIG_LOGIC)
        assert gs.bench.source == 'logic_rand'
        # 第一次 heavy 读
        _, b1, _ = cw_reconcile.reconcile_tracking(
            session, _TRUTH1, DeployedView(), screen=None, source='director')
        assert _slot(b1, 5) == '黑天鹅★1', '随机态基线星差须直采实读星'
        assert _slot(b1, 6) == '黑天鹅★1'
        assert cw_reconcile._star_gate_pending(session) == {}
        gs.observe(gs.bench, b1, sig=_SIG_OBS)
        rows = consume_defect_sink()
        assert [r['kind'] for r in rows] == ['logic_rand_outcome'], rows
        assert rows[0]['field'] == 'bench'
        assert gs.bench.source == 'observation'
        assert _slot(gs.bench.value, 5) == '黑天鹅★1', \
            '观察写回值须为实读真值,不得含保旧猜测星(洗白)'
        # 确定写链(v407-v421 形态:卖槽 6 买景元、卖槽 8 买灵砂,槽 5 原样沿用)
        slots = list(gs.bench.value.slots)
        slots[5] = _u('景元')
        slots[7] = _u('灵砂')
        gs.write_logic(gs.bench, BenchView(slots=slots, capacity=9),
                       produced_by='test', evidence='proj_buy_place', sig=_SIG_LOGIC)
        assert gs.bench.source == 'logic'
        assert _slot(gs.bench.value, 5) == '黑天鹅★1'
        # 第二次 heavy 读 = 逻辑态(v440 / v442 帧)
        truth2 = BenchView(slots=list(gs.bench.value.slots), capacity=9)
        _, b2, _ = cw_reconcile.reconcile_tracking(
            session, truth2, DeployedView(), screen=None, source='director')
        gs.observe(gs.bench, b2, sig=_SIG_OBS)
        assert consume_defect_sink() == [], '第二次实读与逻辑态同值须零行'
        assert andon == [], '随机态基线链全程不得触发停机钩子'
        star_calls = _star_calls(conflict_log)
        assert len(star_calls) == 1, star_calls
        (field, old, new, _screen), kw = star_calls[0]
        assert (field, old, new) == ('star', 2, 1)
        assert kw['verdict'].startswith(cw_reconcile.STAR_ADOPT_RAND_BASELINE_PREFIX)
        assert '字段来源 logic_rand' in kw['verdict']
        assert kw['source'] == 'director'
        assert kw['char'] == '黑天鹅'
        assert kw['slot'] == 5
        assert kw['domain'] == 'bench'
        # deployed 域:采晶矿未变标记翻来的随机态基线,同星差同链
        gs.write_logic_rand(
            gs.deployed,
            DeployedView(front_slots=[None, Unit(char_id='忘归人', star=2), None, None],
                         back_slots=[None] * 6),
            produced_by='CwActionCollectOreParam',
            evidence='proj_ore_mark_deployed#ore1', sig=_SIG_LOGIC)
        _, _, d1 = cw_reconcile.reconcile_tracking(
            session, BenchView(),
            DeployedView(front_slots=[None, Unit(char_id='忘归人', star=1), None, None],
                         back_slots=[None] * 6),
            screen=None, source='director')
        assert d1.front_slots[1] == Unit(char_id='忘归人', star=1)
        assert cw_reconcile._star_gate_pending(session) == {}
        star_calls = _star_calls(conflict_log)
        assert len(star_calls) == 2, star_calls
        _, kw = star_calls[1]
        assert kw['verdict'].startswith(cw_reconcile.STAR_ADOPT_RAND_BASELINE_PREFIX)
        assert kw['char'] == '忘归人'
        assert kw['domain'] in ('front', 'back')
        assert kw['slot'] == 2, 'slot = 子表下标 + 1(前排第 2 槽)'
        assert not any(kw['verdict'].startswith(cw_reconcile.STAR_HOLD_JITTER_PREFIX)
                       for _, kw in _star_calls(conflict_log)), \
            '随机态基线上门不得保旧'
    finally:
        set_reconcile_andon_hook(None)


def test_observation_baseline_jitter_still_holds_two_frames(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """观察态基线同名多星抖动(门的原病灶形态)行为不变:首帧星差保旧 + 登记
    候选 + 披露行(前缀 = 保旧-星级抖动门);次帧同读采新、候选表空、不产行。"""
    session = _Sess()
    gs = game_state_of(session)
    base = BenchView(slots=[_E, _E, _E, _E, _u('黑天鹅', 2), _u('黑天鹅')]
                     + [_E] * 3, capacity=9)
    jit = BenchView(slots=[_E, _E, _E, _E, _u('黑天鹅'), _u('黑天鹅')]
                    + [_E] * 3, capacity=9)
    gs.observe(gs.bench, base, sig=_SIG_OBS)
    consume_defect_sink()   # 开局种子 → 真值的首个 observe 落 logic_rand_outcome
    assert gs.bench.source == 'observation'

    _, b1, _ = cw_reconcile.reconcile_tracking(
        session, jit, DeployedView(), screen=None, source='director')
    assert _slot(b1, 5) == '黑天鹅★2', '观察态基线单帧星差须保旧'
    assert cw_reconcile._star_gate_pending(session) == {('bench', 5, '黑天鹅'): 1}, \
        '候选键 = (域, 物理槽号, 规范名)'
    star_calls = _star_calls(conflict_log)
    assert len(star_calls) == 1, star_calls
    (field, old, new, _screen), kw = star_calls[0]
    assert (field, old, new) == ('star', 2, 1)
    assert kw['verdict'].startswith(cw_reconcile.STAR_HOLD_JITTER_PREFIX)
    assert kw['source'] == 'director'

    _, b2, _ = cw_reconcile.reconcile_tracking(
        session, jit, DeployedView(), screen=None, source='director')
    assert _slot(b2, 5) == '黑天鹅★1', '连续两帧同值须采新'
    assert cw_reconcile._star_gate_pending(session) == {}
    assert len(_star_calls(conflict_log)) == 1, '采新不产披露行'


def test_logic_baseline_star_diff_still_holds_one_frame_then_reports() -> None:
    """逻辑态基线星差行为不变:首帧保旧 + observe 零失配行;保旧窗内再落
    确定写(同值)后次帧采新 → observe 落 observe_vs_logic_mismatch 且 andon
    一次(真失配迟两帧报出,检出网原样)。"""
    session = _Sess()
    gs = game_state_of(session)
    truth = BenchView(slots=[_E] * 4 + [_u('黑天鹅')] + [_E] * 4, capacity=9)
    claim = BenchView(slots=[_E] * 4 + [_u('黑天鹅', 2)] + [_E] * 4, capacity=9)
    gs.observe(gs.bench, truth, sig=_SIG_OBS)
    consume_defect_sink()
    gs.write_logic(gs.bench, claim, produced_by='test', evidence='proj_test',
                   sig=_SIG_LOGIC)
    assert gs.bench.source == 'logic'

    andon: list[dict] = []
    set_reconcile_andon_hook(andon.append)
    try:
        _, b1, _ = cw_reconcile.reconcile_tracking(
            session, truth, DeployedView(), screen=None, source='director')
        assert _slot(b1, 5) == '黑天鹅★2', '逻辑态基线单帧星差须保旧一帧'
        gs.observe(gs.bench, b1, sig=_SIG_OBS)
        assert consume_defect_sink() == [], '保旧副本等值写回须零失配行'
        gs.write_logic(gs.bench, gs.bench.value, produced_by='test',
                       evidence='proj_test2', sig=_SIG_LOGIC)
        assert gs.bench.source == 'logic'
        _, b2, _ = cw_reconcile.reconcile_tracking(
            session, truth, DeployedView(), screen=None, source='director')
        assert _slot(b2, 5) == '黑天鹅★1'
        gs.observe(gs.bench, b2, sig=_SIG_OBS)
        kinds = [r['kind'] for r in consume_defect_sink()]
        assert kinds == ['observe_vs_logic_mismatch'], kinds
        assert len(andon) == 1, '逻辑态基线上的真失配须照报停机'
    finally:
        set_reconcile_andon_hook(None)


def test_merge_effect_window_outranks_rand_baseline_adoption(
        conflict_log: list[tuple[tuple, dict]],
        monkeypatch: pytest.MonkeyPatch) -> None:
    """特效窗优先于来源判定:窗内随机态基线仍保旧(副本槽 5 = ★2、候选表空、
    披露行前缀 = 保旧-合成特效窗,零采新行);撤窗后再读直采(副本槽 5 = ★1,
    采新行此刻才出现)。次序一错(来源判定排到 frozen 之前)窗内不可信读数
    就会直采入账。screen 须传非 None 哑帧(None 直接放行,窗分支不可达);
    cw_shot_unique 打桩 no-op(测试零真实副作用)。"""
    monkeypatch.setattr(cw_observe, 'cw_shot_unique', lambda image, label: None)
    session = _Sess()
    gs = game_state_of(session)
    gs.write_logic_rand(gs.bench, _V301, produced_by='CwActionCollectOreParam',
                        evidence='proj_ore_reward_char#ore3', sig=_SIG_LOGIC)
    dummy = numpy.zeros((2, 2, 3), dtype=numpy.uint8)
    cw_reconcile.set_merge_effect_gate(lambda _screen: True)
    try:
        _, b_in, _ = cw_reconcile.reconcile_tracking(
            session, _TRUTH1, DeployedView(), screen=dummy, source='director')
    finally:
        cw_reconcile.set_merge_effect_gate(None)
    assert _slot(b_in, 5) == '黑天鹅★2', '窗内读数不可信,随机态基线亦须保旧'
    assert cw_reconcile._star_gate_pending(session) == {}
    assert gs.bench.source == 'logic_rand'
    in_window = _star_calls(conflict_log)
    assert len(in_window) == 1, in_window
    _, kw = in_window[0]
    assert kw['verdict'].startswith(cw_reconcile.STAR_HOLD_WINDOW_PREFIX)

    _, b_out, _ = cw_reconcile.reconcile_tracking(
        session, _TRUTH1, DeployedView(), screen=dummy, source='director')
    assert _slot(b_out, 5) == '黑天鹅★1', '撤窗后随机态基线星差须直采'
    assert cw_reconcile._star_gate_pending(session) == {}
    after = _star_calls(conflict_log)
    assert len(after) == 2, after
    _, kw = after[1]
    assert kw['verdict'].startswith(cw_reconcile.STAR_ADOPT_RAND_BASELINE_PREFIX)


def test_merge_effect_window_unfreezes_after_limit(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """合成特效窗的连续时长有上限(``is_merge_effect_window``):门恒真时,同一个会话连续问——
    不到上限算窗内;到了上限算超限(门放行,对局状态不再被拦着);门变假一帧把这一段的计时
    清掉,再变真就是新的一段、从零计时(离上一段的起点已过上限,照样算窗内)。

    期望表现(flow/guards.md「不判也不写的帧」):门在普通备战帧上会误报,窗没有上限时对局状态
    会一直冻着。所以窗内 = 门命中,并且这一局里门连续命中的时长还没到上限
    ``MERGE_EFFECT_FREEZE_MAX_S``。时钟和计时表换成用例自己的,计时不留给别的用例。"""
    now = [1000.0]
    monkeypatch.setattr(cw_reconcile, 'time',
                        types.SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(cw_reconcile, '_MERGE_FREEZE', weakref.WeakKeyDictionary())
    monkeypatch.setattr(cw_reconcile, '_MERGE_FREEZE_BY_ID', {})
    session = _Sess()
    frame = numpy.zeros((2, 2, 3), dtype=numpy.uint8)
    limit = cw_reconcile.MERGE_EFFECT_FREEZE_MAX_S

    cw_reconcile.set_merge_effect_gate(lambda _screen: True)
    try:
        assert cw_reconcile.is_merge_effect_window(frame, session=session) is True
        now[0] += limit / 2
        assert cw_reconcile.is_merge_effect_window(frame, session=session) is True, \
            '不到上限:窗内'
        now[0] += limit / 2
        assert cw_reconcile.is_merge_effect_window(frame, session=session) is False, \
            '到了上限:超限,门放行'

        cw_reconcile.set_merge_effect_gate(lambda _screen: False)
        assert cw_reconcile.is_merge_effect_window(frame, session=session) is False
        cw_reconcile.set_merge_effect_gate(lambda _screen: True)
        assert cw_reconcile.is_merge_effect_window(frame, session=session) is True, \
            '门变假一帧清计时:新的一段从零计时'
    finally:
        cw_reconcile.set_merge_effect_gate(None)


def test_star_gate_unfreezes_after_merge_window_limit(
        conflict_log: list[tuple[tuple, dict]],
        monkeypatch: pytest.MonkeyPatch) -> None:
    """合成特效窗到了时长上限以后星级门不再保旧(``_gate_star_jitter`` 问读口时带对局会话):
    门恒真,观察态基线备战席 5 = 黑天鹅★1,每帧读到 ★2——没到上限的那一帧保旧(披露行前缀 =
    保旧-合成特效窗);时钟到上限后的第一帧仍保旧(前缀 = 保旧-星级抖动门);再读一帧同值就采新(★2)。

    期望表现(合成特效窗的连续时长有上限,flow/guards.md「不判也不写的帧」):超限的帧不算窗内,
    星级门回到平常的「连续两帧读到同一个新星级才采新」;没到上限的窗内帧照旧保旧。
    星级门问读口时要是不带会话,它那边永远算窗内,升星的读数会一直保旧。"""
    now = [1000.0]
    monkeypatch.setattr(cw_reconcile, 'time',
                        types.SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(cw_reconcile, '_MERGE_FREEZE', weakref.WeakKeyDictionary())
    monkeypatch.setattr(cw_reconcile, '_MERGE_FREEZE_BY_ID', {})
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.bench, BenchView(slots=[_E] * 4 + [_u('黑天鹅')] + [_E] * 4,
                                   capacity=9), sig=_SIG_OBS)
    consume_defect_sink()   # 开局种子 → 真值的首个 observe 落 logic_rand_outcome
    assert gs.bench.source == 'observation'
    read = BenchView(slots=[_E] * 4 + [_u('黑天鹅', 2)] + [_E] * 4, capacity=9)
    frame = numpy.zeros((2, 2, 3), dtype=numpy.uint8)

    def gate_once() -> BenchView:
        """读一帧(每帧只问读口一次),返回星级门后面的备战席视图。"""
        _, gated, _ = cw_reconcile.reconcile_tracking(
            session, read, DeployedView(), screen=frame, source='director')
        return gated

    cw_reconcile.set_merge_effect_gate(lambda _screen: True)
    try:
        assert _slot(gate_once(), 5) == '黑天鹅★1', '没到上限:窗内,星级保旧'
        assert _star_calls(conflict_log)[-1][1]['verdict'].startswith(
            cw_reconcile.STAR_HOLD_WINDOW_PREFIX), '没到上限:按窗内保旧记披露行'

        now[0] += cw_reconcile.MERGE_EFFECT_FREEZE_MAX_S
        assert _slot(gate_once(), 5) == '黑天鹅★1', '到了上限后的第一帧:登记候选,仍保旧'
        assert _star_calls(conflict_log)[-1][1]['verdict'].startswith(
            cw_reconcile.STAR_HOLD_JITTER_PREFIX), \
            '到了上限:星级门按平常的星级抖动门处理,不再按窗内'

        assert _slot(gate_once(), 5) == '黑天鹅★2', '超限的帧上连续两帧读到同值:采新'
        assert len(_star_calls(conflict_log)) == 2, '采新不产披露行'
    finally:
        cw_reconcile.set_merge_effect_gate(None)


def test_identity_unreadable_then_restored_via_sidecar(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """对账的身份变化与身份旁表(``reconcile_tracking`` 逐格比;规则出处 game-state.md
    「读不到就不写」的例外(格子的身份)):现值刃★2 带装备、读数未知 → 写未知、判词含
    「身份读不出」和装备名、不记「对账纠漂」、旁表里有刃;下一帧读数刃★2 → 写刃、装备接回来、
    旁表条目删掉;再一帧读数是别的角色 → 写那个角色、旧装备不接、条目删掉、判词含「旧装备未接续」。"""
    session = _Sess()
    gs = game_state_of(session)
    cur = BenchView(slots=[_u('刃', 2, ['蓄能帆'])] + [_E] * 8, capacity=9)
    unreadable = BenchView(slots=[_UNK] + [_E] * 8, capacity=9)
    gs.observe(gs.bench, cur, sig=_SIG_OBS)
    consume_defect_sink()   # 开局种子 → 真值的首个 observe 落 logic_rand_outcome

    _, b1, _ = cw_reconcile.reconcile_tracking(
        session, unreadable, DeployedView(), screen=None, source='director')
    assert b1.slots[0].kind == 'unknown'
    verdicts = [kw['verdict'] for _, kw in conflict_log]
    assert any(v.startswith('身份读不出:备战席1') and '刃★2' in v
               and '蓄能帆' in v for v in verdicts), verdicts
    assert not any('对账纠漂' in v for v in verdicts), verdicts
    assert cw_reconcile.identity_sidecar_of(gs) == {
        ('bench', 1): cw_reconcile._IdentitySidecar(
            prev=Unit(char_id='刃', star=2, equips=['蓄能帆']))}

    gs.observe(gs.bench, b1, sig=_SIG_OBS)
    conflict_log.clear()
    # 读链不读角色身上的装备:读数里的刃★2 自带装备恒空
    _, b2, _ = cw_reconcile.reconcile_tracking(
        session, BenchView(slots=[_u('刃', 2)] + [_E] * 8, capacity=9),
        DeployedView(), screen=None, source='director')
    assert b2.slots[0] == _u('刃', 2, ['蓄能帆']), '同一格认出同名角色:装备接回来'
    assert cw_reconcile.identity_sidecar_of(gs) == {}
    assert [kw['verdict'] for _, kw in conflict_log] == [
        '身份恢复:备战席1 未知 → 刃★2']

    gs.observe(gs.bench, b2, sig=_SIG_OBS)
    _, b3, _ = cw_reconcile.reconcile_tracking(
        session, unreadable, DeployedView(), screen=None, source='director')
    gs.observe(gs.bench, b3, sig=_SIG_OBS)
    conflict_log.clear()
    _, b4, _ = cw_reconcile.reconcile_tracking(
        session, BenchView(slots=[_u('姬子')] + [_E] * 8, capacity=9),
        DeployedView(), screen=None, source='director')
    assert b4.slots[0] == _u('姬子'), '认出的是别的角色:旧装备不接'
    assert cw_reconcile.identity_sidecar_of(gs) == {}
    verdicts = [kw['verdict'] for _, kw in conflict_log]
    assert len(verdicts) == 1, verdicts
    assert verdicts[0].startswith('身份恢复:备战席1') and '旧装备未接续' in verdicts[0]


def test_one_frame_conservative_unknown(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """一帧保守未知(``reconcile_tracking``;规则出处 game-state.md §6):现值 [刃, 姬子, 灵砂]、
    读数 [未知, 空, 空] → 写 [未知, 未知, 未知],三行「身份读不出」;再给一帧同样的读数 →
    写 [未知, 空, 空]。认出的是物品不算「认出」:读数 [未知, 武装箱, 空] 对现值 [刃, 空, 灵砂]
    照样触发,第三格这一帧写未知。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.bench, BenchView(slots=[_u('刃'), _u('姬子'), _u('灵砂')]
                                   + [_E] * 6, capacity=9), sig=_SIG_OBS)
    consume_defect_sink()
    read = BenchView(slots=[_UNK, _E, _E] + [_E] * 6, capacity=9)

    _, b1, _ = cw_reconcile.reconcile_tracking(
        session, read, DeployedView(), screen=None, source='director')
    assert [s.kind for s in b1.slots[:3]] == ['unknown'] * 3
    verdicts = [kw['verdict'] for _, kw in conflict_log]
    assert sum(v.startswith('身份读不出') for v in verdicts) == 3, verdicts
    assert not any('对账纠漂' in v for v in verdicts), verdicts

    gs.observe(gs.bench, b1, sig=_SIG_OBS)
    _, b2, _ = cw_reconcile.reconcile_tracking(
        session, read, DeployedView(), screen=None, source='director')
    assert [s.kind for s in b2.slots[:3]] == ['unknown', 'empty', 'empty']

    _, b3, _ = cw_reconcile.reconcile_tracking(
        session, BenchView(slots=[_u('刃'), _E, _u('灵砂')] + [_E] * 6, capacity=9),
        DeployedView(), screen=None, source='director')
    gs.observe(gs.bench, b3, sig=_SIG_OBS)
    _, b4, _ = cw_reconcile.reconcile_tracking(
        session, BenchView(slots=[_UNK, BenchSlot(kind='supply_box', item='简易武装箱'), _E]
                           + [_E] * 6, capacity=9),
        DeployedView(), screen=None, source='director')
    assert [s.kind for s in b4.slots[:3]] == ['unknown', 'supply_box', 'unknown'], \
        '新读认出的是物品、一个角色都没认出时照样触发'


def test_unknown_entry_equips_continue_by_slot() -> None:
    """装备按格子续接(``reconcile_tracking``;规则出处 game-state.md §6):现值里未知条目名下
    有一件装备、新读那一格还是未知 → 续接后的视图里那一格带着这件装备。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[Unit(char_id='', star=1, equips=['蓄能帆']),
                     None, None, None],
        back_slots=[None] * 6), sig=_SIG_OBS)
    consume_defect_sink()

    _, _, d1 = cw_reconcile.reconcile_tracking(
        session, BenchView(),
        DeployedView(front_slots=[unknown_unit(), None, None, None],
                     back_slots=[None] * 6),
        screen=None, source='director')
    assert unit_is_unknown(d1.front_slots[0])
    assert d1.front_slots[0].equips == ['蓄能帆']


class _WarningCollector(logging.Handler):
    """框架日志采集器(框架 logger 不往外传,pytest 的日志捕获收不到)。"""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


class _InfoCollector(logging.Handler):
    """框架 INFO 日志采集器(种子基线豁免披露行的锁面,形态同 _WarningCollector)。"""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.fixture
def warn_log() -> Iterator[_WarningCollector]:
    """对账告警日志采集器(纠漂行的按域呈现锁面)。"""
    from one_dragon.utils.log_utils import log
    collector = _WarningCollector()
    log.addHandler(collector)
    level_before = log.level
    log.setLevel(logging.WARNING)
    yield collector
    log.removeHandler(collector)
    log.setLevel(level_before)


@pytest.fixture
def info_log() -> Iterator[_InfoCollector]:
    """对账 INFO 日志采集器(种子基线豁免的披露行锁面)。"""
    from one_dragon.utils.log_utils import log
    collector = _InfoCollector()
    log.addHandler(collector)
    level_before = log.level
    log.setLevel(logging.INFO)
    yield collector
    log.removeHandler(collector)
    log.setLevel(level_before)


def test_drift_row_per_domain_and_unread_marker(
        warn_log: _WarningCollector,
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """纠漂行按域判漂呈现(``reconcile_tracking`` 日志;病灶 = match-8-1 第 6 节第 9 条
    `deployed [6 个人]→[]` 误导):bench 漂、deployed 未读(商店开着不读上阵位)时,
    日志只打 bench 的差异、deployed 打「未读」不打空读——空读与「上阵名单真丢」不可分辨;
    bench 没漂(两侧相同)时 bench 不打,只打真漂的 deployed(修前没漂的域也整行打出)。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.bench, BenchView(slots=[_u('刃'), _u('姬子')] + [_E] * 7,
                                   capacity=9), sig=_SIG_OBS)
    gs.observe(gs.deployed, DeployedView(front_slots=[Unit(char_id='刃', star=1),
                                                      None, None, None],
                                         back_slots=[None] * 6), sig=_SIG_OBS)
    consume_defect_sink()

    # 病灶形态:bench 真漂 + deployed 未读(None)
    _, _, _ = cw_reconcile.reconcile_tracking(
        session, BenchView(slots=[_u('刃')] + [_E] * 8, capacity=9), None,
        screen=None, source='director')
    drift_lines = [m for m in warn_log.messages if '对账纠漂' in m]
    assert len(drift_lines) == 1, warn_log.messages
    assert "'刃', 1" in drift_lines[0], drift_lines[0]
    assert 'deployed 未读' in drift_lines[0], drift_lines[0]
    assert 'deployed []' not in drift_lines[0], drift_lines[0]
    assert [kw['verdict'] for _, kw in conflict_log] == [
        '采新-对账纠漂(SIFT 实读)']

    # 形态一:bench 没漂(两侧相同)、deployed 真漂 → 只打 deployed
    gs.observe(gs.bench, BenchView(slots=[_u('刃')] + [_E] * 8, capacity=9),
               sig=_SIG_OBS)
    gs.observe(gs.deployed, DeployedView(front_slots=[Unit(char_id='刃', star=1),
                                                      None, None, None],
                                         back_slots=[None] * 6), sig=_SIG_OBS)
    consume_defect_sink()
    warn_log.messages.clear()
    _, _, _ = cw_reconcile.reconcile_tracking(
        session, BenchView(slots=[_u('刃')] + [_E] * 8, capacity=9),
        DeployedView(front_slots=[Unit(char_id='姬子', star=1), None, None, None],
                     back_slots=[None] * 6),
        screen=None, source='director')
    drift_lines = [m for m in warn_log.messages if '对账纠漂' in m]
    assert len(drift_lines) == 1, warn_log.messages
    assert "'刃', 1" in drift_lines[0] and "'姬子', 1" in drift_lines[0], \
        drift_lines[0]
    assert 'bench' not in drift_lines[0], f'没漂的域不打: {drift_lines[0]}'
    assert 'deployed' in drift_lines[0], drift_lines[0]


def test_seed_baseline_drift_adopts_without_alarm(
        warn_log: _WarningCollector, info_log: _InfoCollector,
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """开局种子基线被读屏覆盖不算对账失配(规范 game-state.md §4:随机态是猜测值,
    观察覆盖差异预期内;病灶 = 对局中途重建上下文后种子空表 vs 首帧实读,每次接局必落
    假告警):现账 = 新建容器的开局种子(空表)+ 实读非空 → 采新(返回门后视图 = 实读)、
    零「对账纠漂」告警行、零 obs_conflict、改落 info 披露行、锚定标志照常置位;
    deployed 未读(None)透传。"""
    session = _Sess()
    gs = game_state_of(session)
    assert is_opening_seed(gs.bench) and is_opening_seed(gs.deployed), \
        '前提:新建容器的席位两域是开局种子'
    consume_defect_sink()
    read = BenchView(slots=[_u('那刻夏', 2), _u('花火', 2)] + [_E] * 7,
                     capacity=9)
    written, b_after, d_after = cw_reconcile.reconcile_tracking(
        session, read, None, screen=None, source='director')
    assert written is True
    assert [_slot(b_after, 1), _slot(b_after, 2)] == ['那刻夏★2', '花火★2'], \
        '种子基线也照常采新:门后视图 = 实读'
    assert d_after is None, '未读域(None)照旧透传'
    assert not any('对账纠漂' in m for m in warn_log.messages), warn_log.messages
    assert conflict_log == [], conflict_log
    assert any('开局种子' in m and '那刻夏' in m for m in info_log.messages), \
        info_log.messages
    assert gs.prep_anchored is True, '锚定标志照常置位'


# ===== 上阵新增未知格漂移门:旧空格锚 + 两帧同形才采新 =====

# 事故形态的旧账:前排 3、4 是空格,后排 3 是已知角色,共 8 条。
_INCIDENT_OLD = DeployedView(
    front_slots=[Unit('那刻夏', 1), Unit('花火', 1), None, None],
    back_slots=[Unit('刻律德菈', 1), Unit('白露', 1), Unit('星期日', 2),
                Unit('千冶·刃', 1), Unit('寒鸦', 1), Unit('镜流', 1)])
# 事故形态的读数:前排 3、4(旧空槽)冒出未知格,后排 3 真身被闪光遮成未知,其余同旧值。
_INCIDENT_READ = DeployedView(
    front_slots=[Unit('那刻夏', 1), Unit('花火', 1), unknown_unit(), unknown_unit()],
    back_slots=[Unit('刻律德菈', 1), Unit('白露', 1), unknown_unit(),
                Unit('千冶·刃', 1), Unit('寒鸦', 1), Unit('镜流', 1)])


def test_pure_new_unknown_drift_holds_one_frame_then_adopts(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """上阵两排的漂移纯粹是「旧的空格上新增了未知格」(其余格子和旧值一致、没有已知格
    变成未知或换成别人)时,首帧保旧:门后视图那几格还是空槽、登记候选、不落「对账纠漂」
    告警;连续两帧读到同形才采(第二帧采新、候选清空、照落纠漂行)。真来了认不出的角色、
    站在空槽上,与假未知读数同形,只能延迟一帧不能不采(星级抖动门同纪律)。
    同帧里的「旧已知格 → 未知」照旧走身份旁表,不受这道门影响。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.deployed, _INCIDENT_OLD, sig=_SIG_OBS)
    consume_defect_sink()

    _, _b1, d1 = cw_reconcile.reconcile_tracking(
        session, None, _INCIDENT_READ, screen=None, source='director')
    assert d1.front_slots[2] is None and d1.front_slots[3] is None, \
        '首帧保旧:旧空槽上的新增未知格写回空槽'
    assert unit_is_unknown(d1.back_slots[2]), '旧已知格 → 未知走身份旁表,照旧写未知'
    assert cw_reconcile.identity_sidecar_of(gs) == {
        ('back', 3): cw_reconcile._IdentitySidecar(prev=Unit('星期日', 2))}
    assert cw_reconcile._deploy_new_unknown_pending(session) == {
        'adds': frozenset({('front', 3), ('front', 4)})}
    verdicts = [kw['verdict'] for _, kw in conflict_log]
    assert sum(v.startswith(cw_reconcile.DEPLOY_NEW_UNKNOWN_HOLD_PREFIX)
               for v in verdicts) == 1, verdicts
    assert not any('对账纠漂' in v for v in verdicts), verdicts

    gs.observe(gs.deployed, d1, sig=_SIG_OBS)
    conflict_log.clear()
    _, _b2, d2 = cw_reconcile.reconcile_tracking(
        session, None, _INCIDENT_READ, screen=None, source='director')
    assert d2.front_slots[2] == unknown_unit() and d2.front_slots[3] == unknown_unit(), \
        '连续两帧同形:采新'
    assert cw_reconcile._deploy_new_unknown_pending(session) == {}
    verdicts = [kw['verdict'] for _, kw in conflict_log]
    assert any('对账纠漂' in v for v in verdicts), verdicts
    assert not any(v.startswith(cw_reconcile.DEPLOY_NEW_UNKNOWN_HOLD_PREFIX)
                   for v in verdicts), verdicts


def test_double_empty_read_clears_new_unknown_drift_pending(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """双空读守卫早退(全帧读失败)时清上阵新增未知格的候选,同星级候选一并清:
    缺读后同形复现帧重新数,不以缺读前的候选当第一帧。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.deployed, _INCIDENT_OLD, sig=_SIG_OBS)
    consume_defect_sink()
    _, _, _ = cw_reconcile.reconcile_tracking(session, None, _INCIDENT_READ,
                                              screen=None, source='director')
    assert cw_reconcile._deploy_new_unknown_pending(session), '前提:首帧已登记候选'
    _, _, _ = cw_reconcile.reconcile_tracking(session, BenchView(), DeployedView(),
                                              screen=None, source='director')
    assert cw_reconcile._deploy_new_unknown_pending(session) == {}


def test_known_slot_turning_unknown_is_not_held(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """旧值某格是已知角色、新读那格是未知:照旧走身份旁表(不算漂移、写未知、记
    「身份读不出」),不进新增未知格门——不保旧、不登记候选。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.deployed, DeployedView(front_slots=[Unit('刃', 2), None, None, None],
                                         back_slots=[None] * 6), sig=_SIG_OBS)
    consume_defect_sink()
    _, _, d1 = cw_reconcile.reconcile_tracking(
        session, None, DeployedView(front_slots=[unknown_unit(), None, None, None],
                                    back_slots=[None] * 6),
        screen=None, source='director')
    assert unit_is_unknown(d1.front_slots[0])
    verdicts = [kw['verdict'] for _, kw in conflict_log]
    assert any(v.startswith('身份读不出:前排1') for v in verdicts), verdicts
    assert not any(v.startswith(cw_reconcile.DEPLOY_NEW_UNKNOWN_HOLD_PREFIX)
                   for v in verdicts), verdicts
    assert cw_reconcile._deploy_new_unknown_pending(session) == {}


def test_changed_drift_recounts_from_zero(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """第二帧漂移变了(不再是同样的新增未知格):重新数——第二帧照旧保旧、登记新候选,
    第三帧同形才采。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.deployed, _INCIDENT_OLD, sig=_SIG_OBS)
    consume_defect_sink()
    narrower = DeployedView(
        front_slots=[Unit('那刻夏', 1), Unit('花火', 1), unknown_unit(), None],
        back_slots=[Unit('刻律德菈', 1), Unit('白露', 1), Unit('星期日', 2),
                    Unit('千冶·刃', 1), Unit('寒鸦', 1), Unit('镜流', 1)])
    _, _, d1 = cw_reconcile.reconcile_tracking(session, None, _INCIDENT_READ,
                                               screen=None, source='director')
    assert d1.front_slots[2] is None and d1.front_slots[3] is None
    gs.observe(gs.deployed, d1, sig=_SIG_OBS)
    _, _, d2 = cw_reconcile.reconcile_tracking(session, None, narrower,
                                               screen=None, source='director')
    assert d2.front_slots[2] is None, '漂移变了:重新数,第二帧照样保旧'
    assert cw_reconcile._deploy_new_unknown_pending(session) == {
        'adds': frozenset({('front', 3)})}
    _, _, d3 = cw_reconcile.reconcile_tracking(session, None, narrower,
                                               screen=None, source='director')
    assert d3.front_slots[2] == unknown_unit(), '第三帧同形:采新'
    assert cw_reconcile._deploy_new_unknown_pending(session) == {}


def test_drift_with_real_unit_change_adopts_same_frame(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """漂移混有真差(旧空槽上来的是认出的角色)照旧当帧采:不保旧、不登记候选、
    落「对账纠漂」告警。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.deployed, _INCIDENT_OLD, sig=_SIG_OBS)
    consume_defect_sink()
    mixed = DeployedView(
        front_slots=[Unit('那刻夏', 1), Unit('花火', 1), unknown_unit(), Unit('千冶·刃', 1)],
        back_slots=[Unit('刻律德菈', 1), Unit('白露', 1), Unit('星期日', 2),
                    Unit('千冶·刃', 1), Unit('寒鸦', 1), Unit('镜流', 1)])
    _, _, d1 = cw_reconcile.reconcile_tracking(session, None, mixed,
                                               screen=None, source='director')
    assert d1.front_slots[3] == Unit('千冶·刃', 1), '混有真差:当帧照旧采'
    assert d1.front_slots[2] == unknown_unit()
    verdicts = [kw['verdict'] for _, kw in conflict_log]
    assert any('对账纠漂' in v for v in verdicts), verdicts
    assert not any(v.startswith(cw_reconcile.DEPLOY_NEW_UNKNOWN_HOLD_PREFIX)
                   for v in verdicts), verdicts
    assert cw_reconcile._deploy_new_unknown_pending(session) == {}


def test_clean_read_between_phantoms_recounts(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """两帧幻影之间夹一张干净读(上阵域有读、与旧值一致):干净帧洗掉过期候选,
    幻影复现帧重新保旧、重新登记,再下一帧同形才采——「连续两帧」不退化成
    「见过两帧即采」(星级门同纪律:读到同值即弹候选)。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.deployed, _INCIDENT_OLD, sig=_SIG_OBS)
    consume_defect_sink()
    _, _, d1 = cw_reconcile.reconcile_tracking(session, None, _INCIDENT_READ,
                                               screen=None, source='director')
    assert d1.front_slots[2] is None and cw_reconcile._deploy_new_unknown_pending(session), \
        '前提:首帧已登记候选'
    assert len(conflict_log) == 2, '前提:首帧两行(身份读不出 + 保旧)'
    gs.observe(gs.deployed, d1, sig=_SIG_OBS)

    clean = DeployedView(
        front_slots=[Unit('那刻夏', 1), Unit('花火', 1), None, None],
        back_slots=[Unit('刻律德菈', 1), Unit('白露', 1), unknown_unit(),
                    Unit('千冶·刃', 1), Unit('寒鸦', 1), Unit('镜流', 1)])
    _, _, d2 = cw_reconcile.reconcile_tracking(session, None, clean,
                                               screen=None, source='director')
    assert d2.front_slots[2] is None and d2.front_slots[3] is None
    assert cw_reconcile._deploy_new_unknown_pending(session) == {}, \
        '干净读洗掉过期候选'
    assert len(conflict_log) == 2, '干净读不产新披露行'

    _, _, d3 = cw_reconcile.reconcile_tracking(session, None, _INCIDENT_READ,
                                               screen=None, source='director')
    assert d3.front_slots[2] is None and d3.front_slots[3] is None, \
        '幻影复现:重新保旧,不当连续第二帧采新'
    assert cw_reconcile._deploy_new_unknown_pending(session) == {
        'adds': frozenset({('front', 3), ('front', 4)})}
    assert len(conflict_log) == 3, '复现帧照落一条保旧披露行(干净读零新行)'
    gs.observe(gs.deployed, d3, sig=_SIG_OBS)
    _, _, d4 = cw_reconcile.reconcile_tracking(session, None, _INCIDENT_READ,
                                               screen=None, source='director')
    assert d4.front_slots[2] == unknown_unit() and d4.front_slots[3] == unknown_unit(), \
        '复现后连续两帧同形:采新'
    assert cw_reconcile._deploy_new_unknown_pending(session) == {}


def test_known_slot_vanish_and_unknown_move_shapes(
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """非纯形态边界与挪位形态:已知格消失(读数空了)混有真差,当帧照旧采;
    未知格挪位是「旧空格上新增未知格」的纯形态(消失的半边由身份旁表按离席吸收,
    到不了漂移签名),首帧保旧、两帧同形才采——挪位的认不出条目与幻影同形。"""
    session = _Sess()
    gs = game_state_of(session)
    seeded = DeployedView(
        front_slots=[Unit('那刻夏', 1), Unit('花火', 1), unknown_unit(), None],
        back_slots=[Unit('刻律德菈', 1), Unit('白露', 1), Unit('星期日', 2),
                    Unit('千冶·刃', 1), Unit('寒鸦', 1), Unit('镜流', 1)])
    gs.observe(gs.deployed, seeded, sig=_SIG_OBS)
    consume_defect_sink()

    vanished = DeployedView(
        front_slots=[Unit('那刻夏', 1), None, None, None],
        back_slots=[Unit('刻律德菈', 1), Unit('白露', 1), Unit('星期日', 2),
                    Unit('千冶·刃', 1), Unit('寒鸦', 1), Unit('镜流', 1)])
    _, _, d1 = cw_reconcile.reconcile_tracking(session, None, vanished,
                                               screen=None, source='director')
    assert d1.front_slots[1] is None, '已知格消失:真差当帧采'
    verdicts = [kw['verdict'] for _, kw in conflict_log]
    assert any('对账纠漂' in v for v in verdicts), verdicts
    assert not any(v.startswith(cw_reconcile.DEPLOY_NEW_UNKNOWN_HOLD_PREFIX)
                   for v in verdicts), verdicts
    assert cw_reconcile._deploy_new_unknown_pending(session) == {}
    gs.observe(gs.deployed, d1, sig=_SIG_OBS)
    conflict_log.clear()

    session = _Sess()
    gs = game_state_of(session)
    seeded = DeployedView(
        front_slots=[Unit('那刻夏', 1), Unit('花火', 1), unknown_unit(), None],
        back_slots=[Unit('刻律德菈', 1), Unit('白露', 1), Unit('星期日', 2),
                    Unit('千冶·刃', 1), Unit('寒鸦', 1), Unit('镜流', 1)])
    gs.observe(gs.deployed, seeded, sig=_SIG_OBS)
    consume_defect_sink()
    moved = DeployedView(
        front_slots=[Unit('那刻夏', 1), Unit('花火', 1), None, unknown_unit()],
        back_slots=[Unit('刻律德菈', 1), Unit('白露', 1), Unit('星期日', 2),
                    Unit('千冶·刃', 1), Unit('寒鸦', 1), Unit('镜流', 1)])
    _, _, d2 = cw_reconcile.reconcile_tracking(session, None, moved,
                                               screen=None, source='director')
    assert d2.front_slots[3] is None, \
        '未知格挪位:新位置的未知格按纯形态首帧保旧'
    assert cw_reconcile._deploy_new_unknown_pending(session) == {
        'adds': frozenset({('front', 4)})}
    assert [kw['verdict'] for _, kw in conflict_log][0].startswith(
        cw_reconcile.DEPLOY_NEW_UNKNOWN_HOLD_PREFIX), conflict_log
    _, _, d3 = cw_reconcile.reconcile_tracking(session, None, moved,
                                               screen=None, source='director')
    assert unit_is_unknown(d3.front_slots[3]), '两帧同形:挪位采新'
    assert cw_reconcile._deploy_new_unknown_pending(session) == {}


def test_non_seed_domain_drift_still_alarms_alongside_seed_domain(
        warn_log: _WarningCollector, info_log: _InfoCollector,
        conflict_log: list[tuple[tuple, dict]]) -> None:
    """豁免只对种子域生效(防豁免变常开):bench 还是开局种子(漂了 → 只落 info
    披露行,不进告警行、不产冲突证据),deployed 已是观察态(漂了 → 照常落
    「对账纠漂」告警行 + obs_conflict 证据)。"""
    session = _Sess()
    gs = game_state_of(session)
    gs.observe(gs.deployed, DeployedView(front_slots=[Unit(char_id='姬子', star=1),
                                                      None, None, None],
                                         back_slots=[None] * 6), sig=_SIG_OBS)
    consume_defect_sink()   # 开局种子 → 真值的首个 observe 落 logic_rand_outcome
    assert is_opening_seed(gs.bench) and not is_opening_seed(gs.deployed), \
        '前提:bench 仍种子、deployed 已观察态'
    _, _, _ = cw_reconcile.reconcile_tracking(
        session, BenchView(slots=[_u('那刻夏', 2)] + [_E] * 8, capacity=9),
        DeployedView(front_slots=[Unit(char_id='刃', star=1), None, None, None],
                     back_slots=[None] * 6),
        screen=None, source='director')
    drift_lines = [m for m in warn_log.messages if '对账纠漂' in m]
    assert len(drift_lines) == 1, warn_log.messages
    assert "'刃', 1" in drift_lines[0] and "'姬子', 1" in drift_lines[0], \
        drift_lines[0]
    assert 'bench' not in drift_lines[0] and '那刻夏' not in drift_lines[0], \
        f'种子域的差异不进告警行: {drift_lines[0]}'
    assert [kw['verdict'] for _, kw in conflict_log] == [
        '采新-对账纠漂(SIFT 实读)']
    assert any('开局种子' in m and '那刻夏' in m for m in info_log.messages), \
        info_log.messages
