"""投资选择动作 op 测试(``CwActionPickInvestOp``,投资环境 / 投资策略两类参数共用)。

契约出处 = skills/sr-od-dev-currency-war/references/flow/action-op.md §1、
details/action-ops.md §2.6(联合类型的 ``param`` 经字典传来要带 ``__type__`` 写明参数类名)、
§3.2(候选点击位置没建档的三屏:动作 op 按 slot 读对局状态坐标域;实机路径坐标域为 None =
对局状态没就绪 → 带原因失败、零点击;模拟局坐标域恒 None、不报错)与 §3.5(这两屏的确认钮
是胶囊形按钮,确认步 = 画面档「按钮-确认」中心的微距拖拽;模拟局点击段跳过、确认步按已发出
簿记)。通用契约在 ``test_action_registry`` 的选择族参数化用例里,本文件只锁本 op 特有的
部分:两类参数的字典构造、点卡落点、确认微距拖拽的起点与方向、上报效果、坐标域缺席、模拟局、
投资策略分组形态整组入账、认不出的格的构造期整组拒绝与强制放行。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

import sr_od.application.currency_war.kernel.cw_game_state as cw_game_state
from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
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
    assert len(receipts) == 1
    assert receipts[0]['detail'] == (
        '投资选择确认链已发(结果已即时上报) slot=2 name=经验到账|免费午餐')


def test_manual_match_rejects_unknown_slot_at_construction(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """手动局里目标格认不出:构造 op 时拒绝(零点击零回执),报错写明哪一格、
    让换卡重读或带 force_unknown=True 重调。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    gs.observe(gs.invest_env_opts, ['特权阶级', CANDIDATE_UNKNOWN, '过剩经费'], sig=_OBS)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)

    with pytest.raises(ValueError) as exc_info:
        mod.CwActionPickInvestOp(test_context, mod.CwActionPickInvestEnvParam(slot=2))

    assert '第 2 张卡认不出' in str(exc_info.value)
    assert 'force_unknown=True' in str(exc_info.value)
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []


def test_manual_match_force_unknown_picks_but_skips_env_bookkeeping(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """手动局带 force_unknown=True:构造放行、照常点卡;上报受理但选了哪个环境不记账
    (active_env 不写),状态文案写明强制执行、没记的账、之后会跟着错什么;落一行语义申报。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    gs.observe(gs.invest_env_opts, ['特权阶级', CANDIDATE_UNKNOWN, '过剩经费'], sig=_OBS)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    sink: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_DEFECT_SINK', sink.append)
    env_before = gs.active_env.value
    op = mod.CwActionPickInvestOp(
        test_context,
        mod.CwActionPickInvestEnvParam(slot=2, force_unknown=True))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert [(p.x, p.y) for p in ctrl.recorded_clicks] == [_XY[1]]
    assert gs.active_env.value == env_before
    assert result.status.startswith('强制执行(目标是未知格);')
    assert 'slot=2 name=unknown' in result.status
    assert 'forced_unknown:active_env_not_recorded' in result.status
    assert '以下一次读屏为准' in result.status and '告警到局终' in result.status
    assert [r['kind'] for r in sink] == ['forced_unknown_pick']
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and 'name=unknown' in receipts[0]['detail']


def test_auto_match_unknown_slot_passes_gate_then_report_rejects(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """自动局(不装手动局读取函数):构造期的闸不生效;点击已发出后,上报期最后一道守卫
    拒单(对所有调用方生效),动作 op 以「记账拒单」失败、不补点,active_env 不写。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    gs.observe(gs.invest_env_opts, ['特权阶级', CANDIDATE_UNKNOWN, '过剩经费'], sig=_OBS)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', None)
    env_before = gs.active_env.value
    op = mod.CwActionPickInvestOp(test_context, mod.CwActionPickInvestEnvParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success, result.status
    assert '记账拒单' in result.status
    assert 'target_unknown:invest_env_opts[2]' in result.status
    assert [(p.x, p.y) for p in ctrl.recorded_clicks] == [_XY[1]]
    assert gs.active_env.value == env_before
    assert list(gs.receipts.value or []) == []


def test_all_unknown_without_points_fails_before_click_even_forced(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """名单全部认不出(观察器此时坐标域写空):自动局里构造闸不生效,但 run 入口按
    「坐标未就绪」失败、零点击——强制参数只放开「目标是认不出的卡」,不放开坐标。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=False)
    gs.observe(gs.invest_env_opts, [CANDIDATE_UNKNOWN] * 3, sig=_OBS)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', None)
    op = mod.CwActionPickInvestOp(
        test_context, mod.CwActionPickInvestEnvParam(slot=1, force_unknown=True))

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success, result.status
    assert '坐标未就绪' in result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []


def test_manual_match_rejects_unknown_strategy_group_at_construction(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """手动局里目标格所在的「两个都带走」组带认不出的格:构造 op 时整组拒绝(零点击零回执),
    报错列出整组的格号(格 3 不是目标格,出现在报错里 = 闸按整组展开后取的交集);
    点了组里任意一张整组一起生效,组里有认不出的就拦,目标格自己认得出也拦。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    gs.observe(gs.invest_strategy_opts,
               ['特战资金', CANDIDATE_UNKNOWN, CANDIDATE_UNKNOWN], sig=_OBS)
    gs.observe(gs.invest_strategy_groups,
               (('选择一个', (1,)), ('两个都带走', (2, 3))), sig=_OBS)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)

    with pytest.raises(ValueError) as exc_info:
        mod.CwActionPickInvestOp(
            test_context, mod.CwActionPickInvestStrategyParam(slot=2))

    assert '第 2、3 张卡认不出' in str(exc_info.value)
    assert 'force_unknown=True' in str(exc_info.value)
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []


def test_manual_match_force_unknown_picks_group_but_skips_strategy_bookkeeping(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """手动局同场景带 force_unknown=True:构造放行、照常点卡(点目标格第 2 张);
    上报受理但组里的卡认不出、active_strategies 不写,状态文案写明强制执行、没记的账、
    之后会跟着错什么;落一行语义申报。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    gs.observe(gs.invest_strategy_opts,
               ['特战资金', CANDIDATE_UNKNOWN, CANDIDATE_UNKNOWN], sig=_OBS)
    gs.observe(gs.invest_strategy_groups,
               (('选择一个', (1,)), ('两个都带走', (2, 3))), sig=_OBS)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    sink: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_DEFECT_SINK', sink.append)
    strategies_before = gs.active_strategies.value
    op = mod.CwActionPickInvestOp(
        test_context,
        mod.CwActionPickInvestStrategyParam(slot=2, force_unknown=True))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert [(p.x, p.y) for p in ctrl.recorded_clicks] == [_XY[1]]
    assert gs.active_strategies.value == strategies_before
    assert result.status.startswith('强制执行(目标是未知格);')
    assert 'slot=2 name=unknown|unknown' in result.status
    assert 'forced_unknown:active_strategies_not_recorded' in result.status
    assert '以下一次读屏为准' in result.status and '告警到局终' in result.status
    assert [r['kind'] for r in sink] == ['forced_unknown_pick']
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and 'name=unknown|unknown' in receipts[0]['detail']
