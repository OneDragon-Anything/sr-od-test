"""买开拓商店商品动作 op 的行为测试(文件镜像 cw_op/cw_buy_train_shop_card_action.py)。

锁的设计约定:
- 零读屏:点击点 = 画面档「商品卡-N」中心;截图与找钮打成抛异常桩以后 ``run()`` 照常跑完;
- 点卡前的检查:商品池没写进对局状态 → 首轮返回失败、文案带原因(先读屏);槽位越界、
  该槽是「全部刷新」卡或认不出 → 构造 op 时抛 ValueError。两种都零点击、不写回执;
- 点击后上报零字段写(流水里除回执以外没有写入行)、写恰一条回执(画面名 = 开拓商店,
  detail 带槽号与牌名);参数能经 ``run_operation`` 的规整入口从字典构造;
- 模拟局点击段跳过,上报与回执照旧;没有对局上下文在入口失败、零点击。
"""

from __future__ import annotations

import types

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_action_report.zero_writes import (
    report_action_buy_train_shop_card_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    PIONEER_SHOP_SCREEN_NAME,
    area_center,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionBuyTrainShopCardParam,
)
from sr_od.application.currency_war.operations.cw_op.cw_buy_train_shop_card_action import (
    CwActionBuyTrainShopCard,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')

#: 商品池四格:1、3 槽是商品,2 槽是「全部刷新」卡,4 槽认不出。
_CARDS: list[dict] = [
    {'slot': 1, 'kind': 'content',
     'card': {'name': '姬子', 'faction': '星穹列车', 'cost': 4, 'star': 1,
              'trial': False, 'item_type': 'char'}},
    {'slot': 2, 'kind': 'refresh', 'card': None},
    {'slot': 3, 'kind': 'content',
     'card': {'name': '银狼', 'faction': '星核猎手', 'cost': 5, 'star': 1,
              'trial': False, 'item_type': 'char'}},
    {'slot': 4, 'kind': 'unknown', 'card': None},
]


def _card_center(ctx: SrTestContext, slot: int) -> tuple[int, int]:
    """期望点击点 = 画面档「商品卡-N」中心(同源派生非手抄)。"""
    pt = area_center(ctx, f'商品卡-{slot}', PIONEER_SHOP_SCREEN_NAME)
    assert pt is not None
    return (int(pt.x), int(pt.y))


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          *, with_cards: bool = True) -> tuple[CwFixtureController, object, list]:
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    gs = game_state_of(match.session)
    if with_cards:
        gs.observe(gs.train_shop_cards, [dict(c) for c in _CARDS], sig=_OBS)
    journal: list = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_buy_train_test')
    return ctrl, gs, journal


def test_direct_call_clicks_card_center_zero_write_and_one_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """参数经规整入口从字典构造 → 点画面档「商品卡-3」中心;上报零字段写(流水里只有
    一行回执写入);回执恰一条,画面名 = 开拓商店,detail 带槽号与牌名。"""
    param = coerce_params(CwActionBuyTrainShopCard, {'param': {'slot': 3}})['param']
    assert isinstance(param, CwActionBuyTrainShopCardParam) and param.slot == 3
    ctrl, gs, journal = _make(test_context, monkeypatch)
    gs.observe(gs.train_shop_balance, 30, sig=_OBS)
    op = CwActionBuyTrainShopCard(test_context, param)

    def _forbid(*_a, **_k):
        raise AssertionError('动作 op 不得截图或找按钮')

    monkeypatch.setattr(CwOperation, 'screenshot', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid)
    journal.clear()   # 种子(余额观察行)不算动作 op 的写入
    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [
        _card_center(test_context, 3)]
    writes = [r for r in journal if r.get('row') == 'write']
    assert [r.get('field') for r in writes] == ['receipts']
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen']) == (
        'CwActionBuyTrainShopCardParam', '', PIONEER_SHOP_SCREEN_NAME)
    assert row['detail'] == '买开拓商店商品 slot=3 name=银狼'
    assert gs.train_shop_balance.value == 30   # 余额归下一帧观察覆盖,上报不写

    # 披露行 = 这个动作唯一的事实记录(买了第几槽的什么):零写上报的 reason 带槽号与牌名。
    journal.clear()
    outcome = report_action_buy_train_shop_card_param(
        gs, param, ChannelSig(family='logic_action', actor='test', mode='compute'))
    assert outcome.applied
    assert outcome.reason == 'zero_write(buy_train_shop_card):slot=3 name=银狼'
    assert [r for r in journal if r.get('row') == 'write'] == []


def test_invalid_slot_asserts_without_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """槽位越界(0、5)、该槽是「全部刷新」卡(2)、该槽认不出(4):构造 op 时抛 ValueError,零点击零回执。"""
    for slot, word in ((0, '商品槽越界'), (5, '商品槽越界'),
                       (2, '不是可买的商品'), (4, '不是可买的商品')):
        ctrl, gs, _journal = _make(test_context, monkeypatch)
        with pytest.raises(ValueError, match=word):
            CwActionBuyTrainShopCard(
                test_context, CwActionBuyTrainShopCardParam(slot=slot))
        assert ctrl.recorded_clicks == []
        assert list(gs.receipts.value or []) == []


def test_unknown_slot_force_unknown_buys_and_marks_status(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """认不出的槽(4)带 force_unknown=True:构造放行(认不出的拒绝对所有调用方生效,
    与手动局无关)、照常点卡(落点 = 画面档「商品卡-4」中心)、上报零字段写;状态文案
    写明强制执行,回执 ``detail`` 名字位置写 ``unknown``。「全部刷新」卡(2)不在
    强制放行之列,带 force_unknown 仍拒。"""
    param = coerce_params(CwActionBuyTrainShopCard,
                          {'param': {'slot': 4, 'force_unknown': True}})['param']
    assert isinstance(param, CwActionBuyTrainShopCardParam) and param.force_unknown
    ctrl, gs, _journal = _make(test_context, monkeypatch)
    op = CwActionBuyTrainShopCard(test_context, param)

    with pytest.raises(ValueError, match='不是可买的商品'):
        CwActionBuyTrainShopCard(
            test_context, CwActionBuyTrainShopCardParam(slot=2, force_unknown=True))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [
        _card_center(test_context, 4)]
    assert result.status == ('强制执行(目标是未知格);'
                             '买开拓商店商品 slot=4 name=unknown'), result.status
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    assert receipts[0]['detail'] == '买开拓商店商品 slot=4 name=unknown', receipts
    assert gs.train_shop_cards.value == _CARDS, '上报零字段写(商品池原样)'


def test_cards_absent_fails_with_reason_without_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """商品池没写进对局状态(展示卡形态,或还没读屏):带原因失败、零点击零回执。"""
    ctrl, gs, _journal = _make(test_context, monkeypatch, with_cards=False)
    op = CwActionBuyTrainShopCard(
        test_context, CwActionBuyTrainShopCardParam(slot=1))
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '开拓商店商品池没读到' in (result.status or '')
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []


def test_sim_skips_click_but_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:点击段跳过,上报与回执照旧。"""
    ctrl, gs, _journal = _make(test_context, monkeypatch)
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(_overlay_confirm, 'mechanical_io_allowed', lambda: False)
    op = CwActionBuyTrainShopCard(
        test_context, CwActionBuyTrainShopCardParam(slot=1))
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert ctrl.recorded_clicks == []
    assert len(list(gs.receipts.value or [])) == 1


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口先失败,零点击。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    op = CwActionBuyTrainShopCard(
        test_context, CwActionBuyTrainShopCardParam(slot=1))
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []
