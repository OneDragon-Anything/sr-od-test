"""机心巧匠改装画面 op 与 pick 动作 op 测试(文件镜像
src cw_screen_machinist_module_select.py / cw_pick_module_action.py)。

锁的设计约定:
- 画面 op 两节点:观察(入口画面判定 + 认一遍上报 + 守卫)→ 决策动作(零参决策 → pick 终结);
- ``need_select`` 按观察事实比(画面事实,不进策略):未选帧 = 候选 → 确认;
  已选帧策略选同卡 = 只点确认(confirm-only);已选帧策略选另卡 = 点另卡再确认(换选);
- 矛盾帧(描边说选了 ∧ 红条说没选)→ 具名 round_fail 零点击;
- 非本画面入口 → round_fail;
- 动作 op:点击序列 = 候选坐标(来自状态容器 ``machinist_module_opts[slot - 1].xy``)→
  「按钮-确认选择」;slot 越界 / 缺 xy / opts 空 → AssertionError 零点击;
  round data 携纯画面转移声明(trigger='',next_screen = 当前节点屏推导值)。

演法 = harness 归档帧剧本(机心巧匠弹窗帧),``fast_sleep`` 跳过框架等待;
controller 用记录型 stub。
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

from sr_od.application.currency_war.kernel.cw_events import MachinistModuleOption
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickModuleParam,
)
from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl
from sr_od.application.currency_war.operations.cw_op.cw_pick_module_action import (
    CwActionPickModuleOp,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_machinist_module_select import (
    CwScreenMachinistModuleSelect,
)
from sr_od.application.currency_war.sim import cw_sim_ports

_SCREEN: str = '货币战争-备战-机心巧匠改装'
_CONFIRM_AREA: str = '按钮-确认选择'
#: 四卡帧候选点击点(观察上报 extras cx/cy,与 fixture 实测同值);键 = 1 基槽位号。
_XY = {1: (512, 374), 2: (810, 374), 3: (1107, 374), 4: (1406, 375)}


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
            state: str, decision) -> tuple[_RecordingController, object, list[WorldDecl],
                                           CwScreenMachinistModuleSelect]:
    """挂假局 + 弹窗归档帧剧本 + 桩策略器(决策 = ``decision`` 或其零参调用)。"""
    controller = _RecordingController(test_context)
    monkeypatch.setattr(test_context, 'controller', controller)
    controller.set_phases([{'frame': (_SCREEN, state)}])
    session = types.SimpleNamespace()
    gs = game_state_of(session)
    strategy = types.SimpleNamespace(
        decide_machinist_module=lambda: decision() if callable(decision) else decision)
    monkeypatch.setattr(test_context, 'cw_match',
                        types.SimpleNamespace(session=session, gs=gs, strategy=strategy),
                        raising=False)
    fed: list[WorldDecl] = []
    monkeypatch.setattr(cw_sim_ports, 'declare_world', fed.append)
    return controller, gs, fed, CwScreenMachinistModuleSelect(test_context)


def _run_op(test_context: SrTestContext, op: CwScreenMachinistModuleSelect):
    """执行画面 op 一遍(运行态前置复位 + 跳过框架等待;剧本测试惯例)。"""
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def test_pick_unselected_then_confirm(test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """未选帧 + 策略选 2 号槽:need_select 真 → 点候选(坐标 = 状态容器 xy)→ 点确认。"""
    controller, _gs, fed, op = _attach(
        test_context, monkeypatch, '四卡-未选',
        CwActionPickModuleParam(slot=2, reason='t'))
    _run_op(test_context, op)
    assert controller.events[0] == ('mouse_move', _XY[2]), controller.events
    assert controller.events[1] == ('click', _XY[2]), controller.events
    assert len(controller.recorded_clicks) == 2, controller.recorded_clicks
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
    assert len(fed) == 1 and isinstance(fed[0], WorldDecl) and fed[0].trigger == ''


def test_confirm_only_when_same_card_selected(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """已选帧 + 策略选同卡(卡 1 已选、decision slot=1):动作 op 自读选中态判
    need_select 为假 → 只点确认(点已选卡是否取消未实证,不赌)。
    确认步 = 画面档固定坐标 safe_click(自带 mouse_move),所以「零点卡」按
    「没有任何事件落在候选坐标」判。"""
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, '四卡-卡1已选',
        CwActionPickModuleParam(slot=1, reason='t'))
    _run_op(test_context, op)
    assert len(controller.recorded_clicks) == 1, controller.recorded_clicks
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
    assert all(e[1] != _XY[1] for e in controller.events), \
        f'已选同卡帧不应有点卡事件(候选坐标 {_XY[1]} 不该出现): {controller.events}'


def test_switch_picks_other_card_then_confirm(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """已选帧 + 策略选另卡(卡 1 已选、decision slot=2):点另卡再确认(换选)。"""
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, '四卡-卡1已选',
        CwActionPickModuleParam(slot=2, reason='t'))
    _run_op(test_context, op)
    assert controller.events[:2] == [('mouse_move', _XY[2]), ('click', _XY[2])], \
        controller.events
    assert len(controller.recorded_clicks) == 2, controller.recorded_clicks
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)


def test_contradiction_frame_named_fail_zero_click(test_context: SrTestContext,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """矛盾帧(描边说选了 ∧ 红条说没选):具名 round_fail 零点击,不进决策。"""
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, '四卡-卡1已选', None)
    # 桩读法:构造矛盾读数(ready 假 + selected_slot 非 None)绕开真帧 OCR。
    from sr_od.application.currency_war.obs.cw_machinist_module_obs import (
        MachinistModuleCandidate,
        MachinistModuleFrameReading,
    )
    fake = MachinistModuleFrameReading(
        candidates=[MachinistModuleCandidate(name='甲', cx=1, cy=1)],
        ready=False, selected_slot=1, detail_count=1)
    import sr_od.application.currency_war.operations.cw_screen.cw_screen_machinist_module_select as sel_mod
    monkeypatch.setattr(sel_mod, 'observe_machinist_module_screen',
                        lambda ctx, screen, *, session: types.SimpleNamespace(
                            reading=fake, candidates_unread=False))
    result = _run_op(test_context, op)
    assert result is not None and not result.success, result
    assert 'border-without-ready' in (result.status or ''), result.status
    assert controller.recorded_clicks == []


def test_wrong_screen_named_fail(test_context: SrTestContext,
                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """非本画面入口:round_fail,零点击,不进决策。"""
    controller = _RecordingController(test_context)
    monkeypatch.setattr(test_context, 'controller', controller)
    controller.set_phases([{'frame': ('货币战争-备战', 'shop_closed')}])
    monkeypatch.setattr(test_context, 'cw_match',
                        types.SimpleNamespace(session=types.SimpleNamespace(),
                                              gs=game_state_of(types.SimpleNamespace()),
                                              strategy=types.SimpleNamespace()),
                        raising=False)
    op = CwScreenMachinistModuleSelect(test_context)
    result = _run_op(test_context, op)
    assert result is not None and not result.success, result
    assert '不在机心巧匠改装画面' in (result.status or ''), result.status
    assert controller.recorded_clicks == []


def test_action_op_guards_zero_click(test_context: SrTestContext,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """动作 op 守卫:opts 空 / slot 越界 / 缺 xy → AssertionError 零点击;
    合法 → 候选 → 确认;round data 携 WorldDecl(trigger='')。"""
    controller, gs, fed, host = _attach(
        test_context, monkeypatch, '四卡-未选', CwActionPickModuleParam(slot=1))
    # opts 空(未上报)→ round_fail 带原因、零点击。
    with fast_sleep(host):
        res_empty = CwActionPickModuleOp(
            test_context, CwActionPickModuleParam(slot=1)).run()
    assert res_empty.is_fail and '未就绪' in (res_empty.status or '')
    assert controller.events == [] and fed == []

    from sr_od.application.currency_war.kernel.cw_screen_report.machinist_module import (
        CwScreenMachinistModuleObs,
        report_screen_machinist_module_obs,
    )
    report_screen_machinist_module_obs(gs, CwScreenMachinistModuleObs(
        options=[MachinistModuleOption(slot=1, name='甲', xy=_XY[1]),
                 MachinistModuleOption(slot=2, name='乙', xy=None)],
        selected_slot=None, ready=False))
    controller.events.clear()

    def _op(slot: int) -> CwActionPickModuleOp:
        return CwActionPickModuleOp(
            test_context, CwActionPickModuleParam(slot=slot))

    with fast_sleep(host), pytest.raises(AssertionError, match='越界'):
        _op(3).run()
    with fast_sleep(host), pytest.raises(AssertionError, match='越界'):
        _op(0).run()
    with fast_sleep(host), pytest.raises(AssertionError, match='缺 xy'):
        _op(2).run()
    assert controller.events == [] and fed == [], '守卫应在任何点击前'

    controller.events.clear()
    result = _op(1).run()
    assert controller.events[:2] == [('mouse_move', _XY[1]), ('click', _XY[1])]
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
    assert isinstance(result.data, WorldDecl) and result.data.trigger == ''
    assert fed == [result.data]


def test_action_op_need_select_false_only_confirm(test_context: SrTestContext,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """动作 op 已选中目标槽:只点确认,零卡点击(已选同卡帧口径)。"""
    from sr_od.application.currency_war.kernel.cw_screen_report.machinist_module import (
        CwScreenMachinistModuleObs,
        report_screen_machinist_module_obs,
    )
    controller, gs, _fed, host = _attach(
        test_context, monkeypatch, '四卡-卡1已选', CwActionPickModuleParam(slot=1))
    report_screen_machinist_module_obs(gs, CwScreenMachinistModuleObs(
        options=[MachinistModuleOption(slot=1, name='甲', xy=_XY[1])],
        selected_slot=1, ready=True))
    controller.events.clear()
    with fast_sleep(host):
        CwActionPickModuleOp(
            test_context, CwActionPickModuleParam(slot=1)).run()
    assert len(controller.recorded_clicks) == 1
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
