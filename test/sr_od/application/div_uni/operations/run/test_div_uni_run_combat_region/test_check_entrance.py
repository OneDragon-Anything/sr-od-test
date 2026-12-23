from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    _EXPLORE_AFTER_FIGHT,
    _EXPLORE_AWAKE_AFTER_FIGHT,
    _EXPLORE_DOOR_HINT,
    _EXPLORE_SLEEP_DOOR,
    _EXPLORE_SPAWN,
    _NEXT_STATION,
    _assert_fail_data,
    _assert_success_data,
    _box,
    _door,
    _edge_box,
    _hold_moves,
    _install_fakes,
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

import sr_od.application.div_uni.operations.run.div_uni_run_combat_region as region_mod
from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)
from sr_od.application.div_uni.operations.run.div_uni_run_combat_region import (
    DivUniRunCombatRegion,
)


def test_sleeping_door_walks_until_near_door_then_hands_over(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """识别入口读出门睡着:不交给找入口,接着往前走;走到门跟前(门板框宽
    到 NEAR_DOOR_WIDTH_PX)才交,且带上认攻击框的检查;门口一步都不多走。"""
    frames = [_EXPLORE_SLEEP_DOOR, _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SLEEP_DOOR},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    hint_id = id(_phase_frame(fixture_controller, 1))
    # 门板逐次变宽:识别入口读到睡着(宽 99)→ 往前走途中 150 → 150 → 450
    # (到门槛,交找入口)
    _install_fakes(
        monkeypatch,
        [[]],
        doors={spawn_id: [_door(99), _door(150), _door(150), _door(450)],
               hint_id: [None]},
        states={spawn_id: [('睡着', '睡眼')]},
        explore_false={id(_phase_frame(fixture_controller, 2))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller)
    approach_calls, stop_checks = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'走到门跟前应改找入口并成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fight_record == [], f'门睡着时应接着走、不该进战斗:{fight_record}'
    assert len(approach_calls) == 1, f'应调一次找入口子 op:{approach_calls}'
    assert all(check is not None for check in stop_checks), (
        f'找入口应带上认攻击框的检查:{stop_checks}')
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'门睡着应先按住前进走一段,到门跟前才松键交给找入口:'
        f'{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [test_context.game_config.key_interact], (
        f'进门按过键才收场:{fixture_controller.recorded_btn_taps}')
    _assert_success_data(result.data, ['走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_other_hint_text_keeps_walking(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门前的交互提示是别的字(实机见过的「调查」,键帽帧上按实机读数打桩):
    不当失败,继续往前走(按住前进边走边认),随后交找入口,进门成功。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT, _NEXT_STATION])
    monkeypatch.setattr(region_mod, 'read_area_text',
                        lambda ctx, screen, s, a: '调查')
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT},
        {'frame': _NEXT_STATION},
    ])
    hint_id = id(_phase_frame(fixture_controller, 0))
    _install_fakes(
        monkeypatch,
        [[]],
        doors={hint_id: [None]},
        explore_false={id(_phase_frame(fixture_controller, 1))},
    )
    approach_calls, _stop_checks = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'提示是别的字应继续往前走并成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert '不是随意门' not in (result.status or ''), (
        f'提示是别的字不应判失败:status={result.status!r}')
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'看到「调查」应先按住前进走(边走边认)再交给找入口:'
        f'{fixture_controller.recorded_moves}')
    assert len(approach_calls) == 1, f'应调一次找入口子 op:{approach_calls}'
    assert fixture_controller.recorded_btn_taps == [test_context.game_config.key_interact], (
        f'进门按过键才收场(门前的「调查」提示不按键):{fixture_controller.recorded_btn_taps}')
    _assert_success_data(result.data, ['走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_keycap_present_text_unread_fails_after_max_waits(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """键帽认出、提示文字连几轮读不出(门口「随意门」提示帧上键帽模板真
    命中,交互对象文字恒回空串打桩):自己数连看轮数,超过封顶走统一失败
    收尾——状态前半句「右下角有交互提示,文字连续几轮没读到」拼已做成
    后半句、data 带「交互提示的文字没读到」、存图,全程不按键、不走步。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    monkeypatch.setattr(region_mod, 'read_area_text',
                        lambda ctx, screen, s, a: '')
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    _install_fakes(monkeypatch, [[]])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'连等超封顶应有界失败:status={result.status!r}'
    assert result.status == ('右下角有交互提示,文字连续几轮没读到'
                             + ';这一层还没做成别的事'), (
        f'失败状态应为统一收尾的三样(一件没做成):status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'文字没读到不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_moves == [], (
        f'键帽在原地连看,不应走步:{fixture_controller.recorded_moves}')
    _assert_fail_data(result.data, [], '交互提示的文字没读到')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_post_battle_edge_box_found_by_idle_polls(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """战后贴边半个准星:门睡着时不瞎走,识别入口站着连认 5 次,第 3 次给出
    压在画面左缘的低分框就进战斗;第二场打完门读出醒着,交给找入口收尾;
    全程站着(一次前进键都不按)。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_AFTER_FIGHT, _EXPLORE_AWAKE_AFTER_FIGHT,
              _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN},
        {'frame': _EXPLORE_AFTER_FIGHT},
        {'frame': _EXPLORE_AWAKE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    after_id = id(_phase_frame(fixture_controller, 1))
    awake_id = id(_phase_frame(fixture_controller, 2))
    hint_id = id(_phase_frame(fixture_controller, 3))
    finder, door_stub, _explore = _install_fakes(
        monkeypatch,
        [[_box(960, 540)], [], [], [_edge_box()]],
        doors={spawn_id: [None], after_id: [_door(120)], awake_id: [_door(179)],
               hint_id: [None]},
        states={after_id: [('睡着', '睡眼')],
                awake_id: [('醒着', '门顶淡蓝光带')]},
        explore_false={id(_phase_frame(fixture_controller, 4))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'战后贴边框应接着打完并成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert len(fight_record) == 2, f'应进两次战斗:{fight_record}'
    assert finder.calls[3][0] == [_edge_box()], (
        f'战后连认第 3 次应给出贴边的低分框:{finder.calls}')
    assert fixture_controller.recorded_moves == [], (
        f'两次都是站着认到框,不应按过前进键:{fixture_controller.recorded_moves}')
    assert (after_id, '睡着', '睡眼') in door_stub.read_calls, (
        f'战后应先读门(睡着才接着认框):{door_stub.read_calls}')
    assert (awake_id, '醒着', '门顶淡蓝光带') in door_stub.read_calls, (
        f'第二场打完应读出门醒着:{door_stub.read_calls}')
    _assert_success_data(result.data,
                         ['打了 2 场战斗', '走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_fought_door_lost_hands_over_to_find_entrance(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """打过以后(交回「这一场打完了」,按过键)读不到门板、连认没有攻击框:
    不再按当前朝向直走,交「打过以后,读不到门板,改找入口」;读得到门板但
    状态读不出也交它。一场都没打过(战斗交「附近没有敌人了」,没按过键)
    同样的画面仍交「接着往前走」(_fought 仍为假,全程不进找入口)。"""
    # 段 1:打完一场 → 门读不到 → 找入口收场
    frames = [_EXPLORE_SPAWN, _EXPLORE_AFTER_FIGHT, _EXPLORE_DOOR_HINT,
              _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN},
        {'frame': _EXPLORE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    after_id = id(_phase_frame(fixture_controller, 1))
    _install_fakes(
        monkeypatch,
        [[_box(960, 540)], [], [], [], [], [], []],
        doors={after_id: [None]},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    approach_calls, stop_checks = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'打过读不到门板应交给找入口并收场:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert op._fought, '打过(按过键)以后 _fought 应为真'
    assert len(approach_calls) == 1, f'应交给找入口一次:{approach_calls}'
    assert all(check is not None for check in stop_checks), (
        f'找入口应带上认攻击框的检查:{stop_checks}')
    _assert_success_data(result.data,
                         ['打了 1 场战斗', '走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')

    # 段 2:打完一场 → 门板在画面里但状态读不出 → 也交「打过以后,读不到门板」
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN},
        {'frame': _EXPLORE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    _install_fakes(
        monkeypatch,
        [[_box(960, 540)], [], [], [], [], [], []],
        doors={id(_phase_frame(fixture_controller, 1)): [_door(99)]},
        states={id(_phase_frame(fixture_controller, 1)):
                [(None, '门板上的记号都没找到')]},
    )
    fight_record2: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record2, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    approach_calls2, _stop_checks2 = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    op2 = _WatchedDivUniRunCombatRegion(test_context)
    op2._init_watchdog()  # type: ignore[attr-defined]

    result2 = _run_execute(test_context, op2)

    assert result2.success, f'门状态读不出也应交给找入口收场:status={result2.status!r}'
    assert op2._fought, '打过以后 _fought 应为真'
    assert len(approach_calls2) == 1, f'门状态读不出也应交给找入口:{approach_calls2}'
    assert op2._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')

    # 段 3:一场没打过(交「附近没有敌人了」,没按过键)同样的画面仍交
    # 「接着往前走」,_fought 全程为假,不进找入口
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN},
        {'frame': _EXPLORE_AFTER_FIGHT},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    finder3, _door_stub3, _explore3 = _install_fakes(
        monkeypatch,
        [[], [], [], [], [], [_box(960, 540)], [_box(960, 540)],
         [], [], [], [], [], [_box(960, 540)], [_box(960, 540)]],
        doors={id(_phase_frame(fixture_controller, 0)): [None],
               id(_phase_frame(fixture_controller, 1)): [None]},
    )
    fight_record3: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record3, fixture_controller,
                   results=[(True, DivUniEnterFight.STATUS_NO_ENEMY, 1, True),
                            (True, DivUniEnterFight.STATUS_FINISHED, 1, True)])
    approach_calls3, _stop_checks3 = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')])
    op3 = _WatchedDivUniRunCombatRegion(test_context)
    op3._init_watchdog()  # type: ignore[attr-defined]

    result3 = _run_execute(test_context, op3)

    assert result3.success, f'没打过应照旧往前走并收场:status={result3.status!r}'
    assert len(approach_calls3) == 0, (
        f'「接着往前走」不进找入口(没打过读不到门板也照旧直走):{approach_calls3}')
    assert len(fight_record3) == 2, (
        f'两场战斗(第一场没按过键)都应照常打:{fight_record3}')
    # 两段「接着往前走」都走到了:识别入口连认 5 次 × 2 + 往前走与停稳
    # 连认各认 1 次 × 2(框都在这几笔给出,其余全空)
    assert len(finder3.calls) == 14, (
        f'认框次数应与「接着往前走」的剧本一致:{len(finder3.calls)}')
    assert op3._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
