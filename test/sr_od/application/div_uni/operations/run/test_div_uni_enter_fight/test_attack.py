from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController
from test.sr_od.application.div_uni.operations.run.test_div_uni_enter_fight._enter_fight_fixtures import (
    _ATTACK_CENTER,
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

import sr_od.operations.technique as technique_mod
from one_dragon.base.geometry.point import Point
from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)

_EXPLORE_SPAWN: tuple[str, str] = ('差分宇宙-探索', '首领站出生点')

_CANCEL_RECT: list[int] = [592, 790, 903, 844]

_CANCEL_CENTER: tuple[int, int] = (747, 817)

_CONFIRM_RECT: list[int] = [1020, 790, 1330, 844]

_CONFIRM_CENTER: tuple[int, int] = (1175, 817)

_SNACK_CENTER: tuple[int, int] = (1175, 530)

# 弹窗三个按钮的拦截记录表:「奇巧零食」是模板大搜索框,画面中心的盲打点击
# 会落进去,「点没点按钮」按拦截记录断言,不按落点矩形判
_DIALOG_BUTTON_CENTERS: dict[str, tuple[int, int]] = {
    '取消': _CANCEL_CENTER,
    '确认': _CONFIRM_CENTER,
    '奇巧零食': _SNACK_CENTER,
}


class _NoRealSleepClock:
    """technique 模块的时钟替身:选完零食后的 ``time.sleep(0.5)`` 不真睡。

    fast_sleep 只桩 op 类族各模块的 ``time``,够不着 ``technique.py``。"""

    def sleep(self, seconds: float) -> None:
        return None

    def time(self) -> float:
        return 0.0


def test_technique_first_presses_technique_instead_of_attack(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """technique_first 开着且秘技点读到正值:按秘技而不是攻击,打完后照常
    选一页祝福、回对局探索;收场前的攻击都是盲打(没框接着打)。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)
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
    assert result.status == DivUniEnterFight.STATUS_FINISHED, (
        f'按过键的收场状态应为「这一场打完了」:status={result.status!r}')
    assert tech_taps == [1], f'应按一次秘技:{tech_taps}'
    assert test_context.game_config.key_technique in fixture_controller.recorded_btn_taps, (
        f'秘技应走技能键:{fixture_controller.recorded_btn_taps}')
    # 秘技那一轮不攻击;收场前回对局探索的盲打各点一次
    assert fixture_controller.attack_count == 2, (
        f'除盲打外不应再攻击:attack_count={fixture_controller.attack_count}')
    assert op.fights_started == 1, (
        f'秘技开战打进一场也应记一场:fights_started={op.fights_started}')
    assert len(bless_record) == 1, f'祝福应交子 op 选一次:{bless_record}'
    assert op._watchdog_round_count <= _WatchedDivUniEnterFight.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_technique_point_misread_above_cap_falls_back_to_attack(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """technique_first 开着但秘技点读出比上限还大的数(实机把 4 读成过 7):
    按读错处理、不按秘技,改攻击开战;收场前的攻击是回探索后的盲打。"""
    frames = [_EXPLORE_ENEMY, _BLESS_UNSELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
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
    # 开战攻击 1 次 + 回探索后盲打 2 次
    assert fixture_controller.attack_count == 3, (
        f'读错时应攻击开战:attack_count={fixture_controller.attack_count}')


def test_fast_recover_dialog_cancelled_when_snacks_disabled(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按秘技后弹出补点窗口、「只用奇巧零食」开关关着:只点「取消」,不点
    奇巧零食和确认,然后照常收场。补点窗口没有归档样本图,窗口的「在/不在」
    在测试里按剧本阶段打桩。"""
    frames = [_EXPLORE_ENEMY, _EXPLORE_CLEAR, _EXPLORE_SPAWN]
    _require_screens(test_context, frames)
    monkeypatch.setitem(test_context.game_config.data, 'use_quirky_snacks', False)
    # 调用序:判定(框A) → 攻击(框A,按秘技) → 刚按过三轮(空) → 盲打前判定(空)
    # → 盲打轮(先查弹窗:命中,点取消;不认框) → 之后的判定与盲打(空)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_click_in', _CANCEL_RECT)},
        {'frame': _EXPLORE_SPAWN},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    orig_find = op.round_by_find_area
    dialog_phase = 1
    dialog_clicks: list[str] = []

    def fake_find_area(screen, screen_name, area_name, **kwargs):
        if (screen_name, area_name) == ('快速恢复对话框', '快速恢复标题'):
            if fixture_controller.phase_idx == dialog_phase:
                return op.round_success(status=area_name)
        return orig_find(screen, screen_name, area_name, **kwargs)

    orig_click = op.round_by_find_and_click_area

    def fake_click_area(screen, screen_name, area_name, **kwargs):
        if screen_name == '快速恢复对话框' and area_name in _DIALOG_BUTTON_CENTERS:
            dialog_clicks.append(area_name)
            fixture_controller.click(Point(*_DIALOG_BUTTON_CENTERS[area_name]))
            return op.round_success(status=area_name)
        return orig_click(screen, screen_name, area_name, **kwargs)

    monkeypatch.setattr(op, 'round_by_find_area', fake_find_area)
    monkeypatch.setattr(op, 'round_by_find_and_click_area', fake_click_area)

    result = _run_execute(test_context, op)

    assert result.success, f'关闭补点窗口后应正常收场:status={result.status!r}'
    assert dialog_clicks == ['取消'], f'开关关着应只点取消:{dialog_clicks}'
    assert fixture_controller.click_hit_area('快速恢复对话框', '取消'), (
        f'取消点击应落在取消按钮上:{fixture_controller.recorded_clicks}')
    assert op._snack_result.use_consumable_times == 0, (
        f'开关关着不应吃零食:use_consumable_times={op._snack_result.use_consumable_times}')
    assert tech_taps == [1], f'应按一次秘技:{tech_taps}'
    # 取消之后按过键的收场走盲打(没框接着打),不再有别的秘技或按框攻击;
    # 盲打几次跟着计时走,不锁次数
    assert fixture_controller.attack_count >= 1, (
        f'关闭补点窗口以后应盲打着收场:attack_count={fixture_controller.attack_count}')


def test_fast_recover_dialog_eats_quirky_snacks_when_enabled(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按秘技后弹出补点窗口、「只用奇巧零食」开关开着:点「奇巧零食」和
    「确认」吃零食补点,不点取消;确认点击后弹窗消失,照常收场。补点窗口
    没有归档样本图,窗口的「在/不在」在测试里按剧本阶段打桩。"""
    frames = [_EXPLORE_ENEMY, _EXPLORE_CLEAR, _EXPLORE_SPAWN]
    _require_screens(test_context, frames)
    monkeypatch.setitem(test_context.game_config.data, 'use_quirky_snacks', True)
    # 调用序:判定(框A) → 攻击(框A,按秘技) → 刚按过三轮(空) → 盲打前判定(空)
    # → 盲打轮起弹窗命中:选奇巧零食、点确认(确认点击推进画面,弹窗消失)
    # → 之后的判定与盲打(空)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 5)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_key', test_context.game_config.key_technique)},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_click_in', _CONFIRM_RECT)},
        {'frame': _EXPLORE_SPAWN},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    orig_find = op.round_by_find_area
    dialog_phase = 1
    dialog_clicks: list[str] = []

    def fake_find_area(screen, screen_name, area_name, **kwargs):
        if (screen_name, area_name) == ('快速恢复对话框', '快速恢复标题'):
            if fixture_controller.phase_idx == dialog_phase:
                return op.round_success(status=area_name)
        return orig_find(screen, screen_name, area_name, **kwargs)

    orig_click = op.round_by_find_and_click_area

    def fake_click_area(screen, screen_name, area_name, **kwargs):
        if screen_name == '快速恢复对话框' and area_name in _DIALOG_BUTTON_CENTERS:
            dialog_clicks.append(area_name)
            fixture_controller.click(Point(*_DIALOG_BUTTON_CENTERS[area_name]))
            return op.round_success(status=area_name)
        return orig_click(screen, screen_name, area_name, **kwargs)

    monkeypatch.setattr(op, 'round_by_find_area', fake_find_area)
    monkeypatch.setattr(op, 'round_by_find_and_click_area', fake_click_area)
    # 选完零食后 technique.py 里的 time.sleep(0.5) 不在 fast_sleep 桩的覆盖范围,换不睡的替身
    monkeypatch.setattr(technique_mod, 'time', _NoRealSleepClock(), raising=False)

    result = _run_execute(test_context, op)

    assert result.success, f'吃零食后应正常收场:status={result.status!r}'
    assert dialog_clicks == ['奇巧零食', '确认'], (
        f'开关开着应选奇巧零食并点确认:{dialog_clicks}')
    assert op._snack_result.use_consumable_times == 1, (
        f'应吃 1 个零食(确认点击后弹窗消失):'
        f'use_consumable_times={op._snack_result.use_consumable_times}')
    assert tech_taps == [1], f'应按一次秘技:{tech_taps}'
    # 吃完零食按过键的收场走盲打(没框接着打),盲打几次跟着计时走,不锁次数
    assert fixture_controller.attack_count >= 1, (
        f'吃零食以后应盲打着收场:attack_count={fixture_controller.attack_count}')


def test_fast_recover_dialog_reselects_snack_for_second_dialog(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同一场战斗弹两次补点窗口:第一扇吃 1 个零食后按「暂无可用消耗品」
    点取消关掉,第二扇要重新先点「奇巧零食」再点确认(不能跳过选择直接
    确认);已吃个数不重置,两扇窗口合吃 2 个。补点窗口没有归档样本图,
    窗口的「在/不在」「暂无可用消耗品」都在测试里按剧本阶段打桩。"""
    frames = [_EXPLORE_ENEMY, _EXPLORE_CLEAR, _EXPLORE_SPAWN]
    _require_screens(test_context, frames)
    monkeypatch.setitem(test_context.game_config.data, 'use_quirky_snacks', True)
    # 调用序:判定(框A) → 攻击轮一(phase 推进后是 phase 1)第一扇窗:选零食+
    # 确认(之后打「暂无」桩) → 攻击轮二(phase 2,弹窗不在):复位选零食标记,
    # 认框仍有框,普通攻击(读数 0 不按秘技,刷新按过键窗口;on_polls 推进进
    # phase 3) → 刚按过几轮(空) → 盲打轮接住第二扇窗(phase 3)重新选零食+
    # 确认 → 预算到顶取消关窗(进 phase 4) → 判定与盲打(空)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 0)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_polls', 2)},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_click_in', _CANCEL_RECT)},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_polls', 2)},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_click_in', _CANCEL_RECT)},
        {'frame': _EXPLORE_SPAWN},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    orig_find = op.round_by_find_area
    dialog_phases = (1, 3)
    dialog_clicks: list[str] = []
    # 吃过 1 个后零食吃完:第一扇窗里点过确认后,「暂无可用消耗品」出现
    ran_out_after_first_confirm = [False]

    def fake_find_area(screen, screen_name, area_name, **kwargs):
        if (screen_name, area_name) == ('快速恢复对话框', '快速恢复标题'):
            if fixture_controller.phase_idx in dialog_phases:
                return op.round_success(status=area_name)
        if (screen_name, area_name) == ('快速恢复对话框', '暂无可用消耗品'):
            if (fixture_controller.phase_idx == 1
                    and ran_out_after_first_confirm[0]):
                return op.round_success(status=area_name)
        return orig_find(screen, screen_name, area_name, **kwargs)

    orig_click = op.round_by_find_and_click_area

    def fake_click_area(screen, screen_name, area_name, **kwargs):
        if screen_name == '快速恢复对话框' and area_name in _DIALOG_BUTTON_CENTERS:
            if area_name == '确认' and fixture_controller.phase_idx == 1:
                ran_out_after_first_confirm[0] = True
            dialog_clicks.append(area_name)
            fixture_controller.click(Point(*_DIALOG_BUTTON_CENTERS[area_name]))
            return op.round_success(status=area_name)
        return orig_click(screen, screen_name, area_name, **kwargs)

    monkeypatch.setattr(op, 'round_by_find_area', fake_find_area)
    monkeypatch.setattr(op, 'round_by_find_and_click_area', fake_click_area)
    # 选完零食后 technique.py 里的 time.sleep(0.5) 不在 fast_sleep 桩的覆盖范围,换不睡的替身
    monkeypatch.setattr(technique_mod, 'time', _NoRealSleepClock(), raising=False)

    result = _run_execute(test_context, op)

    assert result.success, f'两扇补点窗口后应正常收场:status={result.status!r}'
    assert dialog_clicks == ['奇巧零食', '确认', '取消', '奇巧零食', '确认', '取消'], (
        f'第二扇窗口应重新选零食再确认:{dialog_clicks}')
    assert op._snack_result.use_consumable_times == 2, (
        f'已吃个数应跨窗口接着算(两扇合吃 2 个):'
        f'use_consumable_times={op._snack_result.use_consumable_times}')
    # 读数打桩 0,全程不按秘技;弹窗处理只认画面,不依赖按键
    assert tech_taps == [], f'不应按秘技:{tech_taps}'
    # 吃完零食按过键的收场走盲打(没框接着打),盲打几次跟着计时走,不锁次数
    assert fixture_controller.attack_count >= 1, (
        f'吃零食以后应盲打着收场:attack_count={fixture_controller.attack_count}')


def test_fast_recover_dialog_reselects_after_self_closed_dialog(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """弹窗自己收掉的那条路也要复位选零食标记:第一扇窗吃 1 个零食点确认
    后,游戏自己把窗口收掉(没有取消那一步);第二扇窗再弹出时仍要重新先点
    「奇巧零食」。已吃个数跨窗口接着算。补点窗口没有归档样本图,窗口的
    「在/不在」在测试里按剧本阶段打桩。"""
    frames = [_EXPLORE_ENEMY, _EXPLORE_CLEAR, _EXPLORE_SPAWN]
    _require_screens(test_context, frames)
    monkeypatch.setitem(test_context.game_config.data, 'use_quirky_snacks', True)
    # 调用序:判定(框A) → 攻击轮一(phase 推进后是 phase 1)第一扇窗:选零食+
    # 确认,确认点击后游戏自己收窗(进 phase 2) → 攻击轮二(phase 2,弹窗不在):
    # 复位选零食标记,认框仍有框,普通攻击(读数 0 不按秘技,刷新按过键窗口;
    # on_polls 推进进 phase 3) → 刚按过几轮(空) → 盲打轮接住第二扇窗
    # (phase 3)重新选零食+确认(进 phase 4) → 判定与盲打(空)
    _stub_box_finder(monkeypatch, [[_box(600, 500)], [_box(600, 500)], []])
    _install_advancing_time(monkeypatch)
    _stub_technique_points(monkeypatch, 0)
    tech_taps: list[int] = []
    _stub_technique_press(monkeypatch, test_context, fixture_controller, tech_taps)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_ENEMY, 'exit': ('on_polls', 2)},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_click_in', _CONFIRM_RECT)},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_polls', 2)},
        {'frame': _EXPLORE_CLEAR, 'exit': ('on_click_in', _CONFIRM_RECT)},
        {'frame': _EXPLORE_SPAWN},
    ])
    op = _WatchedDivUniEnterFight(test_context, technique_first=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    orig_find = op.round_by_find_area
    dialog_phases = (1, 3)
    dialog_clicks: list[str] = []

    def fake_find_area(screen, screen_name, area_name, **kwargs):
        if (screen_name, area_name) == ('快速恢复对话框', '快速恢复标题'):
            if fixture_controller.phase_idx in dialog_phases:
                return op.round_success(status=area_name)
        return orig_find(screen, screen_name, area_name, **kwargs)

    orig_click = op.round_by_find_and_click_area

    def fake_click_area(screen, screen_name, area_name, **kwargs):
        if screen_name == '快速恢复对话框' and area_name in _DIALOG_BUTTON_CENTERS:
            dialog_clicks.append(area_name)
            fixture_controller.click(Point(*_DIALOG_BUTTON_CENTERS[area_name]))
            return op.round_success(status=area_name)
        return orig_click(screen, screen_name, area_name, **kwargs)

    monkeypatch.setattr(op, 'round_by_find_area', fake_find_area)
    monkeypatch.setattr(op, 'round_by_find_and_click_area', fake_click_area)
    # 选完零食后 technique.py 里的 time.sleep(0.5) 不在 fast_sleep 桩的覆盖范围,换不睡的替身
    monkeypatch.setattr(technique_mod, 'time', _NoRealSleepClock(), raising=False)

    result = _run_execute(test_context, op)

    assert result.success, f'两扇补点窗口后应正常收场:status={result.status!r}'
    assert dialog_clicks == ['奇巧零食', '确认', '奇巧零食', '确认'], (
        f'第二扇窗口应重新选零食再确认(全程不应点取消):{dialog_clicks}')
    assert op._snack_result.use_consumable_times == 2, (
        f'已吃个数应跨窗口接着算(两扇合吃 2 个):'
        f'use_consumable_times={op._snack_result.use_consumable_times}')
    # 读数打桩 0,全程不按秘技;弹窗处理只认画面,不依赖按键
    assert tech_taps == [], f'不应按秘技:{tech_taps}'
    # 吃完零食按过键的收场走盲打(没框接着打),盲打几次跟着计时走,不锁次数
    assert fixture_controller.attack_count >= 1, (
        f'吃零食以后应盲打着收场:attack_count={fixture_controller.attack_count}')
