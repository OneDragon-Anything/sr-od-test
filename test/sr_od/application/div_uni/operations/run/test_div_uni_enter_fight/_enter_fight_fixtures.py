"""DivUniEnterFight(差分宇宙打完眼前的战斗)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),画面判定走真实
识别(is_in_explore / is_in_battle / 各战后标题),认攻击框、战后子 op、秘技
点读数打桩;墙钟计时(刚按过 2 秒、连续没有攻击框 2 秒)用前进时钟快进,
fast_sleep 抽掉轮间等待后墙钟不走,生产秒值(2 秒)不变。

锁的设计约定:
- 判定节点「进入战斗」每轮看一次画面:在对局探索认攻击框,有框(不是刚按过)
  按框打;不在对局探索交战后处理;第一次进起点、认不出战斗或战后标志、且
  调用方没带 caller_saw_battle 时连等 10 轮失败并带认出的画面名,带了参数
  或第二次以后进起点都直接交战后处理只等;
- 按过秘技或攻击:2 秒内只等(秘技演出期间标记不画);之后没有框也接着点
  攻击(盲打:原地、只点攻击不按秘技),连续 2 秒没有框才收场——按过键交
  STATUS_FINISHED,没按过键(起点一直没框)交 STATUS_NO_ENEMY、一次攻击
  都不点;
- 打空:按过 2 秒后框还在按键位置(MISSED_BOX_PX 以内)就是没打中——秘技
  打空退回攻击(下一击不按秘技),攻击打空失败 STATUS_MISSED;框挪了位置
  (标记换目标)不算没打中,回攻击接着打;盲打没有框,不进这个判定;
- 战后处理:战斗失败页失败;说明弹窗点空白关掉;祝福/方程/奇物页交子 op,
  子 op 报起点不对(STATUS_WRONG_START)时当「画面还在切换」再看一轮;
  认不出的画面只等,轮数封顶(MAX_WAIT_ROUNDS)才失败,状态带最后认出的
  画面名;回到对局探索交回判定节点;
- 秘技先按、秘技点读错按 0 退回攻击、秘技点不足弹出的补点窗口按「只用
  奇巧零食」开关处理:开着吃奇巧零食(点「奇巧零食」和「确认」),关着
  只点「取消」;窗口关掉后下一扇重新选零食,已吃个数整场接着算;
- 看到的战斗场数记在 fights_started:头一回看到战斗画面或战后页面记一场,
  一场出两页祝福也只记一场;起点就在战后页面(上一场还没收尾)也算一场;
  攻击没打中、没进战斗画面的一场不记。
"""


from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import sr_od.application.div_uni.operations.run.div_uni_enter_fight as fight_mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import AttackBox

_EXPLORE_ENEMY: tuple[str, str] = ('差分宇宙-探索', '默认')

_EXPLORE_CLEAR: tuple[str, str] = ('差分宇宙-探索', '战后')

_BLESS_UNSELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')

_BATTLE_AUTO: tuple[str, str] = ('差分宇宙-战斗', '自动战斗中')

_ATTACK_CENTER: list[int] = [950, 530, 970, 550]


def _box(cx: int, cy: int) -> AttackBox:
    """构造中心在 (cx, cy) 的整框攻击框(假认框函数用,坐标都在画面内)。"""
    return AttackBox(x1=cx - 30, y1=cy - 30, x2=cx + 30, y2=cy + 30,
                     cx=cx, cy=cy, score=0.9,
                     category='界面提示可攻击', at_edge=False)


class _WatchedDivUniEnterFight(WatchdogOperationMixin, DivUniEnterFight):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 160

    def __init__(self, ctx: SrTestContext, **kwargs) -> None:
        DivUniEnterFight.__init__(self, ctx, **kwargs)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


class _StubBoxFinder:
    """认框函数替身:按剧本逐次给框,条目用尽后重复最后一条。

    画面的推进全靠剧本 phase 的退出条件(攻击点击 / 秘技按键 / 轮次截图),
    假认框函数不推进画面。
    """

    def __init__(self, script: list[list[AttackBox]]) -> None:
        self.script: list[list[AttackBox]] = script
        self.calls: list[list[AttackBox]] = []

    def find_attack_boxes(self, ctx, screen, screenshot_time: float,
                          ignore: tuple[tuple[int, int], ...] = ()) -> list[AttackBox]:
        idx = min(len(self.calls), len(self.script) - 1)
        boxes = self.script[idx]
        self.calls.append(list(boxes))
        return list(boxes)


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


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _stub_box_finder(monkeypatch: pytest.MonkeyPatch,
                     script: list[list[AttackBox]]) -> _StubBoxFinder:
    finder = _StubBoxFinder(script)
    monkeypatch.setattr(fight_mod, 'find_attack_boxes', finder.find_attack_boxes)
    return finder


def _stub_sub_op(monkeypatch: pytest.MonkeyPatch, attr_name: str,
                 record: list[dict], ctrl: FixtureController,
                 success: bool = True) -> None:
    """战后子 op 打桩:记录构造参数,execute 推进剧本画面并返回固定结果。"""

    class _StubSubOp:
        def __init__(self, ctx, **kwargs) -> None:
            record.append(dict(kwargs))

        def execute(self) -> OperationResult:
            if success:
                ctrl._advance_phase()
            return OperationResult(success=success, status='已完成' if success else '子 op 失败')

    monkeypatch.setattr(fight_mod, attr_name, _StubSubOp)


def _stub_technique_points(monkeypatch: pytest.MonkeyPatch, value: int | None) -> None:
    """秘技点读数打桩:每次读返回同一值。"""
    monkeypatch.setattr(fight_mod, 'get_technique_point', lambda ctx, screen: value)


class _AdvancingTime:
    """测试时钟:每次 ``time()`` 前进一步。

    fast_sleep 把轮间等待抽掉后,每轮耗时趋近 0,「刚按过 2 秒」「连续 2 秒
    没有攻击框」这类墙钟计时永远走不完;把被测模块的 ``time`` 换成本替身,
    让计时按调用次数确定地走完,生产秒值(2 秒)不动。步长 0.5 秒:判定节点
    每轮调一次 ``time()``、攻击节点每轮调一次,一轮 0.5 秒贴近生产节奏
    (判定轮间等待 0.5 秒),2 秒的窗口对应 4 个计时点。
    fast_sleep 保存/还原模块 ``time`` 时拿到的是本替身,两层互不冲突。
    """

    def __init__(self, real_module, step_seconds: float) -> None:
        self._real = real_module
        self._step = step_seconds
        self._now: float = real_module.time()

    def sleep(self, seconds: float) -> None:
        self._now += seconds

    def time(self) -> float:
        self._now += self._step
        return self._now

    def __getattr__(self, name):
        return getattr(self._real, name)


def _install_advancing_time(monkeypatch: pytest.MonkeyPatch, step_seconds: float = 0.5) -> None:
    import time as time_module
    clock = _AdvancingTime(time_module, step_seconds)
    monkeypatch.setattr(fight_mod, 'time', clock)
    # 运行时长(不含暂停)走同一个测试时钟;生产取框架的 operation_usage_time
    monkeypatch.setattr(DivUniEnterFight, '_now', lambda self: clock.time())


def _stub_technique_press(monkeypatch: pytest.MonkeyPatch,
                          test_context: SrTestContext,
                          ctrl: FixtureController,
                          tech_taps: list[int]) -> None:
    """秘技按键打桩:记录一次按键,并走技能键让 on_key 剧本能推进。"""

    def fake_use_technique() -> bool:
        tech_taps.append(1)
        ctrl.btn_tap(test_context.game_config.key_technique)
        return True

    monkeypatch.setattr(ctrl, 'use_technique', fake_use_technique, raising=False)
