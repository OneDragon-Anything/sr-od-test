"""DivUniEnterFight(差分宇宙打完眼前的战斗)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),画面判定走真实
OCR(楼层类型 / 各战后标题),识别模型、战后子 op、init_for_sim_uni、秘技点
读数打桩;墙钟计时(连续没有提示框 / 连续没进战斗)用前进时钟快进,
fast_sleep 抽掉轮间等待后墙钟不走,生产秒值(2 秒 / 20 秒)不变。

锁的设计约定:
- 起点:对局探索去攻击;不在对局探索(战斗中/战后页面)交战后处理,起点在
  祝福页时不攻击直接收尾;第一次进起点、对局探索和「战斗或战后页面」标志
  都认不出时只等,连等 10 轮失败并带认出的画面名,攻击后的过场照旧只等
  不失败;
- 认到提示框:technique_first 开着且秘技点读数(两次一致)大于 0 按秘技,
  否则攻击,攻击后回起点节点重新判画面;
- 一直认到提示框但没进过战斗:秒数封顶有界失败「攻击没打中」(不会一直点);
- 战后说明弹窗逐层点空白关掉;「选择祝福」交 DivUniChooseBless、「选择方程」
  交 DivUniChooseEquation、「选择奇物」交 DivUniChooseCurio,子 op 失败本
  op 失败且状态同它,子 op 报起点不对(STATUS_WRONG_START)时当「画面还在
  切换」再看一轮,不失败;
- 秘技点不足弹出的补点窗口只点「取消」,不吃零食;
- 认出「大世界-战斗失败」失败「这场战斗打输了」,零点击(失败页的
  「点击空白区域继续」与说明弹窗关闭文字同位,先判战斗失败防误当弹窗);
- 回到对局探索且连续一段时间认不出提示框,以「附近没有敌人了」成功收场。
"""

from __future__ import annotations

from types import SimpleNamespace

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
from sr_od.application.div_uni.operations.run.div_uni_choose_bless import (
    DivUniChooseBless,
)
from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)

_EXPLORE_ENEMY: tuple[str, str] = ('差分宇宙-探索', '默认')
_EXPLORE_CLEAR: tuple[str, str] = ('差分宇宙-探索', '战后')
_EXPLORE_SPAWN: tuple[str, str] = ('差分宇宙-探索', '首领站出生点')
_BLESS_UNSELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')
_POPUP: tuple[str, str] = ('差分宇宙-说明弹窗', '获得站点卡')
_CURIO_UNSELECTED: tuple[str, str] = ('差分宇宙-选择奇物', '未选')
_BATTLE_FAIL: tuple[str, str] = ('大世界-战斗失败', '战斗失败')
_EVENT_DIALOG: tuple[str, str] = ('差分宇宙-事件对话', '对话中')
# 「过场」替身帧:楼层类型与战斗 / 战后标志都不命中
_TRANSITION: tuple[str, str] = ('大世界', '普通')

#: 攻击 = 对画面中心发一次 click,落进中心矩形即推进(打中进战斗/出战后页)
_ATTACK_CENTER: list[int] = [950, 530, 970, 550]
#: 快速恢复对话框「取消」按钮的位置框(画面档)
_CANCEL_RECT: list[int] = [592, 790, 903, 844]
_CANCEL_CENTER: tuple[int, int] = (747, 817)


class _WatchedDivUniEnterFight(WatchdogOperationMixin, DivUniEnterFight):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 160

    def __init__(self, ctx: SrTestContext, **kwargs) -> None:
        DivUniEnterFight.__init__(self, ctx, **kwargs)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


class _StubDetector:
    """识别模型替身:按剧本逐次返回类别,条目用尽后重复最后一条。

    script 每项 = (类别列表, 是否推进剧本画面);推进用于「打完回到下一
    画面」这类游戏自动流转。
    """

    def __init__(self, script: list[tuple[list[str], bool]],
                 ctrl: FixtureController | None = None) -> None:
        self.script: list[tuple[list[str], bool]] = script
        self.ctrl: FixtureController | None = ctrl
        self.calls: list[list[str]] = []

    def sim_uni_combat_detect(self, screen, screenshot_time: float):
        idx = min(len(self.calls), len(self.script) - 1)
        categories, advance = self.script[idx]
        self.calls.append(list(categories))
        if advance and self.ctrl is not None:
            self.ctrl._advance_phase()
        results = [SimpleNamespace(detect_class=SimpleNamespace(class_category=c))
                   for c in categories]
        return SimpleNamespace(results=results)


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


def _stub_init(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """识别模型加载打桩:记录调用次数,不加载真模型。"""
    calls: list[int] = []
    monkeypatch.setattr(test_context, 'init_for_sim_uni', lambda: calls.append(1))
    return calls


def _stub_detector(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                   script: list[tuple[list[str], bool]],
                   ctrl: FixtureController) -> _StubDetector:
    detector = _StubDetector(script, ctrl)
    monkeypatch.setattr(test_context, 'yolo_detector', detector)
    return detector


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

    fast_sleep 把轮间等待抽掉后,每轮耗时趋近 0,「连续 N 秒没有提示框 /
    没进过战斗」这类墙钟计时永远走不完;把被测模块的 ``time`` 换成本替身,
    让计时按调用次数确定地走完,生产秒值(2 秒 / 20 秒)不动。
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


def _install_advancing_time(monkeypatch: pytest.MonkeyPatch, step_seconds: float = 1.0) -> None:
    import time as time_module
    monkeypatch.setattr(fight_mod, 'time', _AdvancingTime(time_module, step_seconds))


def test_attack_then_bless_then_no_enemy_success(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """认到提示框 → 攻击 → 祝福页由子 op 选完一页 → 回对局探索认不出提示框,
    以「附近没有敌人了」成功收场;收场前攻击只发生过一次。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    init_calls = _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch,
                   [(['界面提示可攻击'], False), ([], False)], fixture_controller)
    _install_advancing_time(monkeypatch)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', _ATTACK_CENTER)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'打完一场应成功:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_NO_ENEMY, (
        f'收场状态应为「附近没有敌人了」:status={result.status!r}')
    assert init_calls, '起点节点应加载识别模型(init_for_sim_uni)'
    assert fixture_controller.attack_count == 1, (
        f'收场前应只攻击过一次:attack_count={fixture_controller.attack_count}')
    assert len(bless_record) == 1, f'祝福应交子 op 选一次:{bless_record}'
    assert bless_record[0] == {}, f'选祝福子 op 应不带选卡参数:{bless_record}'
    assert fixture_controller.recorded_moves == [], (
        f'战斗 op 不走路:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不开秘技不应按技能键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_alert_stuck_without_battle_fails_bounded(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """一直认到提示框但画面不离开对局探索(攻击没打中):秒数封顶后失败
    「攻击没打中」,攻击次数有界,不会一直点下去。"""
    _require_screens(test_context, [_EXPLORE_ENEMY])
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch,
                   [(['界面提示被锁定'], False)], fixture_controller)
    _install_advancing_time(monkeypatch)
    fixture_controller.set_phases([{'frame': _EXPLORE_ENEMY}])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'一直打不中应有界失败:status={result.status!r}'
    assert '攻击没打中' in (result.status or ''), (
        f'失败状态应写明攻击没打中:status={result.status!r}')
    assert 2 <= fixture_controller.attack_count <= 15, (
        f'失败前应攻击过多次且有界:attack_count={fixture_controller.attack_count}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_on_bless_page_claims_and_finishes(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点在祝福页(上一场还没收尾):不攻击,直接交战后处理选完一页祝福,
    回对局探索认不出提示框成功收场。"""
    frames = [_BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch, [([], False)], fixture_controller)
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
    assert fixture_controller.recorded_moves == [], (
        f'战斗 op 不走路:{fixture_controller.recorded_moves}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_technique_first_presses_technique_instead_of_attack(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """technique_first 开着且秘技点读到正值:按秘技而不是攻击,
    打完后照常选一页祝福、回对局探索收场。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch,
                   [(['界面提示可攻击'], False), ([], False)], fixture_controller)
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)
    tech_taps: list[int] = []

    def fake_use_technique() -> bool:
        tech_taps.append(1)
        fixture_controller.btn_tap(test_context.game_config.key_technique)
        return True

    monkeypatch.setattr(fixture_controller, 'use_technique', fake_use_technique,
                        raising=False)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'秘技开战应正常收尾:status={result.status!r}'
    assert tech_taps == [1], f'应按一次秘技:{tech_taps}'
    assert fixture_controller.attack_count == 0, (
        f'有秘技点时那一轮不应再攻击:attack_count={fixture_controller.attack_count}')
    assert test_context.game_config.key_technique in fixture_controller.recorded_btn_taps, (
        f'秘技应走技能键:{fixture_controller.recorded_btn_taps}')
    assert len(bless_record) == 1, f'祝福应交子 op 选一次:{bless_record}'
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_technique_point_misread_above_cap_falls_back_to_attack(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """technique_first 开着但秘技点读出比上限还大的数(实机把 4 读成过 7):
    按读错处理、不按秘技,改攻击开战。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch,
                   [(['界面提示可攻击'], False), ([], False)], fixture_controller)
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, DivUniEnterFight.MAX_TECHNIQUE_POINTS + 1)
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', [], fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', _ATTACK_CENTER)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'读错秘技点应退回攻击并正常收尾:status={result.status!r}'
    assert fixture_controller.recorded_btn_taps == [], (
        f'读错时不应按秘技:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.attack_count == 1, (
        f'读错时应攻击开战:attack_count={fixture_controller.attack_count}')


def test_fast_recover_dialog_cancelled_when_points_short(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按秘技后弹出补点窗口:只点「取消」,不吃零食,然后照常收场。
    补点窗口没有归档样本图,窗口的「在/不在」在测试里按剧本阶段打桩。"""
    frames = [_EXPLORE_ENEMY, _EXPLORE_CLEAR, _EXPLORE_SPAWN]
    _require_screens(test_context, frames)
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch,
                   [(['界面提示可攻击'], False), ([], False)], fixture_controller)
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)

    tech_taps: list[int] = []

    def fake_use_technique() -> bool:
        tech_taps.append(1)
        fixture_controller.btn_tap(test_context.game_config.key_technique)
        return True

    monkeypatch.setattr(fixture_controller, 'use_technique', fake_use_technique,
                        raising=False)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_click_in', _CANCEL_RECT)},
        {'frame': _EXPLORE_SPAWN},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    orig_find = op.round_by_find_area
    dialog_phase = 1

    def fake_find_area(screen, screen_name, area_name, **kwargs):
        if (screen_name, area_name) == ('快速恢复对话框', '快速恢复标题'):
            if fixture_controller.phase_idx == dialog_phase:
                return op.round_success(status=area_name)
        return orig_find(screen, screen_name, area_name, **kwargs)

    orig_click = op.round_by_find_and_click_area

    def fake_click_area(screen, screen_name, area_name, **kwargs):
        if (screen_name, area_name) == ('快速恢复对话框', '取消'):
            from one_dragon.base.geometry.point import Point
            fixture_controller.click(Point(*_CANCEL_CENTER))
            return op.round_success(status=area_name)
        return orig_click(screen, screen_name, area_name, **kwargs)

    monkeypatch.setattr(op, 'round_by_find_area', fake_find_area)
    monkeypatch.setattr(op, 'round_by_find_and_click_area', fake_click_area)

    result = _run_execute(test_context, op)

    assert result.success, f'取消补点窗口后应正常收场:status={result.status!r}'
    assert fixture_controller.click_hit_area('快速恢复对话框', '取消'), (
        f'补点窗口应点取消:{fixture_controller.recorded_clicks}')
    assert tech_taps == [1], f'应按一次秘技:{tech_taps}'
    assert fixture_controller.attack_count == 0, (
        f'有秘技点时不应攻击:attack_count={fixture_controller.attack_count}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_battle_fail_screen_fails_with_status(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """认出「大世界-战斗失败」:失败「这场战斗打输了」,零动作
    (失败页的「点击空白区域继续」不应被当成说明弹窗去点空白)。"""
    _require_screens(test_context, [_BATTLE_FAIL])
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch, [([], False)], fixture_controller)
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


def test_unrelated_start_screen_fails_after_wait(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第一次进起点、画面与战斗 / 战后无关(实机误触发场景:事件对话页):
    等 1 秒再看,连等 10 轮仍认不出失败「起点画面不是战斗或战后页面」,
    状态带认出的画面名,零攻击。"""
    _require_screens(test_context, [_EVENT_DIALOG])
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch, [([], False)], fixture_controller)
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


def test_transition_after_attack_keeps_waiting(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """攻击后重进起点、画面什么都认不出(过场):第二次以后进起点只等
    不失败,过场走完照常选一页祝福、回对局探索成功收场。"""
    frames = [_EXPLORE_ENEMY, _TRANSITION, _BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch,
                   [(['界面提示可攻击'], False), ([], False)], fixture_controller)
    _install_advancing_time(monkeypatch)
    bless_record: list[dict] = []
    _stub_sub_op(monkeypatch, 'DivUniChooseBless', bless_record, fixture_controller)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_click_in', _ATTACK_CENTER)},
        # 过场画面停 3 轮(on_polls 第 3 次截图返回旧帧并推进)
        {'frame': _TRANSITION, 'exit': ('on_polls', 3)},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniEnterFight(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'过场只等不该失败:status={result.status!r}'
    assert result.status == DivUniEnterFight.STATUS_NO_ENEMY, (
        f'收场状态应为「附近没有敌人了」:status={result.status!r}')
    assert fixture_controller.attack_count == 1, (
        f'过场期不应再次攻击:attack_count={fixture_controller.attack_count}')
    assert len(bless_record) == 1, f'祝福应交子 op 选一次:{bless_record}'
    assert fixture_controller.phase_idx == 3, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_two_bless_pages_then_popup_closed_by_self(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """战后连着两页祝福 → 说明弹窗 → 对局探索:选祝福子 op 被发起两次,
    说明弹窗由本 op 自己关掉,最后以「附近没有敌人了」收场(一页一派发)。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _BLESS_UNSELECTED, _POPUP,
              _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch,
                   [(['界面提示可攻击'], False), ([], False)], fixture_controller)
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
    assert result.status == DivUniEnterFight.STATUS_NO_ENEMY, (
        f'收场状态应为「附近没有敌人了」:status={result.status!r}')
    assert fixture_controller.phase_idx == 4, (
        f'应推进到战后对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_curio_page_after_bless_handed_to_curio_sub_op(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """战后祝福页 → 奇物页 → 对局探索:奇物页交给选奇物的子 op,各自派一次。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _CURIO_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch,
                   [(['界面提示可攻击'], False), ([], False)], fixture_controller)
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
    _stub_init(test_context, monkeypatch)
    _stub_detector(test_context, monkeypatch, [([], False)], fixture_controller)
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
