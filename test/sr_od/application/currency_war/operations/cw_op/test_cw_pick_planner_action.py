"""银狼策划选卡动作 op 测试(``CwActionPickPlannerOp``)。

契约出处 = skills/sr-od-dev-currency-war/references/flow/action-op.md §1、
details/action-ops.md §3.2(候选点击位置建了档的两屏:动作 op 自己调
``planner_card_point`` 按画面档卡区取点;区域没建档 = 档案损坏 → 守卫断言,零点击不产行)、
§3.3(分支类型与归一件名由上报函数按 slot 读 ``planner_opts`` 现算)与 §3.5(确认步 = 画面档
「按钮-骇入确认」中心固定坐标,不截图不找钮;模拟局点击段跳过、确认步按已发出簿记)。
通用契约在 ``test_action_registry`` 的选择族参数化用例里,本文件只锁:字典参数经
``coerce_params`` 构造后执行、点卡与确认两个落点、升费分支上报效果、卡位没建档、模拟局。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_economy import effective_cost
from sr_od.application.currency_war.kernel.cw_events import PlannerOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickPlannerParam,
)
from sr_od.application.currency_war.obs.cw_planner_obs import planner_card_point
from sr_od.application.currency_war.operations.cw_op import (
    cw_pick_planner_action as mod,
)
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
_SCREEN = mod.PLANNER_SCREEN
_CONFIRM_AREA = '按钮-骇入确认'
_UPGRADE_TEXT = '提升费用至4费,变为1星银狼LV.999'


def _attach(test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> tuple[CwFixtureController, object]:
    """挂记录控制器与带状态容器的对局对象:左卡「扑满病毒」、右卡升费卡;备战席首槽一枚
    2 星银狼(升费分支的变换对象;其余槽放互不相干的 1 星单位,合成级联零触发)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    gs = game_state_of(session)
    slots: list[BenchSlot] = [
        BenchSlot(kind='unit', unit=Unit(char_id='银狼LV.999', star=2))]
    slots += [BenchSlot(kind='unit', unit=Unit(char_id=f'c{i}', star=1))
              for i in range(1, 9)]
    gs.observe(gs.bench, BenchView(slots=slots, capacity=9), sig=_OBS)
    gs.observe(gs.planner_opts, [
        PlannerOption(slot=1, text='扑满病毒'),
        PlannerOption(slot=2, text=_UPGRADE_TEXT)], sig=_OBS)
    return ctrl, gs


def _simulate_sim(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:机械分支不可达。动作 op 自己的判断与 ``safe_click`` 里的判断各读一个名字,
    两处都要桩。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(_overlay_confirm, 'mechanical_io_allowed', lambda: False)


def _click_xy(ctrl: CwFixtureController) -> list[tuple[int, int]]:
    return [(p.x, p.y) for p in ctrl.recorded_clicks]


def test_dict_param_clicks_card_point_then_confirm_and_applies_upgrade(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """字典参数经 ``coerce_params`` 构造成参数类 → 点右卡(落点 = ``planner_card_point``
    按画面档卡区推出的卡身选中点)→ 点确认(落点 = 画面档「按钮-骇入确认」中心)
    → 升费分支上报:费用档 +1、银狼变 1 星。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    tier_before = effective_cost(gs, '银狼LV.999')
    param = coerce_params(mod.CwActionPickPlannerOp,
                          {'param': {'slot': 2, 'reason': '升费'}})['param']
    assert type(param) is CwActionPickPlannerParam and param.reason == '升费'
    op = mod.CwActionPickPlannerOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    card = planner_card_point(test_context, 2)
    confirm = area_center(test_context, _CONFIRM_AREA, _SCREEN)
    assert _click_xy(ctrl) == [(card.x, card.y), (confirm.x, confirm.y)], \
        ctrl.recorded_clicks
    assert gs.lv999_cost_tier.value == tier_before + 1
    wolf = gs.bench.value.slots[0].unit
    assert wolf is not None and wolf.star == 1, wolf


def test_card_area_missing_asserts_before_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """画面档缺卡位区域 = 档案损坏:守卫断言,零点击、零回执,不拿兜底坐标去点。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    monkeypatch.setattr(mod, 'planner_card_point', lambda ctx, slot: None)
    op = mod.CwActionPickPlannerOp(test_context, CwActionPickPlannerParam(slot=2))

    with fast_sleep(op), pytest.raises(AssertionError, match='卡位 area 缺失'):
        op.run()

    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    assert list(gs.receipts.value or []) == []


def test_sim_skips_clicks_but_still_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:点击段跳过(零点击),上报与回执照走(确认步按已发出簿记)。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    tier_before = effective_cost(gs, '银狼LV.999')
    _simulate_sim(monkeypatch)
    op = mod.CwActionPickPlannerOp(test_context, CwActionPickPlannerParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    assert gs.lv999_cost_tier.value == tier_before + 1
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    assert receipts[0]['op'] == 'CwActionPickPlannerParam'
