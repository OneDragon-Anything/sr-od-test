from __future__ import annotations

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
    _WatchedDivUniEnterFight,
)
from test.sr_od.application.div_uni.operations.run.test_div_uni_enter_fight._enter_fight_fixtures import (
    fixture_controller as fixture_controller,
)

import sr_od.application.div_uni.operations.run.div_uni_enter_fight as fight_mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_choose_bless import (
    DivUniChooseBless,
)
from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)

_POPUP: tuple[str, str] = ('差分宇宙-说明弹窗', '获得站点卡')

_CURIO_UNSELECTED: tuple[str, str] = ('差分宇宙-选择奇物', '未选')

_BATTLE_FAIL: tuple[str, str] = ('大世界-战斗失败', '战斗失败')

_TRANSITION: tuple[str, str] = ('大世界', '普通')

_STUCK_PAGE: tuple[str, str] = ('差分宇宙-选择下一站', '未选')


def test_battle_fail_screen_fails_with_status(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """认出「大世界-战斗失败」:失败「这场战斗打输了」,零动作
    (失败页的「点击空白区域继续」不应被当成说明弹窗去点空白)。"""
    _require_screens(test_context, [_BATTLE_FAIL])
    _stub_box_finder(monkeypatch, [[]])
    fixture_controller.set_phases([{'frame': _BATTLE_FAIL}])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'战斗失败应失败收场:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_BATTLE_LOST, (
        f'失败状态应为「这场战斗打输了」:status={result.status!r}')
    assert fixture_controller.attack_count == 0, '失败页不应攻击'
    assert fixture_controller.recorded_moves == [], (
        f'失败页不应走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_clicks == [], (
        f'失败页不应点空白:{fixture_controller.recorded_clicks}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_post_battle_stuck_on_unknown_page_fails_with_screen_name(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """战后停在战斗画面、弹窗、对局探索、战后选择页都不是的页面(实机场景
    是愿力满盈页,这里用没有关闭文字的选择下一站帧代它,不触发关弹窗循环):
    认不出的画面只等,直到轮数封顶(MAX_WAIT_ROUNDS)才失败,状态带最后
    认出的画面名;失败前只应有关弹窗那一下点击、零攻击。"""
    frames = [_POPUP, _STUCK_PAGE]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[]])
    fixture_controller.set_phases([
        {'frame': _POPUP,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _STUCK_PAGE},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'停在别的页面应等满封顶才失败:status={result.status!r}'
    assert '等战斗结束超时' in (result.status or ''), (
        f'失败状态应写明等战斗结束超时:status={result.status!r}')
    assert '差分宇宙-选择下一站' in (result.status or ''), (
        f'失败状态应带上认出的画面名:status={result.status!r}')
    assert fixture_controller.attack_count == 0, '停在别的页面不应攻击'
    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '说明弹窗应先被点空白关掉'
    assert len(fixture_controller.recorded_clicks) == 1, (
        f'停在别的页面只应有关弹窗那一下点击:{fixture_controller.recorded_clicks}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_battle_and_transition_keeps_waiting(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """战斗画面(is_in_battle 任一全程图标命中,这里用「自动战斗中」帧只
    命中一个图标)和认不出的过场都只等:两种等待都出现,不失败,打完照常
    选一页祝福、回对局探索收场。"""
    frames = [_EXPLORE_ENEMY, _BATTLE_AUTO, _TRANSITION, _BLESS_UNSELECTED,
              _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', _ATTACK_CENTER)},
        {'frame': _BATTLE_AUTO, 'exit': ('on_polls', 2)},
        {'frame': _TRANSITION, 'exit': ('on_polls', 2)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'战斗画面和过场应只等不失败:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'收场状态应为「这一场打完了」:status={result.status!r}')
    assert len(bless_record) == 1, f'打完应选一页祝福:{bless_record}'
    assert op.fights_started == 1, (
        f'战斗画面应记一场:fights_started={op.fights_started}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_transition_after_attack_keeps_waiting(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按过键以后的过场:回判定、交战后处理只等,直到战斗画面、战后页面
    出现,回对局探索收场;过场期不失败。"""
    frames = [_EXPLORE_ENEMY, _TRANSITION, _BATTLE_AUTO, _BLESS_UNSELECTED,
              _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', _ATTACK_CENTER)},
        # 过场画面停 3 轮截图(判定轮 + 两轮战后)后推进到战斗画面
        {'frame': _TRANSITION, 'exit': ('on_polls', 3)},
        {'frame': _BATTLE_AUTO, 'exit': ('on_polls', 2)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'过场只等不该失败:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'收场状态应为「这一场打完了」:status={result.status!r}')
    # 开战攻击 1 次 + 回探索后盲打 2 次;过场期与战斗期都不攻击
    assert fixture_controller.attack_count == 3, (
        f'过场期不应再次攻击,收场前盲打各一轮:attack_count={fixture_controller.attack_count}')
    assert len(bless_record) == 1, f'祝福应交子 op 选一次:{bless_record}'
    assert fixture_controller.phase_idx == 4, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_two_bless_pages_then_popup_closed_by_self(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """战后连着两页祝福 → 说明弹窗 → 对局探索:选祝福子 op 被发起两次,
    说明弹窗由本 op 自己关掉,最后以「这一场打完了」收场(一页一派发)。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _BLESS_UNSELECTED, _POPUP,
              _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', _ATTACK_CENTER)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _POPUP, 'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(bless_record) == 2, f'两页祝福应各派一次子 op:{bless_record}'
    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '说明弹窗应由本 op 关掉'
    assert result.success, f'两页祝福加弹窗应正常收场:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'收场状态应为「这一场打完了」:status={result.status!r}')
    assert fixture_controller.phase_idx == 4, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op.fights_started == 1, (
        f'一场出两页祝福只应记一场:fights_started={op.fights_started}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_curio_page_after_bless_handed_to_curio_sub_op(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """战后祝福页 → 奇物页 → 对局探索:奇物页交给选奇物的子 op,各自派一次,
    最后以「这一场打完了」收场。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _CURIO_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    bless_record: list[dict] = []
    curio_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    _stub_sub_op(monkeypatch, 'DivUniChooseCurio', curio_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', _ATTACK_CENTER)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _CURIO_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(bless_record) == 1, f'祝福页应派一次选祝福:{bless_record}'
    assert len(curio_record) == 1, f'奇物页应派一次选奇物:{curio_record}'
    assert curio_record[0] == {}, f'选奇物子 op 应不带选卡参数:{curio_record}'
    assert result.success, f'祝福加奇物应正常收场:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'收场状态应为「这一场打完了」:status={result.status!r}')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_wrong_start_from_sub_op_retries_without_failing(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """选祝福子 op 报起点不对(派早了,画面还在切换):本 op 不失败,回去
    重新认画面再派,子 op 第二次成功后照常收场。"""
    frames = [_BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[]])
    _install_advancing_time(monkeypatch)
    calls: list[int] = []

    class _StubWrongStartThenOk:
        STATUS_WRONG_START = DivUniChooseBless.STATUS_WRONG_START

        def __init__(self, ctx, **kwargs) -> None:
            pass

        def execute(self) -> OperationResult:
            if len(calls) == 0:
                calls.append(1)
                return OperationResult(success=False,
                                       status=DivUniChooseBless.STATUS_WRONG_START)
            calls.append(1)
            fixture_controller._advance_phase()
            return OperationResult(success=True, status='已选完一页祝福')

    monkeypatch.setattr(fight_mod, 'DivUniChooseBless', _StubWrongStartThenOk)
    fixture_controller.set_phases([
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(calls) == 2, f'起点不对后应重新派一次(共两次):{calls}'
    assert result.success, f'派早了应自愈收场,不失败:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_NO_ENEMY, (
        f'收场状态应为「附近没有敌人了」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
