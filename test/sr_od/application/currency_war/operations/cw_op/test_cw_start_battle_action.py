"""CwActionStartBattleOp 出战单击原子行为测试(harness 剧本 + 固定坐标直点)。

锁设计约定(固定坐标单击原子:不截图、不找钮,按备战画面档「按钮-出战」中心
单击一次 → 自上报 → 自己写恰一条回执 → round_success 交回主循环;零收尾
零验证——点击后的弹窗渲染/画面转移归下一帧观察,弹窗处理归独立弹窗 op 经主
循环阶段一身份分发接管):

- 备战帧经执行器分派 → 点画面档「按钮-出战」中心 + 上报出口 battle_resolve
  (next_screen = 结算屏)+ 恰一条回执(不带 skip_substate,detail='出战已点击');
- 免战帧(「货币战争-备战-免战」)经执行器分派 → 执行器写 env.skip_substate=True
  → 仍点「按钮-出战」中心(同位整钮)+ 上报出口 battle_skip + 回执带
  skip_substate=True;
- env=None 直调 → 按对局状态效果库存「免战牌」在场且余量 > 0、当前节点是战斗
  节点判:三条都满足 → skip_substate=True、余量递减;条目不在账 →
  skip_substate=False 且 detail 带「免战状态未读到」;在账但余量 0、或当前节点
  不是战斗节点 → skip_substate=False、detail 不带未读到;
- env=None 直调、对局状态当前画面是「货币战争-备战-开商店」→ 带原因失败、
  零点击、零回执(商店面板开着时点出战只会收起面板);
- 终结等待:直调时 op 点完自己等满 terminal_wait;执行环境在场时 op 不等
  (归执行器);
- 零截图零查找:把 screenshot / round_by_find_* 打成抛异常桩,直调 op.run() 照常
  成功、落点在「按钮-出战」中心;
- 没有对局上下文(无局):入口检查先于点击失败,零点击零上报;
- 出战点击后弹窗帧弹出 + 弹窗主路径(loop 镜像锚):出战 op 不处理弹窗,下一帧由
  主循环阶段一身份分发接住未达上限警告 / 前台无角色两类弹窗 op 并确认交回。
"""

import time
import types

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_round_result import (
    OperationRoundResultEnum,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    SCREEN_SETTLE,
    ChannelSig,
    NodeKey,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_investments import STRATEGY_EFFECTS
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionStartBattleParam,
)
from sr_od.application.currency_war.operations.cw_loop import CwLoop
from sr_od.application.currency_war.operations.cw_op.cw_start_battle_action import (
    CwActionStartBattleOp,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.prep_actions import (
    PrepActionExecutor,
    PrepExecEnv,
)
from sr_od.operations.sr_operation import SrOperation

#: 备战帧存档(右下主按钮文案「出战」)。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_2star')
#: 免战形态备战帧存档(右下主按钮文案「跳过」)。
_SKIP_FRAME: tuple[str, str] = ('货币战争-备战-免战', '跳过态')
#: 未达上限警告弹窗帧存档。
_POPUP_DEPLOY_FRAME: tuple[str, str] = ('货币战争-未达上限警告', 'default')
#: 前台无角色提示弹窗帧存档。
_POPUP_NO_FRONT_FRAME: tuple[str, str] = ('货币战争-提示-前台无角色', '出战被拒')


class _ClickRecordingController(FixtureController):
    """补出战 op 触达面的记录 stub:mouse_move 记录(防吞点击前置动作)。"""

    def __init__(self, ctx: SrTestContext, standard_width: int = 1920,
                 standard_height: int = 1080) -> None:
        FixtureController.__init__(self, ctx,
                                   standard_width=standard_width,
                                   standard_height=standard_height)
        self.recorded_mouse_moves: list[tuple[int, int]] = []

    def mouse_move(self, pos) -> None:
        self.recorded_mouse_moves.append((int(pos.x), int(pos.y)))


class _HostOp(CwOperation):
    """测试宿主 op(生产 = 备战画面 op;供执行器取当轮截图与画面认领原语)。"""

    def __init__(self, ctx: SrTestContext) -> None:
        CwOperation.__init__(self, ctx, op_name='cw_start_battle_test_host',
                             need_check_game_win=False)


class _WatchedStartBattle(WatchdogOperationMixin, CwActionStartBattleOp):
    """带看门狗的出战 op(流程测试防无限轮)。"""


class _NoSleepTime:
    """模块级 time 替身:sleep 记 no-op,其余属性透传真模块。"""

    def __init__(self, real_module: object) -> None:
        self._real_module: object = real_module

    def sleep(self, seconds: float) -> None:
        pass

    def __getattr__(self, name: str):
        return getattr(self._real_module, name)


def _require_screens(test_context: SrTestContext,
                     *frames: tuple[str, str]) -> None:
    """存档缺失 skip(采到后自动恢复),不 error。"""
    for screen_name, state in (frames or (_PREP_FRAME, _SKIP_FRAME,
                                          _POPUP_DEPLOY_FRAME,
                                          _POPUP_NO_FRONT_FRAME)):
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _expected_battle_center(ctx: SrTestContext) -> tuple[int, int]:
    """期望点击点 = 备战画面档「按钮-出战」中心(同源派生非手抄)。"""
    area = ctx.screen_loader.get_area('货币战争-备战', '按钮-出战')
    assert area is not None and area.pc_rect is not None
    rect = area.pc_rect
    return ((rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2)


def _make_controller(test_context: SrTestContext,
                     monkeypatch: pytest.MonkeyPatch,
                     phases: list[dict] | None = None,
                     ) -> _ClickRecordingController:
    ctrl = _ClickRecordingController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    if phases is not None:
        ctrl.set_phases(phases)
    return ctrl


def _attach_match(test_context: SrTestContext,
                  monkeypatch: pytest.MonkeyPatch):
    """挂假局(session 每次新建 = 独立 GameState),返回 (match, gs)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    return match, game_state_of(match.session)


def test_prep_frame_dispatch_single_click_report_and_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """普通备战帧经执行器分派 → 点「按钮-出战」中心 + 上报 battle_resolve +
    恰一条回执(不带 skip_substate)。"""
    _require_screens(test_context, _PREP_FRAME)
    ctrl = _make_controller(test_context, monkeypatch, [{'frame': _PREP_FRAME}])
    _match, gs = _attach_match(test_context, monkeypatch)
    host = _HostOp(test_context)
    host.last_screenshot = ctrl.current_frame
    executor = PrepActionExecutor(host, test_context)

    executor.execute(CwActionStartBattleParam())

    expected = _expected_battle_center(test_context)
    assert executor.last_launch_ok is True
    assert executor.last_round_result is not None
    assert executor.last_round_result.is_success
    assert ctrl.recorded_mouse_moves == [expected]
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [expected]
    decl = executor.last_round_result.data
    assert decl is not None and decl.trigger == 'battle_resolve'
    assert decl.next_screen == SCREEN_SETTLE
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert (row['op'], row['reason'], row['detail'], row['screen']) == (
        'CwActionStartBattleParam', '', '出战已点击', '货币战争-备战')
    assert 'skip_substate' not in row


def test_skip_frame_dispatch_sets_skip_substate_and_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """免战形态备战帧经执行器分派 → 执行器认出「货币战争-备战-免战」写
    env.skip_substate=True → op 仍点「按钮-出战」中心 + 上报 battle_skip +
    回执带 skip_substate=True。"""
    _require_screens(test_context, _SKIP_FRAME)
    ctrl = _make_controller(test_context, monkeypatch, [{'frame': _SKIP_FRAME}])
    _match, gs = _attach_match(test_context, monkeypatch)
    host = _HostOp(test_context)
    host.last_screenshot = ctrl.current_frame
    executor = PrepActionExecutor(host, test_context)

    executor.execute(CwActionStartBattleParam())

    expected = _expected_battle_center(test_context)
    assert executor.last_launch_ok is True
    assert ctrl.recorded_mouse_moves == [expected]
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [expected]
    decl = executor.last_round_result.data
    assert decl is not None and decl.trigger == 'battle_skip'
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert row['op'] == 'CwActionStartBattleParam'
    assert row['detail'] == '出战已点击'
    assert row['screen'] == '货币战争-备战'
    assert row.get('skip_substate') is True


def test_direct_env_none_reads_skip_card_from_game_state(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """env=None 直调按对局状态「免战牌」在场与余量判(免战牌只在普通战斗节点
    把出战钮换成跳过,所以还要当前节点是战斗节点):
    - 免战牌在场且余量 > 0、当前节点是战斗节点 → battle_skip、回执带
      skip_substate=True、余量递减;
    - 免战牌不在账 → battle_resolve、回执不带 skip_substate 且 detail 带「免战状态未读到」;
    - 免战牌在账但余量 0 → battle_resolve、回执不带 skip_substate、detail 为「出战已点击」;
    - 免战牌在场且余量 > 0、但当前节点不是战斗节点 → battle_resolve、回执不带
      skip_substate、余量不减。"""
    spec = STRATEGY_EFFECTS['免战牌']
    expected = _expected_battle_center(test_context)
    obs = ChannelSig(family='obs', actor='test')

    # 1) 在场且有余量,战斗节点
    ctrl1 = _make_controller(test_context, monkeypatch)
    _m1, gs1 = _attach_match(test_context, monkeypatch)
    entry = gs1.effects.register_strategy(spec, (1, 1))
    gs1.observe(gs1.node, NodeKey(kind='battle'), sig=obs)
    before_uses = entry.remaining_uses
    assert before_uses is not None and before_uses > 0
    op1 = CwActionStartBattleOp(test_context, CwActionStartBattleParam.from_dict({}),
                                env=None)
    with fast_sleep(op1) as skipped1:
        res1 = op1.run()
    assert res1.is_success
    assert [(int(p.x), int(p.y)) for p in ctrl1.recorded_clicks] == [expected]
    assert skipped1[-1] == op1.terminal_wait   # 直调点完自己等满终结等待
    assert res1.data is not None and res1.data.trigger == 'battle_skip'
    assert entry.remaining_uses == before_uses - 1
    r1 = list(gs1.receipts.value or [])
    assert len(r1) == 1 and r1[0].get('skip_substate') is True
    assert r1[0]['detail'] == '出战已点击'

    # 2) 不在账
    ctrl2 = _make_controller(test_context, monkeypatch)
    _m2, gs2 = _attach_match(test_context, monkeypatch)
    op2 = CwActionStartBattleOp(test_context, CwActionStartBattleParam(), env=None)
    with fast_sleep(op2):
        res2 = op2.run()
    assert res2.is_success
    assert [(int(p.x), int(p.y)) for p in ctrl2.recorded_clicks] == [expected]
    assert res2.data is not None and res2.data.trigger == 'battle_resolve'
    assert '免战状态未读到' in (res2.status or '')
    r2 = list(gs2.receipts.value or [])
    assert len(r2) == 1 and 'skip_substate' not in r2[0]
    assert '免战状态未读到' in r2[0]['detail']

    # 3) 在账但余量已耗尽
    _make_controller(test_context, monkeypatch)
    _m3, gs3 = _attach_match(test_context, monkeypatch)
    exhausted = gs3.effects.register_strategy(spec, (1, 1))
    exhausted.remaining_uses = 0
    op3 = CwActionStartBattleOp(test_context, CwActionStartBattleParam(), env=None)
    with fast_sleep(op3):
        res3 = op3.run()
    assert res3.is_success
    assert res3.data is not None and res3.data.trigger == 'battle_resolve'
    assert res3.status == '出战已点击'
    r3 = list(gs3.receipts.value or [])
    assert len(r3) == 1 and 'skip_substate' not in r3[0]

    # 4) 在场且有余量,但当前节点不是战斗节点(按钮仍是出战,免战牌用不掉)
    _ctrl4, gs4 = _attach_match(test_context, monkeypatch)
    entry4 = gs4.effects.register_strategy(spec, (1, 1))
    gs4.observe(gs4.node, NodeKey(kind='encounter'), sig=obs)
    op4 = CwActionStartBattleOp(test_context, CwActionStartBattleParam(), env=None)
    with fast_sleep(op4):
        res4 = op4.run()
    assert res4.is_success
    assert res4.data is not None and res4.data.trigger == 'battle_resolve'
    assert entry4.remaining_uses == before_uses
    r4 = list(gs4.receipts.value or [])
    assert len(r4) == 1 and 'skip_substate' not in r4[0]


def test_direct_call_on_shop_screen_fails_with_reason_without_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """直调时对局状态当前画面是「货币战争-备战-开商店」(商店面板开着,点出战
    只会收起面板):带原因失败,零点击、不上报(节点不推进)、零回执。"""
    ctrl = _make_controller(test_context, monkeypatch)
    _match, gs = _attach_match(test_context, monkeypatch)
    gs.observe(gs.current_screen, '货币战争-备战-开商店',
               sig=ChannelSig(family='obs', actor='test'))
    op = CwActionStartBattleOp(test_context, CwActionStartBattleParam(), env=None)

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success
    assert '商店面板开着' in (result.status or '')
    assert result.data is None
    assert ctrl.recorded_clicks == []
    assert ctrl.recorded_mouse_moves == []
    assert list(gs.receipts.value or []) == []


def test_bot_path_op_does_not_sleep_terminal_wait(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """终结等待的归属:直调时 op 自己等;bot 路径(执行环境在场)op 不等——
    这段等待由执行器在 op 返回以后承担,op 里再等一次就是双倍等待。"""
    ctrl = _make_controller(test_context, monkeypatch)
    match, _gs = _attach_match(test_context, monkeypatch)
    env = PrepExecEnv(op=_HostOp(test_context), match=match, config=None,
                      executor=None)
    op = CwActionStartBattleOp(test_context, CwActionStartBattleParam(), env=env)

    with fast_sleep(op) as skipped:
        result = op.run()

    assert result.is_success
    assert len(ctrl.recorded_clicks) == 1
    assert op.terminal_wait not in skipped


def test_zero_screenshot_zero_find_on_run(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """零截图零查找契约:把 screenshot 与 round_by_find_* 打成抛异常桩后,
    直调 op.run() 不抛异常、点击落在「按钮-出战」中心。"""
    ctrl = _make_controller(test_context, monkeypatch)
    _attach_match(test_context, monkeypatch)

    def _forbid(*_a, **_k):
        raise AssertionError('动作 op 不得截图或找按钮')

    monkeypatch.setattr(SrOperation, 'screenshot', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid)
    env = PrepExecEnv(op=_HostOp(test_context), match=test_context.cw_match,
                      config=None, executor=None, skip_substate=False)
    op = CwActionStartBattleOp(test_context, CwActionStartBattleParam(), env=env)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [
        _expected_battle_center(test_context)]


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口检查先于点击失败,零点击零上报。"""
    ctrl = _make_controller(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    op = CwActionStartBattleOp(test_context, CwActionStartBattleParam(), env=None)
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []
    assert ctrl.recorded_mouse_moves == []


def test_popup_frame_clicks_battle_only_no_settle(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """出战点击后弹窗帧弹出(未达上限警告在场)→ op 只点出战、零弹窗区点击、
    直接返回(零收尾:op 内无弹窗识别/勾选/确认)。"""
    _require_screens(test_context, _PREP_FRAME, _POPUP_DEPLOY_FRAME)
    ctrl = _make_controller(test_context, monkeypatch, [
        {'frame': _PREP_FRAME,
         'exit': ('on_click_in', _PREP_FRAME[0], '按钮-出战')},
        {'frame': _POPUP_DEPLOY_FRAME},
    ])
    match, _gs = _attach_match(test_context, monkeypatch)
    host = _HostOp(test_context)
    env = PrepExecEnv(op=host, match=match, config=None,
                      executor=PrepActionExecutor(host, test_context))
    op = _WatchedStartBattle(test_context, CwActionStartBattleParam(), env=env)
    op._init_watchdog()  # type: ignore[attr-defined]
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert result.success, f'出战点击应终结返回,实际 {result.status}'
    assert ctrl.click_hit_area(_PREP_FRAME[0], '按钮-出战')
    assert len(ctrl.recorded_clicks) == 1
    assert ctrl.phase_idx == 1
    assert not ctrl.click_hit_area(_POPUP_DEPLOY_FRAME[0], '按钮-确认')
    assert not ctrl.click_hit_area(_POPUP_DEPLOY_FRAME[0], '勾选-本局不再提示')


def _run_popup_main_path(test_context: SrTestContext,
                         monkeypatch: pytest.MonkeyPatch,
                         popup_frame: tuple[str, str],
                         confirm_area: str,
                         dispatch_screen: str,
                         tmp_path) -> tuple[_ClickRecordingController,
                                            object, object]:
    """弹窗主路径剧本(loop 镜像锚,分派层直调形态):出战点击返回 → 下一帧
    弹窗帧 → 阶段一身份分发接住弹窗 op → 确认 → 交回。"""
    ctrl = _make_controller(test_context, monkeypatch, [
        {'frame': _PREP_FRAME,
         'exit': ('on_click_in', _PREP_FRAME[0], '按钮-出战')},
        {'frame': popup_frame,
         'exit': ('on_click_in', popup_frame[0], confirm_area)},
        {'frame': _PREP_FRAME},
    ])
    match, _gs = _attach_match(test_context, monkeypatch)
    host = _HostOp(test_context)
    env = PrepExecEnv(op=host, match=match, config=None,
                      executor=PrepActionExecutor(host, test_context))
    op = _WatchedStartBattle(test_context, CwActionStartBattleParam(), env=env)
    op._init_watchdog()  # type: ignore[attr-defined]
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            start_result = op.execute()
        assert start_result.success
        assert ctrl.phase_idx == 1

        monkeypatch.setattr(
            'sr_od.application.currency_war.operations.cw_loop.'
            'save_decision_frame', lambda *a, **k: None)
        monkeypatch.setattr(
            'sr_od.application.currency_war.operations.decision_frame_hooks.'
            'get_project_root', lambda: tmp_path)
        monkeypatch.setattr(
            'sr_od.application.currency_war.operations.cw_screen.'
            'cw_screen_deploy_not_full.time', _NoSleepTime(time))
        monkeypatch.setattr(
            'sr_od.application.currency_war.operations.cw_screen.'
            '_overlay_confirm.time', _NoSleepTime(time))
        loop_shell = CwLoop.__new__(CwLoop)
        loop_shell.ctx = test_context
        loop_shell.last_screenshot = None
        with fast_sleep(loop_shell):
            dispatch_result = loop_shell._dispatch_identity_screen(
                dispatch_screen, ctrl.current_frame)
    finally:
        reset_running_state(test_context, op)
    return ctrl, start_result, dispatch_result


def test_popup_main_path_deploy_not_full(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """未达上限警告形态:出战点击返回 → 下一帧弹窗帧 → 阶段一身份分发接住
    弹窗 op → 勾选 + 确认 → 交回主循环。"""
    _require_screens(test_context, _PREP_FRAME, _POPUP_DEPLOY_FRAME)
    ctrl, _start_result, dispatch_result = _run_popup_main_path(
        test_context, monkeypatch, _POPUP_DEPLOY_FRAME,
        confirm_area='按钮-确认', dispatch_screen='货币战争-未达上限警告',
        tmp_path=tmp_path)

    assert ctrl.click_hit_area(_POPUP_DEPLOY_FRAME[0], '按钮-确认')
    assert ctrl.phase_idx == 2
    assert dispatch_result.result == OperationRoundResultEnum.WAIT


def test_popup_main_path_no_front_hint(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """前台无角色形态:出战点击返回 → 下一帧弹窗帧 → 阶段一身份分发接住
    弹窗 op → 确认 → 交回主循环。"""
    _require_screens(test_context, _PREP_FRAME, _POPUP_NO_FRONT_FRAME)
    ctrl, _start_result, dispatch_result = _run_popup_main_path(
        test_context, monkeypatch, _POPUP_NO_FRONT_FRAME,
        confirm_area='按钮-确认', dispatch_screen='货币战争-提示-前台无角色',
        tmp_path=tmp_path)

    assert ctrl.click_hit_area(_POPUP_NO_FRONT_FRAME[0], '按钮-确认')
    assert ctrl.phase_idx == 2
    assert dispatch_result.result == OperationRoundResultEnum.WAIT
