"""DivUniRunAdventureRegion(差分宇宙做完冒险站的挑战)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),画面判定走
真实 OCR/模板(楼层类型、键帽、结束页两锚、说明弹窗关闭文字);「文本-
剩余时间」区域未进画面档、归档帧上也没有倒计时,倒计时识别与交互提示
文字按剧本打桩(识别归标定流程,不在这里锁);走到门前子 op 打桩。

锁的设计约定(出处:被测 op 类 docstring 与
skills/sr-od-dev-div-uni/references/区域-冒险.md):
- 主线:出生点先看一眼再往前走,每走一步回看站点状态;出「F 开始挑战」
  按交互键,倒计时出现算开始;「挑战结束」页点空白关掉(标题消失才算
  成);走到门前按交互键,「楼层类型」消失以「已进入下一站」收场;
- 走满 12 步没出「F 开始挑战」有界失败,状态带最后看到的提示;提示是
  别的字(实机见过「调查」)不当失败,照常往前走;
- 入口续跑四种起点(挑战说明弹窗开着、倒计时中、挑战结束页开着、已站
  在醒着的门前)各自从对应的那一步接着走,弹窗开着时先关掉;
- 等挑战超过封顶(max_challenge_seconds)失败,状态带等了多少秒和最后
  读到的剩余时间;
- 进门按交互键最多 3 次(剧本走不到,由节点封顶兜底)。
"""

from __future__ import annotations

import time

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import sr_od.application.div_uni.operations.run.div_uni_run_adventure_region as region_mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_run_adventure_region import (
    DivUniRunAdventureRegion,
)

_EXPLORE_SPAWN: tuple[str, str] = ('差分宇宙-探索', '首领站出生点')
_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_EXPLORE_COUNTDOWN: tuple[str, str] = ('差分宇宙-探索', '默认')
_EXPLORE_AFTER_CLOSE: tuple[str, str] = ('差分宇宙-探索', '第二位面战斗站战后')
_CHALLENGE_END: tuple[str, str] = ('差分宇宙-挑战结束', '击破0未达成')
_CHALLENGE_NOTICE: tuple[str, str] = ('差分宇宙-挑战说明弹窗', '敲罐子挑战')
_NEXT_STATION: tuple[str, str] = ('差分宇宙-选择下一站', '未选')


class _WatchedDivUniRunAdventureRegion(WatchdogOperationMixin, DivUniRunAdventureRegion):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 200

    def __init__(self, ctx: SrTestContext, **kwargs) -> None:
        DivUniRunAdventureRegion.__init__(self, ctx, **kwargs)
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


def _phase_key(ctrl: FixtureController, idx: int) -> str:
    name, state = ctrl._phases[idx]['frame']
    return f'{name}/{state}'


def _stub_challenge_running(
    monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
    true_phase_idxs: list[int],
) -> list[str]:
    """倒计时识别打桩:「文本-剩余时间」区域未建档、归档帧上没有倒计时,
    按画面帧返回挑战是否进行中(框架推进 phase 的那一轮,节点看到的帧比
    phase 下标旧一轮,按帧分发才稳定);返回逐次判定「画面/子态=True|False」
    供断言。帧在首次调用时才解析(打桩先于 set_phases 建)。"""
    calls: list[str] = []
    hit: dict[int, str] | None = None

    def _check(ctx, screen) -> bool:
        nonlocal hit
        if hit is None:
            hit = {id(_phase_frame(ctrl, i)): _phase_key(ctrl, i)
                   for i in true_phase_idxs}
        key = hit.get(id(screen))
        verdict = key is not None
        calls.append(f'{key if verdict else "其他帧"}={verdict}')
        return verdict

    monkeypatch.setattr(region_mod, 'is_challenge_running', _check)
    return calls


def _stub_read_text(
    monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
    texts: list[tuple[int, str]],
) -> None:
    """交互提示文字打桩:按画面帧返回(归档帧上没有挑战提示;分发理由同
    倒计时打桩)。帧在首次调用时才解析(打桩先于 set_phases 建)。"""
    entries: list[tuple[object, str]] | None = None

    def _read(ctx, screen, screen_name, area_name) -> str:
        nonlocal entries
        if entries is None:
            entries = [(_phase_frame(ctrl, idx), text) for idx, text in texts]
        for frame, text in entries:
            if screen is frame:
                return text
        return ''

    monkeypatch.setattr(region_mod, 'read_area_text', _read)


def _stub_approach_door(
    monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
    results: list[tuple[bool, str]],
) -> list[OperationResult]:
    """走到门前子 op 打桩:按 results 逐次返回(用尽后重复最后一条),
    成功时推进剧本画面;返回记录供断言调用次数与结果。"""
    calls: list[OperationResult] = []

    class _StubApproach:
        def __init__(self, ctx) -> None:
            pass

        def execute(self) -> OperationResult:
            idx = min(len(calls), len(results) - 1)
            success, status = results[idx]
            result = OperationResult(success=success, status=status)
            calls.append(result)
            if success:
                ctrl._advance_phase()
            return result

    monkeypatch.setattr(region_mod, 'DivUniApproachDoor', _StubApproach)
    return calls


def test_main_line_from_spawn_to_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """主线:出生点先看一眼 → 往前走一步 → 出「F 开始挑战」按交互键 →
    倒计时出现算开始 → 等出「挑战结束」页 → 点空白关掉(标题消失才算成)
    → 走到门前 → 按交互键、「楼层类型」消失,以「已进入下一站」收场。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_DOOR_HINT, _EXPLORE_COUNTDOWN,
              _CHALLENGE_END, _EXPLORE_AFTER_CLOSE, _EXPLORE_DOOR_HINT,
              _NEXT_STATION]
    _require_screens(test_context, frames)
    running_phases = _stub_challenge_running(
        monkeypatch, fixture_controller, [2])
    _stub_read_text(monkeypatch, fixture_controller,
                    [(1, '开始挑战'), (5, '随意门')])
    approach_calls = _stub_approach_door(
        monkeypatch, fixture_controller, [(True, DivUniRunAdventureRegion.STATUS_AT_DOOR)])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN, 'exit': ('on_polls', 3)},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _EXPLORE_COUNTDOWN, 'exit': ('on_polls', 2)},
        {'frame': _CHALLENGE_END,
         'exit': ('on_click_in', '差分宇宙-挑战结束', '区域-点击空白处关闭')},
        {'frame': _EXPLORE_AFTER_CLOSE},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'冒险站主线应成功:status={result.status!r}'
    assert result.status == DivUniRunAdventureRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == 1, (
        f'出生点看一眼后只走一步就到起点线:{fixture_controller.recorded_moves}')
    assert all(m[1] == DivUniRunAdventureRegion.WALK_STEP_SECONDS for m in walk_moves), (
        f'每步应按 0.5 秒:{walk_moves}')
    assert fixture_controller.recorded_btn_taps == [
        test_context.game_config.key_interact,
        test_context.game_config.key_interact,
    ], f'开始挑战与进门各按一次交互键:{fixture_controller.recorded_btn_taps}'
    assert fixture_controller.click_hit_area(
        '差分宇宙-挑战结束', '区域-点击空白处关闭'), '挑战结束页未被点空白关闭'
    assert '差分宇宙-探索/默认=True' in running_phases, (
        f'倒计时识别应在倒计时帧判为进行中:{running_phases}')
    assert len(approach_calls) == 1, f'应调一次走到门前子 op:{approach_calls}'
    assert fixture_controller.phase_idx == 6, (
        f'应推进到下一站画面:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_walk_cap_fails_with_last_hint(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """走满 12 步也没出「F 开始挑战」:有界失败,状态带最后看到的提示;
    提示是别的字(实机见过「调查」)不当失败,照常往前走;全程不按交互键。"""
    _require_screens(test_context, [_EXPLORE_SPAWN])
    _stub_challenge_running(monkeypatch, fixture_controller, [])
    _stub_read_text(monkeypatch, fixture_controller, [(0, '调查')])
    fixture_controller.set_phases([{'frame': _EXPLORE_SPAWN}])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'走满步数应有界失败:status={result.status!r}'
    assert '没找到挑战起点线' in (result.status or ''), (
        f'失败状态应写明没找到起点线:status={result.status!r}')
    assert str(DivUniRunAdventureRegion.MAX_WALK_STEPS) in (result.status or ''), (
        f'失败状态应带步数:{result.status!r}')
    assert '「调查」' in (result.status or ''), (
        f'失败状态应带最后看到的提示:{result.status!r}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == DivUniRunAdventureRegion.MAX_WALK_STEPS, (
        f'应正好走满 {DivUniRunAdventureRegion.MAX_WALK_STEPS} 步:{len(walk_moves)}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'没到起点线不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_resume_from_challenge_notice_popup(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """入口续跑一:挑战说明弹窗还开着——先点空白关掉,再从站里接着走。"""
    frames = [_CHALLENGE_NOTICE, _EXPLORE_SPAWN, _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    _stub_challenge_running(monkeypatch, fixture_controller, [])
    _stub_read_text(monkeypatch, fixture_controller, [(2, '随意门')])
    _stub_approach_door(
        monkeypatch, fixture_controller, [(True, DivUniRunAdventureRegion.STATUS_AT_DOOR)])
    fixture_controller.set_phases([
        {'frame': _CHALLENGE_NOTICE,
         'exit': ('on_click_in', '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭')},
        {'frame': _EXPLORE_SPAWN, 'exit': ('on_polls', 3)},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'弹窗关完应接着走到进下一站:status={result.status!r}'
    assert result.status == DivUniRunAdventureRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.click_hit_area(
        '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭'), '挑战说明弹窗未被点空白区关闭'
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == 1, (
        f'弹窗关完后应从站里接着走:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [
        test_context.game_config.key_interact], (
        f'只有进门按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_resume_from_running_challenge(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """入口续跑二:挑战已在倒计时——不找起点线、不走步,直接接着等结束页。"""
    frames = [_EXPLORE_COUNTDOWN, _CHALLENGE_END, _EXPLORE_AFTER_CLOSE,
              _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    running_phases = _stub_challenge_running(
        monkeypatch, fixture_controller, [0])
    _stub_read_text(monkeypatch, fixture_controller, [(3, '随意门')])
    _stub_approach_door(
        monkeypatch, fixture_controller, [(True, DivUniRunAdventureRegion.STATUS_AT_DOOR)])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_COUNTDOWN, 'exit': ('on_polls', 3)},
        {'frame': _CHALLENGE_END,
         'exit': ('on_click_in', '差分宇宙-挑战结束', '区域-点击空白处关闭')},
        {'frame': _EXPLORE_AFTER_CLOSE},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'从倒计时接着等应走到进下一站:status={result.status!r}'
    assert result.status == DivUniRunAdventureRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert '差分宇宙-探索/默认=True' in running_phases, (
        f'入口后应先判倒计时:{running_phases}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert walk_moves == [], (
        f'挑战已在倒计时不该再找起点线走步:{fixture_controller.recorded_moves}')
    assert fixture_controller.click_hit_area(
        '差分宇宙-挑战结束', '区域-点击空白处关闭'), '挑战结束页未被点空白关闭'
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_resume_from_challenge_end_page(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """入口续跑三:「挑战结束」页还开着——点空白关掉,从找门接着走。"""
    frames = [_CHALLENGE_END, _EXPLORE_AFTER_CLOSE, _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    _stub_challenge_running(monkeypatch, fixture_controller, [])
    _stub_read_text(monkeypatch, fixture_controller, [(2, '随意门')])
    _stub_approach_door(
        monkeypatch, fixture_controller, [(True, DivUniRunAdventureRegion.STATUS_AT_DOOR)])
    fixture_controller.set_phases([
        {'frame': _CHALLENGE_END,
         'exit': ('on_click_in', '差分宇宙-挑战结束', '区域-点击空白处关闭')},
        {'frame': _EXPLORE_AFTER_CLOSE},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'结束页关掉应接着走到进下一站:status={result.status!r}'
    assert result.status == DivUniRunAdventureRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.click_hit_area(
        '差分宇宙-挑战结束', '区域-点击空白处关闭'), '挑战结束页未被点空白关闭'
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert walk_moves == [], (
        f'挑战已做完不该再找起点线走步:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_btn_taps == [
        test_context.game_config.key_interact], (
        f'只有进门按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_resume_at_awake_door_enters_directly(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """入口续跑四:人已站在醒着的门前(右下角「F 随意门」,归档帧真实识别)
    ——不找起点线、不关弹窗,直接按交互键进门收场。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT, _NEXT_STATION])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'站在醒着的门前应直接进门:status={result.status!r}'
    assert result.status == DivUniRunAdventureRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [
        test_context.game_config.key_interact], (
        f'门前应只按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_moves == [], (
        f'已在门前不该走步:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_clicks == [], (
        f'已在门前不该点任何控件:{fixture_controller.recorded_clicks}')
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_challenge_wait_timeout_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """等挑战超过封顶(max_challenge_seconds):失败,状态带等了多少秒和
    最后读到的剩余时间(读数区未建档时写「没读到」)。"""
    _require_screens(test_context, [_EXPLORE_COUNTDOWN])
    _stub_challenge_running(monkeypatch, fixture_controller, [0])
    fixture_controller.set_phases([{'frame': _EXPLORE_COUNTDOWN}])
    op = _WatchedDivUniRunAdventureRegion(test_context, max_challenge_seconds=10)
    # 起始时刻前移,模拟已经等过了封顶(等待本身被 fast_sleep 跳过)
    op._challenge_wait_start = time.time() - 30  # noqa: SLF001
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'超过封顶应失败:status={result.status!r}'
    assert '挑战没结束' in (result.status or ''), (
        f'失败状态应写明挑战没结束:status={result.status!r}')
    assert '还没出「挑战结束」页' in (result.status or ''), (
        f'失败状态应带等了多少秒:{result.status!r}')
    assert '没读到' in (result.status or ''), (
        f'读不到剩余时间应写「没读到」:{result.status!r}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'等挑战期间不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_clicks == [], (
        f'等挑战期间不应点击:{fixture_controller.recorded_clicks}')
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_label_overlap_frame_routes_to_find_door(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """铸造站立体地名牌压住左上角楼层文字的实机帧:左面板两行兜住
    (is_in_explore),看站点状态仍走「对局探索」分支(去找门),
    不落到「不认识的画面」的连等失败路。"""
    from pathlib import Path

    from one_dragon.utils import cv2_utils

    base = Path(__file__).resolve().parent
    for _ in range(8):
        cand = base / 'fixtures' / 'div_uni' / 'explore-label-overlap.webp'
        if cand.exists():
            break
        base = base.parent
    else:
        pytest.skip('fixture 缺失:fixtures/div_uni/explore-label-overlap.webp')
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op.last_screenshot = cv2_utils.read_image(str(cand))

    result = op.check_station_state()

    assert result.status == DivUniRunAdventureRegion.STATUS_GO_FIND_START_LINE, (
        f'左面板两行认得出时应走对局探索分支:{result.status!r}')


def test_challenge_running_by_remaining_time_or_round_text(
    test_context: SrTestContext,
) -> None:
    """「挑战进行中」两条标志任一在即成立:「剩余时间」帧(倒计时制,
    归档帧)与「第N轮」帧(轮次制,第十六轮躲避射线挑战进行中的实机帧
    fixtures/div_uni challenge-round1)都成立;挑战没开始的探索帧不成立。"""
    from pathlib import Path

    from one_dragon.utils import cv2_utils
    from sr_od.application.div_uni.operations.run.div_uni_run_adventure_region import (
        is_challenge_running,
    )

    assert is_challenge_running(
        test_context, test_context.load_screen('差分宇宙-探索', '挑战倒计时')), (
        '倒计时帧应认出挑战进行中')
    # 放 fixtures 不放 screens/差分宇宙-探索:对局探索与大世界画面撞车,
    # screens 下的样本会被 id_mark 全量测试当成探索样本认画面(豁免名单不扩)
    base = Path(__file__).resolve().parent
    for _ in range(8):
        cand = base / 'fixtures' / 'div_uni' / 'challenge-round1.webp'
        if cand.exists():
            break
        base = base.parent
    else:
        pytest.skip('fixture 缺失:fixtures/div_uni/challenge-round1.webp')
    round_frame = cv2_utils.read_image(str(cand))
    assert is_challenge_running(test_context, round_frame), (
        '「第N轮」帧应认出挑战进行中(轮次制挑战没有倒计时)')
    assert not is_challenge_running(
        test_context, test_context.load_screen('差分宇宙-探索', '默认')), (
        '挑战没开始的探索帧不应认出挑战进行中')
