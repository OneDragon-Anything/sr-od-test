"""武装箱选卡动作 op 测试(``CwActionPickBoxCardOp``)。

契约出处 = skills/sr-od-dev-currency-war/references/flow/action-op.md §1、
details/action-ops.md §3.2(已有坐标伴随域的屏:动作 op 按 slot 读 ``box_card_names_xy``;
实机路径坐标域为 None = 对局状态没就绪 → 带原因失败、零点击;元素缺坐标 → 守卫断言)。
点卡即选,没有确认步。通用契约在 ``test_action_registry`` 的选择族参数化用例里,本文件只锁:
字典参数经 ``coerce_params`` 构造后执行、点卡落点、上报让被点开的武装箱离席、坐标域缺席。
清槽规则本身在上报函数自己的测试 ``kernel/cw_action_report/test_zero_writes.py`` 里,
这里只验动作 op 把所选槽位接到了上报上。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_overlay_register import (
    KIND_SCREEN_NAMES,
    register_screen_change,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickBoxCardParam,
)
from sr_od.application.currency_war.operations.cw_op import (
    cw_pick_box_card_action as mod,
)
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
#: 两张候选卡各自的点击坐标(状态坐标域,与名单同长同序)。
_XY = [(300, 500), (700, 500)]


def _attach(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            *, with_xy: bool) -> tuple[CwFixtureController, object]:
    """挂记录控制器与带状态容器的对局对象:两张候选卡;备战席首槽一只被点开的武装箱
    (开件拍登记携槽位 1)。``with_xy`` 定坐标域在不在。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    gs = game_state_of(session)
    gs.observe(gs.bench, BenchView(
        slots=[BenchSlot(kind='supply_box')] + [BenchSlot(kind='empty')] * 8,
        capacity=9), sig=_OBS)
    gs.observe(gs.box_card_names, ['蓄能帆', '反物质引擎'], sig=_OBS)
    if with_xy:
        gs.observe(gs.box_card_names_xy, _XY, sig=_OBS)
    register_screen_change(gs, 'box_card', KIND_SCREEN_NAMES['box_card'],
                           source='test', slot=1)
    return ctrl, gs


def _click_xy(ctrl: CwFixtureController) -> list[tuple[int, int]]:
    return [(p.x, p.y) for p in ctrl.recorded_clicks]


def test_dict_param_clicks_state_point_and_opened_box_leaves_bench(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """字典参数经 ``coerce_params`` 构造成参数类 → 点第 2 张卡(落点 = 状态坐标域第 2 个点)
    → 上报让被点开的那只武装箱离席(选卡即离席);回执 ``detail`` 带名单里的名字。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=True)
    param = coerce_params(mod.CwActionPickBoxCardOp,
                          {'param': {'slot': 2}})['param']
    assert type(param) is CwActionPickBoxCardParam
    op = mod.CwActionPickBoxCardOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert _click_xy(ctrl) == [_XY[1]], ctrl.recorded_clicks
    assert gs.bench.value.slots[0].kind == 'empty'
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['detail'] == 'slot=2 name=反物质引擎', receipts


def test_coord_domain_absent_live_fails_before_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """实机路径坐标域为 None(这一屏的坐标还没读进来):带原因失败、零点击、零回执,
    武装箱仍在备战席(上报没发生)。"""
    ctrl, gs = _attach(test_context, monkeypatch, with_xy=False)
    op = mod.CwActionPickBoxCardOp(test_context, CwActionPickBoxCardParam(slot=2))

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success, result.status
    assert '坐标未就绪' in (result.status or ''), result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    assert list(gs.receipts.value or []) == []
    assert gs.bench.value.slots[0].kind == 'supply_box'
