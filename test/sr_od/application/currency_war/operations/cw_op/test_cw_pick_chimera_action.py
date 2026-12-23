"""奇兽花园选卡动作 op 测试(``CwActionPickChimeraOp``)。

契约出处 = skills/sr-od-dev-currency-war/references/flow/action-op.md §1、
details/action-ops.md §3.2(候选对象自带坐标的屏:动作 op 按 slot 取 ``chimera_opts[slot - 1].xy``)
与 §3.5(确认步 = 画面档「按钮-确认选择」中心固定坐标,不截图不找钮;模拟局点击段跳过、
确认步按已发出簿记)。通用契约在 ``test_action_registry`` 的选择族参数化用例里;「已选中
帧只点确认」(要不要先点卡由动作 op 自读 ``chimera_selected`` 判)在
``test_cw_screen_chimera_select`` 里经画面 op 全链覆盖。本文件只锁:字典参数经
``coerce_params`` 构造后执行、点卡与确认两个落点、槽位号不是整数时构造 op 被拒、模拟局。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_events import ChimeraOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickChimeraParam,
)
from sr_od.application.currency_war.operations.cw_op import (
    cw_pick_chimera_action as mod,
)
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
_SCREEN = mod.CHIMERA_SELECT_SCREEN
_CONFIRM_AREA = '按钮-确认选择'
#: 两张候选卡各自的点击坐标(观察上报进名单)。
_XY = [(111, 222), (333, 444)]


def _attach(test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> tuple[CwFixtureController, object]:
    """挂记录控制器与带状态容器的对局对象,预置两张候选卡、尚无选中卡。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    gs = game_state_of(session)
    gs.observe(gs.chimera_opts, [
        ChimeraOption(slot=1, name='甲', xy=_XY[0]),
        ChimeraOption(slot=2, name='乙', xy=_XY[1])], sig=_OBS)
    gs.observe(gs.chimera_selected, False, sig=_OBS)
    return ctrl, gs


def _simulate_sim(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:机械分支不可达。动作 op 自己的判断与 ``safe_click`` 里的判断各读一个名字,
    两处都要桩。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(_overlay_confirm, 'mechanical_io_allowed', lambda: False)


def _click_xy(ctrl: CwFixtureController) -> list[tuple[int, int]]:
    return [(p.x, p.y) for p in ctrl.recorded_clicks]


def test_dict_param_clicks_state_point_then_confirm(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """字典参数经 ``coerce_params`` 构造成参数类 → 点第 2 张卡(落点 = 名单里第 2 张的坐标)
    → 点确认(落点 = 画面档「按钮-确认选择」中心);回执 ``detail`` 带名单里的名字。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    param = coerce_params(mod.CwActionPickChimeraOp,
                          {'param': {'slot': 2}})['param']
    assert type(param) is CwActionPickChimeraParam
    op = mod.CwActionPickChimeraOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    confirm = area_center(test_context, _CONFIRM_AREA, _SCREEN)
    assert _click_xy(ctrl) == [_XY[1], (confirm.x, confirm.y)], ctrl.recorded_clicks
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['detail'] == 'slot=2 name=乙', receipts


def test_sim_skips_clicks_but_still_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:点击段跳过(零点击),上报与回执照走(确认步按已发出簿记)。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    _simulate_sim(monkeypatch)
    op = mod.CwActionPickChimeraOp(test_context, CwActionPickChimeraParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    assert receipts[0]['op'] == 'CwActionPickChimeraParam'


def test_non_integer_slot_rejected_at_construction(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """槽位号不是整数(JSON 的小数 2.0):提交前的校验放行,构造 op 时报 ValueError 并带原因,
    op 没有执行、零点击(出处:skills/sr-od-dev-currency-war/references/flow/action-op.md §1「校验落点契约」)。"""
    ctrl, _gs = _attach(test_context, monkeypatch)
    param = coerce_params(mod.CwActionPickChimeraOp, {'param': {'slot': 2.0}})['param']

    with pytest.raises(ValueError, match='槽位号必须是整数'):
        mod.CwActionPickChimeraOp(test_context, param)

    assert ctrl.recorded_clicks == []
