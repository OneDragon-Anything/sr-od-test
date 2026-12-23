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

import sr_od.application.currency_war.kernel.cw_game_state as cw_game_state
from sr_od.application.currency_war.kernel.cw_events import SupplyOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    SupplyPayload,
    game_state_of,
    supply_unreadable_slots,
)
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickSupplyParam,
)
from sr_od.application.currency_war.operations.cw_op import cw_pick_supply_action as mod
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.application.currency_war.strategies.impl.mandate_v1 import (
    supply as supply_strategy,
)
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


# ===== 候选列认不出的默认拒绝(只在手动局)与强制参数 =====

def _unreadable(slot: int, *, diamond: bool = False) -> SupplyOption:
    """一列什么内容都没读出来的补给列(卡名行认不出、无角色名、无装备文字)。"""
    return SupplyOption(slot=slot, kind='unknown', char='', equip='',
                        has_diamond=diamond)


def _swap_second_column_unreadable(gs) -> None:
    """把第 2 列换成内容全未读出的列(第 1 列照旧是青雀)。"""
    gs.observe(gs.supply, SupplyPayload(options=[
        SupplyOption(slot=1, char='青雀', equip=''),
        _unreadable(2)]), sig=_OBS)


def test_manual_match_rejects_unreadable_column_at_construction(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """手动局里目标列什么内容都没读出:构造 op 时拒绝(零点击零回执),报错写明哪一列、
    让换列重读或带 force_unknown=True 重调。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    _swap_second_column_unreadable(gs)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)

    with pytest.raises(ValueError) as exc_info:
        mod.CwActionPickSupplyOp(test_context, CwActionPickSupplyParam(slot=2))

    assert '第 2 张卡认不出' in str(exc_info.value)
    assert 'force_unknown=True' in str(exc_info.value)
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []


def test_manual_match_force_unknown_picks_unreadable_column(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """手动局带 force_unknown=True:构造放行、照常点卡与确认(落点 = 状态坐标域)、上报照常
    (受理、内容未解析出口);状态文案写明强制执行与没记的账
    (认不出的角色不入账,以下一次读屏为准)。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    _swap_second_column_unreadable(gs)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    op = mod.CwActionPickSupplyOp(
        test_context, CwActionPickSupplyParam(slot=2, force_unknown=True))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    confirm = area_center(test_context, _CONFIRM_AREA, _SCREEN)
    assert _click_xy(ctrl) == [_XY[1], (confirm.x, confirm.y)], ctrl.recorded_clicks
    assert result.status == ('强制执行(目标是未知格);'
                             '补给选择确认链已发(结果已即时上报);'
                             '没记的账:forced_unknown:char_not_recorded'
                             '(以下一次读屏为准)'), result.status
    assert _bench_chars(gs) == [], '内容全未读出的列,角色记不了账'
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['detail'] == 'slot=2', receipts


def test_auto_match_unreadable_column_passes_gate(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """自动局(不装手动局读取函数):构造期的闸不生效,照常点卡、照常上报——
    一条龙的局里动作 op 的行为和现在完全一样。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    _swap_second_column_unreadable(gs)
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', None)
    op = mod.CwActionPickSupplyOp(test_context, CwActionPickSupplyParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert result.status == '补给选择确认链已发(结果已即时上报)', \
        '没带强制参数,状态文案不带强制标记'
    confirm = area_center(test_context, _CONFIRM_AREA, _SCREEN)
    assert _click_xy(ctrl) == [_XY[1], (confirm.x, confirm.y)], ctrl.recorded_clicks


def test_one_dragon_fallback_columns_not_rejected(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一条龙的补给兜底不被拦:不装手动局读取函数,策略三条路选出的列——带钻的列、
    装备级第一列、名字全空的列——都是内容未读出的列,构造动作 op 都不被拒。"""
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', None)
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    cases: dict[str, list[SupplyOption]] = {
        # 只有这一列带钻时策略选它,不看名字读没读出来。
        '带钻的列': [_unreadable(1, diamond=True),
                     SupplyOption(slot=2, char='青雀', equip='')],
        # 没有角色可用、装备全是 0 档时落回装备级选第一列。
        '装备级第一列': [_unreadable(1), _unreadable(2)],
        # 装备级按装备名打分,名字全空也照样返回一个槽位。
        '名字全空的列': [_unreadable(1), _unreadable(2), _unreadable(3)],
    }
    for label, options in cases.items():
        gs.observe(gs.supply, SupplyPayload(options=options), sig=_OBS)
        decision = supply_strategy.decide(list(options), gs, None, False)
        unread = supply_unreadable_slots(SupplyPayload(options=options))
        assert decision.slot in unread, \
            f'{label}:兜底路选中的列应是内容未读出的列(slot={decision.slot})'
        op = mod.CwActionPickSupplyOp(
            test_context, CwActionPickSupplyParam(slot=decision.slot))
        assert op.param.slot == decision.slot, label
