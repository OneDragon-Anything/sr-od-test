"""刷新商店动作 op 的行为测试(文件镜像 cw_op/cw_refresh_shop_action.py)。

锁的设计约定:
- 回执自己写:执行完恰一条,店内形态(op = 参数类名、reason = ''、无 detail、
  screen = 开商店、载荷带动作序列化结果),来源名 = op 类名;
- 点击点 = 执行环境给的刷新钮;
- 没有对局上下文 → 入口第一句失败、零点击、不写回执;
- 点之前的金币检查(只读对局状态、零读屏):要花金币刷新而金币不够刷价 → 构造 op 时抛
  ValueError;金币读数没读到 → 入口带原因失败;有免费刷新次数时不查金币。两种出口都零点击、
  流水零写入行、不写回执。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.geometry.point import Point
from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_economy import REFRESH_COST_BASE
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    Field,
    ShopPayload,
    ShopSlot,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SHOP_SCREEN_NAME,
    area_center,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionRefreshShopParam,
)
from sr_od.application.currency_war.operations.cw_op import (
    cw_refresh_shop_action as mod,
)
from sr_od.application.currency_war.operations.cw_op.cw_shop_action_ops import (
    ShopExecEnv,
    ShopVisitLedger,
)
from sr_od.application.currency_war.telemetry.journal_query import row_sig
from sr_od.application.currency_war.telemetry.schema import serialize_action
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
_REFRESH_BTN = Point(1500, 900)


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          *, with_match: bool = True,
          ) -> tuple[CwFixtureController, object, object, list]:
    """挂记录控制器与带状态容器的对局对象(商店牌面 = 五个空槽)。

    返回(控制器, 对局状态, 对局对象, 流水)。``with_match`` 为假时不挂对局(无局)。
    """
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = SimpleNamespace(session=SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match if with_match else None,
                        raising=False)
    gs = game_state_of(match.session) if with_match else None
    if gs is not None:
        gs.observe(gs.bench, BenchView(slots=[BenchSlot()] * 9), sig=_OBS)
        gs.observe(gs.shop, ShopPayload(cards=[ShopSlot(kind='empty')] * 5), sig=_OBS)
    journal: list = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_test_refresh_shop')
    return ctrl, gs, match, journal


def _op(test_context: SrTestContext, match: object,
        gs: object) -> mod.CwActionRefreshShopOp:
    env = ShopExecEnv(op=SimpleNamespace(ctx=test_context), match=match, config=None,
                      click_pts=[], level_btn=Point(300, 900),
                      refresh_btn=_REFRESH_BTN, ledger=ShopVisitLedger(), state=gs,
                      executor=None)
    param = CwActionRefreshShopParam(reason='r1')
    return mod.CwActionRefreshShopOp(test_context, param, env)


def test_refresh_clicks_button_and_writes_one_receipt_with_payload(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点刷新钮;回执恰一条、带动作载荷;来源名 = op 类名;访问账记一次刷新。"""
    ctrl, gs, match, journal = _make(test_context, monkeypatch)
    op = _op(test_context, match, gs)
    journal.clear()   # 种子观察行不算动作 op 的写入

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(1500, 900)]
    assert op.env.ledger.total_refresh == 1
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen']) == (
        'CwActionRefreshShopParam', '', SHOP_SCREEN_NAME)
    assert 'detail' not in row
    assert row['action'] == serialize_action(op.param)
    assert [row_sig(r)['actor'] for r in journal
            if r.get('field') == 'receipts'] == ['CwActionRefreshShopOp']


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口第一句失败,零点击、不写回执。"""
    ctrl, _gs, match, _journal = _make(test_context, monkeypatch, with_match=False)
    op = _op(test_context, match, None)

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []


def test_direct_call_without_env_takes_button_from_screen_archive(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """直调(不传执行环境):点击点 = 画面档「按钮-刷新」中心(开商店画面档);参数经规整入口
    从字典构造;回执恰一条、带动作载荷。"""
    param = coerce_params(mod.CwActionRefreshShopOp, {'param': {'reason': 'r1'}})['param']
    assert isinstance(param, CwActionRefreshShopParam) and param.reason == 'r1'
    ctrl, gs, _match, _journal = _make(test_context, monkeypatch)
    op = mod.CwActionRefreshShopOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    pt = area_center(test_context, '按钮-刷新', SHOP_SCREEN_NAME)
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(int(pt.x), int(pt.y))]
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['action'] == serialize_action(param)


def _seed(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, *,
          gold: int | None = None, gold_unread: bool = False,
          free: int | None = None,
          cost: int | None = None) -> tuple[CwFixtureController, object, object, list]:
    """``_make`` 以后按观察摆对局状态:手里金币 ``gold``、免费余量 ``free``、刷价 ``cost``,
    没摆的不动(没读到)。``gold_unread`` 把金币字段整个换成没读到的空字段(observe 不收空值)。"""
    ctrl, gs, match, journal = _make(test_context, monkeypatch)
    if gold is not None:
        gs.observe(gs.gold, gold, sig=_OBS)
    if gold_unread:
        gs.gold = Field()
    if free is not None:
        gs.observe(gs.free_refresh_left, free, sig=_OBS)
    if cost is not None:
        gs.observe(gs.shop_refresh_cost, cost, sig=_OBS)
    journal.clear()   # 种子观察行不算动作 op 的写入
    return ctrl, gs, match, journal


def _write_fields(journal: list) -> list:
    return [r.get('field') for r in journal if r.get('row') == 'write']


@pytest.mark.parametrize('gold', [1, 0])
def test_paid_refresh_without_enough_gold_rejected_at_construction(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        gold: int) -> None:
    """要花金币刷新(免费余量没读到,按付费)而金币不到刷价:构造 op 时抛 ValueError,话里带
    金币数和刷价;零点击、不写回执、金币不变(不写负数)、流水零写入行(不换牌面)、刷新计数不动。"""
    ctrl, gs, match, journal = _seed(test_context, monkeypatch, gold=gold)

    with pytest.raises(ValueError,
                       match=f'金币 {gold} 不足以支付刷新价 {REFRESH_COST_BASE}'):
        _op(test_context, match, gs)

    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []
    assert gs.gold.value == gold
    assert _write_fields(journal) == []
    assert gs.effects.refresh_total == 0


@pytest.mark.parametrize(('gold', 'cost'), [(2, None), (1, 1)])
def test_paid_refresh_with_enough_gold_passes(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        gold: int, cost: int | None) -> None:
    """要花金币刷新而金币够刷价((手里 2,刷价不摆用基础价)、(手里 1,刷价摆成 1)):放行;
    点 1 下,金币扣到 0,访问账记刷新 1 次、花了刷价。"""
    fee = REFRESH_COST_BASE if cost is None else cost
    ctrl, gs, match, _journal = _seed(test_context, monkeypatch, gold=gold, cost=cost)
    op = _op(test_context, match, gs)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert len(ctrl.recorded_clicks) == 1
    assert gs.gold.value == 0
    assert op.env.ledger.total_refresh == 1 and op.env.ledger.spend_executed == fee


def test_free_refresh_passes_without_enough_gold(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有免费刷新次数(余量 1)而金币(1)不到刷价:不查金币,放行;点 1 下,金币不变,
    免费余量扣到 0,付费刷新计数不增,访问账记刷新 1 次、花 0。"""
    ctrl, gs, match, _journal = _seed(test_context, monkeypatch, gold=1, free=1)
    op = _op(test_context, match, gs)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert len(ctrl.recorded_clicks) == 1
    assert gs.gold.value == 1
    assert gs.free_refresh_left.value == 0
    assert gs.effects.refresh_paid == 0
    assert op.env.ledger.total_refresh == 1 and op.env.ledger.spend_executed == 0


@pytest.mark.parametrize('free', [None, 1], ids=['付费帧', '免费帧'])
def test_gold_unread_fails_before_clicking_only_on_paid_frame(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        free: int | None) -> None:
    """金币读数没读到:构造 op 不报;付费帧跑完带原因失败,零点击、流水零写入行、不写回执;
    免费帧(余量 1)不查金币,跑完成功、点 1 下。"""
    ctrl, gs, match, journal = _seed(test_context, monkeypatch, gold_unread=True, free=free)
    op = _op(test_context, match, gs)

    with fast_sleep(op):
        result = op.run()

    if free is None:
        assert not result.is_success and '金币读数没读到' in (result.status or '')
        assert ctrl.recorded_clicks == [] and _write_fields(journal) == []
        assert list(gs.receipts.value or []) == []
    else:
        assert result.is_success, result.status
        assert len(ctrl.recorded_clicks) == 1
