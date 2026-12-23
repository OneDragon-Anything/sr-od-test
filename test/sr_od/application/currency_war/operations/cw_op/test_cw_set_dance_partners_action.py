"""梦境交织共舞选舞伴动作 op 测试(``CwActionSetDancePartnersOp``)。

契约出处 = skills/sr-od-dev-currency-war/references/flow/action-op.md §1、
details/action-ops.md §3.4(带「已选择」标记的目标不点——反选语义未实证;全部已带就只点确认;
确认点击没生效时主循环重派同样的槽位,每一遍都必须能走通,不能在守卫上断言到上限)与 §3.5
(确认步 = 画面档「按钮-确认选择」中心固定坐标;模拟局点击段跳过、确认步按已发出簿记)。
通用契约在 ``test_action_registry`` 的选择族参数化用例里,本文件只锁:字典参数经
``coerce_params`` 构造后执行、逐张点卡的落点与次序、三种选中形态各点哪几张、模拟局。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_events import DreamDanceOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionSetDancePartnersParam,
)
from sr_od.application.currency_war.operations.cw_op import (
    cw_set_dance_partners_action as mod,
)
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
_SCREEN = mod.DREAM_DANCE_SCREEN
_CONFIRM_AREA = '按钮-确认选择'
#: 三名候选舞伴各自的点击坐标(观察上报进名单)。
_XY = [(111, 222), (333, 444), (555, 666)]


def _attach(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            selected_slots: tuple[int, ...] = ()) -> tuple[CwFixtureController, object]:
    """挂记录控制器与带状态容器的对局对象,预置三名候选;``selected_slots`` 里的已带「已选择」标记。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    gs = game_state_of(session)
    gs.observe(gs.dream_dance_opts, [
        DreamDanceOption(slot=i, name=name, xy=xy, selected=i in selected_slots)
        for i, name, xy in zip((1, 2, 3), ('甲', '乙', '丙'), _XY, strict=True)],
        sig=_OBS)
    return ctrl, gs


def _simulate_sim(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:机械分支不可达。动作 op 自己的判断与 ``safe_click`` 里的判断各读一个名字,
    两处都要桩。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(_overlay_confirm, 'mechanical_io_allowed', lambda: False)


def _confirm_xy(ctx: SrTestContext) -> tuple[int, int]:
    c = area_center(ctx, _CONFIRM_AREA, _SCREEN)
    return (c.x, c.y)


def test_dict_param_clicks_each_target_then_confirm(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """字典参数(列表形式的 ``slots``)经 ``coerce_params`` 构造成参数类 → 按槽位升序
    逐张点卡(落点 = 名单里各自的坐标)→ 点确认;回执 ``detail`` 列出各槽的名字。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    param = coerce_params(mod.CwActionSetDancePartnersOp,
                          {'param': {'slots': [1, 2]}})['param']
    assert type(param) is CwActionSetDancePartnersParam and param.slots == (1, 2)
    op = mod.CwActionSetDancePartnersOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    clicks = [(p.x, p.y) for p in ctrl.recorded_clicks]
    assert clicks == [_XY[0], _XY[1], _confirm_xy(test_context)], ctrl.recorded_clicks
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['detail'] == 'slots=[1, 2] name=甲,乙', receipts


def test_all_targets_already_selected_only_confirms(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """目标全部已带「已选择」标记(确认点击没生效后主循环重派同样槽位的形态):
    零点卡、只点确认,照常上报与写回执。"""
    ctrl, gs = _attach(test_context, monkeypatch, selected_slots=(2,))
    op = mod.CwActionSetDancePartnersOp(
        test_context, CwActionSetDancePartnersParam(slots=(2,)))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    clicks = [(p.x, p.y) for p in ctrl.recorded_clicks]
    assert clicks == [_confirm_xy(test_context)], ctrl.recorded_clicks
    assert len(list(gs.receipts.value or [])) == 1


def test_partly_selected_clicks_only_unmarked_targets(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一部分目标已带「已选择」标记:只点没带标记的那几张,已带标记的不碰(反选语义未实证),
    再点确认。"""
    ctrl, _gs = _attach(test_context, monkeypatch, selected_slots=(1,))
    op = mod.CwActionSetDancePartnersOp(
        test_context, CwActionSetDancePartnersParam(slots=(1, 2)))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    clicks = [(p.x, p.y) for p in ctrl.recorded_clicks]
    assert clicks == [_XY[1], _confirm_xy(test_context)], ctrl.recorded_clicks


def test_sim_skips_clicks_but_still_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:点击段跳过(零点击),上报与回执照走(确认步按已发出簿记)。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    _simulate_sim(monkeypatch)
    op = mod.CwActionSetDancePartnersOp(
        test_context, CwActionSetDancePartnersParam(slots=(1, 2)))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    assert receipts[0]['op'] == 'CwActionSetDancePartnersParam'
