"""奇兽花园选择画面 op 与 pick 动作 op 测试(文件镜像 src cw_screen_chimera_select.py /
cw_pick_chimera_action.py)。

锁的设计约定:
- 画面 op 两节点:观察(入口画面判定 + 认一遍上报 + 守卫)→ 决策动作(零参决策 → 刷新终结 ∨ pick 终结);
- 选卡案:``need_select`` 随 ``gs.chimera_selected``(未选中 = 候选 → 确认;已选中 = 只点确认);
- 刷新案(刷新走动作 op ``CwActionRefreshChimera``):点「按钮-刷新」后 round_success 且不点卡,回执一条
  带刷新前剩余次数;画面无刷新区(对局状态里没有剩余次数)→ 动作 op 带原因失败,画面 op 以失败
  结束本次访问、零点击;
- 道具面板案:具名 round_fail 零点击;
- 动作 op:点击序列 = 候选坐标(来自状态容器 ``chimera_opts[slot - 1].xy``)→「按钮-确认选择」;
  slot 越界 → 构造 op 时抛 ValueError;缺 xy → AssertionError;都零点击;
  round data 携纯画面转移声明(trigger='',next_screen = 备战)。

演法 = harness 归档帧剧本(局 51 面板帧),``fast_sleep`` 跳过框架等待;controller 用记录型 stub。
"""

from __future__ import annotations

import types

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.kernel.cw_events import ChimeraOption
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_screen_report.chimera_select import (
    CwScreenChimeraSelectObs,
    report_screen_chimera_select_obs,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickChimeraParam,
    CwActionRefreshChimeraParam,
)
from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl
from sr_od.application.currency_war.operations.cw_op.cw_pick_chimera_action import (
    CwActionPickChimeraOp,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_chimera_select import (
    CwScreenChimeraSelect,
)
from sr_od.application.currency_war.sim import cw_sim_ports

_SCREEN: str = '货币战争-备战-奇兽花园选择'
_CONFIRM_AREA: str = '按钮-确认选择'
_REFRESH_AREA: str = '按钮-刷新'


class _RecordingController(FixtureController):
    """记录型 stub:mouse_move / click 顺序(防吞点击口径:mouse_move 先于 click)。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.events: list[tuple[str, tuple[int, int]]] = []

    def mouse_move(self, pos) -> None:
        self.events.append(('mouse_move', (int(pos.x), int(pos.y))))

    def click(self, pos=None, press_time: float = 0, pc_alt: bool = False,
              gamepad_key: str | None = None) -> bool:
        if pos is not None:
            self.events.append(('click', (int(pos.x), int(pos.y))))
        return FixtureController.click(self, pos, press_time=press_time,
                                       pc_alt=pc_alt, gamepad_key=gamepad_key)


def _attach(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            state: str, decision) -> tuple[_RecordingController, object, list[WorldDecl], CwScreenChimeraSelect]:
    """挂假局 + 面板归档帧剧本 + 桩策略器(决策 = ``decision`` 或其零参调用)。"""
    controller = _RecordingController(test_context)
    monkeypatch.setattr(test_context, 'controller', controller)
    controller.set_phases([{'frame': (_SCREEN, state)}])
    session = types.SimpleNamespace()
    gs = game_state_of(session)
    strategy = types.SimpleNamespace(
        decide_chimera_select=lambda: decision() if callable(decision) else decision)
    monkeypatch.setattr(test_context, 'cw_match',
                        types.SimpleNamespace(session=session, gs=gs, strategy=strategy),
                        raising=False)
    fed: list[WorldDecl] = []
    monkeypatch.setattr(cw_sim_ports, 'declare_world', fed.append)
    return controller, gs, fed, CwScreenChimeraSelect(test_context)


def _run_op(test_context: SrTestContext, op: CwScreenChimeraSelect):
    """执行画面 op 一遍(运行态前置复位 + 跳过框架等待;剧本测试惯例)。"""
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _in_rect(pt, rect: tuple[int, int, int, int]) -> bool:
    x, y = (pt.x, pt.y) if hasattr(pt, 'x') else (pt[0], pt[1])
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]


#: 「按钮-刷新」area 矩形(画面档)。
_REFRESH_RECT: tuple[int, int, int, int] = (905, 565, 1292, 632)


def test_pick_unselected_then_confirm(test_context: SrTestContext,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """选卡案(未选中帧):点候选(坐标 = 状态容器 chimera_opts[1].xy,即 2 号槽)→ 点确认 → round_success。"""
    controller, _gs, fed, op = _attach(
        test_context, monkeypatch, '3档-未选择',
        CwActionPickChimeraParam(slot=2, reason='t'))
    _run_op(test_context, op)
    assert controller.events[0] == ('mouse_move', (1050, 305)), controller.events
    assert controller.events[1] == ('click', (1050, 305)), controller.events
    assert len(controller.recorded_clicks) == 2, controller.recorded_clicks
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
    assert len(fed) == 1 and isinstance(fed[0], WorldDecl) and fed[0].trigger == ''


def test_pick_already_selected_only_confirm(test_context: SrTestContext,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    """已选中案:``need_select=False`` → 只点确认(再点已选卡可能反选)。"""
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, '3档-已选努努斯',
        CwActionPickChimeraParam(slot=2, reason='t'))
    _run_op(test_context, op)
    assert len(controller.recorded_clicks) == 1, controller.recorded_clicks
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)


def test_refresh_clicks_refresh_only(test_context: SrTestContext,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """刷新案:点「按钮-刷新」后 round_success 且不点卡;回执一条,detail 带刷新前剩余次数。"""
    controller, gs, _fed, op = _attach(
        test_context, monkeypatch, '5档-可刷新',
        CwActionRefreshChimeraParam(reason='t'))
    result = _run_op(test_context, op)
    assert result is not None and result.success, result
    assert len(controller.recorded_clicks) == 1, controller.recorded_clicks
    assert all(_in_rect(p, _REFRESH_RECT) for p in controller.recorded_clicks), controller.recorded_clicks
    assert not controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['op'] == 'CwActionRefreshChimeraParam', receipts
    assert receipts[0]['detail'] == f'刷新奇美拉候选(刷新前剩余 {gs.chimera_refresh_left.value} 次)'


def test_refresh_without_refresh_area_ends_visit_with_round_fail(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """3 档面板没有刷新区:策略仍建议刷新 → 刷新动作 op 带原因失败,画面 op 以失败结束本次访问
    (状态文案带动作 op 的原因),零点击、不写回执。"""
    controller, gs, _fed, op = _attach(
        test_context, monkeypatch, '3档-未选择',
        CwActionRefreshChimeraParam(reason='t'))
    result = _run_op(test_context, op)
    assert result is not None and not result.success, result
    assert '刷新余量没读到' in (result.status or ''), result.status
    assert controller.recorded_clicks == []
    assert list(gs.receipts.value or []) == []


def test_item_panel_named_fail_zero_click(test_context: SrTestContext,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """道具面板案:观察 node 具名 round_fail,零点击,不进决策。"""
    called = []
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, '道具面板-奇巧零食',
        lambda: called.append(1) or CwActionPickChimeraParam(slot=1))
    _run_op(test_context, op)
    assert controller.recorded_clicks == []
    assert called == [], '道具面板不应进决策'


def test_action_op_guards_zero_click(test_context: SrTestContext,
                                     monkeypatch: pytest.MonkeyPatch,
                                     ) -> None:
    """动作 op 拒绝:槽位越界 → 构造时抛 ValueError;选项缺坐标 → AssertionError;都零点击;
    合法 → 候选 → 确认。"""
    controller, gs, fed, host = _attach(
        test_context, monkeypatch, '3档-未选择', CwActionPickChimeraParam(slot=1))

    def _op(slot: int) -> CwActionPickChimeraOp:
        return CwActionPickChimeraOp(
            test_context, CwActionPickChimeraParam(slot=slot))

    report_screen_chimera_select_obs(gs, CwScreenChimeraSelectObs(
        panel_kind='recruit', options=[
            ChimeraOption(slot=1, name='甲', xy=(111, 222)),
            ChimeraOption(slot=2, name='乙', xy=None)],
        selected=False))
    controller.events.clear()
    with pytest.raises(ValueError, match='越界'):
        _op(3)
    with fast_sleep(host), pytest.raises(AssertionError, match='缺 xy'):
        _op(2).run()
    assert controller.events == [] and fed == [], '守卫应在任何点击前'

    controller.events.clear()
    result = _op(1).run()
    assert controller.events[:2] == [('mouse_move', (111, 222)), ('click', (111, 222))]
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
    assert isinstance(result.data, WorldDecl) and result.data.trigger == ''
    assert result.data.next_screen == '货币战争-备战'
    assert fed == [result.data]


def test_action_op_failure_ends_visit_with_round_fail(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """动作 op 交回失败 → 奇美拉画面 op 以 round_fail 结束、状态文案带动作 op 的 status。"""
    from types import SimpleNamespace
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, '3档-未选择', CwActionPickChimeraParam(slot=1))
    fail_stub = SimpleNamespace(
        execute=lambda: SimpleNamespace(success=False, status='奇美拉候选名单未就绪'))
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_op.cw_action_registry.action_op_for',
        lambda param, ctx, env=None: fail_stub)
    res = _run_op(test_context, op)
    assert not res.success
    assert '奇美拉候选名单未就绪' in (res.status or '')
