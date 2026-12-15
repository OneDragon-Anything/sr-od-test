"""DivUniFightEnemy(差分宇宙找敌人打一场)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
(楼层类型 / 怪物上方等级 / 标题-选择祝福),攻击与走路走假控制器动作记录。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-14.md):
- 起点只认对局探索(标志线上时好时坏,给 3 轮重试),其它画面有界失败;
- 追踪条在:走一步、攻击一次;连续 8 步没打中按扫描序列转镜头(30 度一步);
- 追踪条不在:按扫描序列转镜头,转满一圈(12 步)失败「转了一圈没发现敌人」;
- 进战斗看正面信号:敌方/我方行动中标识或祝福标题任一在,一轮直接判进战斗
  (攻击后等 1.5 秒截图可能已过转场,不能在战斗画面里接着走);原有的
  「连续 2 轮认不出楼层类型 = 进了战斗」保留,管转场那段时间;
- 进战斗后等打完 → 见祝福页调子 op DivUniClaimBless → 回对局探索,
  收尾按追踪条判「附近没有敌人了」。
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

from sr_od.application.div_uni.operations.run.div_uni_fight_enemy import (
    DivUniFightEnemy,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    scan_turn_angle,
)

_EXPLORE_ENEMY: tuple[str, str] = ('差分宇宙-探索', '默认')
_EXPLORE_CLEAR: tuple[str, str] = ('差分宇宙-探索', '战后')
_BATTLE: tuple[str, str] = ('差分宇宙-战斗', '自动战斗中')
_BLESS_UNSELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')
_BLESS_SELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-已选')
_OTHER: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')


class _WatchedDivUniFightEnemy(WatchdogOperationMixin, DivUniFightEnemy):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 160

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniFightEnemy.__init__(self, ctx, bless_slot=2)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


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


def test_wrong_start_screen_fails_bounded(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点不是对局探索:重试预算内再认 3 轮仍认不出,有界失败,不动不攻击。"""
    _require_screens(test_context, [_OTHER])
    fixture_controller.set_phases([{'frame': _OTHER}])
    op = _WatchedDivUniFightEnemy(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点不对' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert fixture_controller.recorded_moves == [], (
        f'起点不对不应走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.attack_count == 0, '起点不对不应攻击'
    assert fixture_controller.recorded_turns == [], (
        f'起点不对不应转镜头:{fixture_controller.recorded_turns}')


def test_walk_attack_then_battle_bless_back_to_explore(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """追踪条在:走一步攻击一次 → 画面连续 2 轮离开对局探索 = 打中进战斗
    → 等打完见祝福页调子 op 选完 → 回对局探索,以「附近没有敌人了」成功收场。
    剧本攻击后直接停在祝福页:「离开探索」在实机靠进战斗的 1~2 秒转场帧成立,
    战斗稳定帧仍带着对局探索的「楼层类型」HUD,存档样本图截不到转场帧(交付
    报告实机核对项),这里按设计前提模拟转场后已到祝福页。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _BLESS_SELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 攻击 = 对画面中心发一次 click,落进中心矩形即推进到祝福页(战斗过场略)
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', [950, 530, 970, 550])},
        {'frame': _BLESS_UNSELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-2')},
        {'frame': _BLESS_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniFightEnemy(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 主断言:开打前走过一步、攻击过一次;战后祝福由子 op 选完(点卡+点确认);
    # 收场状态写明附近没有敌人
    assert fixture_controller.recorded_moves[:1] == [('w', DivUniFightEnemy.WALK_STEP_SECONDS)], (
        f'开打前应先往前走一步:{fixture_controller.recorded_moves}')
    assert fixture_controller.attack_count >= 1, '应发起过攻击'
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '祝福卡-2'), (
        '子 op 未点祝福卡(战后祝福没选)')
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '按钮-确认'), (
        '子 op 未点确认')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'打完一场应成功:status={result.status!r}'
    assert result.status == DivUniFightEnemy.STATUS_NO_ENEMY, (
        f'收场状态应为「附近没有敌人了」:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'全程不应按交互键:{fixture_controller.recorded_btn_taps}')


def test_scan_full_circle_fails_when_no_enemy(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """追踪条不在:按扫描序列转镜头找,转满一圈(12 步)失败「转了一圈没发现
    敌人」,全程不走路不攻击。"""
    _require_screens(test_context, [_EXPLORE_CLEAR])
    fixture_controller.set_phases([{'frame': _EXPLORE_CLEAR}])
    op = _WatchedDivUniFightEnemy(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'转一圈没发现敌人应失败:status={result.status!r}'
    assert '转了一圈没发现敌人' in (result.status or ''), (
        f'失败状态应写明转了一圈:status={result.status!r}')
    assert fixture_controller.recorded_turns == [
        scan_turn_angle(step) for step in range(1, DivUniFightEnemy.MAX_SCAN_STEPS + 1)
    ], f'应按扫描序列转满 {DivUniFightEnemy.MAX_SCAN_STEPS} 步:{fixture_controller.recorded_turns}'
    assert fixture_controller.recorded_moves == [], (
        f'没敌人时不应走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.attack_count == 0, '没敌人时不应攻击'


def test_walk_steps_then_scan_turn_when_hits_miss(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """追踪条一直在但打不中:先连续走够 8 步并攻击,之后按扫描序列转镜头;
    总轮数封顶有界失败(不无限打)。"""
    _require_screens(test_context, [_EXPLORE_ENEMY])
    fixture_controller.set_phases([{'frame': _EXPLORE_ENEMY}])
    op = _WatchedDivUniFightEnemy(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 前 8 步:走+攻击;第 9 步才转镜头(扫描序列第一步 +30 度)
    assert fixture_controller.attack_count >= DivUniFightEnemy.MAX_WALK_NO_HIT_STEPS, (
        f'转镜头前应先走够 {DivUniFightEnemy.MAX_WALK_NO_HIT_STEPS} 步并攻击:'
        f'attack_count={fixture_controller.attack_count}')
    assert len(fixture_controller.recorded_turns) >= 1, '走够步数后应转镜头扫描'
    assert fixture_controller.recorded_turns[0] == scan_turn_angle(1), (
        f'扫描第一步应为 +30 度:{fixture_controller.recorded_turns[0]}')
    assert not result.success, f'一直打不中应有界失败:status={result.status!r}'
    assert '靠近敌人超时' in (result.status or ''), (
        f'应以总轮数封顶收场:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniFightEnemy.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_battle_frame_positive_signal_enters_wait(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """攻击后落在战斗稳定帧:右下角「敌方行动中」一认出就直接判进战斗,
    不再走路、攻击、转镜头(这张帧上楼层类型已不在,也不会等两轮漏认);
    战斗帧停留一轮后画面切到战后探索,等打完判回探索、收尾「附近没有敌人了」。"""
    frames = [_EXPLORE_ENEMY, _BATTLE, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 攻击 = 对画面中心发一次 click,落进中心矩形即推进到战斗帧
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', [950, 530, 970, 550])},
        # 战斗帧经历等打完 1 轮截图后推进(on_polls 第 2 次截图返回旧帧并推进)
        {'frame': _BATTLE, 'exit': ('on_polls', 2)},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniFightEnemy(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 主断言:打中后只攻击过一次、只走过攻击前那一步,战斗画面里零动作;
    # 等打完判回探索后按「附近没有敌人」成功收场
    assert fixture_controller.attack_count == 1, (
        f'进战斗后不应再攻击:attack_count={fixture_controller.attack_count}')
    assert fixture_controller.recorded_moves == [
        ('w', DivUniFightEnemy.WALK_STEP_SECONDS)], (
        f'进战斗后不应再走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'进战斗后不应转镜头扫描:{fixture_controller.recorded_turns}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'全程不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'正面信号判进战斗应走到收场:status={result.status!r}'
    assert result.status == DivUniFightEnemy.STATUS_NO_ENEMY, (
        f'收场状态应为「附近没有敌人了」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniFightEnemy.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_bless_page_positive_signal_claims_bless(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """攻击后直接落在祝福页(战斗秒结束):标题「选择祝福」正面信号一轮
    判进战斗,交给等打完调子 op 领完祝福(点卡+点确认),回对局探索收场。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _BLESS_SELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', [950, 530, 970, 550])},
        {'frame': _BLESS_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-2')},
        {'frame': _BLESS_SELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniFightEnemy(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 主断言:攻击后零多余动作,祝福由子 op 领完,回探索成功收场
    assert fixture_controller.attack_count == 1, (
        f'应只攻击过一次:attack_count={fixture_controller.attack_count}')
    assert fixture_controller.recorded_moves == [
        ('w', DivUniFightEnemy.WALK_STEP_SECONDS)], (
        f'开打后不应再走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_turns == [], (
        f'不应转镜头扫描:{fixture_controller.recorded_turns}')
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '祝福卡-2'), (
        '子 op 未点祝福卡')
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '按钮-确认'), (
        '子 op 未点确认')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'祝福页正面信号应走到收场:status={result.status!r}'
    assert result.status == DivUniFightEnemy.STATUS_NO_ENEMY, (
        f'收场状态应为「附近没有敌人了」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniFightEnemy.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
