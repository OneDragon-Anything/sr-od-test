from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    _EXPLORE_AWAKE_AFTER_FIGHT,
    _EXPLORE_DOOR_HINT,
    _EXPLORE_SLEEP_DOOR,
    _EXPLORE_SPAWN,
    _NEXT_STATION,
    _assert_success_data,
    _box,
    _door,
    _hold_moves,
    _install_advancing_time,
    _install_fakes,
    _load_label_overlap_frame,
    _phase_frame,
    _require_screens,
    _run_execute,
    _stub_approach_door,
    _stub_fight_op,
    _WatchedDivUniRunCombatRegion,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    fixture_controller as fixture_controller,
)

from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)
from sr_od.application.div_uni.operations.run.div_uni_run_combat_region import (
    DivUniRunCombatRegion,
)


@pytest.mark.parametrize('spawn_state,spawn_door,sleeping,level_type', [
    ('战斗站-出生点-门睡着', True, '睡眼', None),
    ('首领站出生点', False, None, '首领'),
], ids=['sleeping-door', 'no-door-board'])
def test_fight_then_walk_to_door_and_enter_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    spawn_state: str,
    spawn_door: bool,
    sleeping: str | None,
    level_type: str | None,
) -> None:
    """出生点没有框、门睡着或读不到门板:站着连认 5 次没框 → 按住前进
    边走边认 → 认到框松键、停稳后连认第 3 次有框 → 进战斗 → 战后处理读门
    醒着 → 找入口(带认攻击框的检查)→ 进门,以「已进入下一站」成功;
    「按住前进」在「松开前进」之前,找入口在战斗之后,走的时间在战斗以后
    从头数(G20,收场时为 0)。两帧参数化:睡着的门与读不到门板走同一条路。"""
    spawn_frame = ('差分宇宙-探索', spawn_state)
    frames = [spawn_frame, _EXPLORE_AWAKE_AFTER_FIGHT, _EXPLORE_DOOR_HINT,
              _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': spawn_frame},
        {'frame': _EXPLORE_AWAKE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    awake_id = id(_phase_frame(fixture_controller, 1))
    hint_id = id(_phase_frame(fixture_controller, 2))
    spawn_spec = ([_door(99)] if spawn_door else [])
    spawn_state_spec = ([('睡着', sleeping)] if sleeping else [])
    finder, door, _explore = _install_fakes(
        monkeypatch,
        [[], [], [], [], [], [], [], [_box(960, 540)], [], [], [_box(960, 540)]],
        doors={spawn_id: spawn_spec, awake_id: [_door(179)],
               hint_id: [None]},
        states={spawn_id: spawn_state_spec,
                awake_id: [('醒着', '门顶淡蓝光带')]},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    approach_calls, stop_checks = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    _install_advancing_time(monkeypatch, step_seconds=0.1)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'清完区域应成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert len(fight_record) == 1, f'应调一次战斗子 op:{fight_record}'
    assert fight_record[0]['technique_first'] is True, (
        f'technique_first 默认应原样传 True:{fight_record}')
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'按住前进应在松开前进之前,中间不打折:{fixture_controller.recorded_moves}')
    idle_calls = finder.calls[:5]
    assert all(boxes == [] for boxes, _ignore in idle_calls), (
        f'站着连认 5 次应都没框:{[b for b, _ in finder.calls]}')
    assert finder.calls[7][0] and finder.calls[10][0], (
        f'第 8 次认框(走途中)与第 11 次(停稳连认)应有框:'
        f'{[b for b, _ in finder.calls]}')
    assert len(finder.calls) == 11, f'认框调用数应与剧本一致:{len(finder.calls)}'
    assert len(approach_calls) == 1, f'应调一次找入口子 op:{approach_calls}'
    assert all(check is not None for check in stop_checks), (
        f'找入口应带上认攻击框的检查:{stop_checks}')
    assert fixture_controller.recorded_btn_taps == [test_context.game_config.key_interact], (
        f'门前应只按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到下一站画面:phase_idx={fixture_controller.phase_idx}')
    assert op._walk_seconds == 0.0, (
        f'战后处理应把走的时间清零且之后没再走:{op._walk_seconds}')
    _assert_success_data(result.data,
                         ['打了 1 场战斗', '走到了随意门前', '按了随意门'])
    if level_type is not None:
        assert result.data.level_type == level_type, (
            f'层类型应从出生点帧现读:{result.data.level_type!r}')
    else:
        assert result.data.level_type != '', (
            f'层类型应从出生点帧现读(读不出为空串):{result.data.level_type!r}')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_fight_op_without_a_fight_is_not_counted(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """战斗子 op 交回时一场都没打进(它的 fights_started 为 0,收场状态同样
    是成功):不记进「打了几场战斗」——实机只出了 1 页祝福,状态文字却写
    「打了 2 场战斗」。随后门读出醒着,照常交给找入口收尾,做成的清单里
    只有走到门前与按门,没有打了 N 场战斗。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_AWAKE_AFTER_FIGHT, _EXPLORE_DOOR_HINT,
              _NEXT_STATION]
    _require_screens(test_context, frames)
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
        [[_box(960, 540)], [], [], [], [], []],
        doors={spawn_id: [None], awake_id: [_door(179)], hint_id: [None]},
        states={awake_id: [('醒着', '门顶淡蓝光带')]},
        explore_false={id(_phase_frame(fixture_controller, 3))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   fights_started=0)
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])

    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'清完区域应成功:status={result.status!r}'
    assert len(fight_record) == 1, f'应调一次战斗子 op:{fight_record}'
    _assert_success_data(result.data, ['走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_check_screen_on_label_overlap_frame_stays_explore(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """铸造站立体地名牌压住左上角楼层文字的实机帧:「楼层类型」认不出,
    画面识别靠左面板两行兜住,仍判在对局探索(不误路由进战斗子 op)。"""
    op = _WatchedDivUniRunCombatRegion(test_context)
    op.last_screenshot = _load_label_overlap_frame()

    result = op.check_screen()

    assert result.status == DivUniRunCombatRegion.STATUS_ON_EXPLORE, (
        f'左面板两行认得出时应判在对局探索:{result.status!r}')


def test_late_bless_page_caught_by_screen_check(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """迟弹的祝福页(兜底):战斗 op 交回「这一场打完了」但没进过战斗画面
    (不记场)→ 战后处理 → 画面识别 → 识别入口(门睡着、连认没框)接着往前
    走 → 往前走的「楼层类型」检查发现画面不在对局探索(祝福页弹了上来)→
    松键、进战斗,这次战斗 op 从祝福页把战斗收完(记一场)→ 回画面识别走完
    进门。"""
    frames = [_EXPLORE_SLEEP_DOOR, _EXPLORE_AWAKE_AFTER_FIGHT, _EXPLORE_DOOR_HINT,
              _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SLEEP_DOOR},
        {'frame': _EXPLORE_AWAKE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    awake_id = id(_phase_frame(fixture_controller, 1))
    hint_id = id(_phase_frame(fixture_controller, 2))
    # 对局探索判定逐次剧本:出生点帧 画面识别 True → 往前走第 1 轮 True →
    # 第 2 轮 False(祝福页弹了上来)
    _install_fakes(
        monkeypatch,
        [[]],
        doors={spawn_id: [_door(99)], awake_id: [_door(179)], hint_id: [None]},
        states={spawn_id: [('睡着', '睡眼')],
                awake_id: [('醒着', '门顶淡蓝光带')]},
        explore_scripts={spawn_id: [True, True, False]},
        explore_false={id(_phase_frame(fixture_controller, 3))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 0, False),
                            (True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'迟弹页面被接住应收场成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert len(fight_record) == 2, f'战斗 op 应被再调一次收页面:{fight_record}'
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'画面不在对局探索那一轮应先松键再交战斗 op:'
        f'{fixture_controller.recorded_moves}')
    _assert_success_data(result.data,
                         ['打了 1 场战斗', '走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
