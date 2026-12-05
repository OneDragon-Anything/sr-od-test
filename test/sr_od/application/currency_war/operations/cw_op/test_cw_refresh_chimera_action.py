"""刷新奇美拉候选动作 op 的行为测试(文件镜像 cw_op/cw_refresh_chimera_action.py)。

锁的设计约定:
- 零读屏:点击点 = 画面档「按钮-刷新」中心;截图与找钮打成抛异常桩以后 ``run()`` 照常跑完;
- 点之前的检查:对局状态里没有刷新剩余次数(画面上没有刷新区,或者还没读过这一屏)→
  首轮返回失败、文案带原因;读到了但 ≤ 0 → 构造 op 时抛 ValueError。两种都零点击、不写回执;
- 点击后上报零字段写(流水里除回执以外没有写入行;披露行 ``zero_write(refresh_chimera)``)、
  写恰一条回执(detail 带刷新前剩余次数);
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
    report_action_refresh_chimera_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    area_center,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionRefreshChimeraParam,
)
from sr_od.application.currency_war.obs.cw_chimera_select_obs import (
    CHIMERA_SELECT_SCREEN,
)
from sr_od.application.currency_war.operations.cw_op import (
    cw_refresh_chimera_action as mod,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          *, refresh_left: int | None = None
          ) -> tuple[CwFixtureController, object, list]:
    """挂记录控制器与带状态容器的对局对象;``refresh_left`` 不是 None 时按观察写入刷新剩余次数。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    gs = game_state_of(match.session)
    if refresh_left is not None:
        gs.observe(gs.chimera_refresh_left, refresh_left, sig=_OBS)
    journal: list = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_refresh_chimera_test')
    return ctrl, gs, journal


def _op(test_context: SrTestContext,
        param: CwActionRefreshChimeraParam) -> mod.CwActionRefreshChimera:
    return mod.CwActionRefreshChimera(test_context, param)


def test_direct_call_clicks_refresh_button_zero_write_and_one_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """参数经规整入口从字典构造 → 点画面档「按钮-刷新」中心;上报零字段写(流水里只有一行回执写入,
    披露行 = zero_write(refresh_chimera));回执恰一条,detail 带刷新前剩余次数;剩余次数不被上报改写。"""
    param = coerce_params(mod.CwActionRefreshChimera, {'param': {'reason': '候选都不合适'}})['param']
    assert isinstance(param, CwActionRefreshChimeraParam) and param.reason == '候选都不合适'
    ctrl, gs, journal = _make(test_context, monkeypatch, refresh_left=2)

    def _forbid(*_a, **_k):
        raise AssertionError('动作 op 不得截图或找按钮')

    monkeypatch.setattr(CwOperation, 'screenshot', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid)
    journal.clear()   # 种子(刷新次数的观察行)不算动作 op 的写入
    op = _op(test_context, param)
    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    pt = area_center(test_context, '按钮-刷新', CHIMERA_SELECT_SCREEN)
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(int(pt.x), int(pt.y))]
    writes = [r for r in journal if r.get('row') == 'write']
    assert [r.get('field') for r in writes] == ['receipts']
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen'], row['detail']) == (
        'CwActionRefreshChimeraParam', '', CHIMERA_SELECT_SCREEN, '刷新奇美拉候选(刷新前剩余 2 次)')
    assert gs.chimera_refresh_left.value == 2   # 刷新后的次数归下一帧观察覆盖,上报不写

    journal.clear()
    outcome = report_action_refresh_chimera_param(
        gs, param, ChannelSig(family='logic_action', actor='test', mode='compute'))
    assert outcome.applied and outcome.reason == 'zero_write(refresh_chimera)'
    assert outcome.world_decl is None
    assert [r for r in journal if r.get('row') == 'write'] == []


def test_refresh_left_unread_fails_with_reason_without_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """对局状态里没有刷新剩余次数(画面上没有刷新区,或还没读过这一屏):带原因失败、零点击零回执。"""
    ctrl, gs, _journal = _make(test_context, monkeypatch)
    op = _op(test_context, CwActionRefreshChimeraParam(reason='t'))
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '刷新余量没读到' in (result.status or '')
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []


def test_refresh_left_exhausted_asserts_without_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """读到了刷新剩余次数但 ≤ 0(次数用完还调刷新):构造 op 时抛 ValueError,零点击零回执。"""
    for left in (0, -1):
        ctrl, gs, _journal = _make(test_context, monkeypatch, refresh_left=left)
        with pytest.raises(ValueError, match='刷新次数已用完'):
            _op(test_context, CwActionRefreshChimeraParam())
        assert ctrl.recorded_clicks == []
        assert list(gs.receipts.value or []) == []


def test_sim_skips_click_but_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:点击段跳过,上报与回执照旧。"""
    ctrl, gs, _journal = _make(test_context, monkeypatch, refresh_left=1)
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(_overlay_confirm, 'mechanical_io_allowed', lambda: False)
    op = _op(test_context, CwActionRefreshChimeraParam())
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert ctrl.recorded_clicks == []
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['detail'] == '刷新奇美拉候选(刷新前剩余 1 次)'


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口先失败,零点击。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    op = _op(test_context, CwActionRefreshChimeraParam())
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []
