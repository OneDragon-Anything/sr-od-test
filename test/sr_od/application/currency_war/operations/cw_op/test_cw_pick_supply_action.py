"""补给选卡动作 op 测试(``CwActionPickSupplyOp``)。

契约出处 = skills/sr-od-dev-currency-war/references/flow/action-op.md §1、
details/action-ops.md §3.2(候选点击位置没建档的三屏:动作 op 按 slot 读对局状态坐标域;
实机路径坐标域为 None = 对局状态没就绪 → 带原因失败、零点击;模拟局坐标域恒 None、不报错)
与 §3.5(确认步 = 画面档确认钮中心固定坐标;模拟局点击段跳过、确认步按已发出簿记)。
通用契约在 ``test_action_registry`` 的选择族参数化用例里,本文件只锁本 op 特有的部分:
字典参数经 ``coerce_params`` 构造后执行、点卡与确认两个落点、单位与装备入账、
坐标域缺席、模拟局。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_events import SupplyOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    SupplyPayload,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickSupplyParam,
)
from sr_od.application.currency_war.operations.cw_op import cw_pick_supply_action as mod
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
_SCREEN = mod.SUPPLY_SCREEN
_CONFIRM_AREA = '按钮-确认'
#: 两列补给各一个点击点(状态坐标域,与名单同长同序);第 2 列 = 角色「万敌」+ 装备「蓄能帆」。
_XY = [(300, 500), (700, 500)]


def _attach(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            *, with_xy: bool) -> tuple[CwFixtureController, object]:
    """挂记录控制器与带状态容器的对局对象,预置两列补给;``with_xy`` 定坐标域在不在。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    gs = game_state_of(session)
    gs.observe(gs.bench,
               BenchView(slots=[BenchSlot(kind='empty')] * 9, capacity=9), sig=_OBS)
    gs.observe(gs.equips, [], sig=_OBS)
    gs.observe(gs.supply, SupplyPayload(options=[
        SupplyOption(slot=1, char='青雀', equip=''),
        SupplyOption(slot=2, char='万敌', equip='蓄能帆')]), sig=_OBS)
    if with_xy:
        gs.observe(gs.supply_opts_xy, _XY, sig=_OBS)
    return ctrl, gs


def _simulate_sim(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:机械分支不可达。动作 op 自己的判断与 ``safe_click`` 里的判断各读一个名字,
    两处都要桩。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(_overlay_confirm, 'mechanical_io_allowed', lambda: False)


def _click_xy(ctrl: CwFixtureController) -> list[tuple[int, int]]:
    return [(p.x, p.y) for p in ctrl.recorded_clicks]


def _bench_chars(gs) -> list[str]:
    return [s.unit.char_id for s in gs.bench.value.slots
            if s is not None and s.unit is not None]


def test_dict_param_clicks_state_point_then_confirm_and_reports(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """字典参数经 ``coerce_params`` 构造成参数类 → 点第 2 列(落点 = 状态坐标域第 2 个点)
    → 点确认(落点 = 画面档「按钮-确认」中心)→ 角色入备战席、装备入装备栏。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    param = coerce_params(mod.CwActionPickSupplyOp,
                          {'param': {'slot': 2}})['param']
    assert type(param) is CwActionPickSupplyParam
    op = mod.CwActionPickSupplyOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    confirm = area_center(test_context, _CONFIRM_AREA, _SCREEN)
    assert _click_xy(ctrl) == [_XY[1], (confirm.x, confirm.y)], ctrl.recorded_clicks
    assert _bench_chars(gs) == ['万敌']
    assert gs.equips.value == ['蓄能帆']


def test_coord_domain_absent_live_fails_before_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """实机路径坐标域为 None(这一屏的坐标还没读进来):带原因失败、零点击、零回执——
    不拿别的值顶上,也不按旧坐标盲点。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=False)
    op = mod.CwActionPickSupplyOp(test_context, CwActionPickSupplyParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success, result.status
    assert '坐标未就绪' in (result.status or ''), result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    assert list(gs.receipts.value or []) == []
    assert _bench_chars(gs) == []


def test_sim_skips_clicks_but_still_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:坐标域为 None 不报错,点击段跳过(零点击),上报与回执照走(确认步按已发出簿记)。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=False)
    _simulate_sim(monkeypatch)
    op = mod.CwActionPickSupplyOp(test_context, CwActionPickSupplyParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    assert _bench_chars(gs) == ['万敌']
    assert gs.equips.value == ['蓄能帆']
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    assert receipts[0]['op'] == 'CwActionPickSupplyParam'
