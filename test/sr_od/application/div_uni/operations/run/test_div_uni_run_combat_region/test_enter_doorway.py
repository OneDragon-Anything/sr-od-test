from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    _EXPLORE_DOOR_HINT,
    _EXPLORE_SPAWN,
    _NEXT_STATION,
    _assert_success_data,
    _hold_moves,
    _install_fakes,
    _phase_frame,
    _require_screens,
    _run_execute,
    _stub_approach_door,
    _WatchedDivUniRunCombatRegion,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    fixture_controller as fixture_controller,
)

import sr_od.application.div_uni.operations.run.div_uni_run_combat_region as region_mod
from one_dragon.base.operation.operation_round_result import (
    OperationRoundResult,
    OperationRoundResultEnum,
)
from sr_od.application.div_uni.operations.run.div_uni_run_combat_region import (
    DivUniRunCombatRegion,
)


def test_floor_type_gone_right_after_press_succeeds_immediately(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按完门「楼层类型」消失:立刻以「已进入下一站」成功,不等结算页
    (结算页归一局认);全程只按一次交互键。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN, 'exit': ('on_polls', 3)},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    hint_id = id(_phase_frame(fixture_controller, 1))
    _install_fakes(
        monkeypatch,
        [[]],
        doors={spawn_id: [None], hint_id: [None]},
        explore_false={id(_phase_frame(fixture_controller, 2))},
    )
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'按完门楼层类型消失应立刻成功:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [test_context.game_config.key_interact], (
        f'按完门收场,全程只按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到下一站画面:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= 8, (
        f'按完门应立刻收场不等结算页:轮次={op._watchdog_round_count}')
    _assert_success_data(result.data, ['走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_floor_type_missed_before_press_presses_once(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """人站在门前还没按键时「楼层类型」漏认一帧(按帧打桩):不当成功,
    照按键那一段按一次;按过键以后「楼层类型」消失才以「已进入下一站」
    收场(全程只按一次交互键,按过键后不再有按住前进的段)。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN, 'exit': ('on_polls', 3)},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    hint_id = id(_phase_frame(fixture_controller, 1))
    _install_fakes(
        monkeypatch,
        [[]],
        doors={spawn_id: [None], hint_id: [None]},
        explore_false={id(_phase_frame(fixture_controller, 2))},
    )
    approach_calls, _stop_checks = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, '已站在随意门正前方')],
        advance=False)
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]
    # 「楼层类型」漏认打桩:只在门前那一帧判成没找到,其余帧照真识别
    door_frame = _phase_frame(fixture_controller, 1)
    real_find_area = op.round_by_find_area

    def _miss_floor_type_on_door_frame(screen, screen_name, area_name, **kwargs):
        result = real_find_area(screen, screen_name, area_name, **kwargs)
        if screen is door_frame and area_name == region_mod.AREA_FLOOR_TYPE:
            return OperationRoundResult(
                result=OperationRoundResultEnum.FAIL, status='打桩:这一帧漏认楼层类型')
        return result

    monkeypatch.setattr(op, 'round_by_find_area', _miss_floor_type_on_door_frame)

    result = _run_execute(test_context, op)

    assert result.success, f'按过键以后「楼层类型」消失应收场:status={result.status!r}'
    assert result.status == DivUniRunCombatRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [
        test_context.game_config.key_interact], (
        f'漏认一帧应照按键那一段按一次,全程只按这一下:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 2, (
        f'漏认帧不应报成功,应按键推进到下一站画面:phase_idx={fixture_controller.phase_idx}')
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'人到门跟前就松键,按过键后不应再按住前进:'
        f'{fixture_controller.recorded_moves}')
    _assert_success_data(result.data, ['走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
