"""CwScreenShop 兜底建核防御支 + 商店循环回执归属测试。

锁设计约定:
- 兜底建核防御支(cw_screen_shop.py::observe):无对局态(独立 run_operation 调
  本 op)→ 先弃置残留容器再经 establish 漏斗建核,opened_via='takeover'(局外
  兜底 = 缺口接管语义,与新局链写入方向禁反);
- 商店循环不写回执,每个动作 op 执行完自己写恰一条(cw_screen_shop.py::act):
  店内发出时每动作恰一条(screen = 开商店,无 detail),渠道来源名 actor = 对应
  动作 op 类名,不是 ``CwScreenShop``。两域共用动作(卖备战席 / 买经验)与商店原生
  动作(买牌 / 刷新商店 / 关商店)载荷形态复刻改前商店循环代写的样子:前四个带
  ``action`` = serialize_action(param),关商店不带。
"""

import importlib
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from one_dragon.base.geometry.point import Point
from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    ShopCard,
    ShopPayload,
    ShopSlot,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import SHOP_SCREEN_NAME
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionBuyCardParam,
    CwActionCloseShopParam,
    CwActionLevelUpParam,
    CwActionRefreshShopParam,
    CwActionSellBenchParam,
)
from sr_od.application.currency_war.operations.cw_op.cw_shop_action_ops import (
    ShopVisitLedger,
)
from sr_od.application.currency_war.operations.cw_screen import cw_screen_shop
from sr_od.application.currency_war.operations.cw_screen.cw_screen_shop import (
    CwScreenShop,
)
from sr_od.application.currency_war.telemetry import state as cw_state
from sr_od.application.currency_war.telemetry.journal_query import row_sig
from sr_od.application.currency_war.telemetry.schema import serialize_action


class _SentinelExit(Exception):
    """驱动哨兵:防御支之后的第一个机械触达点抛出,截断后续识别面。"""


class _NoSleepTime:
    """模块级 ``time`` 替身:sleep 记录 no-op、其余属性透传真模块。"""

    def __init__(self, real_module) -> None:
        self._real = real_module

    def sleep(self, seconds: float) -> None:
        pass

    def __getattr__(self, name: str):
        return getattr(self._real, name)


@pytest.fixture
def shop_env(test_context: SrTestContext,
             monkeypatch: pytest.MonkeyPatch) -> SrTestContext:
    """防御支夹具:controller 桩 + 遥测 run 态簇前后复位 + ctx 挂拆还原。"""
    cw_state.reset_run_state()
    monkeypatch.setattr(test_context, 'controller',
                        FixtureController(ctx=test_context))
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(test_context, 'cw_selected_difficulty', None,
                        raising=False)
    yield test_context
    cw_state.reset_run_state()


def test_defensive_rebuild_passes_takeover(
        shop_env: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """无对局态防御支:discard+establish(takeover)→ 容器字段 = 缺口
    接管语义(opened_via/created_run_id/probed 一次写入)。"""
    # 防御支之后的识别/等待面全桩;park_cursor 抛哨兵截断驱动。
    monkeypatch.setattr(cw_screen_shop, 'shop_card_click_points',
                        lambda ctx: [SimpleNamespace()] * 5)
    monkeypatch.setattr(cw_screen_shop, 'area_center',
                        lambda ctx, name, screen_name=None: SimpleNamespace())
    monkeypatch.setattr(cw_screen_shop, 'time', _NoSleepTime(cw_screen_shop.time))
    monkeypatch.setattr(CwScreenShop, 'park_cursor',
                        lambda self, **kwargs: (_ for _ in ()).throw(
                            _SentinelExit()))

    op = CwScreenShop(shop_env)
    with pytest.raises(_SentinelExit):
        op.observe()

    container = shop_env.cw_match
    assert container is not None, '无对局态防御支应兜底建核'
    assert container.opened_via == 'takeover', \
        (f'局外兜底 = 缺口接管语义应写 takeover,'
         f'实际 {container.opened_via!r}')
    assert container.created_run_id == cw_state.current_run_id(), \
        '防御建核容器应经漏斗记 created_run_id'
    assert container.probed is False, '新建容器探针去重标志应缺省 False'


class _ShopActionController(FixtureController):
    """补商店循环动作 op 触达面的记录 stub(mouse_move / drag_to / game_win)。"""

    def __init__(self, ctx: SrTestContext) -> None:
        FixtureController.__init__(self, ctx)
        self.game_win = SimpleNamespace(is_win_active=True)

    def mouse_move(self, pos) -> None:
        pass

    def drag_to(self, end, start=None, duration: float = 0.5,
                *, timing=None) -> None:
        pass


def _receipt_actors(journal: list[dict]) -> list[str]:
    """流水里回执写入行的渠道来源名,按写入顺序。"""
    return [row_sig(r)['actor'] for r in journal if r.get('field') == 'receipts']


def _run_shop_loop(shop_env: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                   actions: list, *, bench_slots: list | None = None,
                   shop_cards: list | None = None) -> tuple[object, list, CwScreenShop]:
    """按顺序驱动商店循环的决策动作 node(不经观察 node),每个动作调一次 ``act()``。

    返回(对局状态, 流水, 画面 op)。备战席默认全空,``bench_slots`` 可给占用的席位;
    ``shop_cards`` 给商店牌面(定长五槽)。
    """
    ctrl = _ShopActionController(shop_env)
    monkeypatch.setattr(shop_env, 'controller', ctrl)
    for mod_name in (
        'sr_od.application.currency_war.operations.actions.drag_cw_char',
        'sr_od.application.currency_war.operations.cw_op.cw_prep_sell_bench_action',
        'sr_od.application.currency_war.operations.cw_op.cw_buy_card_action',
        'sr_od.application.currency_war.operations.cw_op.cw_refresh_shop_action',
        'sr_od.application.currency_war.operations.cw_op.cw_close_shop_action',
        'sr_od.application.currency_war.prep_actions',
        'sr_od.application.currency_war.operations.cw_screen.cw_screen_shop',
    ):
        mod = importlib.import_module(mod_name)
        if hasattr(mod, 'time'):
            monkeypatch.setattr(mod, 'time', _NoSleepTime(mod.time))
    monkeypatch.setattr(CwScreenShop, 'park_cursor', lambda self, **kw: None)

    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER',
                        lambda: 'run_test_shop_loop_receipt')

    queue = iter(actions)
    strategy = SimpleNamespace(decide_shop_action=lambda: next(queue))
    # 策略器状态只给循环体解引用到的几个字段(内置策略状态对象的异型替身)。
    session = SimpleNamespace(strategy_state=SimpleNamespace(
        cw4_visit_bought_names=[], cw4_segment_serial=1, cw4_counters={},
        v3_disclosure_key=None, v3_release_spent=0))
    gs = game_state_of(session)
    obs_sig = ChannelSig(family='obs', actor='test')
    gs.observe(gs.bench,
               BenchView(slots=list(bench_slots if bench_slots is not None
                                    else [BenchSlot()] * 9)),
               sig=obs_sig)
    if shop_cards is not None:
        gs.observe(gs.shop, ShopPayload(cards=list(shop_cards)), sig=obs_sig)
    gs.observe(gs.gold, 50, sig=obs_sig)
    gs.observe(gs.level, 4, sig=obs_sig)
    gs.observe(gs.xp, (0, 8), sig=obs_sig)
    match = SimpleNamespace(session=session, strategy=strategy, gs=gs)
    monkeypatch.setattr(shop_env, 'cw_match', match)
    journal.clear()

    op = CwScreenShop(shop_env)
    op._config = None
    op._click_pts = [Point(100, 100)] * 5
    op._level_btn = Point(300, 900)
    op._refresh_btn = Point(1500, 900)
    op._entry = SimpleNamespace(
        gold=50, gold_readable=True, hp=100, hp_readable=True, hp_trusted=True,
        level=4, level_readable=True, plane=1, round_num=2, node_type='battle',
        board={}, shop=[])
    op._obs = op._entry
    op._visit_actions = []
    op.ledger = ShopVisitLedger()

    with fast_sleep(op):
        for _ in actions:
            op.act()
    return gs, journal, op


def test_shop_loop_sell_bench_and_level_up_single_receipt_by_op_actor(
        shop_env: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """店内卖备战席 / 买经验每动作恰一条回执(不双写)、形态复刻店内格式
    (screen = 开商店,无 detail,载荷 action = serialize_action(param)),
    且渠道来源名 actor = 对应动作 op 类名。"""
    sell_param = CwActionSellBenchParam(slot=1, reason='shop_fuel')
    level_param = CwActionLevelUpParam(cost=4, clicks=1)
    gs, journal, op = _run_shop_loop(
        shop_env, monkeypatch, [sell_param, level_param],
        bench_slots=[BenchSlot(kind='unit', unit=Unit(char_id='银狼', star=1, equips=[]))]
        + [BenchSlot()] * 8)

    assert op.ledger.total_sell == 1
    assert op.ledger.total_xp_buy == 1

    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 2, f'两个动作应恰写两条回执(不得双写),实际 {receipts}'
    assert receipts[0] == {
        'op': 'CwActionSellBenchParam',
        'reason': '',
        'screen': SHOP_SCREEN_NAME,
        'action': serialize_action(sell_param),
    }
    assert receipts[1] == {
        'op': 'CwActionLevelUpParam',
        'reason': '',
        'screen': SHOP_SCREEN_NAME,
        'action': serialize_action(level_param),
    }

    assert _receipt_actors(journal) == ['CwActionSellBenchOp', 'CwActionLevelUpOp']


def test_shop_loop_native_actions_single_receipt_by_op_actor(
        shop_env: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """店内买牌 / 刷新商店 / 关商店每动作恰一条回执,由各动作 op 自己写(循环不再代写):
    形态复刻改前循环代写的样子(op = 参数类名、screen = 开商店、无 detail;买牌与刷新
    带 action 载荷,买牌载荷带完整的牌),渠道来源名 actor = 对应动作 op 类名。"""
    card = ShopCard(name='桂乃芬', faction='仙舟舰队', cost=1)
    buy_param = CwActionBuyCardParam(card=card, reason='p2_core')
    refresh_param = CwActionRefreshShopParam(reason='r1')
    close_param = CwActionCloseShopParam()
    gs, journal, op = _run_shop_loop(
        shop_env, monkeypatch, [buy_param, refresh_param, close_param],
        shop_cards=[ShopSlot(kind='content', card=card)] + [ShopSlot(kind='empty')] * 4)

    assert op.ledger.total_buy == 1 and op.ledger.total_refresh == 1
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 3, f'三个动作应恰写三条回执(不得双写),实际 {receipts}'
    assert receipts[0] == {
        'op': 'CwActionBuyCardParam',
        'reason': '',
        'screen': SHOP_SCREEN_NAME,
        'action': serialize_action(buy_param),
    }
    assert receipts[1] == {
        'op': 'CwActionRefreshShopParam',
        'reason': '',
        'screen': SHOP_SCREEN_NAME,
        'action': serialize_action(refresh_param),
    }
    assert receipts[2] == {
        'op': 'CwActionCloseShopParam',
        'reason': '',
        'screen': SHOP_SCREEN_NAME,
    }
    buy_payload = receipts[0]['action']
    assert buy_payload['card']['name'] == '桂乃芬' and buy_payload['cost'] == 1
    assert 'char_id' in buy_payload
    assert _receipt_actors(journal) == [
        'CwActionBuyCardOp', 'CwActionRefreshShopOp', 'CwActionCloseShopOp']
