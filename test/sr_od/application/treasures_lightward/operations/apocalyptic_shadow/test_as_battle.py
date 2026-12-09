"""TlAsBattleOp(末日幻影)流程测试(fixture 剧本,不连真游戏;施放秘技子 op 打桩)。

锁行为(出处 = battle.py「战斗循环」节点在节点画面待命面板上的两支):
- 已施秘技后的开战 = 前进 2 秒 + 框架标准开战(不带 Alt 的普通左键点击画面中心)。
  按住 Alt 的点击是「显示光标状态下」的点击,游戏不把它当成场外攻击——实机上队伍
  站进首领脚下的红圈也开不了战,操作单元每一轮都重复同样的点击、一直空转;
- 待命面板上发起攻击到上限还没进战斗 → 操作单元失败,失败消息写明攻击次数和停住的面板;
  上限按节点计,进下一个节点时清零。

待命帧用的是混沌回忆的存档帧:节点画面档三个玩法共用,末日幻影自己的待命帧测试仓里没有。
"""
from __future__ import annotations

from types import MethodType

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.treasures_lightward.obs.tl_team_common import (
    get_area_center_point,
)
from sr_od.application.treasures_lightward.operations.apocalyptic_shadow.battle import (
    TlAsBattleOp,
)
from sr_od.context.sr_pc_controller import SrPcController
from sr_od.operations.technique import UseTechnique

_RESULT_SCREEN = '末日幻影-节点结算'
_STANDBY_FRAME = ('忘却之庭-节点画面', '待命态')
# 末日幻影节点一打完的结算页:有「前往节点二」,没有「返回末日幻影」
_NODE1_RESULT_FRAME = (_RESULT_SCREEN, '节点结算-退出按钮')
_FINAL_RESULT_FRAME = (_RESULT_SCREEN, '最终结算')
_NEXT_NODE_AREA = '按钮-前往节点二'
_BACK_AREA = '按钮-返回末日幻影'
_ATTACK_LIMIT = 4  #: 设计定的发起攻击次数上限。故意写死、不从被测代码的常量取:常量被改时上限用例要变红
_SCREEN_CENTER = (960, 540)  # 1920×1080 的画面中心,框架 initiate_attack 的点击位


class _WatchedAsBattle(WatchdogOperationMixin, TlAsBattleOp):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。

    走真实构造函数,构造后关掉「检测游戏窗口」前置链。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx: SrTestContext) -> None:
        TlAsBattleOp.__init__(self, ctx)
        self.need_check_game_win = False


@pytest.fixture()
def fixture_controller(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> FixtureController:
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(ctrl, 'mouse_move', lambda pos: None, raising=False)
    return ctrl


def _run_execute(test_context: SrTestContext, op: object) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _spy_click(
    ctrl: FixtureController, monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[int, int, bool, int]]:
    """包装 ctrl.click,记下每次点击的 (x, y, 是否带 Alt, 点击时剧本走到第几帧)。
    帧号是剧本 phases 的下标(0 基),点击当时现读。"""
    clicks: list[tuple[int, int, bool, int]] = []
    real_click = ctrl.click

    def _spy(pos=None, press_time=0, pc_alt=False, gamepad_key=None):
        if pos is not None:
            clicks.append((int(pos.x), int(pos.y), bool(pc_alt), ctrl.phase_idx))
        return real_click(pos=pos, press_time=press_time, pc_alt=pc_alt,
                          gamepad_key=gamepad_key)

    monkeypatch.setattr(ctrl, 'click', _spy)
    return clicks


def _stub_move(ctrl: FixtureController, monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """假控制器没有前进(真控制器 SrPcController 才有):补一个只记时长的,
    记下每次按住前进键多少秒。"""
    moves: list[float] = []

    def _move(direction, press_time=0, run=False) -> None:
        moves.append(press_time)

    monkeypatch.setattr(ctrl, 'move', _move, raising=False)
    return moves


def _use_real_initiate_attack(
    ctrl: FixtureController, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """让假控制器用真控制器的开战动作。假控制器没有 initiate_attack(真控制器
    SrPcController 才有);真动作就是不带 Alt 点画面中心,这一下落到假控制器的
    click 上被记下来,用例按记下的点击断言。"""
    monkeypatch.setattr(
        ctrl, 'initiate_attack',
        MethodType(SrPcController.initiate_attack, ctrl), raising=False)


def _stub_technique(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """把施放秘技子 op 换成桩:记下它被调用时剧本走到第几帧(phases 的下标,0 基,
    调用当时现读),不点任何东西。"""
    tech_phases: list[int] = []

    def fake_execute(self) -> OperationResult:
        tech_phases.append(self.ctx.controller.phase_idx)
        return OperationResult(True, '测试桩:已施放秘技')

    monkeypatch.setattr(UseTechnique, 'execute', fake_execute)
    return tech_phases


def test_attack_is_plain_click_at_screen_center(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """已施秘技后的开战:施放秘技那一轮和开战那一轮各前进 2 秒;开战是点画面中心的
    普通左键点击,不带 Alt。全程只有两下点击:开战这一下,和最终结算页点「返回末日幻影」。
    开战这一下若变回按住 Alt 的点击,本用例变红——实机上开不了战的正是那种点击。"""
    _require_screens(test_context, [_STANDBY_FRAME, _FINAL_RESULT_FRAME])
    fixture_controller.set_phases([
        # 节点画面待命:施放秘技(桩,不点击)→ 攻击那一下点击后进战斗 → 打完出最终结算页
        {'frame': _STANDBY_FRAME, 'exit': ('on_action',)},
        {'frame': _FINAL_RESULT_FRAME},
    ])
    clicks = _spy_click(fixture_controller, monkeypatch)
    moves = _stub_move(fixture_controller, monkeypatch)
    _use_real_initiate_attack(fixture_controller, monkeypatch)
    tech_phases = _stub_technique(monkeypatch)
    op = _WatchedAsBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    back_center = get_area_center_point(test_context, _RESULT_SCREEN, _BACK_AREA)
    assert result.success and result.status == TlAsBattleOp.STATUS_DONE, (
        f'攻击后应进战斗并走到最终结算页:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} clicks={clicks}')
    assert tech_phases == [0], f'待命帧上应先施放一次秘技再开战:{tech_phases}'
    assert moves == [2, 2], f'施放秘技、开战两轮都应前进 2 秒:{moves}'
    assert clicks == [
        (_SCREEN_CENTER[0], _SCREEN_CENTER[1], False, 0),
        (int(back_center.x), int(back_center.y), False, 1),
    ], f'开战应是不带 Alt 的画面中心点击,且全程只有开战和返回两下:{clicks}'


def test_attack_limit_fails_when_battle_never_starts(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """待命面板上发起攻击到上限还没进战斗:操作单元失败,失败消息写明发起了几次攻击、
    停在哪个面板;发满上限那一下之后不再点。上限按节点计:节点一用掉 1 次,进节点二时清零,
    节点二自己能发满上限(不清零的话节点二只剩上限减一次)。
    剧本:节点一待命(攻击一次后进战斗)→ 节点一结算页(点「前往节点二」)→ 节点二待命,
    之后画面一直停在待命。"""
    _require_screens(test_context, [_STANDBY_FRAME, _NODE1_RESULT_FRAME])
    limit = _ATTACK_LIMIT
    fixture_controller.set_phases([
        {'frame': _STANDBY_FRAME, 'exit': ('on_action',)},
        {'frame': _NODE1_RESULT_FRAME,
         'exit': ('on_click_in', _RESULT_SCREEN, _NEXT_NODE_AREA)},
        {'frame': _STANDBY_FRAME},
    ])
    clicks = _spy_click(fixture_controller, monkeypatch)
    _stub_move(fixture_controller, monkeypatch)
    _use_real_initiate_attack(fixture_controller, monkeypatch)
    tech_phases = _stub_technique(monkeypatch)
    op = _WatchedAsBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    # 节点一、节点二的待命帧上只有开战那一下点击(施放秘技是桩,不点击)
    node1_attacks = [c for c in clicks if c[3] == 0]
    node2_attacks = [c for c in clicks if c[3] == 2]
    assert not result.success, (
        f'节点二一直没进战斗应转失败,实际 success=True status={result.status!r}')
    assert f'发起了 {limit} 次攻击' in (result.status or ''), (
        f'失败消息应写明发起了几次攻击:{result.status!r}')
    assert '面板-查看详情' in (result.status or ''), (
        f'失败消息应写明画面停在哪个面板:{result.status!r}')
    assert len(node2_attacks) == limit, (
        f'节点二应发满 {limit} 次攻击即停,不再点第 {limit + 1} 下:{clicks}')
    assert len(node1_attacks) == 1 and tech_phases == [0, 2], (
        f'节点一只用掉 1 次攻击、每个节点各施放一次秘技:'
        f'node1_attacks={node1_attacks} tech_phases={tech_phases}')
