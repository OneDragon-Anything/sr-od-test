"""DivUniRunEventRegion(差分宇宙做完事件站)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),层操作单元
自己认画面走真实识别链(说明弹窗关闭文字、三张事件页标志、对局探索、
键帽模板);五个子操作单元(找画框、做事件页、走到门前、进门、选奇物)
全部打桩——按剧本回成功或失败、记录构造参数与调用次序;交互提示文字
只有「做到一半起点」那条走真实识别(门口帧上键帽和文字都在),其余按
帧打桩保确定(识别归标定流程,不在这里锁)。

锁的设计约定(出处:被测 op 类 docstring,DivUniRunEventRegion):
- 两框站主线:找画框(直走) → 做事件页 → 找画框(probe_only=True) → 做事件页
  → 找画框(probe_only=True) → 走到门前 → 进门;一框站是它的前半段,不另写;
- 找画框交「右下角是「随意门」提示」时不调走到门前的,直接进门,人已在
  门前也算走到了(data.done 里有「走到了随意门前」);
- 门睡着如实失败、不回头找(规范 G30):状态带「;没做成的事:站里还有事件
  没做(门睡着)」;别的走到门前失败不记没做成的事;
- 事件页失败、人回到对局探索:记一条没做成的事接着做,累计 2 次以失败
  收场;人停在页面里立刻失败、一步不走;
- 开头认出做到一半的画面报失败不动(规范 G37):人已在醒着的门前、画面停
  在事件页上,各报一条专属失败,零动作;
- 路上踩到战利品箱:按交互键、认出选择奇物页调一次选奇物子 op;开完箱
  再找画框时 probe_only=False(踩到宝箱那一次不算找过一轮);
- 开战利品的按键和等待预算按一个箱子算:箱子开掉就清零,下一个箱子从
  0 数起;
- 说明弹窗关不完走统一的失败收尾(规范 G33/G36):状态拼三样、data 带
  「说明弹窗没关完」;
- 键帽在、提示文字没读到的连等只数连着的轮数:读到一次就清零,不连着的
  漏读不累计;
- 做完的事件超过封顶(MAX_EVENTS_DONE)以失败收场,状态与 data 都带封顶
  文字;找画框与做事件页的调用次数停在封顶那一刻。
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

import sr_od.application.div_uni.operations.run.div_uni_run_event_region as region_mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_approach_event_frame import (
    DivUniApproachEventFrame,
)
from sr_od.application.div_uni.operations.run.div_uni_run_event_region import (
    DivUniRunEventRegion,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    DivUniRegionResult,
)

# 各帧的实认读数(离线用认画面的函数核过):层类型与括号站数
_EXPLORE_EVENT: tuple[str, str] = ('差分宇宙-探索', '事件站')  # 事件 (2,13)
_EXPLORE_EVENT_TWO_DONE1: tuple[str, str] = ('差分宇宙-探索', '事件站两框-做完第一个门睡')  # 事件 (5,13)
_EXPLORE_EVENT_ALL_DONE: tuple[str, str] = ('差分宇宙-探索', '事件站-做完最后一个门醒')  # 事件 (5,13)
_EXPLORE_EVENT_LOOT_HINT: tuple[str, str] = ('差分宇宙-探索', '事件站-丰厚战利品提示')  # 事件 (2,13)
_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')  # 「F 随意门」
_EVENT_DIALOG: tuple[str, str] = ('差分宇宙-事件对话', '对话中')
_CURIO_UNSELECTED: tuple[str, str] = ('差分宇宙-选择奇物', '未选')
_NOTICE: tuple[str, str] = ('差分宇宙-说明弹窗', '获得站点卡')

# 找画框子 op 交回的状态(与 DivUniApproachEventFrame 的成功收场状态同前缀)
_FRAME_PRESSED_TEXT: str = '已按交互键，事件页出来了(「差分宇宙-事件对话」)'
_DOOR_AWAKE_TEXT: str = '右下角是「随意门」提示，门已经醒了，没有要做的画框'
_AT_LOOT_TEXT: str = '站到了战利品箱前(「丰厚战利品」)，没有按交互键'
_NOTHING_LEFT_TEXT: str = (
    '这排没有了：后退 1 步，往左 '
    f'{DivUniApproachEventFrame.PROBE_STEPS_PER_SIDE} 步、再往右 '
    f'{DivUniApproachEventFrame.PROBE_STEPS_PER_SIDE} 步，都没出「F 事件」')
# 做事件页子 op 的失败状态(起点不对,带认出的画面名)
_EVENT_PAGE_WRONG_START: str = ('起点不对,应在事件对话页、事件对话选项页或事件选项页'
                                '(认出的是「未认出」)')
# 走到门前子 op 的两条失败状态(门睡着 / 人偏在门板侧面)
_DOOR_ASLEEP_TEXT: str = '贴到门板上，往前走满 2 步也不出「随意门」提示:门还睡着，或站在门的背面'
_BESIDE_DOOR_TEXT: str = '走到门跟前,人偏在门板侧面,没停在门板正面'


class _StubRecord:
    """一个子操作单元假实现的账:构造参数与每次运行的成败。"""

    def __init__(self, label: str) -> None:
        self.label: str = label
        self.init_kwargs: list[dict] = []  # 每次构造收到的不含 ctx 的参数
        self.calls: list[OperationResult] = []  # 每次 execute 的返回


def _stub_sub_op(monkeypatch: pytest.MonkeyPatch, attr: str, label: str,
                 results: list[tuple[bool, str]],
                 ctrl: FixtureController | None = None,
                 call_log: list[str] | None = None,
                 advance: str = 'success') -> _StubRecord:
    """把被测模块里的子操作单元换成假实现。

    results 按构造次序逐次消耗、用尽后重复最后一条;advance 决定 execute
    是否推进剧本画面:always=成败都推进(做事件页失败、人回到站里也推进)、
    success=只在成功时推进(人停在页面里的失败不推进)、never=不推进。
    """
    record = _StubRecord(label)
    state = {'next': 0}
    original = getattr(region_mod, attr, None)

    class _Stub:
        def __init__(self, ctx, **kwargs) -> None:
            record.init_kwargs.append(dict(kwargs))

        def execute(self) -> OperationResult:
            idx = min(state['next'], len(results) - 1)
            state['next'] += 1
            success, status = results[idx]
            result = OperationResult(success=success, status=status)
            record.calls.append(result)
            if call_log is not None:
                call_log.append(label)
            if ctrl is not None and (advance == 'always'
                                     or (advance == 'success' and success)):
                ctrl._advance_phase()
            return result

    # 层操作单元按子 op 交回的状态文字分流,桩带上原类同名的状态常量
    if original is not None:
        for name in dir(original):
            if name.startswith('STATUS') and isinstance(
                    getattr(original, name), str):
                setattr(_Stub, name, getattr(original, name))

    monkeypatch.setattr(region_mod, attr, _Stub)
    return record


def _stub_layer_children(monkeypatch: pytest.MonkeyPatch,
                         ctrl: FixtureController,
                         call_log: list[str],
                         approach_frame: list[tuple[bool, str]] | None = None,
                         do_event_page: list[tuple[bool, str]] | None = None,
                         approach_door: list[tuple[bool, str]] | None = None,
                         enter_door: list[tuple[bool, str]] | None = None,
                         choose_curio: list[tuple[bool, str]] | None = None,
                         page_advance: str = 'success',
                         ) -> dict[str, _StubRecord]:
    """五个子操作单元的假实现。做事件页的推进语义由 page_advance 定
    (失败、人回到站里时也推进传 'always')。"""
    return {
        'approach_frame': _stub_sub_op(
            monkeypatch, 'DivUniApproachEventFrame', 'approach_frame',
            approach_frame or [(False, '不应调到找画框')], ctrl, call_log),
        'do_event_page': _stub_sub_op(
            monkeypatch, 'DivUniDoEventPage', 'do_event_page',
            do_event_page or [(False, '不应调到做事件页')], ctrl, call_log,
            advance=page_advance),
        'approach_door': _stub_sub_op(
            monkeypatch, 'DivUniApproachDoor', 'approach_door',
            approach_door or [(False, '不应调到走到门前')], ctrl, call_log),
        'enter_door': _stub_sub_op(
            monkeypatch, 'DivUniEnterDoor', 'enter_door',
            enter_door or [(False, '不应调到进门')], ctrl, call_log),
        'choose_curio': _stub_sub_op(
            monkeypatch, 'DivUniChooseCurio', 'choose_curio',
            choose_curio or [(False, '不应调到选奇物')], ctrl, call_log),
    }


def _stub_read_text(
    monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
    texts: list[tuple[int, str]],
) -> None:
    """交互提示文字打桩:按画面帧返回(分发理由同 test_div_uni_run_adventure_region)。
    帧在首次调用时才解析(打桩先于 set_phases 建)。"""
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


class _WatchedDivUniRunEventRegion(WatchdogOperationMixin, DivUniRunEventRegion):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 200

    def __init__(self, ctx: SrTestContext, **kwargs) -> None:
        DivUniRunEventRegion.__init__(self, ctx, **kwargs)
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


def test_two_frame_station_done_and_enter_next(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """两框站走通:找画框(直走) → 做事件页 → 找画框(probe_only=True) →
    做事件页 → 找画框(probe_only=True) → 走到门前 → 进门;做事件页的
    equation_slot 固定 1,进门带 after_door='floor_type_gone',data 三样
    与「已进入下一站」收场(一框站是它的前半段,不另写)。"""
    frames = [_EXPLORE_EVENT, _EVENT_DIALOG, _EXPLORE_EVENT_TWO_DONE1,
              _EVENT_DIALOG, _EXPLORE_EVENT_ALL_DONE, _EXPLORE_DOOR_HINT]
    _require_screens(test_context, frames)
    # 探索帧的提示文字统一按帧打桩回「事件」(真实画面有的帧键帽与文字都在,
    # 不打桩会走「文字没读到」的连等失败路;这里锁的是流程编排不是识别)
    _stub_read_text(monkeypatch, fixture_controller,
                    [(0, '事件'), (2, '事件'), (4, '事件')])
    call_log: list[str] = []
    layer_ops = _stub_layer_children(
        monkeypatch, fixture_controller, call_log,
        approach_frame=[(True, _FRAME_PRESSED_TEXT), (True, _FRAME_PRESSED_TEXT),
                        (True, _NOTHING_LEFT_TEXT)],
        do_event_page=[(True, '已回对局探索'), (True, '已回对局探索')],
        approach_door=[(True, '已站在随意门正前方')],
        enter_door=[(True, '楼层类型已消失')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_EVENT},
        {'frame': _EVENT_DIALOG},
        {'frame': _EXPLORE_EVENT_TWO_DONE1},
        {'frame': _EVENT_DIALOG},
        {'frame': _EXPLORE_EVENT_ALL_DONE},
        {'frame': _EXPLORE_DOOR_HINT},
    ])
    op = _WatchedDivUniRunEventRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'两框站应走通:status={result.status!r}'
    assert result.status == DivUniRunEventRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert call_log == ['approach_frame', 'do_event_page', 'approach_frame',
                        'do_event_page', 'approach_frame', 'approach_door',
                        'enter_door'], f'调用次序不符:{call_log}'
    frame_rec = layer_ops['approach_frame']
    assert frame_rec.init_kwargs == [{'probe_only': False}, {'probe_only': True},
                                     {'probe_only': True}], (
        f'第一次找直走、之后 probe_only:{frame_rec.init_kwargs}')
    assert layer_ops['do_event_page'].init_kwargs == [{'equation_slot': 1},
                                                      {'equation_slot': 1}], (
        f'做事件页应固定 equation_slot=1:{layer_ops["do_event_page"].init_kwargs}')
    assert layer_ops['enter_door'].init_kwargs == [{'after_door': 'floor_type_gone'}], (
        f'进门应按到「楼层类型」消失:{layer_ops["enter_door"].init_kwargs}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'层操作单元自己不按键(按门归子 op):{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_moves == [], (
        f'层操作单元自己不走步(走归子 op):{fixture_controller.recorded_moves}')
    data = result.data
    assert isinstance(data, DivUniRegionResult), f'应交三样结果:{data!r}'
    assert data.done == ['做完了 2 个事件', '走到了随意门前', '按了随意门'], (
        f'做成了哪些不符:{data.done!r}')
    assert data.failed == [], f'顺利走通不应有没做成的事:{data.failed!r}'
    assert data.level_type == '事件', (
        f'层类型应从出生点帧现读:{data.level_type!r}')
    assert op._watchdog_round_count <= _WatchedDivUniRunEventRegion.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_door_awake_from_find_frame_goes_straight_to_enter(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """找画框交「右下角是「随意门」提示」:不调走到门前的子 op,直接进门;
    人已经在门前也算走到了,data.done 里有「走到了随意门前」。"""
    frames = [_EXPLORE_EVENT, _EVENT_DIALOG, _EXPLORE_EVENT_ALL_DONE]
    _require_screens(test_context, frames)
    _stub_read_text(monkeypatch, fixture_controller, [(0, '事件'), (2, '事件')])
    call_log: list[str] = []
    layer_ops = _stub_layer_children(
        monkeypatch, fixture_controller, call_log,
        approach_frame=[(True, _FRAME_PRESSED_TEXT), (True, _DOOR_AWAKE_TEXT)],
        do_event_page=[(True, '已回对局探索')],
        enter_door=[(True, '楼层类型已消失')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_EVENT},
        {'frame': _EVENT_DIALOG},
        {'frame': _EXPLORE_EVENT_ALL_DONE},
    ])
    op = _WatchedDivUniRunEventRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'门醒了应直接进门:status={result.status!r}'
    assert result.status == DivUniRunEventRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert call_log == ['approach_frame', 'do_event_page', 'approach_frame',
                        'enter_door'], f'不应调走到门前:{call_log}'
    assert len(layer_ops['approach_door'].calls) == 0, '门已在跟前,不应调走到门前'
    data = result.data
    assert '走到了随意门前' in data.done, f'人已在门前也算走到了:{data.done!r}'
    assert data.done == ['做完了 1 个事件', '走到了随意门前', '按了随意门'], (
        f'做成了哪些不符:{data.done!r}')


def test_door_asleep_fails_listing_done(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """门睡着如实失败、不回头找(规范 G30),两段只差走到门前子 op 交回的
    失败:门睡着段记一条没做成的事「站里还有事件没做(门睡着)」;人偏在
    门板侧面段不记;两段都不再调进门、不再做事件页,data.done 里都没有
    「走到了随意门前」。"""
    frames = [_EXPLORE_EVENT, _EVENT_DIALOG, _EXPLORE_EVENT_ALL_DONE]
    _require_screens(test_context, frames)
    _stub_read_text(monkeypatch, fixture_controller, [(0, '事件'), (2, '事件')])
    for approach_fail in (_DOOR_ASLEEP_TEXT, _BESIDE_DOOR_TEXT):
        call_log: list[str] = []
        layer_ops = _stub_layer_children(
            monkeypatch, fixture_controller, call_log,
            approach_frame=[(True, _FRAME_PRESSED_TEXT), (True, _NOTHING_LEFT_TEXT)],
            do_event_page=[(True, '已回对局探索')],
            approach_door=[(False, approach_fail)])
        fixture_controller.set_phases([
            {'frame': _EXPLORE_EVENT},
            {'frame': _EVENT_DIALOG},
            {'frame': _EXPLORE_EVENT_ALL_DONE},
        ])
        op = _WatchedDivUniRunEventRegion(test_context)
        op._init_watchdog()  # type: ignore[attr-defined]

        result = _run_execute(test_context, op)

        assert not result.success, f'没走到门前应失败:status={result.status!r}'
        assert (result.status or '').startswith('事件找过一轮没有了，但没走到随意门前('), (
            f'失败状态前半句不符:{result.status!r}')
        assert '这一层做成了:做完了 1 个事件' in (result.status or ''), (
            f'失败状态应带做成了的:{result.status!r}')
        assert approach_fail in (result.status or ''), (
            f'失败状态应带子 op 的失败状态:{result.status!r}')
        data = result.data
        assert isinstance(data, DivUniRegionResult), f'失败应交三样:{data!r}'
        assert data.done == ['做完了 1 个事件'], (
            f'没走到门前不应记「走到了随意门前」:{data.done!r}')
        if approach_fail == _DOOR_ASLEEP_TEXT:
            assert ';没做成的事:站里还有事件没做(门睡着)' in (result.status or ''), (
                f'门睡着段应记没做成的事:{result.status!r}')
            assert data.failed == ['站里还有事件没做(门睡着)'], (
                f'门睡着段 data.failed 不符:{data.failed!r}')
        else:
            assert '没做成的事' not in (result.status or ''), (
                f'偏在门板侧面段不应记没做成的事:{result.status!r}')
            assert data.failed == [], f'偏侧段 data.failed 应为空:{data.failed!r}'
        assert len(layer_ops['enter_door'].calls) == 0, '门睡着不应再调进门'
        assert len(layer_ops['do_event_page'].calls) == 1, (
            f'失败后不应回头再做事件页:{layer_ops["do_event_page"].calls}')
        assert len(layer_ops['approach_frame'].calls) == 2, (
            f'失败后不应回头再找画框:{layer_ops["approach_frame"].calls}')


def test_event_page_fail_back_in_explore_twice_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """事件页失败、人回到对局探索:第一次失败记一条没做成的事、接着找画框
    再做;第二次失败以失败收场,状态带「累计 2 次(最后一次:…)」,data.failed
    两条(过渡期按「同一件再试一次」办,编排者裁定第 1 条)。"""
    frames = [_EXPLORE_EVENT, _EVENT_DIALOG, _EXPLORE_EVENT_TWO_DONE1,
              _EVENT_DIALOG, _EXPLORE_EVENT_TWO_DONE1]
    _require_screens(test_context, frames)
    _stub_read_text(monkeypatch, fixture_controller, [(0, '事件'), (2, '事件')])
    call_log: list[str] = []
    layer_ops = _stub_layer_children(
        monkeypatch, fixture_controller, call_log,
        approach_frame=[(True, _FRAME_PRESSED_TEXT), (True, _FRAME_PRESSED_TEXT)],
        do_event_page=[(False, _EVENT_PAGE_WRONG_START), (False, _EVENT_PAGE_WRONG_START)],
        page_advance='always')
    fixture_controller.set_phases([
        {'frame': _EXPLORE_EVENT},
        {'frame': _EVENT_DIALOG},
        {'frame': _EXPLORE_EVENT_TWO_DONE1},
        {'frame': _EVENT_DIALOG},
        {'frame': _EXPLORE_EVENT_TWO_DONE1},
    ])
    op = _WatchedDivUniRunEventRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'累计 2 次应失败收场:status={result.status!r}'
    assert (result.status or '').startswith('事件页没做成，人回到了对局探索，累计 2 次('), (
        f'失败状态前半句不符:{result.status!r}')
    assert '最后一次:' in (result.status or ''), (
        f'失败状态应带最后一次的子 op 状态:{result.status!r}')
    assert len(layer_ops['approach_frame'].calls) == 2, (
        f'第一次失败后应接着找画框:{layer_ops["approach_frame"].calls}')
    data = result.data
    assert len(data.failed) == 2, f'每次失败各记一条:{data.failed!r}'
    assert all(item.startswith('事件页没做成(') for item in data.failed), (
        f'没做成的事应是事件页失败条目:{data.failed!r}')


def test_event_page_fail_stuck_in_page_fails_at_once(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """人停在页面里立刻失败、一步不走:状态写明停在哪一页,后半句「这一层
    还没做成别的事」;找画框只被调过一次,走到门前没调。"""
    frames = [_EXPLORE_EVENT, _EVENT_DIALOG]
    _require_screens(test_context, frames)
    _stub_read_text(monkeypatch, fixture_controller, [(0, '事件')])
    call_log: list[str] = []
    layer_ops = _stub_layer_children(
        monkeypatch, fixture_controller, call_log,
        approach_frame=[(True, _FRAME_PRESSED_TEXT)],
        do_event_page=[(False, _EVENT_PAGE_WRONG_START)],
        page_advance='never')
    fixture_controller.set_phases([
        {'frame': _EXPLORE_EVENT},
        {'frame': _EVENT_DIALOG},
    ])
    op = _WatchedDivUniRunEventRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'停在页面里应立刻失败:status={result.status!r}'
    assert (result.status or '').startswith('事件页做失败，人停在「差分宇宙-事件对话」('), (
        f'失败状态应写明停在哪一页:{result.status!r}')
    assert _EVENT_PAGE_WRONG_START in (result.status or ''), (
        f'失败状态应带子 op 的失败状态:{result.status!r}')
    assert ';这一层还没做成别的事' in (result.status or ''), (
        f'一件没做成,后半句应是「还没做成别的事」:{result.status!r}')
    assert '没做成的事:' not in (result.status or ''), (
        f'停在页面里的失败不记没做成的事:{result.status!r}')
    assert len(layer_ops['approach_frame'].calls) == 1, (
        f'失败后不应再找画框:{layer_ops["approach_frame"].calls}')
    assert len(layer_ops['approach_door'].calls) == 0, '不应调走到门前'
    assert fixture_controller.recorded_btn_taps == [], (
        f'失败收场一步不走、一个键不按:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.recorded_moves == [], (
        f'失败收场不应走步:{fixture_controller.recorded_moves}')


def test_start_half_done_fails_without_action(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开头认出做到一半的画面报失败、不动(规范 G37),两段:画面停在事件页
    (对话页帧)报「停在事件页」;人已站在醒着的门前(门口帧,右下角提示走
    真实识别读出「随意门」)报「人已站在醒着的门前」;两段零按键、零走动、
    零点击,data.done 为空。"""
    _require_screens(test_context, [_EVENT_DIALOG, _EXPLORE_DOOR_HINT])
    for phase_frame_pair, expected_prefix in (
        (_EVENT_DIALOG, '事件站做到一半停在事件页(「差分宇宙-事件对话」)'),
        (_EXPLORE_DOOR_HINT, '事件站做到一半，人已站在醒着的门前'),
    ):
        call_log: list[str] = []
        layer_ops = _stub_layer_children(monkeypatch, fixture_controller, call_log)
        fixture_controller.set_phases([{'frame': phase_frame_pair}])
        op = _WatchedDivUniRunEventRegion(test_context)
        op._init_watchdog()  # type: ignore[attr-defined]

        result = _run_execute(test_context, op)

        assert not result.success, f'起点做到一半应报失败:status={result.status!r}'
        assert (result.status or '').startswith(expected_prefix), (
            f'失败状态前半句不符:{result.status!r}')
        if phase_frame_pair == _EVENT_DIALOG:
            assert '不从这一步接着做' in (result.status or ''), (
                f'事件页那条应写明不从这一步接着做:{result.status!r}')
        assert fixture_controller.recorded_btn_taps == [], (
            f'开头报失败不应按交互键:{fixture_controller.recorded_btn_taps}')
        assert fixture_controller.recorded_moves == [], (
            f'开头报失败不应走步:{fixture_controller.recorded_moves}')
        assert fixture_controller.recorded_clicks == [], (
            f'开头报失败不应点击:{fixture_controller.recorded_clicks}')
        data = result.data
        assert isinstance(data, DivUniRegionResult), f'失败应交三样:{data!r}'
        assert data.done == [], f'开头失败不应有做成了的:{data!r}'
        assert data.failed == [], (
            f'开头一件都没开始做,失败清单应为空(没做成的事写在状态前半句):{data!r}')
        assert all(len(rec.calls) == 0 for rec in layer_ops.values()), (
            f'开头失败不应调任何子操作单元:{call_log}')
        if phase_frame_pair == _EVENT_DIALOG:
            assert data.level_type == '', (
                f'事件页上读不出层类型应为空串:{data.level_type!r}')


def test_loot_on_the_way_opened_then_straight_again(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """直走踩到战利品箱:按一次交互键、认出「选择奇物」页调一次选奇物子
    op;开完箱再找画框时 probe_only=False(踩到宝箱那一次不算找过一轮,
    开完箱从原地接着直走);data.done 里有「开了路上的战利品箱」。"""
    frames = [_EXPLORE_EVENT, _EXPLORE_EVENT_LOOT_HINT, _CURIO_UNSELECTED,
              _EXPLORE_EVENT, _EVENT_DIALOG, _EXPLORE_EVENT_ALL_DONE]
    _require_screens(test_context, frames)
    # 帧 0 与帧 3 是同一帧(事件站),桩按帧对象分发,'事件' 对两处都对
    _stub_read_text(monkeypatch, fixture_controller,
                    [(0, '事件'), (1, '丰厚战利品'), (3, '事件'), (5, '事件')])
    call_log: list[str] = []
    layer_ops = _stub_layer_children(
        monkeypatch, fixture_controller, call_log,
        approach_frame=[(True, _AT_LOOT_TEXT), (True, _FRAME_PRESSED_TEXT),
                        (True, _DOOR_AWAKE_TEXT)],
        do_event_page=[(True, '已回对局探索')],
        choose_curio=[(True, '已选中')],
        enter_door=[(True, '楼层类型已消失')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_EVENT},
        {'frame': _EXPLORE_EVENT_LOOT_HINT,
         'exit': ('on_key', test_context.game_config.key_interact)},
        {'frame': _CURIO_UNSELECTED},
        {'frame': _EXPLORE_EVENT},
        {'frame': _EVENT_DIALOG},
        {'frame': _EXPLORE_EVENT_ALL_DONE},
    ])
    op = _WatchedDivUniRunEventRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'开完箱应接着做完事件站:status={result.status!r}'
    assert result.status == DivUniRunEventRegion.STATUS_ENTERED_NEXT, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    frame_rec = layer_ops['approach_frame']
    assert frame_rec.init_kwargs == [{'probe_only': False}, {'probe_only': False},
                                     {'probe_only': True}], (
        f'开箱那一次不算找过一轮,第二次仍直走:{frame_rec.init_kwargs}')
    assert len(layer_ops['choose_curio'].calls) == 1, (
        f'选择奇物页应调一次选奇物子 op:{layer_ops["choose_curio"].calls}')
    assert fixture_controller.recorded_btn_taps == [
        test_context.game_config.key_interact], (
        f'开箱只按一次交互键:{fixture_controller.recorded_btn_taps}')
    data = result.data
    assert data.done == ['做完了 1 个事件', '开了路上的战利品箱',
                         '走到了随意门前', '按了随意门'], (
        f'做成了哪些不符:{data.done!r}')
    assert data.failed == [], f'顺利走通不应有没做成的事:{data.failed!r}'


def test_popup_unclosable_fails_with_evidence(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """说明弹窗关不完走统一的失败收尾(规范 G33/G36):状态拼「说明弹窗关
    不完(公共函数的状态)」+ 做成了的后半句 + 没做成的事清单,data 带
    「说明弹窗没关完」;找画框、做事件页都没调。"""
    _require_screens(test_context, [_NOTICE])

    def _fail_once(op, screen, state):
        return op.round_fail(status='说明弹窗关不完,已连点 7 次空白')

    monkeypatch.setattr(region_mod, 'close_notice_popup', _fail_once)
    call_log: list[str] = []
    layer_ops = _stub_layer_children(monkeypatch, fixture_controller, call_log)
    fixture_controller.set_phases([{'frame': _NOTICE}])
    op = _WatchedDivUniRunEventRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'弹窗关不完应失败收场:status={result.status!r}'
    assert (result.status or '').startswith('说明弹窗关不完(说明弹窗关不完,已连点 7 次空白)'), (
        f'失败状态应带公共函数的状态:{result.status!r}')
    assert (result.status or '').endswith(
        ';这一层还没做成别的事;没做成的事:说明弹窗没关完'), (
        f'失败状态应拼三样:{result.status!r}')
    data = result.data
    assert isinstance(data, DivUniRegionResult), f'失败应交三样:{data!r}'
    assert data.done == [], f'一件没做成:{data.done!r}'
    assert data.failed == ['说明弹窗没关完'], f'没做成的事不符:{data.failed!r}'
    assert all(len(rec.calls) == 0 for rec in layer_ops.values()), (
        f'弹窗没关完不应调任何子操作单元:{call_log}')


def test_events_done_over_cap_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """做完的事件超过封顶以失败收场(MAX_EVENTS_DONE 打桩成 1,两圈到顶):
    状态「做完的事件超过封顶(做完了 2 个,封顶 1 个)」拼三样,data.done 是
    做成了的两个事件、failed 一条;走到门前没调。"""
    frames = [_EXPLORE_EVENT, _EVENT_DIALOG, _EXPLORE_EVENT, _EVENT_DIALOG]
    _require_screens(test_context, frames)
    _stub_read_text(monkeypatch, fixture_controller, [(0, '事件')])
    monkeypatch.setattr(DivUniRunEventRegion, 'MAX_EVENTS_DONE', 1)
    call_log: list[str] = []
    layer_ops = _stub_layer_children(
        monkeypatch, fixture_controller, call_log,
        approach_frame=[(True, _FRAME_PRESSED_TEXT), (True, _FRAME_PRESSED_TEXT)],
        do_event_page=[(True, '已回对局探索'), (True, '已回对局探索')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_EVENT},
        {'frame': _EVENT_DIALOG},
        {'frame': _EXPLORE_EVENT},
        {'frame': _EVENT_DIALOG},
    ])
    op = _WatchedDivUniRunEventRegion(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'超过封顶应失败收场:status={result.status!r}'
    assert (result.status or '').startswith('做完的事件超过封顶(做完了 2 个,封顶 1 个)'), (
        f'失败状态前半句不符:{result.status!r}')
    assert ';这一层做成了:做完了 2 个事件' in (result.status or ''), (
        f'失败状态应带做成了的:{result.status!r}')
    assert ';没做成的事:做完了 2 个事件，超过封顶 1 个' in (result.status or ''), (
        f'失败状态应带没做成的事:{result.status!r}')
    data = result.data
    assert isinstance(data, DivUniRegionResult), f'失败应交三样:{data!r}'
    assert data.done == ['做完了 2 个事件'], f'做成了哪些不符:{data.done!r}'
    assert data.failed == ['做完了 2 个事件，超过封顶 1 个'], (
        f'没做成的事不符:{data.failed!r}')
    assert len(layer_ops['approach_frame'].calls) == 2, (
        f'找画框应停在封顶那一刻:{layer_ops["approach_frame"].calls}')
    assert len(layer_ops['do_event_page'].calls) == 2, (
        f'做事件页应停在封顶那一刻:{layer_ops["do_event_page"].calls}')
    assert len(layer_ops['approach_door'].calls) == 0, '超过封顶不应调走到门前'


def test_hint_text_miss_count_is_consecutive(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """「键帽在、提示文字没读到」的连等只数连着的轮数:中间读到一次别的
    名字就清零,不连着的漏读不累计到封顶(连着第 3 轮没读到才失败)。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    op = _WatchedDivUniRunEventRegion(test_context)
    op.last_screenshot = test_context.load_screen(*_EXPLORE_DOOR_HINT)
    texts = ['', '调查', '', '', '']
    read_calls: list[str] = []

    def _read(ctx, screen, screen_name, area_name) -> str:
        text = texts[min(len(read_calls), len(texts) - 1)]
        read_calls.append(text)
        return text

    monkeypatch.setattr(region_mod, 'read_area_text', _read)
    op._init_watchdog()  # type: ignore[attr-defined]

    with fast_sleep(op):
        results = [op.check_station_state() for _ in range(5)]

    assert read_calls == texts, f'每轮读一次提示文字:{read_calls}'
    assert [r.status for r in results[:4]] == [
        '交互键帽在但提示文字未读到', DivUniRunEventRegion.STATUS_GO_FIND_FRAME,
        '交互键帽在但提示文字未读到', '交互键帽在但提示文字未读到'], (
        f'读到过一次别的名字以后,要重新连着 3 轮没读到才失败:{[r.status for r in results]}')
    assert results[4].is_fail, f'重新连着第 3 轮没读到应失败:{[r.status for r in results]}'
    assert '文字连续 3 轮没读到' in (results[4].status or ''), (
        f'失败状态应写连续几轮没读到:{results[4].status!r}')


def test_loot_press_budget_resets_per_box(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开战利品的按键预算按一个箱子算:第一个箱子按过 2 次、开掉以后,第二个
    箱子自己还能按满 3 次(不清零的话第二个箱子按到第 2 次就判「按了 3 次」)。"""
    _require_screens(test_context, [_EXPLORE_EVENT, _EXPLORE_EVENT_LOOT_HINT])
    op = _WatchedDivUniRunEventRegion(test_context)
    frame_loot = test_context.load_screen(*_EXPLORE_EVENT_LOOT_HINT)
    frame_clear = test_context.load_screen(*_EXPLORE_EVENT)

    def _read(ctx, screen, screen_name, area_name) -> str:
        return '丰厚战利品' if screen is frame_loot else ''

    monkeypatch.setattr(region_mod, 'read_area_text', _read)
    op._init_watchdog()  # type: ignore[attr-defined]

    def press(times: int) -> list:
        op.last_screenshot = frame_loot
        with fast_sleep(op):
            return [op.open_loot() for _ in range(times)]

    first_box = press(2)
    op.last_screenshot = frame_clear
    with fast_sleep(op):
        opened = op.open_loot()
    second_box = press(4)

    assert all(not r.is_success and not r.is_fail for r in first_box), (
        f'第一个箱子按 2 次都还在等:{[r.status for r in first_box]}')
    assert opened.is_success and opened.status == DivUniRunEventRegion.STATUS_LOOT_OPENED, (
        f'提示没了应判箱子开掉:{opened.status!r}')
    assert all(not r.is_success and not r.is_fail for r in second_box[:3]), (
        f'第二个箱子应从 0 数起、能按满 3 次:{[r.status for r in second_box]}')
    assert second_box[3].is_fail, f'第二个箱子第 4 次才到封顶:{[r.status for r in second_box]}'
    assert '按了 3 次交互键战利品箱没开' in (second_box[3].status or ''), (
        f'失败状态应写按了几次:{second_box[3].status!r}')
    assert len(fixture_controller.recorded_btn_taps) == 5, (
        f'第一个箱子按 2 次、第二个箱子按 3 次:{fixture_controller.recorded_btn_taps}')
