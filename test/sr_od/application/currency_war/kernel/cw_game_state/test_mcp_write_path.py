"""来源标记测试:MCP 这条路写出的行,来源名带 ``@mcp`` 后缀。

锁的设计约定(kernel/cw_game_state.py「MCP 路径的来源标记」节与两个行出口
``ChannelSig.to_json`` / ``_emit_defect``):

- 判定式 = 在 ``mcp_write_path`` 的范围里,或现在的对局容器是手动局的;在行写出的
  那一刻现查,两项各测一遍,都是假不带;
- 后缀只加在行里的来源名上:签名对象自己的 ``actor`` 不改、``group_id`` 不加——所以
  模块导入时构造好的签名常量写的行也带后缀;
- 容器在一次 op 执行中途被换成 bot 的:后一行跟着变不带,真失配也从只告警变回停机;
- 开局原语建容器时(在 ``mcp_write_path`` 范围里)写下的开局种子行带后缀;
- 动作 op 的上报行只靠「容器是手动局的」带后缀(动作 op 不设上下文变量);
- 上下文变量各线程各一份。

状态流水的出口换成收集列表(不落盘);缺陷行缓冲是进程级共享的,每条用例开头取走
残留。真失配只告警那半边的完整用例在 test_emit_defect.py。
"""

from __future__ import annotations

import threading
import types
from typing import TYPE_CHECKING

import pytest
from test.conftest import SrTestContext

from one_dragon.base.operation.operation_node import operation_node
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from sr_od.application.currency_war.kernel import (
    cw_env_grants,
    cw_game_state,
    cw_mismatch_policy,
    cw_ore_channel,
)
from sr_od.application.currency_war.kernel.cw_action_report.buy_card import (
    report_action_buy_card_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    GameState,
    NodeKey,
    ShopPayload,
    ShopSlot,
    Unit,
    consume_defect_sink,
    game_state_of,
    in_mcp_write_path,
    mcp_write_path,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ShopCard as ContainerShopCard,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionBuyCardParam,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as prep_observer_mod,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sr_od.context.sr_context import SrContext

_SUFFIX = cw_game_state.MCP_ACTOR_SUFFIX
_SIG_OBS = ChannelSig(family='obs', actor='test', screen='货币战争-备战',
                      mode='read', group_id='act:test@1')
_SIG_LOGIC = ChannelSig(family='logic_action', actor='test')


@pytest.fixture
def journal(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict]]:
    """状态流水出口换成收集列表,运行记录号给常量(行落盘以它在场为前提);
    手动局供给槽清空,由各条用例自己决定注不注入。缺陷行缓冲先取走残留。"""
    rows: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', rows.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'test_run')
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', None)
    consume_defect_sink()
    yield rows
    consume_defect_sink()


def _actors(rows: list[dict]) -> list[str]:
    return [row['sig']['actor'] for row in rows]


def _new_gs() -> GameState:
    return GameState(schema_version=GAME_STATE_SCHEMA_VERSION)


def _write_gold(gs: GameState, value: int) -> None:
    gs.observe(gs.gold, value, sig=_SIG_OBS)


def _manual_match_provider(ctx: object):
    """「现在的容器是不是手动局的」读取函数,生产装配注入的就是这一句的语义。"""
    return lambda: bool(getattr(getattr(ctx, 'cw_match', None), 'manual', False))


# ===== 判定式的两项 =====

def test_rows_inside_write_path_carry_suffix_and_recover_after(
        journal: list[dict]) -> None:
    """范围里写出的行带后缀,出了范围复原;签名对象与组标识不被改写。"""
    gs = _new_gs()

    with mcp_write_path():
        _write_gold(gs, 50)
    _write_gold(gs, 51)

    assert _actors(journal) == [f'test{_SUFFIX}', 'test']
    assert _SIG_OBS.actor == 'test', '后缀只加在行里,签名对象的 actor 字段不改'
    assert all(row['sig']['group_id'] == 'act:test@1' for row in journal), \
        '组标识里的名字不加后缀'


def test_rows_in_manual_match_carry_suffix(
        journal: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """供给槽读到手动局容器:写出的行带后缀;读到 bot 的容器:不带。"""
    container = types.SimpleNamespace(manual=False)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER',
                        lambda: container.manual)
    gs = _new_gs()

    _write_gold(gs, 50)
    container.manual = True
    _write_gold(gs, 51)

    assert _actors(journal) == ['test', f'test{_SUFFIX}']


def test_write_path_is_per_thread() -> None:
    """一个线程里设的范围,另一个线程里看不到。"""
    entered = threading.Event()
    checked = threading.Event()
    seen: dict[str, bool] = {}

    def setter() -> None:
        with mcp_write_path():
            seen['setter_inside'] = in_mcp_write_path()
            entered.set()
            assert checked.wait(timeout=10), '另一个线程没有完成检查'
            seen['setter_still_inside'] = in_mcp_write_path()

    def reader() -> None:
        assert entered.wait(timeout=10), '设范围的线程没有进入范围'
        seen['reader'] = in_mcp_write_path()
        checked.set()

    threads = [threading.Thread(target=setter), threading.Thread(target=reader)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert seen == {'setter_inside': True, 'reader': False,
                    'setter_still_inside': True}


# ===== 模块级签名常量 / 开局种子行 / 动作 op 上报 =====

def test_rows_written_with_module_level_sig_constants_carry_suffix(
        journal: list[dict]) -> None:
    """模块导入时就构造好的签名常量(晶矿声明等级检查、持续伤害契约的观察证实)写的行
    也带后缀。

    期望表现(状态内核的行出口):后缀加在行写出的出口,不加在构造签名时——这两个
    常量构造那一刻不在任何范围里,在构造时加永远带不上。"""
    gs = _new_gs()
    # 晶矿声明入队的前提:节点在位面 1、这一局的投资环境是「增发货币」。
    gs.observe(gs.node, NodeKey(plane=1, round_num=1), sig=_SIG_OBS)
    gs.observe(gs.active_env, '增发货币', sig=_SIG_OBS)
    with mcp_write_path():
        cw_ore_channel.check_ore_declared_level(
            gs, hook_sig=prep_observer_mod._ORE_HOOK_SIG)
    ore_rows = [row for row in journal
                if row['sig']['actor'].startswith('CwScreenPrep')]

    gs = _new_gs()
    gs.observe(gs.active_env, cw_env_grants.DOT_CONTRACT_ENV, sig=_SIG_OBS)
    dot_bench = BenchView(
        slots=[BenchSlot(kind='unit', unit=Unit(char_id='黑天鹅', star=1))]
        + [BenchSlot(kind='empty')] * 8, capacity=9)
    before = len(journal)
    with mcp_write_path():
        confirmed = cw_env_grants.check_env_dot_grants(
            gs, prep_observer_mod._DOT_HOOK_SIG, bench_observation=dot_bench)
    dot_rows = journal[before:]

    assert confirmed is not None, '前提:观察含黑天鹅,证实分支确实写了'
    assert [(row['field'], row['sig']['actor']) for row in ore_rows] == [
        ('ore_declared_pending', f'CwScreenPrep{_SUFFIX}')]
    assert [(row['field'], row['sig']['actor']) for row in dot_rows] == [
        ('env_grants_done', f'CwScreenPrep{_SUFFIX}')]


def test_opening_seed_rows_written_inside_write_path_carry_suffix(
        journal: list[dict]) -> None:
    """在范围里建状态容器:建容器时写下的开局种子行都带后缀(开局原语就是这样做——
    建容器发生在容器的手动局标记置真之前,只能靠上下文变量);范围外建的不带。"""
    with mcp_write_path():
        game_state_of(types.SimpleNamespace())
    inside = list(journal)
    journal.clear()
    game_state_of(types.SimpleNamespace())

    assert inside, '前提:建容器会写开局种子行'
    assert {row['sig']['actor'] for row in inside} == {f'GsOpeningSeed{_SUFFIX}'}
    assert all(not row['sig']['actor'].endswith(_SUFFIX) for row in journal)


def test_action_report_rows_carry_suffix_only_in_manual_match(
        journal: list[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """动作 op 的上报行:容器是手动局的带后缀,bot 局里同一个上报不带。

    动作 op 是 bot 和 MCP 共用的同一段代码,不设上下文变量,上报行只靠供给槽区分
    来路。"""
    ctx = types.SimpleNamespace(cw_match=types.SimpleNamespace(manual=True))
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER',
                        _manual_match_provider(ctx))
    action_sig = ChannelSig(family='logic_action', actor='CwActionBuyCardOp')
    param = CwActionBuyCardParam(slot=1)

    def _gs_with_card() -> GameState:
        """新容器,商店牌面第 1 槽放一张可买的牌(买牌上报按槽位取牌)。"""
        gs = _new_gs()
        gs.observe(gs.shop, ShopPayload(cards=[
            ShopSlot(kind='content', card=ContainerShopCard(
                name='桂乃芬', faction='仙舟舰队', cost=1))]), sig=_SIG_OBS)
        return gs

    gs_manual = _gs_with_card()
    gs_bot = _gs_with_card()
    journal.clear()   # 种子(商店牌面的观察行)不是动作 op 的上报行
    outcome = report_action_buy_card_param(gs_manual, param, action_sig)
    manual_rows = list(journal)
    journal.clear()
    ctx.cw_match.manual = False
    outcome_bot = report_action_buy_card_param(gs_bot, param, action_sig)

    assert outcome.applied and outcome_bot.applied, '前提:两次上报都真的写了'
    assert {row['sig']['actor'] for row in manual_rows} == {
        f'CwActionBuyCardOp{_SUFFIX}'}
    assert {row['sig']['actor'] for row in journal} == {'CwActionBuyCardOp'}


# ===== 容器在一次 op 执行中途被换掉 =====

class _MismatchTwiceOp(CwOperation):
    """一个节点里制造两次真失配,中间把上下文上的容器换成 bot 的(新 session)。"""

    def __init__(self, ctx: SrContext) -> None:
        CwOperation.__init__(self, ctx, op_name='两次失配', need_check_game_win=False)

    @operation_node(name='两次失配', is_start_node=True)
    def mismatch_twice(self) -> OperationRoundResult:
        for _ in range(2):
            gs = game_state_of(self.ctx.cw_match.session)
            gs.observe(gs.gold, 50, sig=_SIG_OBS)
            gs.write_logic(gs.gold, 50, produced_by='test', evidence='proj_test',
                           sig=_SIG_LOGIC)
            gs.observe(gs.gold, 49, sig=_SIG_OBS)   # 实读 49 对推算 50:真失配
            self.ctx.cw_match = types.SimpleNamespace(
                session=types.SimpleNamespace(), manual=False)
        return self.round_success(wait=0)


def test_rows_follow_the_container_at_the_moment_of_writing(
        test_context: SrTestContext, journal: list[dict],
        monkeypatch: pytest.MonkeyPatch) -> None:
    """一次 op 执行中途容器从手动局换成 bot 的:前一行带后缀、后一行不带;真失配前
    一行只告警、后一行调停机钩子。

    期望表现(来源标记):后缀和停不停机都在行写出的那一刻现查——进 op 时看一眼就把
    结论定死的话,bot 接管手动局以后的那一整局都会被当成 MCP 这条路。直接调 op 的节点
    方法(不经框架的执行入口):要锁的是行出口,执行入口不碰判定式。"""
    monkeypatch.setattr(test_context, 'cw_match', types.SimpleNamespace(
        session=types.SimpleNamespace(), manual=True))
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER',
                        _manual_match_provider(test_context))
    andon_rows: list[dict] = []
    monkeypatch.setattr(cw_mismatch_policy, '_ANDON_HOOK', andon_rows.append)

    _MismatchTwiceOp(test_context).mismatch_twice()

    # 只看真失配的两种行类别:开局预填的金币值被首次观察覆盖时还会落随机态行,不在本题。
    defects = [row for row in consume_defect_sink()
               if row['kind'] in ('mcp_mismatch', 'observe_vs_logic_mismatch')]
    assert [(row['kind'], row['actor']) for row in defects] == [
        ('mcp_mismatch', f'test{_SUFFIX}'),
        ('observe_vs_logic_mismatch', 'test'),
    ]
    assert [row['kind'] for row in andon_rows] == ['observe_vs_logic_mismatch'], \
        '停机钩子只为 bot 容器那一行触发'
    gold_observes = [row['sig']['actor'] for row in journal
                     if row.get('row') == 'write' and row['field'] == 'gold'
                     and row['after'] == 49]
    assert gold_observes == [f'test{_SUFFIX}', 'test']
