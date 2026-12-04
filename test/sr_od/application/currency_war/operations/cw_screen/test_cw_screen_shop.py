"""CwScreenShop 兜底建核防御支 + 商店循环共用动作回执归属测试。

锁设计约定:
- 兜底建核防御支(cw_screen_shop.py::observe):无对局态(独立 run_operation 调
  本 op)→ 先弃置残留容器再经 establish 漏斗建核,opened_via='takeover'(局外
  兜底 = 缺口接管语义,与新局链写入方向禁反);
- 商店循环对两域共用动作(卖备战席 / 买经验)不再代写回执(cw_screen_shop.py::act):
  店内发出这两个动作时,每动作恰写一条回执(screen = 开商店,无 detail,载荷带
  action = serialize_action(param)),且渠道来源名 actor = 对应动作 op 类名
  (``CwActionSellBenchOp`` / ``CwActionLevelUpOp``),不是 ``CwScreenShop``。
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
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionLevelUpParam,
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


def test_shop_loop_sell_bench_and_level_up_single_receipt_by_op_actor(
        shop_env: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """店内卖备战席 / 买经验每动作恰一条回执(不双写)、形态复刻店内格式
    (screen = 开商店,无 detail,载荷 action = serialize_action(param)),
    且渠道来源名 actor = 对应动作 op 类名。"""
    ctrl = _ShopActionController(shop_env)
    monkeypatch.setattr(shop_env, 'controller', ctrl)
    for mod_name in (
        'sr_od.application.currency_war.operations.actions.drag_cw_char',
        'sr_od.application.currency_war.operations.cw_op.cw_prep_sell_bench_action',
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

    sell_param = CwActionSellBenchParam(slot=1, reason='shop_fuel')
    level_param = CwActionLevelUpParam(cost=4, clicks=1)
    actions = iter([sell_param, level_param])
    strategy = SimpleNamespace(decide_shop_action=lambda: next(actions))
    session = SimpleNamespace()
    gs = game_state_of(session)
    obs_sig = ChannelSig(family='obs', actor='test')
    gs.observe(gs.bench,
               BenchView(slots=[BenchSlot(kind='unit',
                                          unit=Unit(char_id='银狼', star=1,
                                                    equips=[]))]
                         + [BenchSlot()] * 8),
               sig=obs_sig)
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
        op.act()
        op.act()

    assert op.ledger.total_sell == 1
    assert op.ledger.total_xp_buy == 1

    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 2, f'两个动作应恰写两条回执(不得双写),实际 {receipts}'
    assert receipts[0] == {
        'op': 'CwActionSellBenchParam',
        'reason': '',
        'screen': '货币战争-备战-开商店',
        'action': serialize_action(sell_param),
    }
    assert receipts[1] == {
        'op': 'CwActionLevelUpParam',
        'reason': '',
        'screen': '货币战争-备战-开商店',
        'action': serialize_action(level_param),
    }

    receipt_rows = [r for r in journal if r.get('field') == 'receipts']
    assert len(receipt_rows) == 2
    assert [row_sig(r)['actor'] for r in receipt_rows] == [
        'CwActionSellBenchOp',
        'CwActionLevelUpOp',
    ]
