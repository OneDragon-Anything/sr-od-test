"""买经验动作 op(CwActionLevelUpOp)直接调用形态测试。

锁设计约定(直接调用 = 不传执行环境也能跑;点击点恒取画面档固定坐标,
零截图零查找):
- 参数能从字典来;单价可不传——不传时取对局状态现算的单击价,上报写进
  对局状态的金币数按「单价 × 击数」直写;传了照传的记;
- 点击落点 = 备战画面档「备战标识-购买经验」中心,连点授权击数,两击之间有一段
  固定等待,升级那一击之后的等待更长;停光标后补等 1 秒;
- 上报与回执写进对局状态:恰一条回执,画面名 = 备战,回执 detail = op 的
  返回文案;
- 参数不合法(击数小于 1、单价为负)报错且零点击;没有对局上下文先失败、
  零点击。
"""

from __future__ import annotations

import types

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_economy import xp_click_cost
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import SHOP_SCREEN_NAME
from sr_od.application.currency_war.kernel.cw_vocab import CwActionLevelUpParam
from sr_od.application.currency_war.operations.cw_op.cw_prep_level_up_action import (
    _LEVEL_UP_ANIM_WAIT_S,
    _LEVEL_UP_CLICK_GAP_S,
    CwActionLevelUpOp,
)
from sr_od.application.currency_war.telemetry.schema import serialize_action

_OBS = ChannelSig(family='obs', actor='test')


def _btn_center(ctx: SrTestContext) -> tuple[int, int]:
    """期望点击点 = 备战画面档「备战标识-购买经验」中心(同源派生非手抄)。"""
    rect = ctx.screen_loader.get_area('货币战争-备战', '备战标识-购买经验').pc_rect
    return ((rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2)


def _seed(gs, *, gold: int = 50) -> None:
    """种子金 / 等级 / 经验(上报要写的三域;等级 3 经验 0/8)。"""
    gs.observe(gs.gold, gold, sig=_OBS)
    gs.observe(gs.level, 3, sig=_OBS)
    gs.observe(gs.xp, (0, 8), sig=_OBS)


def _attach(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
            ) -> tuple[CwFixtureController, object]:
    """挂假控制器与假局(控制器记录点击;假局给上报用)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    return ctrl, game_state_of(match.session)


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          param: CwActionLevelUpParam) -> tuple[CwFixtureController, object,
                                                CwActionLevelUpOp]:
    ctrl, gs = _attach(test_context, monkeypatch)
    return ctrl, gs, CwActionLevelUpOp(test_context, param)


def test_direct_call_from_dict_uses_state_price_and_clicks_button(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """不传执行环境、参数从字典来:连点授权击数,落点 = 画面档按钮中心,两击之间有一段固定等待;
    金按「现算单价 × 击数」直写;恰一条回执(画面名 = 备战);停光标后补等 1 秒。"""
    param = CwActionLevelUpParam.from_dict({'clicks': 2})
    ctrl, gs, op = _make(test_context, monkeypatch, param)
    _seed(gs)
    gs.observe(gs.level, 5, sig=_OBS)     # 5 级经验 0/20:这两击都不升级
    gs.observe(gs.xp, (0, 20), sig=_OBS)
    price = xp_click_cost(gs)

    with fast_sleep(op) as skipped:
        result = op.run()

    assert result.is_success
    center = _btn_center(test_context)
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [center, center]
    assert gs.gold.value == 50 - price * 2
    assert skipped == [_LEVEL_UP_CLICK_GAP_S, 1.0]
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen']) == (
        'CwActionLevelUpParam', '', '货币战争-备战')
    assert row['detail'] == result.status


def test_batch_that_levels_up_waits_longer_after_the_leveling_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一批 3 击里第 2 击会升级(5 级、经验 14/20,每击 4 点):升级那一击之后等升级动画,
    其余两击之间等常规间隔(实机:升级后紧挨着的点击被吞)。"""
    param = CwActionLevelUpParam.from_dict({'clicks': 3})
    ctrl, gs, op = _make(test_context, monkeypatch, param)
    _seed(gs)
    gs.observe(gs.level, 5, sig=_OBS)
    gs.observe(gs.xp, (14, 20), sig=_OBS)

    with fast_sleep(op) as skipped:
        result = op.run()

    assert result.is_success
    assert len(ctrl.recorded_clicks) == 3
    assert skipped == [_LEVEL_UP_CLICK_GAP_S, _LEVEL_UP_ANIM_WAIT_S, 1.0]
    assert gs.level.value == 6


def test_cost_passed_is_used_as_is(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """单价:传了照传的记;没传取对局状态现算的单击价(读到按钮价就用按钮价)。"""
    ctrl1, gs1, op1 = _make(test_context, monkeypatch,
                            CwActionLevelUpParam.from_dict({'cost': 4}))
    _seed(gs1)
    gs1.observe(gs1.level_up_cost, 3, sig=_OBS)
    with fast_sleep(op1):
        assert op1.run().is_success
    assert gs1.gold.value == 46

    _ctrl2, gs2, op2 = _make(test_context, monkeypatch,
                             CwActionLevelUpParam.from_dict({}))
    _seed(gs2)
    gs2.observe(gs2.level_up_cost, 3, sig=_OBS)
    with fast_sleep(op2):
        assert op2.run().is_success
    assert gs2.gold.value == 47


def test_invalid_clicks_or_cost_raise_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """击数小于 1、单价为负:参数不合法,构造 op 时抛 ValueError 带原因,零点击、零上报。"""
    for bad, word in (({'clicks': 0}, 'clicks'), ({'cost': -1}, 'cost')):
        ctrl, gs = _attach(test_context, monkeypatch)
        _seed(gs)
        with pytest.raises(ValueError, match=word):
            CwActionLevelUpOp(test_context, CwActionLevelUpParam.from_dict(bad))
        assert ctrl.recorded_clicks == []
        assert gs.gold.value == 50
        assert list(gs.receipts.value or []) == []


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口先失败,零点击。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    op = CwActionLevelUpOp(test_context, CwActionLevelUpParam.from_dict({}))
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []


def test_direct_call_in_open_shop_screen_writes_shop_form_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """直调(不传执行环境)且对局状态里当前画面是开商店:回执按店内形态写——
    screen = 开商店、无 detail、载荷带动作(画面名读对局状态,不读屏)。"""
    param = CwActionLevelUpParam(cost=4, clicks=1)
    ctrl, gs, op = _make(test_context, monkeypatch, param)
    _seed(gs)
    gs.observe(gs.current_screen, SHOP_SCREEN_NAME, sig=_OBS)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert list(gs.receipts.value or []) == [{
        'op': 'CwActionLevelUpParam', 'reason': '', 'screen': SHOP_SCREEN_NAME,
        'action': serialize_action(param)}]
