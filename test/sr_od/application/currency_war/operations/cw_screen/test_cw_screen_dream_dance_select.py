"""梦境交织共舞画面 op 与选舞伴动作 op 测试(文件镜像 src cw_screen_dream_dance_select.py /
cw_set_dance_partners_action.py)。

锁的设计约定:
- 画面 op 两节点:观察(入口画面判定 + 认一遍上报 + 三守卫)→ 决策动作(零参决策 →
  SetDancePartners 终结);决策动作断言:ready ∧ slots 非空 / (not ready) ∧
  len(slots)+selected != 2 → AssertionError;
- 动作 op:点击序列 = 逐个 slots 的 ``dream_dance_opts[s - 1].xy``(段间固定等待)→
  「按钮-确认选择」;slots 空 = 只确认;含已选槽位 / 越界 / 缺 xy / 非升序 →
  AssertionError 零点击;round data 携纯画面转移声明(trigger='',next_screen = 备战);
- 矛盾帧 / 候选不足帧 / 非本画面入口 → 具名 round_fail 零点击。

演法 = harness 归档帧剧本(六帧 fixture),``fast_sleep`` 跳过框架等待;controller 用记录型 stub。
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

from sr_od.application.currency_war.kernel.cw_events import DreamDanceOption
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_screen_report.dream_dance import (
    CwScreenDreamDanceObs,
    report_screen_dream_dance_obs,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionSetDancePartnersParam,
)
from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl
from sr_od.application.currency_war.operations.cw_op.cw_overlay_pick_env import (
    OverlayPickExecEnv,
)
from sr_od.application.currency_war.operations.cw_op.cw_set_dance_partners_action import (
    CwActionSetDancePartnersOp,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_dream_dance_select import (
    CwScreenDreamInterweaveSelect,
)
from sr_od.application.currency_war.sim import cw_sim_ports

_SCREEN: str = '货币战争-备战-梦境交织共舞'
_CONFIRM_AREA: str = '按钮-确认选择'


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
            state: str, decision) -> tuple[_RecordingController, object, list, CwScreenDreamInterweaveSelect]:
    """挂假局 + 弹窗归档帧剧本 + 桩策略器(决策 = ``decision`` 或其零参调用)。"""
    controller = _RecordingController(test_context)
    monkeypatch.setattr(test_context, 'controller', controller)
    controller.set_phases([{'frame': (_SCREEN, state)}])
    session = types.SimpleNamespace()
    gs = game_state_of(session)
    strategy = types.SimpleNamespace(
        decide_dream_dance=lambda: decision() if callable(decision) else decision)
    monkeypatch.setattr(test_context, 'cw_match',
                        types.SimpleNamespace(session=session, gs=gs, strategy=strategy),
                        raising=False)
    fed: list[WorldDecl] = []
    monkeypatch.setattr(cw_sim_ports, 'declare_world', fed.append)
    return controller, gs, fed, CwScreenDreamInterweaveSelect(test_context)


def _run_op(test_context: SrTestContext, op: CwScreenDreamInterweaveSelect):
    """执行画面 op 一遍(运行态前置复位 + 跳过框架等待;剧本测试惯例)。"""
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def test_pick_two_then_confirm(test_context: SrTestContext,
                               monkeypatch: pytest.MonkeyPatch) -> None:
    """未选帧 + slots 两个(1、2 号槽):点卡 1 → 点卡 2 → 点确认;声明为纯画面转移。"""
    controller, _gs, fed, op = _attach(
        test_context, monkeypatch, 'initial',
        CwActionSetDancePartnersParam(slots=(1, 2), reason='t'))
    _run_op(test_context, op)
    assert controller.events[:4] == [
        ('mouse_move', (927, 357)), ('click', (927, 357)),
        ('mouse_move', (1164, 357)), ('click', (1164, 357))], controller.events
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
    assert len(fed) == 1 and isinstance(fed[0], WorldDecl) and fed[0].trigger == ''


def test_pick_one_fill_then_confirm(test_context: SrTestContext,
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """已选 1 帧 + slots 一个(2 号槽):点未选的卡 → 确认。"""
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, 'selected1',
        CwActionSetDancePartnersParam(slots=(2,), reason='t'))
    _run_op(test_context, op)
    assert controller.events[:2] == [('mouse_move', (1164, 357)),
                                     ('click', (1164, 357))], controller.events
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)


def test_selected_full_confirm_only(test_context: SrTestContext,
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """已选满帧 + slots 空:只点确认,零卡点击。"""
    controller, _gs, fed, op = _attach(
        test_context, monkeypatch, 'selected2',
        CwActionSetDancePartnersParam(slots=(), reason='t'))
    _run_op(test_context, op)
    assert ('mouse_move', (927, 357)) not in controller.events, controller.events
    assert ('mouse_move', (1164, 357)) not in controller.events, controller.events
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
    assert len(fed) == 1 and fed[0].trigger == ''


def test_ready_with_clicks_asserts(test_context: SrTestContext,
                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """已选满帧但策略发卡点击 → 决策动作断言 AssertionError,零卡点击。"""
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, 'selected2',
        CwActionSetDancePartnersParam(slots=(1,), reason='t'))
    result = _run_op(test_context, op)
    assert result is not None and not result.success, result
    assert controller.recorded_clicks == [], controller.recorded_clicks


def test_underfill_asserts(test_context: SrTestContext,
                           monkeypatch: pytest.MonkeyPatch) -> None:
    """未选满帧但策略只补 0 个(总选数 <2)→ 决策动作断言 AssertionError。"""
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, 'initial',
        CwActionSetDancePartnersParam(slots=(), reason='t'))
    result = _run_op(test_context, op)
    assert result is not None and not result.success, result
    assert controller.recorded_clicks == [], controller.recorded_clicks


def test_contradiction_frame_named_fail(test_context: SrTestContext,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    """矛盾帧(marks-without-ready):具名 round_fail 零点击,不进决策。"""
    called: list[int] = []
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, 'initial',
        lambda: called.append(1) or CwActionSetDancePartnersParam(slots=(1, 2)))
    reading = types.SimpleNamespace(
        candidates=[types.SimpleNamespace(name='甲', xy=(1, 1), selected=True),
                    types.SimpleNamespace(name='乙', xy=(2, 2), selected=True)],
        ready=False, detail_count=2, orphan_marks=0,
        selected_count=2, consistent=True,
        contradiction='marks-without-ready')
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_screen.cw_screen_dream_dance_select.'
        'observe_dream_dance_screen',
        lambda ctx, screen, session: types.SimpleNamespace(reading=reading,
                                                           payload=None,
                                                           candidates_unread=False))
    _run_op(test_context, op)
    assert controller.recorded_clicks == []
    assert called == [], '矛盾帧不应进决策'


def test_under_two_candidates_named_fail(test_context: SrTestContext,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """候选 1 帧(未选满):具名 round_fail 零点击,不进决策。"""
    called: list[int] = []
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, 'initial',
        lambda: called.append(1) or CwActionSetDancePartnersParam(slots=(1,)))
    reading = types.SimpleNamespace(
        candidates=[types.SimpleNamespace(name='甲', xy=(1, 1), selected=False)],
        ready=False, detail_count=1, orphan_marks=0,
        selected_count=0, consistent=True, contradiction='')
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_screen.cw_screen_dream_dance_select.'
        'observe_dream_dance_screen',
        lambda ctx, screen, session: types.SimpleNamespace(reading=reading,
                                                           payload=None,
                                                           candidates_unread=False))
    _run_op(test_context, op)
    assert controller.recorded_clicks == []
    assert called == [], '候选不足帧不应进决策'


def test_wrong_screen_named_fail(test_context: SrTestContext,
                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """非本画面入口:具名 round_fail 零点击。"""
    controller, _gs, _fed, op = _attach(
        test_context, monkeypatch, 'initial', CwActionSetDancePartnersParam(slots=(1, 2)))
    controller.set_phases([{'frame': ('货币战争-备战', 'shop_closed')}])
    _run_op(test_context, op)
    assert controller.recorded_clicks == []


def test_action_op_guards_zero_click(test_context: SrTestContext,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """动作 op 守卫:含已选槽位 / 越界 / 缺 xy / 非升序 → AssertionError 零点击;
    合法 → 逐卡 → 确认;round data 携声明(next_screen = 备战)。"""
    controller, gs, fed, host = _attach(
        test_context, monkeypatch, 'initial', CwActionSetDancePartnersParam(slots=(1,)))
    report_screen_dream_dance_obs(gs, CwScreenDreamDanceObs(options=[
        DreamDanceOption(slot=1, name='甲', xy=(111, 222)),
        DreamDanceOption(slot=2, name='乙', xy=None),
        DreamDanceOption(slot=3, name='丙', xy=(3, 3), selected=True)]))

    def _op(slots: tuple[int, ...]) -> CwActionSetDancePartnersOp:
        return CwActionSetDancePartnersOp(
            test_context, CwActionSetDancePartnersParam(slots=slots),
            OverlayPickExecEnv(op=host, need_select=False))

    with fast_sleep(host), pytest.raises(AssertionError, match='缺 xy'):
        _op((2,)).run()
    with fast_sleep(host), pytest.raises(AssertionError, match='已带「已选择」'):
        _op((3,)).run()
    with fast_sleep(host), pytest.raises(AssertionError, match='越界'):
        _op((4,)).run()
    with fast_sleep(host), pytest.raises(AssertionError, match='严格升序'):
        _op((2, 1)).run()
    assert controller.events == [] and fed == [], '守卫应在任何点击前'

    controller.events.clear()
    result = _op((1,)).run()
    assert controller.events[:2] == [('mouse_move', (111, 222)), ('click', (111, 222))]
    assert controller.click_hit_area(_SCREEN, _CONFIRM_AREA)
    assert isinstance(result.data, WorldDecl) and result.data.trigger == ''
    assert result.data.next_screen == '货币战争-备战'
    assert fed == [result.data]
