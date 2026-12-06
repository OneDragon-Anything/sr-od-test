"""遭遇选卡动作 op 测试(``CwActionPickEncounterOp``)。

契约出处 = skills/sr-od-dev-currency-war/references/flow/action-op.md §1、
details/action-ops.md §3.2 与 §3.5(候选点击位置建了档的两屏:动作 op 按画面档卡区
取点;确认步 = 画面档确认钮中心固定坐标,不截图不找钮;模拟局点击段跳过、确认步按已
发出簿记)。通用契约(没有对局上下文 / 名单缺席 / 槽位越界 / 零截图零查找与恰一条回执)
在 ``test_action_registry`` 的选择族参数化用例里,本文件只锁本 op 特有的部分:字典参数
经 ``coerce_params`` 构造后执行、点卡与确认两个落点、上报把所选卡写进对局状态、模拟局、
名单没读到时槽位不是 1 或 2 照样被拒(本 op 特有)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_events import EncounterOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    EncounterPayload,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickEncounterParam,
)
from sr_od.application.currency_war.operations.cw_op import (
    cw_pick_encounter_action as mod,
)
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
_SCREEN = mod.ENCOUNTER_SCREEN
_CONFIRM_AREA = '按钮-选择'


def _attach(test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> tuple[CwFixtureController, object]:
    """挂记录控制器与带状态容器的对局对象,预置两张遭遇卡(难度 2 / 5)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    gs = game_state_of(session)
    gs.observe(gs.encounter, EncounterPayload(options=[
        EncounterOption(slot=1, difficulty=2, rewards=['金币']),
        EncounterOption(slot=2, difficulty=5, rewards=['装备'])]), sig=_OBS)
    return ctrl, gs


def _simulate_sim(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:机械分支不可达。动作 op 自己的判断与 ``safe_click`` 里的判断各读一个名字,
    两处都要桩。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(_overlay_confirm, 'mechanical_io_allowed', lambda: False)


def _xy_list(points) -> list[tuple[int, int]]:
    return [(p.x, p.y) for p in points]


def test_dict_param_clicks_card_then_confirm_and_reports(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """字典参数经 ``coerce_params`` 构造成参数类 → 点第 2 张卡(落点 = 画面档「遭遇卡-其二」
    中心)→ 点确认(落点 = 画面档「按钮-选择」中心)→ 所选卡写进 ``chosen_encounter``。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    param = coerce_params(mod.CwActionPickEncounterOp,
                          {'param': {'slot': 2}})['param']
    assert type(param) is CwActionPickEncounterParam
    op = mod.CwActionPickEncounterOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert _xy_list(ctrl.recorded_clicks) == [
        (area_center(test_context, '遭遇卡-其二', _SCREEN).x,
         area_center(test_context, '遭遇卡-其二', _SCREEN).y),
        _xy_list([area_center(test_context, _CONFIRM_AREA, _SCREEN)])[0],
    ], ctrl.recorded_clicks
    assert gs.chosen_encounter.value == (5, '装备')


def test_sim_skips_clicks_but_still_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:点击段跳过(零点击),上报与回执照走(确认步按已发出簿记)。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    _simulate_sim(monkeypatch)
    op = mod.CwActionPickEncounterOp(test_context,
                                     CwActionPickEncounterParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    assert gs.chosen_encounter.value == (5, '装备')
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    assert receipts[0]['op'] == 'CwActionPickEncounterParam'


def test_out_of_range_slot_rejected_at_construction_without_roster(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """遭遇卡只有 1、2 两张:名单还没读进来(没先读屏)、槽位传 3 时照样在构造 op 时被拒,
    抛 ValueError、文案含「越界」;零点击零回执
    (出处:skills/sr-od-dev-currency-war/references/flow/action-op.md §1「校验落点契约」)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    gs = game_state_of(session)

    with pytest.raises(ValueError, match='越界'):
        mod.CwActionPickEncounterOp(test_context, CwActionPickEncounterParam(slot=3))

    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []
