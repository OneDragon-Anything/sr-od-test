"""买牌动作 op 的行为测试(文件镜像 cw_op/cw_buy_card_action.py)。

锁的设计约定:
- 回执自己写:执行完恰一条,店内形态(op = 参数类名、reason = ''、无 detail、
  screen = 开商店、载荷带动作序列化结果——含完整的牌、费用、注册表名),来源名 = op 类名;
- 点击点 = 执行环境点表里被买那张牌所在槽的点;
- 没有对局上下文 → 入口第一句失败、零点击、不写回执。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.geometry.point import Point
from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    ShopCard,
    ShopPayload,
    ShopSlot,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import SHOP_SCREEN_NAME
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionBuyCardParam,
)
from sr_od.application.currency_war.operations.cw_op import cw_buy_card_action as mod
from sr_od.application.currency_war.operations.cw_op.cw_shop_action_ops import (
    ShopExecEnv,
    ShopVisitLedger,
)
from sr_od.application.currency_war.telemetry.journal_query import row_sig
from sr_od.application.currency_war.telemetry.schema import serialize_action

_OBS = ChannelSig(family='obs', actor='test')
#: 商店牌行五个槽的点击点(执行环境给的点表;第 N 槽 = 第 N 个点)。
_CLICK_PTS: list[Point] = [Point(100 + 50 * i, 200) for i in range(5)]


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          *, with_match: bool = True, shop_cards: list | None = None,
          ) -> tuple[CwFixtureController, object, object, list]:
    """挂记录控制器与带状态容器的对局对象;商店牌面按 ``shop_cards``(定长五槽)写入。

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
        if shop_cards is not None:
            gs.observe(gs.shop, ShopPayload(cards=list(shop_cards)), sig=_OBS)
    journal: list = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_test_buy_card')
    return ctrl, gs, match, journal


def _env(test_context: SrTestContext, match: object, gs: object) -> ShopExecEnv:
    """商店执行环境:宿主只要能拿到控制器(动作 op 经 ``env.op.ctx`` 点)。"""
    return ShopExecEnv(op=SimpleNamespace(ctx=test_context), match=match, config=None,
                       click_pts=list(_CLICK_PTS), level_btn=Point(300, 900),
                       refresh_btn=Point(1500, 900), ledger=ShopVisitLedger(),
                       state=gs, executor=None)


def _op(test_context: SrTestContext, match: object, gs: object,
        card: ShopCard) -> mod.CwActionBuyCardOp:
    param = CwActionBuyCardParam(card=card, reason='p2_core')
    return mod.CwActionBuyCardOp(test_context, param, _env(test_context, match, gs))


def test_buys_card_in_slot_and_writes_one_receipt_with_full_card(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """买第 2 槽的牌:点第 2 槽的点击点;回执恰一条、带完整载荷;来源名 = op 类名。"""
    card = ShopCard(name='桂乃芬', faction='仙舟舰队', cost=1)
    ctrl, gs, match, journal = _make(
        test_context, monkeypatch,
        shop_cards=[ShopSlot(kind='empty'), ShopSlot(kind='content', card=card)])
    op = _op(test_context, match, gs, card)
    journal.clear()   # 种子观察行不算动作 op 的写入

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(150, 200)]
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen']) == (
        'CwActionBuyCardParam', '', SHOP_SCREEN_NAME)
    assert 'detail' not in row
    payload = row['action']
    assert payload == serialize_action(op.param)
    assert payload['card']['name'] == '桂乃芬' and payload['cost'] == 1
    assert 'char_id' in payload
    assert [row_sig(r)['actor'] for r in journal
            if r.get('field') == 'receipts'] == ['CwActionBuyCardOp']


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口第一句失败,零点击、不写回执。"""
    ctrl, _gs, match, _journal = _make(test_context, monkeypatch, with_match=False)
    card = ShopCard(name='桂乃芬', cost=1)
    op = mod.CwActionBuyCardOp(test_context, CwActionBuyCardParam(card=card),
                               _env(test_context, match, None))

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []
