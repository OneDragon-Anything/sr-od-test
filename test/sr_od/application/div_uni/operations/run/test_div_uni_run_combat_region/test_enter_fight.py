from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_combat_region._combat_region_fixtures import (
    _EXPLORE_SLEEP_DOOR,
    _NEXT_STATION,
    _assert_fail_data,
    _box,
    _door,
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

from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)


def test_missed_box_ignored_then_second_miss_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """攻击框认错:打空一次不失败,记住位置接着走——同一位置的框再出现
    不再进战斗(假的认框函数照生产的 ignore 口径把它滤掉);换个位置出框
    才进战斗;第二次打空整层失败,状态带「累计 2 次」。"""
    frames = [_EXPLORE_SLEEP_DOOR, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SLEEP_DOOR},
        {'frame': _NEXT_STATION},
    ])
    spawn_id = id(_phase_frame(fixture_controller, 0))
    box_a = _box(500, 500)
    box_b = _box(900, 500)
    # 前 11 次认框都是同一位置的框(第 1 次进战斗打空,之后的被 ignore 滤掉),
    # 第 12 次(走途中)换成新位置的框,下一次(停稳连认)还是它
    finder, _door_stub, _explore = _install_fakes(
        monkeypatch,
        [[box_a]] + [[box_a]] * 10 + [[box_b], [box_b]],
        doors={spawn_id: [_door(99)]},
        states={spawn_id: [('睡着', '睡眼')]},
        explore_false={id(_phase_frame(fixture_controller, 1))},
    )
    fight_record: list[dict] = []
    _stub_fight_op(monkeypatch, fight_record, fixture_controller,
                   results=[(False, DivUniEnterFight.STATUS_MISSED, 0, False)])
    _stub_approach_door(monkeypatch, fixture_controller,
                        [(True, '已站在随意门正前方')])
    op = _WatchedDivUniRunCombatRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'打空累计到封顶应失败:status={result.status!r}'
    assert result.status == ('认到的攻击框按了秘技和攻击都没打中,累计 2 次'
                             ';这一层还没做成别的事'), (
        f'失败状态应带打空累计:{result.status!r}')
    assert len(fight_record) == 2, f'两次打空应各调一次战斗 op:{fight_record}'
    assert finder.calls[0][1] == (), f'第一枪前没有不再信的位置:{finder.calls}'
    assert finder.calls[1][1] == ((500, 500),), (
        f'打空以后同一位置应进 ignore 名单:{finder.calls}')
    assert len(finder.calls) == 13, (
        f'走途中认到与停稳连认各认一次,调用数应与剧本一致:{len(finder.calls)}')
    assert _hold_moves(fixture_controller) == [
        ('按住前进', False), ('松开前进',)], (
        f'打空一次应接着往前走,新位置的框认到才松键:'
        f'{fixture_controller.recorded_moves}')
    _assert_fail_data(result.data, [], '攻击框打空')
    assert op._watchdog_round_count <= _WatchedDivUniRunCombatRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
