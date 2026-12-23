from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    _EXPLORE_AFTER_FIGHT,
    _EXPLORE_AWAKE_AFTER_FIGHT,
    _EXPLORE_DOOR,
    _EXPLORE_DOOR_HINT,
    _EXPLORE_SLEEP_DOOR,
    _EXPLORE_SPAWN,
    _NEXT_STATION,
    _assert_fail_data,
    _assert_success_data,
    _box,
    _door,
    _install_fakes,
    _phase_frame,
    _require_screens,
    _run_execute,
    _stub_approach_door,
    _stub_approach_door_with_check,
    _stub_fight_op,
    _WatchedDivUniRunCombatRegion,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    fixture_controller as fixture_controller,
)

from sr_od.application.div_uni.operations.run.div_uni_approach_door import (
    DivUniApproachDoor,
)
from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)
from sr_od.application.div_uni.operations.run.div_uni_run_combat_region import (
    DivUniRunCombatRegion,
)


def test_approach_against_no_prompt_reads_door_and_splits_text(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门读出醒着交给找入口,子 op 报「贴到门板上…不出提示」:本 op 读一次
    门,把「门还睡着」与「站在门的背面」分开写(规范 G30)——读出睡着时
    状态是「门还睡着(依据),这一层还有敌人没打」,failed 记「走到随意门前
    门还睡着」;找入口只调一次,本 op 自己不走步、不按键。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_SLEEP_DOOR, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN},
        {'frame': _EXPLORE_SLEEP_DOOR},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    sleep_id = id(_phase_frame(fixture_controller, 1))
    # 同一帧两次读门:识别入口读出醒着(交找入口),找入口失败后本 op 再读
    # 读出睡着(拼「门还睡着」的失败文字)
    finder, _door_stub, _explore = _install_fakes(
        monkeypatch,
        [[_box(960, 540)]],
        doors={spawn_id: [None], sleep_id: [_door(179), _door(99)]},
        states={sleep_id: [('醒着', '门顶淡蓝光带'), ('睡着', '门板上还有 Zz')]},
        explore_false={id(_phase_frame(fixture_controller, 2))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    approach_calls, _stop_checks = _stub_approach_door(
        monkeypatch, fixture_controller,
        [(False, DivUniApproachDoor.STATUS_AGAINST_NO_PROMPT
          + ':门还睡着,或站在门的背面')],
        advance=False)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'贴门没出提示应有界失败:status={result.status!r}'
    assert result.status == ('走到随意门前,右下角没有「随意门」提示:门还睡着'
                             '(门板上还有 Zz),这一层还有敌人没打'
                             ';这一层做成了:打了 1 场战斗'), (
        f'失败状态应按读到的门状态分开写:status={result.status!r}')
    assert len(approach_calls) == 1, f'应只调一次找入口子 op:{approach_calls}'
    assert len(finder.calls) == 1, f'门醒着不该再站着认框:{finder.calls}'
    assert fixture_controller.recorded_moves == [], (
        f'门醒着直接交给找入口,本 op 不走步:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'没走到门前不应按交互键:{fixture_controller.recorded_btn_taps}')
    _assert_fail_data(result.data, ['打了 1 场战斗'], '走到随意门前门还睡着')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_approach_stopped_by_enemy_fights_then_enters(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门读出醒着交给走到门前 op(带检查回调),它走到第 3 步时出现攻击框
    原地停下 → 调战斗子 op 打完 → 门还醒着,再交给找入口走到门前、按门、
    进下一站(整段路不再遇到敌人,路上不再走步)。"""
    frames = [_EXPLORE_DOOR, _EXPLORE_AWAKE_AFTER_FIGHT, _EXPLORE_DOOR_HINT,
              _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR},
        {'frame': _EXPLORE_AWAKE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    door_id = id(_phase_frame(fixture_controller, 0))
    awake_id = id(_phase_frame(fixture_controller, 1))
    finder, _door_stub, _explore = _install_fakes(
        monkeypatch,
        [[], [], [_box(960, 540)], [], [], [], [], []],
        doors={door_id: [_door(179)], awake_id: [_door(200)]},
        states={door_id: [('醒着', '门顶淡蓝光带')],
                awake_id: [('醒着', '门顶淡蓝光带')]},
        explore_false={id(_phase_frame(fixture_controller, 3))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller)
    check_results = _stub_approach_door_with_check(
        monkeypatch, fixture_controller, max_steps=5)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'路上遇敌打完应继续进门:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert check_results[:3] == [None, None, DivUniRunCombatRegion.STATUS_ENEMY_FOUND], (
        f'子 op 应走到第 3 步才被攻击框拦下:{check_results}')
    assert all(check is None for check in check_results[3:]), (
        f'打完以后找入口的检查不应再被拦:{check_results}')
    assert len(fight_record) == 1, (
        f'拦下后应调一次战斗子 op,打完不再遇敌:{fight_record}')
    assert finder.calls[2][0], f'拦下那一步应认到攻击框:{finder.calls}'
    assert fixture_controller.recorded_moves == [], (
        f'门醒着交给找入口,路上认到框打完再找门,本 op 不走步:'
        f'{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [test_context.game_config.key_interact], (
        f'门前应按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到下一站画面:phase_idx={fixture_controller.phase_idx}')
    _assert_success_data(result.data,
                         ['打了 1 场战斗', '走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_approach_other_failure_fails_directly(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """找入口子 op 报「贴到门板上…」以外的失败(如走过了门):照规范 G32
    直接失败,不回出生点重试——状态前半句「没走到随意门前:(X)」(X 是子
    op 的失败状态)拼已做成的后半句,data 的 failed 是不带后半句的
    「没走到随意门前(X)」;失败以后不再调找入口、不再按前进键。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_SLEEP_DOOR, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN},
        {'frame': _EXPLORE_SLEEP_DOOR},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    sleep_id = id(_phase_frame(fixture_controller, 1))
    finder, _door_stub, _explore = _install_fakes(
        monkeypatch,
        [[_box(960, 540)]],
        doors={spawn_id: [None], sleep_id: [_door(179)]},
        states={sleep_id: [('醒着', '门顶淡蓝光带')]},
        explore_false={id(_phase_frame(fixture_controller, 2))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    approach_calls, _stop_checks = _stub_approach_door(
        monkeypatch, fixture_controller,
        [(False, DivUniApproachDoor.STATUS_PAST_DOOR)],
        advance=False)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'子 op 其它失败应直接失败:status={result.status!r}'
    assert result.status.startswith('没走到随意门前:('), (
        f'失败状态应以「没走到随意门前:(」开头:status={result.status!r}')
    assert DivUniApproachDoor.STATUS_PAST_DOOR in (result.status or ''), (
        f'失败状态应带着子 op 的失败状态:status={result.status!r}')
    assert (result.status or '').endswith(';这一层做成了:打了 1 场战斗'), (
        f'失败状态后半句应拼已做成的:status={result.status!r}')
    _assert_fail_data(
        result.data, ['打了 1 场战斗'],
        f'没走到随意门前({DivUniApproachDoor.STATUS_PAST_DOOR})')
    assert len(approach_calls) == 1, f'失败以后不应再调找入口:{approach_calls}'
    assert fixture_controller.recorded_moves == [], (
        f'失败以后不应再按前进键:{fixture_controller.recorded_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_door_lost_find_entrance_failure_text(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """打过以后读不到门板交给找入口,子 op 报「转了一圈没看到随意门」:
    失败状态前半句带上「打过以后读不到门板,走到随意门前没走到:(X)」(X 是
    子 op 失败状态原样),后半句照拼已做成的(G33 三样),data.failed 是
    「打过以后没走到随意门前」(不带 X)。门醒着来的找入口不受影响。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_AFTER_FIGHT, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN},
        {'frame': _EXPLORE_AFTER_FIGHT},
        {'frame': _NEXT_STATION},
    ])
    after_id = id(_phase_frame(fixture_controller, 1))
    _install_fakes(
        monkeypatch,
        [[_box(960, 540)], [], [], [], [], []],
        doors={after_id: [None]},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    approach_calls, _stop_checks = _stub_approach_door(
        monkeypatch, fixture_controller,
        [(False, '转了一圈没看到随意门')], advance=False)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'找门失败应有界失败:status={result.status!r}'
    assert result.status == ('打过以后读不到门板,走到随意门前没走到:'
                             '(转了一圈没看到随意门)'
                             ';这一层做成了:打了 1 场战斗'), (
        f'失败状态应按「打过以后」的来路拼前半句:status={result.status!r}')
    assert len(approach_calls) == 1, f'应只调一次找入口子 op:{approach_calls}'
    _assert_fail_data(result.data, ['打了 1 场战斗'], '打过以后没走到随意门前')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
