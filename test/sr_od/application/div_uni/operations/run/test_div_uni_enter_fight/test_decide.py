from __future__ import annotations

import time

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController
from test.sr_od.application.div_uni.operations.run.test_div_uni_enter_fight._enter_fight_fixtures import (
    _ATTACK_CENTER,
    _BATTLE_AUTO,
    _BLESS_UNSELECTED,
    _EXPLORE_CLEAR,
    _EXPLORE_ENEMY,
    _box,
    _install_advancing_time,
    _require_screens,
    _run_execute,
    _stub_box_finder,
    _stub_sub_op,
    _stub_technique_points,
    _stub_technique_press,
    _WatchedDivUniEnterFight,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_enter_fight._enter_fight_fixtures import (
    fixture_controller as fixture_controller,
)

from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)

_EVENT_DIALOG: tuple[str, str] = ('差分宇宙-事件对话', '对话中')

_ULTIMATE_ANIM: tuple[str, str] = ('差分宇宙-战斗', '战斗中-终结技全屏动画')


def test_attack_then_bless_then_no_enemy_success(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按攻击 → 战斗画面 → 祝福页 → 回对局探索 → 连续 2 秒没有框才交
    「这一场打完了」:回到对局探索那一轮不交回,之后 2 秒里每轮点一次攻击
    (盲打),最后成功且记一场。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', _ATTACK_CENTER)},
        # 战斗画面停 2 轮截图(判定轮 + 战后轮)后推进到祝福页
        {'frame': _BATTLE_AUTO, 'exit': ('on_polls', 2)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'打完一场应成功:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'按过键的收场状态应为「这一场打完了」:status={result.status!r}')
    # 按框攻击 1 次 + 回对局探索后盲打 2 次;若回到探索那一轮就交回,盲打不会发生
    assert fixture_controller.attack_count == 3, (
        f'回探索后应有盲打攻击:attack_count={fixture_controller.attack_count}')
    assert len(bless_record) == 1, f'祝福应交子 op 选一次:{bless_record}'
    assert bless_record[0] == {}, f'选祝福子 op 应不带选卡参数:{bless_record}'
    assert fixture_controller.recorded_moves == [], (
        f'战斗 op 不走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不开秘技不应按技能键:{fixture_controller.recorded_btn_taps}')
    assert op.fights_started == 1, f'攻击打进一场应记一场:fights_started={op.fights_started}'
    assert fixture_controller.phase_idx == 3, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_technique_kill_bless_page_handled_during_blind(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按秘技把怪打死、没进战斗画面:按键后 2 秒内只等、不盲打;约 2 秒起
    每轮点一次攻击(盲打,没有第二次秘技);祝福页在盲打期间弹出,由本 op
    处理完才交回,记一场,交「这一场打完了」。"""
    _require_screens(test_context, [_EXPLORE_ENEMY])
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        # 秘技后画面还在对局探索(怪被打死),祝福页要再过几秒才弹:
        # 刚按过的 3 轮等待 + 出分支那轮共 4 次截图后推进到祝福页
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_polls', 4)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'盲打期间弹出的祝福页应在本 op 内处理完:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'收场状态应为「这一场打完了」:status={result.status!r}')
    assert tech_taps == [1], f'秘技只应按一次:{tech_taps}'
    assert fixture_controller.attack_count >= 2, (
        f'盲打应点过多次攻击:attack_count={fixture_controller.attack_count}')
    assert len(bless_record) == 1, f'祝福应交子 op 选一次:{bless_record}'
    assert op.fights_started == 1, (
        f'祝福页算战后页面,这一场要记:fights_started={op.fights_started}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_alert_stuck_without_battle_fails_bounded(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """提示框还在原处:按秘技 → 2 秒后同一个框 → 退回按攻击 → 2 秒后还是
    同一个框 → 失败「按了秘技和攻击都没打中」;按键记录是秘技一次、攻击
    一次,不会一直点下去。"""
    _require_screens(test_context, [_EXPLORE_ENEMY])
    _stub_box_finder(monkeypatch, [[_box(600, 500)]])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        {'frame': _EXPLORE_ENEMY},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'框一直在原处应有界失败:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_MISSED, (
        f'失败状态应为「按了秘技和攻击都没打中」:status={result.status!r}')
    assert tech_taps == [1], f'秘技只应按一次(打空退回攻击):{tech_taps}'
    assert fixture_controller.attack_count == 1, (
        f'攻击只应按一次就判失败:attack_count={fixture_controller.attack_count}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_on_bless_page_claims_and_finishes(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点在祝福页(上一场还没收尾):不攻击,直接交战后处理选完一页祝福,
    回对局探索连续 2 秒没有框(没按过键,不盲打)以「附近没有敌人了」收场。"""
    frames = [_BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[]])
    _install_advancing_time(monkeypatch)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'起点在祝福页应正常收尾:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_NO_ENEMY, (
        f'收场状态应为「附近没有敌人了」:status={result.status!r}')
    assert len(bless_record) == 1, f'祝福应交子 op 选一次:{bless_record}'
    assert fixture_controller.attack_count == 0, (
        f'起点在祝福页不应攻击:attack_count={fixture_controller.attack_count}')
    assert op.fights_started == 1, (
        f'起点在祝福页的这一场要记(上一次运行按过攻击就收场了):fights_started={op.fights_started}')
    assert fixture_controller.recorded_moves == [], (
        f'战斗 op 不走路:{fixture_controller.recorded_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_unrelated_start_screen_fails_after_wait(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第一次进起点、画面与战斗 / 战后无关(实机误触发场景:事件对话页):
    等 1 秒再看,连等 10 轮仍认不出失败「起点画面不是战斗或战后页面」,
    状态带认出的画面名,零攻击。"""
    _require_screens(test_context, [_EVENT_DIALOG])
    _stub_box_finder(monkeypatch, [[]])
    fixture_controller.set_phases([{'frame': _EVENT_DIALOG}])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'无关起点应有界失败:status={result.status!r}'
    assert '起点画面不是战斗或战后页面' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert '差分宇宙-事件对话' in (result.status or ''), (
        f'失败状态应带上认出的画面名:status={result.status!r}')
    assert fixture_controller.attack_count == 0, (
        f'无关起点不应攻击:attack_count={fixture_controller.attack_count}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_pressed_then_blind_attack_until_two_seconds_clear(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按过以后没有标记也接着打(盲打),连续 2 秒没有框才收场。三段:
    主段按秘技 → 2 秒内只等 → 之后每轮点一次攻击、不按秘技 → 连续 2 秒
    没有框 → 「这一场打完了」;对照一:盲打期间出了框 → 按框打(走秘技);
    对照二:没按过键(起点在对局探索、一直没有框)→ 一次攻击都不点,
    2 秒后交「附近没有敌人了」。"""
    _require_screens(test_context, [_EXPLORE_ENEMY, _EXPLORE_CLEAR])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)

    # —— 主段:盲打到连续 2 秒没有框收场 ——
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        {'frame': _EXPLORE_ENEMY},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]
    result = _run_execute(test_context, op)
    assert result.success, f'主段应正常收场:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'按过键收场应为「这一场打完了」:status={result.status!r}')
    assert tech_taps == [1], f'秘技只应按一次,盲打不按秘技:{tech_taps}'
    assert fixture_controller.attack_count == 2, (
        f'刚按过的 2 秒里不盲打,之后每轮点一次(2 次):attack_count={fixture_controller.attack_count}')
    assert op.fights_started == 0, (
        f'没进战斗画面也没出战后页面,不记场:fights_started={op.fights_started}')

    # —— 对照一:盲打期间出了框 → 按框打(走秘技) ——
    tech_taps.clear()
    _stub_box_finder(monkeypatch,
                     [[_box(600, 500)], [_box(600, 500)], [], [], [], [],
                      [_box(800, 500)], [_box(800, 500)], []])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        # 第二次秘技不推进画面(phase 无退出条件),走完盲打收场
        {'frame': _EXPLORE_ENEMY},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]
    result = _run_execute(test_context, op)
    assert result.success, f'对照一应正常收场:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'对照一收场应为「这一场打完了」:status={result.status!r}')
    assert tech_taps == [1, 1], f'盲打出的框应再按一次秘技:{tech_taps}'
    assert fixture_controller.attack_count == 3, (
        f'除秘技外应盲打 3 次:attack_count={fixture_controller.attack_count}')

    # —— 对照二:没按过键,一次攻击都不点 ——
    _stub_box_finder(monkeypatch, [[]])
    fixture_controller.set_phases([{'frame': _EXPLORE_CLEAR}])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]
    result = _run_execute(test_context, op)
    assert result.success, f'对照二应正常收场:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_NO_ENEMY, (
        f'没按过键收场应为「附近没有敌人了」:status={result.status!r}')
    assert fixture_controller.attack_count == 0, (
        f'没按过键不应盲打:attack_count={fixture_controller.attack_count}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'对照二不应按任何技能键:{fixture_controller.recorded_btn_taps}')


def test_second_box_after_bless_keeps_fighting(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第一只打掉、标记换到另一只:第一场打完(战斗画面 → 祝福页)回到对局
    探索以后又出框就接着打——两次战斗,秘技按了两次,记两场,最后交
    「这一场打完了」。"""
    frames = [_EXPLORE_ENEMY, _BATTLE_AUTO, _BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    # 调用序:判定(框A) → 攻击(框A) → 回探索三轮(刚按过两轮 + 出分支出框B)
    # → 攻击(框B) → 第二场回探索后无框(盲打不认框,尾部重复空)
    _stub_box_finder(monkeypatch,
                     [[_box(600, 500)], [_box(600, 500)],
                      [_box(800, 500)], [_box(800, 500)], [_box(800, 500)],
                      [_box(800, 500)], []])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        {'frame': _BATTLE_AUTO, 'exit': ('on_polls', 2)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_key', test_context.game_config.key_technique)},
        {'frame': _BATTLE_AUTO, 'exit': ('on_polls', 2)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'两场战斗应都打完:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'收场状态应为「这一场打完了」:status={result.status!r}')
    assert tech_taps == [1, 1], f'标记换到另一只应再按一次秘技:{tech_taps}'
    assert op.fights_started == 2, (
        f'两次战斗应记两场:fights_started={op.fights_started}')
    assert len(bless_record) == 2, f'两场战斗应各选一页祝福:{bless_record}'
    assert fixture_controller.phase_idx == 6, (
        f'应推进到第二场战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_moved_box_not_counted_as_missed(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """框挪了位置不算没打中:按秘技 → 2 秒后框在按键位置 60 像素以外
    (标记换目标)→ 再按一次秘技,不当打空;之后框停在原处才按打空判。"""
    _require_screens(test_context, [_EXPLORE_ENEMY])
    # 调用序:判定(A) → 攻击(A) → 刚按过三轮(A) → 框挪到 B → 攻击(B)
    # → 刚按过三轮(B) → B 还在原处(秘技打空) → 攻击(B) → 刚按过三轮
    # → B 还在(攻击打空 → 失败)
    _stub_box_finder(monkeypatch,
                     [[_box(600, 500)], [_box(600, 500)],
                      [_box(600, 500)], [_box(600, 500)], [_box(600, 500)],
                      [_box(800, 500)], [_box(800, 500)],
                      [_box(800, 500)], [_box(800, 500)], [_box(800, 500)],
                      [_box(800, 500)], [_box(800, 500)],
                      [_box(800, 500)], [_box(800, 500)], [_box(800, 500)],
                      [_box(800, 500)]])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        {'frame': _EXPLORE_ENEMY},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'框最终停在原处应判打空失败:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_MISSED, (
        f'失败状态应为「按了秘技和攻击都没打中」:status={result.status!r}')
    assert tech_taps == [1, 1], (
        f'框挪位后应再按一次秘技(共两次),不当打空:{tech_taps}')
    assert fixture_controller.attack_count == 1, (
        f'攻击只应按一次(强制攻击那轮):attack_count={fixture_controller.attack_count}')


def test_caller_saw_battle_skips_start_waits(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """调用方已看到战斗画面(caller_saw_battle=True)时不等认出战斗画面:
    起点是终结技全屏动画(两个战斗图标、各战后标志都不命中)直接交战后
    处理只等,之后战斗画面、战后页面、回对局探索,成功收场;不带参数的
    对照:同一起点连等 10 轮后失败「起点画面不是战斗或战后页面」。"""
    frames = [_ULTIMATE_ANIM, _BATTLE_AUTO, _BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _install_advancing_time(monkeypatch)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)

    # —— 带参数:直接进战后处理只等 ——
    _stub_box_finder(monkeypatch, [[]])
    fixture_controller.set_phases([
        {'frame': _ULTIMATE_ANIM, 'exit': ('on_polls', 2)},
        {'frame': _BATTLE_AUTO, 'exit': ('on_polls', 2)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context, caller_saw_battle=True)
    op._init_watchdog()  # type: ignore[attr-defined]
    result = _run_execute(test_context, op)
    assert result.success, f'带 caller_saw_battle 应不等起点标志:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_NO_ENEMY, (
        f'没按过键收场应为「附近没有敌人了」:status={result.status!r}')
    assert op.fights_started == 1, (
        f'战斗画面应记一场:fights_started={op.fights_started}')
    assert fixture_controller.attack_count == 0, (
        f'没按过键不应攻击:attack_count={fixture_controller.attack_count}')
    assert len(bless_record) == 1, f'祝福应交子 op 选一次:{bless_record}'

    # —— 不带参数:连等 10 轮失败 ——
    fixture_controller.set_phases([{'frame': _ULTIMATE_ANIM}])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]
    result = _run_execute(test_context, op)
    assert not result.success, f'不带参数应有界失败:status={result.status!r}'
    assert '起点画面不是战斗或战后页面' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert fixture_controller.attack_count == 0, (
        f'起点等待期不应攻击:attack_count={fixture_controller.attack_count}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_now_excludes_paused_time(test_context: SrTestContext,
                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """计时不含暂停时长:暂停多久,「按过键多久」「连续多久没有框」就停多久。

    取时间走 self._now() = 框架的 operation_usage_time;别的测试把 _now 换成
    假时钟,锁不到「不含暂停」这一层,这里不替换 _now、只设框架的两个计数。
    """
    op = _WatchedDivUniEnterFight(test_context)
    monkeypatch.setattr(op, 'operation_start_time', time.time() - 100)
    monkeypatch.setattr(op, 'pause_total_time', 40.0)
    assert 55 <= op._now() <= 65, f'运行时长应约为 100 - 40 = 60 秒,实际 {op._now()}'
