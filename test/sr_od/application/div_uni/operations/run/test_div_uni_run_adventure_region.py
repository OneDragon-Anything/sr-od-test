"""DivUniRunAdventureRegion(差分宇宙做完冒险站的挑战)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),画面判定走
真实 OCR/模板(楼层类型、键帽、结束页两锚、说明弹窗关闭文字);「文本-
剩余时间」的倒计时识别与交互提示文字按剧本打桩保确定(识别归标定流程,
不在这里锁);走到门前子 op 打桩;「楼层类型」的漏认一帧按帧打桩。

锁的设计约定(出处:被测 op 类 docstring 与
skills/sr-od-dev-div-uni/references/区域-冒险.md):
- 主线:出生点先看一眼再往前走,每走一步回看站点状态;出「F 开始挑战」
  按交互键,倒计时出现算开始;「挑战结束」页点空白关掉(标题消失才算
  成);走到门前按交互键,按过键以后「楼层类型」消失以「已进入下一站」
  收场;
- 走满 12 步没出「F 开始挑战」有界失败,状态带最后看到的提示;提示是
  别的字(实机见过「调查」)不当失败,照常往前走;
- 键帽在、提示文字连几轮读不出:自己数连看轮数,超过封顶统一失败收尾
  (G33 三样),不靠节点重试预算报失败;
- 说明弹窗关不完走本 op 的失败收尾(G33/G36):状态带关弹窗那一步的失败
  状态和三样,data 里没做成的事是「说明弹窗没关完」;
- 开头认出做到一半的画面报失败不动(G37):挑战进行中、「挑战结束」页
  开着、人已站在醒着的门前三种,各失败一次,一次按键、一步走动都没有;
  进站说明弹窗开着是合法起点,先关掉再开始;
- 失败状态写三样(G33):后半句拼「;这一层做成了:…」或「;这一层还没做成
  别的事」,失败出口各存一张截图(测试仓把存图换成只回文件名的空实现);
- 按门那一步按过键才算成功:还没按键时「楼层类型」漏认一帧不报成功、
  照常按一次;
- 等挑战超过封顶(max_challenge_seconds)失败,状态带等了多少秒和最后
  读到的剩余时间;
- 成功和失败的运行结果 data 里都有三样(DivUniRegionResult);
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
from one_dragon.base.operation.operation_round_result import (
    OperationRoundResult,
    OperationRoundResultEnum,
)
from sr_od.application.div_uni.operations.run.div_uni_run_adventure_region import (
    DivUniRunAdventureRegion,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    DivUniRegionResult,
)

_EXPLORE_SPAWN: tuple[str, str] = ('差分宇宙-探索', '首领站出生点')
_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_EXPLORE_COUNTDOWN: tuple[str, str] = ('差分宇宙-探索', '默认')
#: 真正带倒计时的归档帧(「挑战进行中」起点失败用;「默认」帧没有倒计时,
# 只是主线倒计时段的替代帧)
_EXPLORE_REAL_COUNTDOWN: tuple[str, str] = ('差分宇宙-探索', '挑战倒计时')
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
    """倒计时识别打桩:按画面帧返回挑战是否进行中(框架推进 phase 的那一
    轮,节点看到的帧比 phase 下标旧一轮,按帧分发才稳定);返回逐次判定
    「画面/子态=True|False」供断言。帧在首次调用时才解析(打桩先于
    set_phases 建)。"""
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


def _assert_success_data(data: object, done: list[str]) -> None:
    """成功收场的三样:做成了哪些按传入断言,没做成的事为空。"""
    assert isinstance(data, DivUniRegionResult), f'成功应交三样结果:{data!r}'
    assert data.done == done, f'做成了哪些不符:{data.done!r}'
    assert data.failed == [], f'成功不应有没做成的事:{data.failed!r}'
    assert isinstance(data.level_type, str), f'层类型应为字符串:{data.level_type!r}'


def _assert_start_fail_data(data: object) -> None:
    """开头报失败的三样:还没做成任何事,没做成的事一条。"""
    assert isinstance(data, DivUniRegionResult), f'失败应交三样结果:{data!r}'
    assert data.done == [], f'开头失败不应有做成了的:{data!r}'
    assert len(data.failed) == 1, f'没做成的事应一条:{data!r}'
    assert isinstance(data.level_type, str), f'层类型应为字符串:{data.level_type!r}'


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
    _assert_success_data(result.data, ['挑战做完了', '走到了随意门前', '按了随意门'])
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
    assert '这一层还没做成别的事' in (result.status or ''), (
        f'失败状态后半句应拼已做成清单:{result.status!r}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == DivUniRunAdventureRegion.MAX_WALK_STEPS, (
        f'应正好走满 {DivUniRunAdventureRegion.MAX_WALK_STEPS} 步:{len(walk_moves)}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'没到起点线不应按交互键:{fixture_controller.recorded_btn_taps}')
    data = result.data
    assert isinstance(data, DivUniRegionResult), f'失败应交三样结果:{data!r}'
    assert data.done == [], f'没走成任何一步不应有做成了的:{data!r}'
    assert data.failed == ['没找到挑战起点线'], f'没做成的事不符:{data.failed!r}'
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_resume_from_challenge_notice_popup(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """说明弹窗开着是合法起点(规范 G1):先点空白关掉,再从站里接着走。"""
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
    _assert_success_data(result.data, ['走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_on_running_challenge_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开头认出「挑战进行中」(顶部倒计时帧):报失败、不动(规范 G37),
    一次按键、一步走动、一次点击都没有;开头读出层类型交进结果。"""
    _require_screens(test_context, [_EXPLORE_REAL_COUNTDOWN])
    running_phases = _stub_challenge_running(
        monkeypatch, fixture_controller, [0])
    _stub_read_text(monkeypatch, fixture_controller, [])
    fixture_controller.set_phases([{'frame': _EXPLORE_REAL_COUNTDOWN}])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点在倒计时中应报失败:status={result.status!r}'
    assert result.status == (DivUniRunAdventureRegion.STATUS_HALF_DONE_RUNNING
                             + ';这一层还没做成别的事'), (
        f'失败状态应是完整三样(开头一件没做成):status={result.status!r}')
    assert '差分宇宙-探索/挑战倒计时=True' in running_phases, (
        f'开头应先判倒计时:{running_phases}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'开头报失败不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_moves == [], (
        f'开头报失败不应走步:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_clicks == [], (
        f'开头报失败不应点击:{fixture_controller.recorded_clicks}')
    _assert_start_fail_data(result.data)
    assert result.data.level_type == '冒险', (
        f'开头应现读层类型(归档帧是冒险站):{result.data.level_type!r}')
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_on_challenge_end_page_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开头认出「挑战结束」页:报失败、不动(规范 G37);结束页先认
    (它的关闭文字与说明弹窗的只差二十来像素,不会被当说明弹窗关掉),
    一次点击都没有;结束页盖住楼层文字,层类型读不出为空串。"""
    _require_screens(test_context, [_CHALLENGE_END])
    _stub_challenge_running(monkeypatch, fixture_controller, [])
    fixture_controller.set_phases([{'frame': _CHALLENGE_END}])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点在挑战结束页应报失败:status={result.status!r}'
    assert result.status == (DivUniRunAdventureRegion.STATUS_HALF_DONE_END_PAGE
                             + ';这一层还没做成别的事'), (
        f'失败状态应是完整三样(开头一件没做成):status={result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'开头报失败不应点击任何控件(含结束页空白):{fixture_controller.recorded_clicks}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'开头报失败不应按交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_moves == [], (
        f'开头报失败不应走步:{fixture_controller.recorded_moves}')
    _assert_start_fail_data(result.data)
    assert result.data.level_type == '', (
        f'结束页读不出层类型应为空串:{result.data.level_type!r}')
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_at_awake_door_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """开头认出人已站在醒着的门前(右下角「F 随意门」,归档帧真实识别):
    报失败、不动(规范 G37),一次按键、一步走动、一次点击都没有。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点在醒着的门前应报失败:status={result.status!r}'
    assert result.status == (DivUniRunAdventureRegion.STATUS_HALF_DONE_AT_DOOR
                             + ';这一层还没做成别的事'), (
        f'失败状态应是完整三样(开头一件没做成):status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'开头报失败不应按交互键(门不该被按):{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_moves == [], (
        f'开头报失败不应走步:{fixture_controller.recorded_moves}')
    assert fixture_controller.recorded_clicks == [], (
        f'开头报失败不应点击:{fixture_controller.recorded_clicks}')
    _assert_start_fail_data(result.data)
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_keycap_present_text_unread_fails_after_max_waits(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """键帽认出、提示文字连几轮读不出:用门口「随意门」提示的归档帧(挑战
    做完后的门前帧,结束页、说明弹窗、挑战进行中一样都认不出),交互对象
    文字恒回空串打桩。自己数连看轮数,超过封顶走统一失败收尾——状态
    前半句「右下角有交互提示,文字连续几轮没读到」拼已做成后半句、data
    带「交互提示的文字没读到」、存图,全程不按键、不走步、不点击(锁的约定:
    层操作单元不靠节点的重试预算报失败,见被测 op 的类说明)。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    _stub_challenge_running(monkeypatch, fixture_controller, [])
    monkeypatch.setattr(region_mod, 'read_area_text',
                        lambda ctx, screen, s, a: '')
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    op = _WatchedDivUniRunAdventureRegion(test_context)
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
    assert fixture_controller.recorded_clicks == [], (
        f'连看期间不应点击:{fixture_controller.recorded_clicks}')
    data = result.data
    assert isinstance(data, DivUniRegionResult), f'失败应交三样结果:{data!r}'
    assert data.done == [], f'没做成任何事不应有做成了的:{data!r}'
    assert data.failed == ['交互提示的文字没读到'], f'没做成的事不符:{data.failed!r}'
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_enter_door_missed_frame_presses_instead_of_success(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按门那一步按过键才算成功:人站在门前、还没按键时「楼层类型」漏认
    一帧,不当成功,照按键那一段按一次;按过键以后「楼层类型」消失才以
    「已进入下一站」收场(全程只按一次交互键)。"""
    frames = [_EXPLORE_SPAWN, _EXPLORE_DOOR_HINT, _NEXT_STATION]
    _require_screens(test_context, frames)
    _stub_challenge_running(monkeypatch, fixture_controller, [])
    _stub_read_text(monkeypatch, fixture_controller, [(1, '随意门')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_SPAWN, 'exit': ('on_polls', 3)},
        {'frame': _EXPLORE_DOOR_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniRunAdventureRegion(test_context)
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
    assert result.status == DivUniRunAdventureRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [
        test_context.game_config.key_interact], (
        f'漏认一帧应照按键那一段按一次,全程只按这一下:{fixture_controller.recorded_btn_taps}')
    walk_moves = [m for m in fixture_controller.recorded_moves if m[0] == 'w']
    assert len(walk_moves) == 1, (
        f'到门前只该走一步:{fixture_controller.recorded_moves}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到下一站画面:phase_idx={fixture_controller.phase_idx}')
    _assert_success_data(result.data, ['走到了随意门前', '按了随意门'])
    assert op._watchdog_round_count <= _WatchedDivUniRunAdventureRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_challenge_wait_timeout_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """等挑战超过封顶(max_challenge_seconds):失败,状态带等了多少秒和
    最后读到的剩余时间(读数区未读到时写「没读到」)。"""
    _require_screens(test_context, [_EXPLORE_COUNTDOWN])
    op = _WatchedDivUniRunAdventureRegion(test_context, max_challenge_seconds=10)
    op.last_screenshot = test_context.load_screen(*_EXPLORE_COUNTDOWN)
    # 起始时刻前移,模拟已经等过了封顶(等待本身被 fast_sleep 跳过)
    op._challenge_wait_start = time.time() - 30  # noqa: SLF001
    op._init_watchdog()  # type: ignore[attr-defined]

    with fast_sleep(op):
        result = op.wait_challenge_end()

    assert result.is_fail, f'超过封顶应失败:status={result.status!r}'
    assert '挑战没结束' in (result.status or ''), (
        f'失败状态应写明挑战没结束:{result.status!r}')
    assert '还没出「挑战结束」页' in (result.status or ''), (
        f'失败状态应带等了多少秒:{result.status!r}')
    assert '没读到' in (result.status or ''), (
        f'读不到剩余时间应写「没读到」:{result.status!r}')
    assert '这一层还没做成别的事' in (result.status or ''), (
        f'失败状态后半句应拼已做成清单:{result.status!r}')
    data = result.data
    assert isinstance(data, DivUniRegionResult), f'失败应交三样结果:{data!r}'
    assert data.done == [], f'挑战没等完不应有做成了的:{data!r}'
    assert data.failed == ['挑战没等到结束'], f'没做成的事不符:{data.failed!r}'
    assert fixture_controller.recorded_btn_taps == [], (
        f'等挑战超时失败不应由本测试按任何键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_clicks == [], (
        f'等挑战超时失败不应点击:{fixture_controller.recorded_clicks}')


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


def test_notice_popup_unclosable_fails_with_evidence(
    test_context: SrTestContext,
) -> None:
    """说明弹窗关不完走本 op 的失败收尾(G33/G36):状态带关弹窗那一步的失败
    状态和「;这一层还没做成别的事」,data 里没做成的事是「说明弹窗没关完」;
    不把公共函数的结果直接交回(那样状态没有三样、data 里没有没做成的事)。"""
    _require_screens(test_context, [_CHALLENGE_NOTICE])
    op = _WatchedDivUniRunAdventureRegion(test_context)
    op.last_screenshot = test_context.load_screen(*_CHALLENGE_NOTICE)
    # 第一次看到的时刻前移,模拟从看到弹窗起已经等过了时限(等待本身被 fast_sleep 跳过)
    op._popup_state.first_seen_time = time.time() - 60  # noqa: SLF001
    op._init_watchdog()  # type: ignore[attr-defined]

    with fast_sleep(op):
        result = op.close_popup()

    assert result.is_fail, f'弹窗关不完应失败:status={result.status!r}'
    assert (result.status or '').startswith(
        '说明弹窗关不完(说明弹窗关不完,已连点 0 次空白、等了 60 秒)'), (
        f'状态前半句应带关弹窗那一步的失败状态:{result.status!r}')
    assert (result.status or '').endswith(';这一层还没做成别的事'), (
        f'状态后半句应拼做成了的清单:{result.status!r}')
    data = result.data
    assert isinstance(data, DivUniRegionResult), f'失败应交三样结果:{data!r}'
    assert data.done == [], f'一件没做成:{data.done!r}'
    assert data.failed == ['说明弹窗没关完'], f'没做成的事不符:{data.failed!r}'
