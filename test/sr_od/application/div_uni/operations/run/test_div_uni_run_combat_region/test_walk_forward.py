from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    _EXPLORE_AWAKE_AFTER_FIGHT,
    _EXPLORE_DOOR_HINT,
    _EXPLORE_NO_DOOR,
    _EXPLORE_SLEEP_DOOR,
    _EXPLORE_SPAWN,
    _NEXT_STATION,
    _assert_fail_data,
    _box,
    _door,
    _hold_moves,
    _install_advancing_time,
    _install_fakes,
    _phase_frame,
    _require_screens,
    _run_execute,
    _run_execute_with_pause_resume,
    _stub_approach_door,
    _stub_fight_op,
    _WatchedDivUniRunCombatRegion,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    fixture_controller as fixture_controller,
)

from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunContextStateEnum,
)
from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)
from sr_od.application.div_uni.operations.run.div_uni_run_combat_region import (
    DivUniRunCombatRegion,
)


@pytest.mark.parametrize('door_present,last_width,expected_failed,expected_head', [
    (True, 300, '往前走没走到门跟前', '也没走到门跟前(最后门板框宽 300 像素)'),
    (False, None, '往前走没看到门板', '也没看到门板、也没认到攻击框'),
], ids=['door-board-seen', 'no-door-board'])
def test_walk_cap_fails_without_return_to_spawn(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    door_present: bool,
    last_width: int | None,
    expected_failed: str,
    expected_head: str,
) -> None:
    """一直认不到攻击框:按着前进键的时间走满上限直接失败(规范 G32,不回
    出生点重试),失败文字按最后一次读门的结果分两条——看得到门板写
    「没走到门跟前(最后门板框宽 N 像素)」,看不到写「没看到门板、也没认到
    攻击框」;交互键一下都不按。走满上限用假时钟(每轮 0.14 秒,不超单轮
    预算、不切小步子),上限常量按测试改小,期望文字按常量现拼。"""
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    doors = {spawn_id: [_door(last_width)]} if door_present else None
    _install_fakes(monkeypatch, [[]], doors=doors)
    approach_calls, _stop_checks = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    _install_advancing_time(monkeypatch, step_seconds=0.14)
    monkeypatch.setattr(DivUniRunCombatRegion, 'MAX_WALK_SECONDS', 1.31)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    expected_status = (f'往前走满 {DivUniRunCombatRegion.MAX_WALK_SECONDS:.0f} 秒'
                       f'{expected_head};这一层还没做成别的事')
    assert not result.success, f'走满时间应有界失败:status={result.status!r}'
    assert result.status == expected_status, (
        f'失败状态应按最后一次读门的结果分两条:status={result.status!r}')
    assert approach_calls == [], f'走满失败不应调找入口:{approach_calls}'
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'走满应先松键再报失败:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'没到门前不应按交互键:{fixture_controller.recorded_btn_taps}')
    _assert_fail_data(result.data, [], expected_failed)
    assert result.data.level_type == '事件', (
        f'层类型应从起点帧现读(事件站归档帧):{result.data.level_type!r}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_forward_key_released_on_box_pause_stop_and_finish(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """前进键不挂着:① 按住走认到框,同一轮记录里「松开前进」紧跟其后,
    收场后 is_moving 为假;② 走满时间失败的收场也不留键;③ 按住走到一半
    发暂停 → 立刻松键,恢复后重新按住接着走;④ 按住走到一半发停机 → 松键,
    以「已停止」收场。"""
    # ---- ① 认到框先松键;成功收场后 is_moving 为假 ----
    frames_a = [_EXPLORE_SPAWN, _EXPLORE_AWAKE_AFTER_FIGHT, _EXPLORE_DOOR_HINT,
                _NEXT_STATION]
    _require_screens(test_context, frames_a)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN},
        {'frame': _EXPLORE_AWAKE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    awake_id = id(_phase_frame(fixture_controller, 1))
    hint_id = id(_phase_frame(fixture_controller, 2))
    _install_fakes(
        monkeypatch,
        [[], [], [], [], [], [_box(960, 540)], [_box(960, 540)]],
        doors={spawn_id: [None], awake_id: [_door(179)], hint_id: [None]},
        states={awake_id: [('醒着', '门顶淡蓝光带')]},
        explore_false={id(_phase_frame(fixture_controller, 3))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'① 应成功收场:status={result.status!r}'
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'① 认到框那一轮应立刻松键:{fixture_controller.recorded_moves}')
    assert fixture_controller.is_moving is False, '① 收场后不应留着前进键'

    # ---- ② 走满时间失败:松键再报失败 ----
    _require_screens(test_context, [_EXPLORE_NO_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_DOOR}])
    no_door_id = id(_phase_frame(fixture_controller, 0))
    _install_fakes(monkeypatch, [[]], doors={no_door_id: [None]})
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    _install_advancing_time(monkeypatch, step_seconds=0.14)
    monkeypatch.setattr(DivUniRunCombatRegion, 'MAX_WALK_SECONDS', 1.31)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'② 走满时间应失败:status={result.status!r}'
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'② 走满应先松键再报失败:{fixture_controller.recorded_moves}')
    assert fixture_controller.is_moving is False, '② 失败收场后不应留着前进键'

    # ---- ③ 按住走到一半发暂停:松键,恢复后重新按住接着走 ----
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SLEEP_DOOR, 'exit': ('on_polls', 12)},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_sleep_id = id(_phase_frame(fixture_controller, 0))
    hint_id_c = id(_phase_frame(fixture_controller, 1))
    run_context = test_context.run_context

    def _pause_at_sixth_call(idx: int) -> None:
        if idx == 6:
            run_context._run_state = ApplicationRunContextStateEnum.PAUSE  # noqa: SLF001

    _install_fakes(monkeypatch, [[]],
                   doors={spawn_sleep_id: [_door(99)], hint_id_c: [None]},
                   states={spawn_sleep_id: [('睡着', '睡眼')]},
                   explore_false={id(_phase_frame(fixture_controller, 2))},
                   on_call=_pause_at_sixth_call)
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute_with_pause_resume(test_context, op)

    assert result.success, f'③ 暂停恢复后应接着走完:status={result.status!r}'
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',),
        ('按住前进', False), ('松开前进',)], (
        f'③ 暂停应松键,恢复后重新按住,到门跟前再松:'
        f'{fixture_controller.recorded_moves}')
    assert fixture_controller.is_moving is False, '③ 收场后不应留着前进键'

    # ---- ④ 按住走到一半发停机:松键,以「已停止」收场 ----
    fixture_controller.set_phases([{'frame': _EXPLORE_SLEEP_DOOR}])
    spawn_sleep_id_d = id(_phase_frame(fixture_controller, 0))
    run_context_d = test_context.run_context

    def _stop_at_sixth_call(idx: int) -> None:
        if idx == 6:
            run_context_d.stop_running(reason='mcp:stop_run')

    _install_fakes(monkeypatch, [[]],
                   doors={spawn_sleep_id_d: [_door(99)]},
                   states={spawn_sleep_id_d: [('睡着', '睡眼')]},
                   on_call=_stop_at_sixth_call)
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'④ 停机应以失败收场:status={result.status!r}'
    assert '已停止' in (result.status or ''), f'④ 应报已停止:{result.status!r}'
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'④ 停机应松键收场:{fixture_controller.recorded_moves}')
    assert fixture_controller.is_moving is False, '④ 停机后不应留着前进键'


def test_slow_polls_switch_to_small_step_and_seconds_accrue(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """一轮耗时连续 3 轮超预算切小步子:第 4 轮起记录里是 ('w', 0.2) 的步、
    没有新的「按住前进」;小步子每步给按着前进键的时间加 SMALL_STEP_SECONDS,
    加满上限才走满(假时钟每轮 0.3 秒超预算;上限常量按测试改小,期望文字
    按常量现拼)。"""
    _require_screens(test_context, [_EXPLORE_SLEEP_DOOR])
    fixture_controller.set_phases([{'frame': _EXPLORE_SLEEP_DOOR}])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    _install_fakes(monkeypatch, [[]], doors={spawn_id: [None]})
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    _install_advancing_time(monkeypatch, step_seconds=0.3)
    monkeypatch.setattr(DivUniRunCombatRegion, 'MAX_WALK_SECONDS', 1.31)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'小步子走满上限应失败:status={result.status!r}'
    assert result.status == (f'往前走满 {DivUniRunCombatRegion.MAX_WALK_SECONDS:.0f} '
                             f'秒也没看到门板、也没认到攻击框'
                             ';这一层还没做成别的事'), (
        f'小步子走满应按「没看到门板」收场:status={result.status!r}')
    moves = fixture_controller.recorded_moves
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'切小步子前应只有一段按住前进并已松键:{moves}')
    steps = [m for m in moves if m[0] == 'w']
    assert len(steps) >= 3, f'切小步子后应出现 0.2 秒的小步:{moves}'
    assert all(step == ('w', DivUniRunCombatRegion.SMALL_STEP_SECONDS)
               for step in steps), f'小步子每步应按 SMALL_STEP_SECONDS 走:{steps}'
    assert op._walk_seconds >= 1.31, (
        f'小步子每步应给走的时间加 SMALL_STEP_SECONDS,加满上限才走满:'
        f'{op._walk_seconds}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'没到门前不应按交互键:{fixture_controller.recorded_btn_taps}')
    _assert_fail_data(result.data, [], '往前走没看到门板')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_flicker_backstep_then_reconfirm_or_walk_on(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """闪烁:按住走认到框、松键、停稳后连认 3 次都没框 → 后退一小步
    (记录里出现 ('s', 0.2))再认一次。对照两枝:再认有框 → 进战斗;再认
    还没有 → 不进战斗,接着往前走(记录里有新的「按住前进」)。"""
    # ---- 再认有框:进战斗 ----
    frames_a = [_EXPLORE_SLEEP_DOOR, _EXPLORE_AWAKE_AFTER_FIGHT,
                _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames_a)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SLEEP_DOOR},
        {'frame': _EXPLORE_AWAKE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_a_id = id(_phase_frame(fixture_controller, 0))
    awake_a_id = id(_phase_frame(fixture_controller, 1))
    finder, _door_stub_a, _explore_a = _install_fakes(
        monkeypatch,
        [[], [], [], [], [], [], [], [_box(960, 540)], [], [], [], [_box(960, 540)]],
        doors={spawn_a_id: [_door(99)], awake_a_id: [_door(179)]},
        states={spawn_a_id: [('睡着', '睡眼')],
                awake_a_id: [('醒着', '门顶淡蓝光带')]},
        explore_false={id(_phase_frame(fixture_controller, 3))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'后退再认到应收场成功:status={result.status!r}'
    assert fixture_controller.recorded_moves == [
        ('按住前进', False), ('松开前进',),
        ('s', DivUniRunCombatRegion.SMALL_STEP_SECONDS)], (
        f'闪烁应后退一小步再认,认到进战斗:{fixture_controller.recorded_moves}')
    assert len(fight_record) == 1, f'后退再认到应进一次战斗:{fight_record}'
    assert op._flickers == 1, f'应记一次闪烁:{op._flickers}'
    assert finder.calls[7][0] and finder.calls[11][0], (
        f'移动中与后退后各认到一次框:{[b for b, _ in finder.calls]}')

    # ---- 对照:再认还没有 → 接着往前走,不进战斗 ----
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SLEEP_DOOR},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_b_id = id(_phase_frame(fixture_controller, 0))
    hint_b_id = id(_phase_frame(fixture_controller, 1))
    # 门板逐次变宽:识别入口 99 → 往前走途中的门板读数 99 → 99 → 450(到门槛)
    _install_fakes(
        monkeypatch,
        [[], [], [], [], [], [], [], [_box(960, 540)], [], [], [], []],
        doors={spawn_b_id: [_door(99), _door(99), _door(99), _door(450)],
               hint_b_id: [None]},
        states={spawn_b_id: [('睡着', '睡眼')]},
        explore_false={id(_phase_frame(fixture_controller, 2))},
    )
    fight_record_b: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record_b, fixture_controller)
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'后退再认没有应接着走并成功:status={result.status!r}'
    assert fixture_controller.recorded_moves == [
        ('按住前进', False), ('松开前进',),
        ('s', DivUniRunCombatRegion.SMALL_STEP_SECONDS),
        ('按住前进', False), ('松开前进',)], (
        f'后退再认没有应接着往前走(新的按住前进),到门跟前松键:'
        f'{fixture_controller.recorded_moves}')
    assert fight_record_b == [], f'再认没有框不应进战斗:{fight_record_b}'
    assert op._flickers == 1, f'应记一次闪烁:{op._flickers}'
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
