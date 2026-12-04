"""开店动作 op 的行为测试(文件镜像 cw_op/cw_open_shop_action.py)。

锁的设计约定:
- 零读屏:点击点 = 画面档「按钮-商店开关」中心(备战画面档);截图与找钮打成抛异常桩
  以后 ``run()`` 照常跑完;
- 点击后光标停到中立区(商店开关紧邻备战画面的识别区);
- 回执自己写:恰一条,``op`` = 参数类名、无 detail、无载荷、``screen`` = 备战;上报是
  零写(商店牌面不因开店动作而变,面板内容由下一帧观察写入);
- 没有对局上下文 → 入口失败、零点击、不写回执;
- 模拟局零点击,向端口报一次点击源(「货币战争-备战 / 按钮-商店」);端口交回的结果
  不作发出判读,上报与回执照旧;
- 装了模拟后端:报点击源后商店面板呈现、离屏牌面补写;关店后再开一次也成立。
"""

from __future__ import annotations

import types
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    bind_session_container,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SCREEN_NAME,
    SHOP_SCREEN_NAME,
    area_center,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionCloseShopParam,
    CwActionOpenShopParam,
)
from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl
from sr_od.application.currency_war.operations.cw_op import cw_open_shop_action as mod
from sr_od.application.currency_war.operations.cw_op.cw_close_shop_action import (
    CwActionCloseShopOp,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.sim import cw_sim_backend, cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          *, with_match: bool = True
          ) -> tuple[CwFixtureController, object | None]:
    """挂记录控制器与带状态容器的对局对象(备战态:商店牌面离屏)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = SimpleNamespace(session=SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match if with_match else None,
                        raising=False)
    gs = game_state_of(match.session) if with_match else None
    return ctrl, gs


def _op(test_context: SrTestContext,
        param: CwActionOpenShopParam | None = None) -> mod.CwActionOpenShopOp:
    """开店 op 直调形态(执行环境可省,体内不读)。"""
    return mod.CwActionOpenShopOp(
        test_context, param if param is not None else CwActionOpenShopParam())


def _forbid_screen_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbid(*_a, **_k):
        raise AssertionError('动作 op 不得截图或找按钮')

    monkeypatch.setattr(CwOperation, 'screenshot', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid)


def test_clicks_toggle_center_parks_cursor_and_writes_one_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """直调(不传执行环境):参数经规整入口从字典构造;点画面档「按钮-商店开关」中心后
    光标停到中立区;上报零写(商店牌面仍离屏);回执恰一条(op = 参数类名、无 detail、
    无载荷、screen = 备战)。"""
    param = coerce_params(mod.CwActionOpenShopOp, {'param': {}})['param']
    assert isinstance(param, CwActionOpenShopParam)
    ctrl, gs = _make(test_context, monkeypatch)
    events: list[str] = []
    orig_click = ctrl.click
    monkeypatch.setattr(ctrl, 'click',
                        lambda pos: (events.append('click'), orig_click(pos)))
    monkeypatch.setattr(mod.CwActionOpenShopOp, 'park_cursor',
                        lambda self: events.append('park'))
    _forbid_screen_reading(monkeypatch)
    op = _op(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    pt = area_center(test_context, '按钮-商店开关', SCREEN_NAME)
    assert pt is not None
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(int(pt.x), int(pt.y))]
    assert events == ['click', 'park'], '光标停靠在点击之后'
    assert gs.shop.value is None, '开店上报 = 零写'
    assert list(gs.receipts.value or []) == [{
        'op': 'CwActionOpenShopParam', 'reason': '', 'screen': SCREEN_NAME}]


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


def test_sim_skips_click_and_reports_click_source_to_port(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:不点,向端口报一次点击源(备战 / 按钮-商店);端口交回的结果不作发出
    判读(回失败也算已发出),上报与回执照旧。"""
    ctrl, gs = _make(test_context, monkeypatch)
    reported: list[tuple] = []
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)

    def _answer(op, screen_name, area_name, until_find_all, until_not_find_all):
        reported.append((screen_name, area_name))
        return SimpleNamespace(is_success=False, status=f'未找到 {area_name}')

    monkeypatch.setattr(cw_sim_ports, 'click_answer', _answer)
    op = _op(test_context)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    assert reported == [(SCREEN_NAME, '按钮-商店')]
    assert [r['op'] for r in gs.receipts.value or []] == ['CwActionOpenShopParam']


def test_sim_backend_presents_shop_and_reopen_after_close(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """装了模拟后端:开店动作 op 报点击源后商店面板呈现、离屏牌面补写;关店后再开
    一次也成立;全程零机械点击。"""
    ctrl, _gs = _make(test_context, monkeypatch)
    backend = cw_sim_backend.SimBackend(
        seed=0, cfg=cw_sim_backend.RunConfig(selected_difficulty='A8',
                                             enemy_difficulty=108))
    cw_sim_ports.install_sim_backend(backend)
    try:
        class _Session:
            pass

        # 绑定口用弱引用表登记 session,SimpleNamespace 不可弱引用。
        match = types.SimpleNamespace(session=_Session())
        bind_session_container(match.session, backend.gs)
        monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
        backend._enter_node_window((1, 4))
        backend.advance(WorldDecl(next_screen=SCREEN_NAME, trigger=''))
        assert backend.screen_identity() == SCREEN_NAME, '节点窗收尾回到备战'
        dealt = backend.gs.shop.value
        assert dealt is not None, '节点窗起点发过牌'

        # 第一次开:面板呈现,牌面保持节点窗发的那一份。
        first = _op(test_context)
        with fast_sleep(first):
            assert first.run().is_success
        assert backend.screen_identity() == SHOP_SCREEN_NAME, '报点击源后面板呈现'
        assert backend.gs.shop.value == dealt

        close_op = CwActionCloseShopOp(test_context, CwActionCloseShopParam())
        with fast_sleep(close_op):
            assert close_op.run().is_success
        assert backend.screen_identity() == SCREEN_NAME
        assert backend.gs.shop.value is None, '关店 = 牌面离屏'

        # 关店后再开一次:离屏牌面补写 = 重新呈现关店前的牌面。
        again = _op(test_context)
        with fast_sleep(again):
            assert again.run().is_success
        assert backend.screen_identity() == SHOP_SCREEN_NAME
        assert backend.gs.shop.value == dealt
        assert ctrl.recorded_clicks == [], '模拟局零机械点击'
        assert [r['op'] for r in backend.gs.receipts.value or []] == [
            'CwActionOpenShopParam', 'CwActionCloseShopParam', 'CwActionOpenShopParam']
    finally:
        cw_sim_ports.uninstall_sim_backend()
