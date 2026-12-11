"""投资选择动作 op 测试(``CwActionPickInvestOp``,投资环境 / 投资策略两类参数共用)。

契约出处 = skills/sr-od-dev-currency-war/references/flow/action-op.md §1、
details/action-ops.md §2.6(联合类型的 ``param`` 经字典传来要带 ``__type__`` 写明参数类名)、
§3.2(候选点击位置没建档的三屏:动作 op 按 slot 读对局状态坐标域;实机路径坐标域为 None =
对局状态没就绪 → 带原因失败、零点击;模拟局坐标域恒 None、不报错)与 §3.5(这两屏的确认钮
是胶囊形按钮,确认步 = 画面档「按钮-确认」中心的微距拖拽;模拟局点击段跳过、确认步按已发出
簿记)。通用契约在 ``test_action_registry`` 的选择族参数化用例里,本文件只锁本 op 特有的
部分:两类参数的字典构造、点卡落点、确认微距拖拽的起点与方向、上报效果、坐标域缺席、模拟局、
投资策略分组形态整组入账。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.operations.cw_op import cw_pick_invest_action as mod
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
_CONFIRM_AREA = '按钮-确认'
#: 三个候选各一个点击点(状态坐标域,与名单同长同序),两屏同值。
_XY = [(300, 500), (700, 500), (1100, 500)]
_ENV_OPTS = ['特权阶级', '二手市场', '过剩经费']
_STRATEGY_OPTS = ['特战资金', '经验到账', '免费午餐']

#: 两类参数各一例:(标签, 回执画面名, ``coerce_params`` 的字典, 期望点卡落点, 上报写入的
#: 状态字段名, 期望值)。
_CASES: tuple[tuple[str, str, dict, tuple[int, int], str, object], ...] = (
    ('env', mod.INVEST_ENV_SCREEN,
     {'__type__': 'CwActionPickInvestEnvParam', 'slot': 2}, _XY[1],
     'active_env', '二手市场'),
    ('strategy', mod.INVEST_STRATEGY_SCREEN,
     {'__type__': 'CwActionPickInvestStrategyParam', 'slot': 1}, _XY[0],
     'active_strategies', ['特战资金']),
)
_CASE_IDS = [c[0] for c in _CASES]


def _attach(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            *, with_xy: bool) -> tuple[CwFixtureController, object]:
    """挂记录控制器与带状态容器的对局对象,预置两屏的候选名单;``with_xy`` 定坐标域在不在。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    gs = game_state_of(session)
    gs.observe(gs.invest_env_opts, _ENV_OPTS, sig=_OBS)
    gs.observe(gs.invest_strategy_opts, _STRATEGY_OPTS, sig=_OBS)
    if with_xy:
        gs.observe(gs.invest_env_opts_xy, _XY, sig=_OBS)
        gs.observe(gs.invest_strategy_opts_xy, _XY, sig=_OBS)
    return ctrl, gs


def _simulate_sim(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:机械分支不可达。动作 op 自己的判断与 ``safe_click`` 里的判断各读一个名字,
    两处都要桩。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(_overlay_confirm, 'mechanical_io_allowed', lambda: False)


@pytest.mark.parametrize(('label', 'screen', 'payload', 'point', 'field', 'expected'),
                         _CASES, ids=_CASE_IDS)
def test_dict_param_clicks_state_point_then_drags_confirm_and_reports(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        label: str, screen: str, payload: dict, point: tuple[int, int],
        field: str, expected: object) -> None:
    """带 ``__type__`` 的字典经 ``coerce_params`` 做成对应参数类 → 点卡(落点 = 状态坐标域
    里对应槽位的点)→ 从画面档「按钮-确认」中心起微距横拖确认 → 上报效果写进对局状态,
    回执 ``screen`` = 本屏画面名。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    param = coerce_params(mod.CwActionPickInvestOp, {'param': dict(payload)})['param']
    assert type(param).__name__ == payload['__type__'], label
    op = mod.CwActionPickInvestOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, f'{label} {result.status!r}'
    clicks = [(p.x, p.y) for p in ctrl.recorded_clicks]
    assert clicks == [point], (label, ctrl.recorded_clicks)
    confirm = area_center(test_context, _CONFIRM_AREA, screen)
    assert ctrl.recorded_drags == [
        ((confirm.x, confirm.y), (confirm.x + mod.CONFIRM_DRAG_DX, confirm.y))], \
        (label, ctrl.recorded_drags)
    assert getattr(gs, field).value == expected, label
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    assert receipts[0]['screen'] == screen


def test_coord_domain_absent_live_fails_before_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """实机路径坐标域为 None(这一屏的坐标还没读进来):带原因失败、零点击零拖拽、零回执,
    投资环境字段保持原值(上报没发生)。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=False)
    env_before = gs.active_env.value
    param = mod.CwActionPickInvestEnvParam(slot=2)
    op = mod.CwActionPickInvestOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success, result.status
    assert '坐标未就绪' in (result.status or ''), result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []
    assert ctrl.recorded_mouse_moves == []
    assert list(gs.receipts.value or []) == []
    assert gs.active_env.value == env_before


def test_sim_skips_clicks_but_still_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:坐标域为 None 不报错,点击段跳过(零点击零拖拽),上报与回执照走。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=False)
    _simulate_sim(monkeypatch)
    param = mod.CwActionPickInvestEnvParam(slot=2)
    op = mod.CwActionPickInvestOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []
    assert ctrl.recorded_mouse_moves == []
    assert gs.active_env.value == '二手市场'
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, receipts
    assert receipts[0]['op'] == 'CwActionPickInvestEnvParam'


def test_grouped_strategy_pick_takes_the_whole_group_with_one_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """投资策略分组形态:对局状态里写着右组是卡位 2、3。传 slot=2 → 只点第 2 张卡(游戏里点了这一张就是选这一组),
    两张都记进对局状态,回执把两张的名字都写上。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    gs.observe(gs.invest_strategy_groups,
               (('选择一个', (1,)), ('两个都带走', (2, 3))), sig=_OBS)
    op = mod.CwActionPickInvestOp(test_context, mod.CwActionPickInvestStrategyParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert [(p.x, p.y) for p in ctrl.recorded_clicks] == [_XY[1]]
    assert gs.active_strategies.value == ['经验到账', '免费午餐']
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['detail'] == 'slot=2 name=经验到账|免费午餐'
