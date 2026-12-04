"""关商店动作 op 的行为测试(文件镜像 cw_op/cw_close_shop_action.py)。

锁的设计约定:
- 零读屏:点击点 = 画面档「按钮-商店开关」中心(开商店画面档);截图与找钮打成抛异常桩
  以后 ``run()`` 照常跑完;
- 回执自己写:恰一条,``op`` = 参数类名、无 detail、无载荷、``screen`` = 开商店;清场上报
  照旧(对局状态里的商店牌面被清掉,后果声明经端口喂入);
- 没有对局上下文 → 入口失败、零点击、不写回执;
- 模拟局零点击,上报与回执照旧。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.geometry.point import Point
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    ShopCard,
    ShopPayload,
    ShopSlot,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SHOP_SCREEN_NAME,
    area_center,
)
from sr_od.application.currency_war.kernel.cw_vocab import CwActionCloseShopParam
from sr_od.application.currency_war.operations.cw_op import cw_close_shop_action as mod
from sr_od.application.currency_war.operations.cw_op.cw_shop_action_ops import (
    ShopExecEnv,
    ShopVisitLedger,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.sim import cw_sim_ports

_OBS = ChannelSig(family='obs', actor='test')


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          *, with_match: bool = True
          ) -> tuple[CwFixtureController, object | None]:
    """挂记录控制器与带状态容器的对局对象;商店牌面在场(开商店态)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = SimpleNamespace(session=SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match if with_match else None,
                        raising=False)
    gs = game_state_of(match.session) if with_match else None
    if gs is not None:
        gs.observe(gs.shop, ShopPayload(cards=[
            ShopSlot(kind='content', card=ShopCard(name='桂乃芬', cost=1)),
            ShopSlot(kind='empty')]), sig=_OBS)
    return ctrl, gs


def _op(test_context: SrTestContext) -> mod.CwActionCloseShopOp:
    """关店 op 的执行环境不参与执行(体内不读),给一份字段齐全的最小环境。"""
    env = ShopExecEnv(op=SimpleNamespace(), match=None, config=None, click_pts=[],
                      level_btn=Point(0, 0), refresh_btn=Point(0, 0),
                      ledger=ShopVisitLedger(), state=None, executor=None)
    return mod.CwActionCloseShopOp(test_context, CwActionCloseShopParam(), env)


def _forbid_screen_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbid(*_a, **_k):
        raise AssertionError('动作 op 不得截图或找按钮')

    monkeypatch.setattr(CwOperation, 'screenshot', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid)


def test_clicks_toggle_center_clears_shop_and_writes_one_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """直调:点画面档「按钮-商店开关」中心;清场上报把商店牌面清掉、后果声明喂入端口;
    回执恰一条(op = 参数类名、无 detail、无载荷、screen = 开商店)。"""
    ctrl, gs = _make(test_context, monkeypatch)
    fed: list = []
    monkeypatch.setattr(cw_sim_ports, 'declare_world', fed.append)
    _forbid_screen_reading(monkeypatch)
    op = _op(test_context)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    pt = area_center(test_context, '按钮-商店开关', SHOP_SCREEN_NAME)
    assert pt is not None
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(int(pt.x), int(pt.y))]
    assert gs.shop.value is None, '关店上报 = 商店牌面离屏'
    assert len(fed) == 1 and fed[0].next_screen == '货币战争-备战' and fed[0].trigger == ''
    receipts = list(gs.receipts.value or [])
    assert receipts == [{'op': 'CwActionCloseShopParam', 'reason': '',
                         'screen': SHOP_SCREEN_NAME}], receipts


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口先失败,零点击、不写回执。"""
    ctrl, _gs = _make(test_context, monkeypatch, with_match=False)
    op = _op(test_context)

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []


def test_sim_skips_click_but_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:点击段跳过,清场上报(声明喂入)与回执照旧。"""
    ctrl, gs = _make(test_context, monkeypatch)
    fed: list = []
    monkeypatch.setattr(cw_sim_ports, 'declare_world', fed.append)
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    op = _op(test_context)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert ctrl.recorded_clicks == []
    assert gs.shop.value is None and len(fed) == 1
    assert len(list(gs.receipts.value or [])) == 1
