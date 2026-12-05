"""刷新开拓商店商品池动作 op 的行为测试(文件镜像 cw_op/cw_refresh_train_shop_action.py)。

锁的设计约定:
- 零读屏:点击点 = 画面档「商品卡-N」中心(N = 刷新卡所在的槽);截图与找钮打成抛异常桩
  以后 ``run()`` 照常跑完;
- 点卡前的检查:商品池没写进对局状态 → 首轮返回失败、文案带原因(先读屏);槽位越界、
  该槽不是「全部刷新」卡 → 构造 op 时抛 ValueError。两种都零点击、不写回执;
- 点击后上报零字段写(流水里除回执以外没有写入行)、写恰一条回执(画面名 = 开拓商店);
- 没有对局上下文在入口失败、零点击。
"""

from __future__ import annotations

import types

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_action_report.zero_writes import (
    report_action_refresh_train_shop_param,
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
    CwActionRefreshTrainShopParam,
)
from sr_od.application.currency_war.operations.cw_op.cw_refresh_train_shop_action import (
    CwActionRefreshTrainShop,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')

#: 商品池四格:只有 2 槽是「全部刷新」卡。
_CARDS: list[dict] = [
    {'slot': 1, 'kind': 'content', 'card': {'name': '姬子'}},
    {'slot': 2, 'kind': 'refresh', 'card': None},
    {'slot': 3, 'kind': 'content', 'card': {'name': '银狼'}},
    {'slot': 4, 'kind': 'unknown', 'card': None},
]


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
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_refresh_train_test')
    return ctrl, gs, journal


def test_direct_call_clicks_refresh_card_zero_write_and_one_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """参数经规整入口从字典构造 → 点画面档「商品卡-2」中心;上报零字段写;回执恰一条。"""
    param = coerce_params(CwActionRefreshTrainShop, {'param': {'slot': 2}})['param']
    assert isinstance(param, CwActionRefreshTrainShopParam) and param.slot == 2
    ctrl, gs, journal = _make(test_context, monkeypatch)
    op = CwActionRefreshTrainShop(test_context, param)

    def _forbid(*_a, **_k):
        raise AssertionError('动作 op 不得截图或找按钮')

    monkeypatch.setattr(CwOperation, 'screenshot', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid)
    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    pt = area_center(test_context, '商品卡-2', PIONEER_SHOP_SCREEN_NAME)
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(int(pt.x), int(pt.y))]
    writes = [r for r in journal if r.get('row') == 'write']
    assert [r.get('field') for r in writes] == ['receipts']
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen'], row['detail']) == (
        'CwActionRefreshTrainShopParam', '', PIONEER_SHOP_SCREEN_NAME, '刷新开拓商店商品池')

    # 披露行:零写上报的 reason 记这是个什么动作。
    journal.clear()
    outcome = report_action_refresh_train_shop_param(
        gs, param, ChannelSig(family='logic_action', actor='test', mode='compute'))
    assert outcome.applied and outcome.reason == 'zero_write(refresh_train_shop)'
    assert [r for r in journal if r.get('row') == 'write'] == []


def test_invalid_slot_asserts_without_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """槽位越界(0、5)、该槽不是刷新卡(商品槽 1、认不出槽 4):构造 op 时抛 ValueError,零点击零回执。"""
    for slot, word in ((0, '商品槽越界'), (5, '商品槽越界'),
                       (1, '不是「全部刷新」卡'), (4, '不是「全部刷新」卡')):
        ctrl, gs, _journal = _make(test_context, monkeypatch)
        with pytest.raises(ValueError, match=word):
            CwActionRefreshTrainShop(
                test_context, CwActionRefreshTrainShopParam(slot=slot))
        assert ctrl.recorded_clicks == []
        assert list(gs.receipts.value or []) == []


def test_cards_absent_fails_with_reason_without_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """商品池没写进对局状态:带原因失败、零点击零回执。"""
    ctrl, gs, _journal = _make(test_context, monkeypatch, with_cards=False)
    op = CwActionRefreshTrainShop(
        test_context, CwActionRefreshTrainShopParam(slot=2))
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '开拓商店商品池没读到' in (result.status or '')
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口先失败,零点击。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    op = CwActionRefreshTrainShop(
        test_context, CwActionRefreshTrainShopParam(slot=2))
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []
