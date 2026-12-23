"""DivUniApproachEventFrame(差分宇宙走到事件画框跟前按交互键)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),画面判定走
真实画面识别(起点画面、事件页、键帽模板);交互提示文字按帧打桩保确定,
只有主线一条走真实识别(存档帧上键帽和文字都在);门板颜色函数走真实的
(事件站相关帧离线核对 find_pink_door 都认不出,「到门旁」那条按剧本打桩
交一个占满高度的门板框);find_event_frames 恒交空列表,对齐分支那条把它
打桩成交位置框(锁的是「拿到框以后怎么走」,模型来了函数换实现、这条不改)。

锁的设计约定(出处:被测 op 类 DivUniApproachEventFrame 的类说明;
skills/sr-od-dev-div-uni/references/层操作单元规范.md §5.2 的退化走法):
- 主线:出生点直走每步 0.3 秒、每步看右下角,出「F 事件」按一次交互键,
  认出事件页以「已按交互键,事件页出来了(页面名)」收场;
- 走到门旁:后退 3 步各 0.6 秒,先往左、再往右走过中线、回中线(步数随常量
  PROBE_STEPS_PER_SIDE,各 0.3 秒),都没出「F 事件」以「这排没有了」收场,
  全程不按交互键;
- probe_only=True:不直走,后退 1 步就左右横移试探,收场文字写「后退 1 步」;
- 「随意门」「丰厚战利品」提示不按键,分别以门醒 / 战利品两个成功状态收场;
- 键帽在、文字连着 3 轮没读到才失败,中间读到一次名字计数就清零;
- 起点在三张事件页上:起点判定失败、零动作;
- 对齐分支:框在中线右边超过 60 像素按右键 0.15 秒横移,进了 60 像素按
  前进键 0.3 秒往前走,框没了回直走,出提示照按。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import sr_od.application.div_uni.operations.run.div_uni_approach_event_frame as approach_mod
from sr_od.application.div_uni.operations.run.div_uni_approach_event_frame import (
    DivUniApproachEventFrame,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    DoorTarget,
    EventFrame,
)

_EXPLORE_SPAWN: tuple[str, str] = ('差分宇宙-探索', '事件站')
#: 一框站出生点(找画框函数的真样本「远」;直走路上门板被画框挡着,离线核对
#: find_pink_door 认不出)
_EXPLORE_EVENT_HINT: tuple[str, str] = ('差分宇宙-探索', '事件站-画框跟前F事件')
_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_EXPLORE_LOOT_HINT: tuple[str, str] = ('差分宇宙-探索', '事件站-丰厚战利品提示')
_EXPLORE_ALL_DONE: tuple[str, str] = ('差分宇宙-探索', '事件站-做完最后一个门醒')
_EVENT_DIALOG: tuple[str, str] = ('差分宇宙-事件对话', '对话中')


class _WatchedDivUniApproachEventFrame(WatchdogOperationMixin, DivUniApproachEventFrame):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 200

    def __init__(self, ctx: SrTestContext, **kwargs) -> None:
        DivUniApproachEventFrame.__init__(self, ctx, **kwargs)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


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


def _phase_frame(ctrl: FixtureController, idx: int):
    """取剧本第 idx 个 phase 的帧对象(harness 按帧缓存,与运行时
    last_screenshot 是同一对象,可用同一性比较)。"""
    old_idx = ctrl._phase_idx
    ctrl._phase_idx = idx
    try:
        return ctrl.current_frame
    finally:
        ctrl._phase_idx = old_idx


def _stub_read_text(
    monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
    texts: list[tuple[int, str]],
) -> None:
    """交互提示文字打桩:按画面帧返回(键帽模板每轮照常真匹配;分发理由同
    test_div_uni_run_adventure_region 的同名打桩)。帧在首次调用时才解析
    (打桩先于 set_phases 建)。"""
    entries: list[tuple[object, str]] | None = None

    def _read(ctx, screen, screen_name, area_name) -> str:
        nonlocal entries
        if entries is None:
            entries = [(_phase_frame(ctrl, idx), text) for idx, text in texts]
        for frame, text in entries:
            if screen is frame:
                return text
        return ''

    monkeypatch.setattr(approach_mod, 'read_area_text', _read)


def _stub_event_frames_by_call(
    monkeypatch: pytest.MonkeyPatch, boxes_by_call: list[list[EventFrame]],
) -> list[list[EventFrame]]:
    """find_event_frames 打桩:按调用次序逐次交位置框,用尽后交空列表;
    返回逐次交的框供断言。"""
    calls: list[list[EventFrame]] = []

    def _find(ctx, screen) -> list[EventFrame]:
        idx = min(len(calls), len(boxes_by_call) - 1) if boxes_by_call else 0
        boxes = boxes_by_call[idx] if idx < len(boxes_by_call) else []
        calls.append(boxes)
        return list(boxes)

    monkeypatch.setattr(approach_mod, 'find_event_frames', _find)
    return calls


def _stub_door_from_phase(
    monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
    door_phase: int, door_rect: tuple[int, int, int, int],
) -> None:
    """门板颜色函数打桩:从第 door_phase 个剧本画面起交一个占满高度的
    门板框;之前的画面走真实识别(一框站直走的路上门板被画框挡着,离线
    核对这些帧认不出)。"""
    real_find = approach_mod.find_pink_door

    def _find(ctx, screen):
        if ctrl.phase_idx >= door_phase:
            return DoorTarget(*door_rect)
        return real_find(ctx, screen)

    monkeypatch.setattr(approach_mod, 'find_pink_door', _find)


def _assert_no_action(ctrl: FixtureController) -> None:
    """一次按键、一步走动、一次点击都没有。"""
    assert ctrl.recorded_btn_taps == [], f'不应按任何键:{ctrl.recorded_btn_taps}'
    assert ctrl.recorded_moves == [], f'不应走动:{ctrl.recorded_moves}'
    assert ctrl.recorded_clicks == [], f'不应点击:{ctrl.recorded_clicks}'


def test_straight_walk_presses_event_hint_opens_event_page(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """主线(提示文字走真实识别):出生点直走 3 步都是按前进键 0.3 秒、
    每步看一次右下角;读到「事件」按一次交互键;认出事件页以
    「已按交互键,事件页出来了(「差分宇宙-事件对话」)」成功收场。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_EVENT_HINT, _EVENT_DIALOG]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN, 'exit': ('on_polls', 4)},
        {'frame': _EXPLORE_EVENT_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _EVENT_DIALOG},
    ])
    op = _WatchedDivUniApproachEventFrame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'直走踩到提示应成功收场:status={result.status!r}'
    assert result.status == (
        f'{DivUniApproachEventFrame.STATUS_EVENT_PAGE_OUT}(「{_EVENT_DIALOG[0]}」)'), (
        f'收场状态应带事件页画面名:{result.status!r}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert walk_moves == [('w', DivUniApproachEventFrame.WALK_STEP_SECONDS)] * 3, (
        f'应直走 3 步、每步 0.3 秒:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [
        test_context.game_config.key_interact], (
        f'读到「事件」应按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到事件页画面:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachEventFrame.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_reach_door_then_back_off_and_probe_left_first(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """直走 2 步后门板框占满搜索区高度(桩):记「直走 2 步到门旁」,后退
    3 步各 0.6 秒,先往左、再往右走过中线、回中线(各 0.3 秒,步数随常量
    PROBE_STEPS_PER_SIDE),都没
    出「F 事件」以「这排没有了」收场;全程没按过交互键(锁的约定:到门旁
    以后不再前进,横移序列先左后右、试完回中线)。"""
    frames = [_EXPLORE_SPAWN]
    _require_screens(test_context, frames)
    _stub_read_text(monkeypatch, fixture_controller, [])
    _stub_door_from_phase(monkeypatch, fixture_controller, 1,
                          (900, 120, 1020, 780))
    fixture_controller.set_phases([
        # on_polls 4 = 起点判定 1 轮 + 直走 2 轮 + 检出门旁那轮(harness 的
        # on_polls 在该轮截图后、节点运行前推进,桩按 phase_idx 分发)
        {'frame': _EXPLORE_SPAWN, 'exit': ('on_polls', 4)},
        {'frame': _EXPLORE_SPAWN},
    ])
    op = _WatchedDivUniApproachEventFrame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'两侧都没试出提示应收场「这排没有了」:status={result.status!r}'
    probe = DivUniApproachEventFrame.PROBE_STEPS_PER_SIDE
    assert result.status == (
        f'{DivUniApproachEventFrame.STATUS_NOTHING_LEFT}：直走 2 步到门旁，'
        f'往左 {probe} 步、再往右 {probe} 步，都没出「F 事件」'), (
        f'收场状态应写怎么到的门旁和两侧试探:{result.status!r}')
    moves = fixture_controller.recorded_moves
    assert [m for m in moves if m[0] == 'w'] == [
        ('w', DivUniApproachEventFrame.WALK_STEP_SECONDS)] * 2, (
        f'到门旁前应直走 2 步:{moves}')
    assert [m for m in moves if m[0] == 's'] == [
        ('s', DivUniApproachEventFrame.BACK_STEP_SECONDS)] * 3, (
        f'到门旁应后退 3 步、每步 0.6 秒:{moves}')
    sides = [m for m in moves if m[0] in ('a', 'd')]
    assert [d for d, _ in sides] == ['a'] * probe + ['d'] * (probe * 2) + ['a'] * probe, (
        f'横移序列应先左、再右两倍、回中线:{sides}')
    assert all(sec == DivUniApproachEventFrame.SIDE_STEP_SECONDS for _, sec in sides), (
        f'横移每步 0.3 秒:{sides}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'这排没有了不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachEventFrame.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_probe_only_backs_off_then_probes_left_first(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """probe_only=True(做完一件事以后再找):不直走,后退 1 步 0.6 秒,先往
    左、再往右走过中线、回中线(各 0.3 秒,步数随常量 PROBE_STEPS_PER_SIDE),
    收场文字写「后退 1 步」;
    全程没按过交互键、没有前进的一步。"""
    frames = [_EXPLORE_ALL_DONE]
    _require_screens(test_context, frames)
    _stub_read_text(monkeypatch, fixture_controller, [])
    fixture_controller.set_phases([{'frame': _EXPLORE_ALL_DONE}])
    op = _WatchedDivUniApproachEventFrame(test_context, probe_only=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'两侧都没试出提示应收场「这排没有了」:status={result.status!r}'
    probe = DivUniApproachEventFrame.PROBE_STEPS_PER_SIDE
    assert result.status == (
        f'{DivUniApproachEventFrame.STATUS_NOTHING_LEFT}：'
        f'后退 {DivUniApproachEventFrame.BACK_STEPS_PROBE} 步，'
        f'往左 {probe} 步、再往右 {probe} 步，都没出「F 事件」'), (
        f'收场状态应写「后退 1 步」和两侧试探:{result.status!r}')
    moves = fixture_controller.recorded_moves
    assert [m for m in moves if m[0] == 'w'] == [], (
        f'probe_only 不应直走:{moves}')
    assert [m for m in moves if m[0] == 's'] == [
        ('s', DivUniApproachEventFrame.BACK_STEP_SECONDS)], (
        f'应后退 1 步、0.6 秒:{moves}')
    sides = [m for m in moves if m[0] in ('a', 'd')]
    assert [d for d, _ in sides] == ['a'] * probe + ['d'] * (probe * 2) + ['a'] * probe, (
        f'横移序列应先左、再右两倍、回中线:{sides}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'这排没有了不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachEventFrame.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_door_awake_and_loot_hints_return_without_press(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """两段:右下角提示是「随意门」→ 以「门已经醒了」收场;是「丰厚战利品」
    → 以「站到了战利品箱前」收场(不按键,开箱归调用方)。两段都一步没走、
    一次键没按、一次点击没有。"""
    frames = [_EXPLORE_DOOR_HINT, _EXPLORE_LOOT_HINT]
    _require_screens(test_context, frames)
    for hint_frame, expected_status in (
            (_EXPLORE_DOOR_HINT, DivUniApproachEventFrame.STATUS_DOOR_AWAKE),
            (_EXPLORE_LOOT_HINT, DivUniApproachEventFrame.STATUS_AT_LOOT)):
        fixture_controller.set_phases([{'frame': hint_frame}])
        # 「随意门」帧的文字打桩成读出「随意门」,战利品帧打桩成「丰厚战利品」
        _stub_read_text(monkeypatch, fixture_controller,
                        [(0, '随意门' if hint_frame is _EXPLORE_DOOR_HINT else '丰厚战利品')])
        op = _WatchedDivUniApproachEventFrame(test_context)
        op._init_watchdog()  # type: ignore[attr-defined]

        result = _run_execute(test_context, op)

        assert result.success, f'{hint_frame[1]} 应以成功收场:status={result.status!r}'
        assert result.status == expected_status, (
            f'{hint_frame[1]} 收场状态应为「{expected_status}」:{result.status!r}')
        _assert_no_action(fixture_controller)
        assert op._watchdog_round_count <= _WatchedDivUniApproachEventFrame.watchdog_max_rounds, (
            '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_on_event_page_fails_without_action(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点停在事件页上(对话中帧,真实画面识别认出):起点判定失败,状态
    写明人在哪张事件页;零动作,不点任何东西。"""
    frames = [_EVENT_DIALOG]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([{'frame': _EVENT_DIALOG}])
    op = _WatchedDivUniApproachEventFrame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点在事件页上应失败:{result.status!r}'
    assert result.status == (
        f'起点不对，人已经停在事件页上(「{_EVENT_DIALOG[0]}」)，'
        f'本操作单元从对局探索发起'), (
        f'失败状态应写明人在哪张事件页:{result.status!r}')
    _assert_no_action(fixture_controller)
    assert op._watchdog_round_count <= _WatchedDivUniApproachEventFrame.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_align_branch_walks_by_frame_box(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """对齐分支(锁「拿到框以后怎么走」;find_event_frames 打桩,模型来了
    函数换实现、这条不改):第 1 轮框中心在中线右边 340 像素(超过 60)→ 按
    右键 0.15 秒横移一步;第 2 轮框中心 980(进了 60 像素)→ 按前进键 0.3 秒
    往前走;第 3 轮起交空 → 回直走(再走一步);出「F 事件」照按交互键。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_EVENT_HINT, _EVENT_DIALOG]
    _require_screens(test_context, frames)
    _stub_read_text(monkeypatch, fixture_controller, [(1, '事件')])
    stubbed = _stub_event_frames_by_call(monkeypatch, [
        [EventFrame(1150, 300, 1450, 700)],   # 中心 1300:中线右边 340 像素
        [EventFrame(830, 300, 1130, 700)],    # 中心 980:偏差 20,进了容差
        [],
    ])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN, 'exit': ('on_polls', 4)},
        {'frame': _EXPLORE_EVENT_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _EVENT_DIALOG},
    ])
    op = _WatchedDivUniApproachEventFrame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'对齐后走到提示应收场:status={result.status!r}'
    assert fixture_controller.recorded_moves == [
        ('d', DivUniApproachEventFrame.ALIGN_STEP_SECONDS),
        ('w', DivUniApproachEventFrame.WALK_STEP_SECONDS),
        ('w', DivUniApproachEventFrame.WALK_STEP_SECONDS),
    ], (f'应先按右键横移对齐、进了容差按前进键、框没了回直走:'
        f'{fixture_controller.recorded_moves}')
    assert len(stubbed) == 3, f'find_event_frames 应被调 3 次:{stubbed}'
    assert fixture_controller.recorded_btn_taps == [
        test_context.game_config.key_interact], (
        f'出「F 事件」应按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert result.status == (
        f'{DivUniApproachEventFrame.STATUS_EVENT_PAGE_OUT}(「{_EVENT_DIALOG[0]}」)'), (
        f'收场状态应带事件页画面名:{result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniApproachEventFrame.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_hint_text_miss_count_is_consecutive(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """键帽在、提示文字连着 3 轮没读到才失败(第 3 轮),中间读到一次名字计数
    就清零:没读到 1 轮 → 读到别的名字 1 轮 → 再连着没读到,要到重新连着
    第 3 轮才失败(读文字共 5 次),不是累计到第 3 次没读到就失败。"""
    frames = [_EXPLORE_EVENT_HINT]
    _require_screens(test_context, frames)
    texts = ['', '调查', '', '', '']
    read_calls: list[str] = []

    def _read(ctx, screen, screen_name, area_name) -> str:
        text = texts[min(len(read_calls), len(texts) - 1)]
        read_calls.append(text)
        return text

    monkeypatch.setattr(approach_mod, 'read_area_text', _read)
    fixture_controller.set_phases([{'frame': _EXPLORE_EVENT_HINT}])
    op = _WatchedDivUniApproachEventFrame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'连着没读到应失败:{result.status!r}'
    assert result.status == '右下角有交互提示，文字连续 3 轮没读到', (
        f'失败状态应写明连着几轮没读到:{result.status!r}')
    assert read_calls == texts, (
        f'读到名字那次应把计数清零,之后重新连着 3 轮才失败:{read_calls}')
    assert fixture_controller.recorded_btn_taps == [], '一次键都不按'
