"""QuickSweepByTicket(快速刷取券刷本)的剧本测试。

锁的设计约定(出处 = src/sr_od/operations/challenge/quick_sweep_by_ticket.py 的类说明文字与节点实现):
- 入口画面级判定:编队帧认不出挑战副本按「不在挑战副本面板」失败;面板上没有
  「快速刷取」文字按「该副本没有快速刷取」成功返回,不点任何按钮;
- 打开刷取弹窗:按钮只点一次,4 个识别轮次标题没出现按「弹窗没打开」成功返回,
  关窗小函数先关补充弹窗再关刷取弹窗;
- 拉满读单次消耗:消耗行与关卡数据对账(开拓力总数 != 单次 × 上限、券总数除不尽、
  整行读成一个词都重试),5 次用尽后关窗按「读不到刷取消耗」成功返回;
- 顶栏读数走严的模式(ticket_leading=True);
- 设次数:n = min(计划, 券, 可用开拓力, 滑条上限),为 0 时关窗按「券不够」/
  「开拓力不够」成功返回;重试那一轮重新现读当前次数再点减号,不按上一轮的数续减;
- 确认:点不上重试 3 次后关窗按「确认没点上」成功返回;被「开拓力补充」拦下时
  先关补充弹窗再关刷取弹窗,按「开拓力不够」成功返回;
- 等结果:弹窗还在时先等满 10 个识别轮次(每轮 1 秒,暂定 10 秒)才重发确认,
  重发 3 次后第 4 次按「确认三次都没生效」失败;记账按自己设的次数,
  结果弹窗读数不一致只存截图写日志、不改账;
- 再来一次或关闭:「再来一次」只点一次、以快刷弹窗标题出现为成功;
  关闭以结果弹窗自己的标题消失为成功;刷取轮数到兜底上限按「刷完」返回;
  超时收尾三条出路:结果弹窗在就补记、快刷弹窗在就关窗失败、都不在等到
  50 秒(10 轮 × 5 秒)后按「刷取结果不明」失败;
- 节点抛异常走失败方向的边到「出错就关窗」,按出错的节点定成功状态。

流程素材 = screens/拟造花萼-金/、screens/快速刷取弹窗/、screens/开拓力补充弹窗/
的面板帧与弹窗帧(面板帧识别为挑战副本、编队帧不识别,均经框架画面判定实测);
快速刷取结果弹窗没有存档帧(实机没见过),它的区域命中由 _area_present 桩按
(phase, 画面, 区域) 脚本控制;读数桩同理,严模式的解析本身由
test_power_resource_reader.py 锁定。
"""
from __future__ import annotations

from collections.abc import Callable

import pytest

import sr_od.operations.challenge.quick_sweep_by_ticket as qs_module
from one_dragon.base.geometry.point import Point
from one_dragon.base.operation.operation_round_result import OperationRoundResultEnum
from sr_od.interastral_peace_guide.power_resource_reader import ResourceBarReadings
from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

_PANEL_FRAME = ('拟造花萼-金', '挑战面板')
_TEAM_FRAME = ('拟造花萼-金', '编队')
_POPUP_FRAME = ('快速刷取弹窗', '默认')

_AREA_SWEEP_TEXT = ('挑战副本', '文本-快速刷取')
_AREA_BTN_SWEEP = ('挑战副本', '按钮-快速刷取副本')
_AREA_TITLE_SWEEP = ('快速刷取弹窗', '标题-快速刷取弹窗')
_AREA_TITLE_RESTORE = ('开拓力补充弹窗', '标题-开拓力补充弹窗')
_AREA_BTN_CONFIRM = ('快速刷取弹窗', '按钮-确认快速刷取')
_AREA_BTN_MAX = ('快速刷取弹窗', '按钮-刷取次数拉满')
_AREA_BTN_MINUS = ('快速刷取弹窗', '按钮-刷取次数减')
_AREA_BTN_RESULT_AGAIN = ('快速刷取结果弹窗', '按钮-再来一次')
_AREA_BTN_RESULT_CLOSE = ('快速刷取结果弹窗', '按钮-关闭刷取结果')
_AREA_TITLE_RESULT = ('快速刷取结果弹窗', '标题-快速刷取弹窗')


class _WatchedSweep(WatchdogOperationMixin, QuickSweepByTicket):
    """带看门狗 + 免游戏窗口检查(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 150

    def __init__(self, ctx, unit_power: int, max_times: int, allow_reserve: bool = False,
                 on_sweep_success: Callable[[int, int, int], None] | None = None) -> None:
        QuickSweepByTicket.__init__(self, ctx, unit_power=unit_power, max_times=max_times,
                                    allow_reserve=allow_reserve, on_sweep_success=on_sweep_success)
        self.need_check_game_win = False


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
    return ctrl


def _require_frames(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run(test_context: SrTestContext, op: QuickSweepByTicket):
    """跑完整 op,返回 (运行结果, 被跳过的等待时长列表)。"""
    enter_running_state(test_context)
    try:
        with fast_sleep(op) as skipped:
            return op.execute(), skipped
    finally:
        reset_running_state(test_context, op)


def _stub_presence(monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
                   table: dict[tuple[int, str, str], bool]) -> None:
    """桩 _area_present:按 (phase_idx, 画面名, 区域名) 查表,缺省 False。"""

    def fake(self, screen, screen_name: str, area_name: str) -> bool:
        return table.get((ctrl.phase_idx, screen_name, area_name), False)

    monkeypatch.setattr(QuickSweepByTicket, '_area_present', fake)


def _stub_read_times(monkeypatch: pytest.MonkeyPatch, values: list[int | None]) -> None:
    """桩 _read_times:按调用顺序弹出,弹尽后重复最后一个值。"""
    state = {'i': 0}

    def fake(self, screen) -> int | None:
        v = values[min(state['i'], len(values) - 1)]
        state['i'] += 1
        return v

    monkeypatch.setattr(QuickSweepByTicket, '_read_times', fake)


def _stub_cost_line(monkeypatch: pytest.MonkeyPatch,
                    values: list[tuple[int, int] | None]) -> None:
    """桩 _read_cost_line:按调用顺序弹出的 (开拓力总数, 券总数),None 表示读不出。"""
    state = {'i': 0}

    def fake(self, screen) -> tuple[int, int] | None:
        v = values[min(state['i'], len(values) - 1)]
        state['i'] += 1
        return v

    monkeypatch.setattr(QuickSweepByTicket, '_read_cost_line', fake)


def _stub_top_bar(monkeypatch: pytest.MonkeyPatch,
                  readings: list[tuple[int, int, int]]) -> None:
    """桩 read_resource_bar:按 (开拓力, 后备, 券) 弹出;断言券刷弹窗走严的模式。"""
    state = {'i': 0}

    def fake(ctx, screen, screen_name: str, ticket_leading: bool = False) -> ResourceBarReadings:
        assert ticket_leading, '券刷弹窗的顶栏必须走严的模式'
        power, reserve, ticket = readings[min(state['i'], len(readings) - 1)]
        state['i'] += 1
        return ResourceBarReadings(power=power, reserve=reserve, ticket=ticket)

    monkeypatch.setattr(qs_module, 'read_resource_bar', fake)


def _stub_close_popup(monkeypatch: pytest.MonkeyPatch,
                      table: dict[str, list[bool]]) -> list[str]:
    """桩 close_popup:按画面名查返回值序列(弹尽重复最后一个),缺省 True;返回调用记录。"""
    calls: list[str] = []
    idx: dict[str, int] = {}

    def fake(self, screen_name: str, title_area: str, cancel_area: str) -> bool:
        calls.append(screen_name)
        seq = table.get(screen_name, [True])
        i = idx.get(screen_name, 0)
        idx[screen_name] = i + 1
        return seq[min(i, len(seq) - 1)]

    monkeypatch.setattr(QuickSweepByTicket, 'close_popup', fake)
    return calls


def _stub_find_and_click(monkeypatch: pytest.MonkeyPatch, area_names: set[str]) -> None:
    """桩 screen_utils.find_and_click_area:area_names 里的区域假装 OCR 命中、直接点
    区域中心(快速刷取结果弹窗没有存档帧,它的按钮在弹窗帧上 OCR 命中不了);
    其它区域照真跑。
    """
    from one_dragon.base.screen import screen_utils as su

    orig = su.find_and_click_area

    def fake(ctx, screen, screen_name: str, area_name: str, **kwargs):
        if area_name in area_names:
            area = ctx.screen_loader.get_area(screen_name, area_name)
            ctx.controller.click(area.center)
            return su.OcrClickResultEnum.OCR_CLICK_SUCCESS
        return orig(ctx, screen, screen_name, area_name, **kwargs)

    monkeypatch.setattr(su, 'find_and_click_area', fake)


def _rect(test_context: SrTestContext, screen_name: str, area_name: str) -> tuple[int, int, int, int]:
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'建档缺少 {screen_name}.{area_name}'
    rect = area.pc_rect
    return rect.x1, rect.y1, rect.x2, rect.y2


def _clicks_in_rect(ctrl: FixtureController, rect: tuple[int, int, int, int]) -> int:
    x1, y1, x2, y2 = rect
    return sum(1 for p in ctrl.recorded_clicks if x1 <= p.x <= x2 and y1 <= p.y <= y2)


def test_entry_not_on_panel_fails(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> None:
    """编队帧认不出挑战副本:按「不在挑战副本面板」失败,不点任何东西。"""
    _require_frames(test_context, [_TEAM_FRAME])
    fixture_controller.set_phases([{'frame': _TEAM_FRAME}])
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '不在挑战副本面板'
    assert fixture_controller.recorded_clicks == []


def test_no_fast_sweep_text_returns_not_supported(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """面板上没有「快速刷取」文字:按「该副本没有快速刷取」成功返回,不点任何按钮。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME}])
    _stub_presence(monkeypatch, fixture_controller, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_NOT_SUPPORTED
    assert result.data == {'times': 0, 'tickets_left': None}
    assert fixture_controller.recorded_clicks == []


def test_popup_never_opens_closes_and_returns_dialog_not_open(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点了按钮 4 个识别轮次标题没出现:关窗并按「弹窗没打开」成功返回,按钮只点过一次。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {(0, *_AREA_SWEEP_TEXT): True})
    close_calls = _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_DIALOG_NOT_OPEN
    assert result.data == {'times': 0, 'tickets_left': None}
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_SWEEP)) == 1
    assert close_calls == ['开拓力补充弹窗', '快速刷取弹窗']


@pytest.mark.parametrize('cost_read',
                         [(250, 24), (240, 47), pytest.param(None, id='one-word')],
                         ids=['power-mismatch', 'tickets-indivisible', 'one-word'])
def test_cost_mismatch_retries_then_unreadable(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch, cost_read: tuple[int, int] | None,
) -> None:
    """消耗行对账不过(开拓力总数对不上 / 券总数除不尽 / 整行读成一个词):
    重试用尽后关窗,按「读不到刷取消耗」成功返回。
    """
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
    })
    _stub_read_times(monkeypatch, [24])
    _stub_cost_line(monkeypatch, [cost_read])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_UNREADABLE
    assert result.data == {'times': 0, 'tickets_left': None}
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_MAX)) >= 1


def test_top_bar_reads_strict_mode(
    test_context: SrTestContext,
) -> None:
    """券刷弹窗顶栏按严的模式读出三个数(券、后备、开拓力),端到端走真实识别。"""
    if not test_context.has_screen(*_POPUP_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_POPUP_FRAME[0]}/{_POPUP_FRAME[1]}.webp')
    frame = test_context.load_screen(*_POPUP_FRAME)
    readings = _read_top_bar(test_context, frame)
    assert readings is not None
    assert readings.ticket is not None
    assert readings.power is not None
    assert readings.reserve is not None
    assert readings.ticket > 0
    assert readings.power > 0


def _read_top_bar(test_context: SrTestContext, frame):
    from sr_od.interastral_peace_guide.power_resource_reader import read_resource_bar
    return read_resource_bar(test_context, frame, '快速刷取弹窗', ticket_leading=True)


@pytest.mark.parametrize('max_times, tickets, power, expect_n, expect_minus_clicks',
                         [(10, 3, 300, 3, 21),
                          (10, 100, 30, 3, 21),
                          (2, 100, 300, 2, 22),
                          (100, 100, 300, 24, 0)],
                         ids=['by-tickets', 'by-power', 'by-plan', 'by-slider-max'])
def test_times_capped_and_confirmed(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch, max_times: int, tickets: int, power: int,
    expect_n: int, expect_minus_clicks: int,
) -> None:
    """次数被券 / 被开拓力 / 被计划 / 被滑条上限各卡一次:设到对应值后确认,
    确认后被「开拓力补充」拦下收尾(成功结束,便于断言)。
    """
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (2, *_AREA_TITLE_RESTORE): True,
    })
    _stub_read_times(monkeypatch, [24, 24, expect_n])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(power, 0, tickets)])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=max_times)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_POWER_SHORT
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_MINUS)) == expect_minus_clicks
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_CONFIRM)) == 1


def test_no_tickets_closes_and_returns_no_tickets(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """券数不够一次(n=0):关窗并按「券不够」成功返回,tickets_left 是读到的券数。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
    })
    _stub_read_times(monkeypatch, [24])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(300, 0, 0)])
    close_calls = _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_NO_TICKETS
    assert result.data == {'times': 0, 'tickets_left': 0}
    assert close_calls == ['快速刷取弹窗']


def test_no_power_closes_and_returns_power_short(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开拓力不够一次且不允许后备(n=0):关窗并按「开拓力不够」成功返回。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
    })
    _stub_read_times(monkeypatch, [24])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(5, 0, 10)])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_POWER_SHORT
    assert result.data == {'times': 0, 'tickets_left': 10}


def test_cannot_close_reports_blocked(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """n=0 时弹窗关不掉:失败边的去向「出错就关窗」也关不掉,由它报「拦路的弹窗关不掉」。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
    })
    _stub_read_times(monkeypatch, [24])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(300, 0, 0)])
    close_calls = _stub_close_popup(monkeypatch, {'快速刷取弹窗': [False, False]})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '拦路的弹窗关不掉'
    assert close_calls == ['快速刷取弹窗', '开拓力补充弹窗', '快速刷取弹窗']


def test_times_not_settable_returns_times_not_set(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """复读的次数一直不等于目标:重试用尽后关窗,按「次数设不上」成功返回。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
    })
    _stub_read_times(monkeypatch, [24])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(300, 0, 100)])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_TIMES_NOT_SET
    assert result.data == {'times': 0, 'tickets_left': 100}


def test_retry_rereads_current_times(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第一次读偏大(10)、重试那一轮现读(3)再点减号:总减号次数 8+1=9,
    证明重试按现读续减、不按第一次的数续减。
    """
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (2, *_AREA_TITLE_RESTORE): True,
    })
    _stub_read_times(monkeypatch, [24, 10, 3, 3, 2])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(300, 0, 100)])
    _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=2)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_POWER_SHORT
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_MINUS)) == 9


def test_confirm_never_clicks_returns_confirm_not_clicked(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """确认按钮点击执行失败:重试 3 次后关窗,按「确认没点上」成功返回。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
    })
    _stub_read_times(monkeypatch, [24, 1, 1])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(10, 0, 100)])
    _stub_close_popup(monkeypatch, {})
    confirm_rect = _rect(test_context, *_AREA_BTN_CONFIRM)
    orig_click = fixture_controller.click

    def fake_click(pos: Point | None = None, **kwargs):
        result = orig_click(pos=pos, **kwargs)
        if pos is not None and confirm_rect[0] <= pos.x <= confirm_rect[2] \
                and confirm_rect[1] <= pos.y <= confirm_rect[3]:
            return False
        return result

    monkeypatch.setattr(fixture_controller, 'click', fake_click)
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_CONFIRM_NOT_CLICKED
    # 框架重试语义:第 4 次重试超限才转失败,节点函数一共跑了 4 次、点了 4 次
    assert _clicks_in_rect(fixture_controller, confirm_rect) == 4


def test_blocked_closes_both_popups_returns_power_short(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """确认后被「开拓力补充」拦下:先关补充弹窗、再关刷取弹窗,按「开拓力不够」成功返回。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (2, *_AREA_TITLE_RESTORE): True,
    })
    _stub_read_times(monkeypatch, [24, 1, 1])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(10, 0, 5)])
    close_calls = _stub_close_popup(monkeypatch, {})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_POWER_SHORT
    assert result.data == {'times': 0, 'tickets_left': 5}
    assert close_calls == ['开拓力补充弹窗', '快速刷取弹窗']


def test_blocked_and_popup_cannot_close_fails(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """被拦下后补充弹窗关不掉:按「拦路的弹窗关不掉」失败。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (2, *_AREA_TITLE_RESTORE): True,
    })
    _stub_read_times(monkeypatch, [24, 1, 1])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(10, 0, 5)])
    _stub_close_popup(monkeypatch, {'开拓力补充弹窗': [False]})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '拦路的弹窗关不掉'


def test_confirm_ineffective_reconfirms_three_times_then_fails(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """确认后快刷弹窗一直在:先等满 10 个识别轮次才重发,重发 3 次后
    第 4 次按「确认三次都没生效」失败;确认按钮一共点了 4 次(初始 1 + 重发 3)。
    """
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (2, *_AREA_TITLE_SWEEP): True,
    })
    _stub_read_times(monkeypatch, [24, 1, 1])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(10, 0, 100)])
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '确认三次都没生效'
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_CONFIRM)) == 4


def test_wait_result_counts_rounds_before_reconfirm(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """白盒:确认后弹窗还在,前 10 个识别轮次只等不重发,第 10 轮才重发一次。"""
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    monkeypatch.setattr(
        QuickSweepByTicket, '_area_present',
        lambda self, screen, sn, an: (sn, an) == _AREA_TITLE_SWEEP)
    with fast_sleep(op):
        for _ in range(9):
            r = op.wait_result()
            assert r.result == OperationRoundResultEnum.WAIT
        r = op.wait_result()
    assert r.result == OperationRoundResultEnum.SUCCESS
    assert r.status == '重发确认'
    assert op._reconfirm_count == 1


def test_two_rounds_then_close(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """连刷两个刷取轮后关闭:记账每轮交回调一次,第二轮「再来一次」只点了一次,
    关闭后以结果弹窗自己的标题消失才算「刷完」。
    """
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_CONFIRM)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_RESULT_AGAIN)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_CONFIRM)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_RESULT_CLOSE)},
        {'frame': _PANEL_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (3, *_AREA_BTN_RESULT_CLOSE): True,
        (3, *_AREA_TITLE_RESULT): True,
        (4, *_AREA_TITLE_SWEEP): True,
        (4, *_AREA_BTN_RESULT_CLOSE): True,
        (5, *_AREA_BTN_RESULT_CLOSE): True,
        (5, *_AREA_TITLE_RESULT): True,
    })
    _stub_read_times(monkeypatch, [1, 1, 1, 1, 1, 1])
    _stub_cost_line(monkeypatch, [(10, 1)])
    _stub_top_bar(monkeypatch, [(300, 0, 2)])
    _stub_find_and_click(monkeypatch, {_AREA_BTN_RESULT_AGAIN[1], _AREA_BTN_RESULT_CLOSE[1]})
    calls: list[tuple[int, int, int]] = []
    op = _WatchedSweep(test_context, unit_power=10, max_times=2,
                       on_sweep_success=lambda t, p, tk: calls.append((t, p, tk)))
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_FINISHED
    assert result.data == {'times': 2, 'tickets_left': 0}
    assert calls == [(1, 10, 1), (1, 10, 1)]
    assert op.times == 2
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_AGAIN)) == 1
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_CLOSE)) == 1


def test_round_limit_returns_finished(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """刷取轮数到兜底上限(剩余次数 ÷ 每轮上限向上取整 + 2)按「刷完」成功返回,
    已刷到的次数照常记了账;这个剧本里「再来一次」一次都没点(每轮标题直接在)。
    """
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_CONFIRM)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (3, *_AREA_TITLE_SWEEP): True,
        (3, *_AREA_BTN_RESULT_CLOSE): True,
    })
    _stub_read_times(monkeypatch, [24, 1, 1] * 4)
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(10, 0, 100)])
    _stub_find_and_click(monkeypatch, {_AREA_BTN_RESULT_AGAIN[1], _AREA_BTN_RESULT_CLOSE[1]})
    calls: list[tuple[int, int, int]] = []
    op = _WatchedSweep(test_context, unit_power=10, max_times=24,
                       on_sweep_success=lambda t, p, tk: calls.append((t, p, tk)))
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_FINISHED
    assert result.data == {'times': 4, 'tickets_left': 96}
    assert calls == [(1, 10, 1)] * 4
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_AGAIN)) == 0
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_CLOSE)) == 0


def test_close_never_back_to_panel_fails(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点关闭后 4 个识别轮次结果弹窗标题还在:按「关闭后没回到面板」失败,关闭只点一次。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
        (2, *_AREA_BTN_RESULT_CLOSE): True,
        (2, *_AREA_TITLE_RESULT): True,
    })
    _stub_read_times(monkeypatch, [24, 1, 1])
    _stub_cost_line(monkeypatch, [(240, 24)])
    _stub_top_bar(monkeypatch, [(10, 0, 100)])
    _stub_find_and_click(monkeypatch, {_AREA_BTN_RESULT_CLOSE[1]})
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '关闭后没回到面板'
    assert _clicks_in_rect(fixture_controller, _rect(test_context, *_AREA_BTN_RESULT_CLOSE)) == 1


def test_node_exception_goes_to_error_close(
    test_context: SrTestContext, fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """节点抛异常:走失败方向的边到「出错就关窗」,按出错的节点报「读不到刷取消耗」。"""
    _require_frames(test_context, [_PANEL_FRAME, _POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', *_AREA_BTN_SWEEP)},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', *_AREA_BTN_MAX)},
        {'frame': _POPUP_FRAME},
    ])
    _stub_presence(monkeypatch, fixture_controller, {
        (0, *_AREA_SWEEP_TEXT): True,
        (1, *_AREA_TITLE_SWEEP): True,
    })
    _stub_close_popup(monkeypatch, {})

    def boom(self, screen) -> int | None:
        raise RuntimeError('读数炸了')

    monkeypatch.setattr(QuickSweepByTicket, '_read_times', boom)
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == QuickSweepByTicket.STATUS_UNREADABLE
    assert result.data == {'times': 0, 'tickets_left': None}


def test_timeout_tail_accounts_when_result_popup_present(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超时收尾出路一:结果弹窗在,补记这个刷取轮的账后按「已记账」成功。"""
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    monkeypatch.setattr(
        QuickSweepByTicket, '_area_present',
        lambda self, screen, sn, an: (sn, an) == _AREA_BTN_RESULT_CLOSE)
    monkeypatch.setattr(QuickSweepByTicket, '_read_result_times', lambda self, screen: None)
    calls: list[tuple[int, int, int]] = []
    op._on_sweep_success = lambda t, p, tk: calls.append((t, p, tk))
    op._round_sweep_times = 2
    op._sweep_per_ticket = 1
    op._tickets_read = 5
    with fast_sleep(op):
        r = op.wait_result_timeout()
    assert r.result == OperationRoundResultEnum.SUCCESS
    assert r.status == '已记账'
    assert calls == [(2, 20, 2)]
    assert op.times == 2


def test_timeout_tail_closes_sweep_popup_and_fails(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超时收尾出路二:快刷弹窗在,关掉它并按「确认后一直没有结果」失败。"""
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    monkeypatch.setattr(
        QuickSweepByTicket, '_area_present',
        lambda self, screen, sn, an: (sn, an) == _AREA_TITLE_SWEEP)
    close_calls = _stub_close_popup(monkeypatch, {})
    with fast_sleep(op):
        r = op.wait_result_timeout()
    assert not r.is_success
    assert r.status == '确认后一直没有结果'
    assert close_calls == ['快速刷取弹窗']


def test_timeout_tail_gives_up_after_fifty_seconds(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超时收尾出路三:两个弹窗都不在,等满 10 轮(每轮 5 秒 = 50 秒)后
    按「刷取结果不明」失败;前 9 轮都是等待。
    """
    op = _WatchedSweep(test_context, unit_power=10, max_times=1)
    monkeypatch.setattr(QuickSweepByTicket, '_area_present',
                        lambda self, screen, sn, an: False)
    with fast_sleep(op):
        for _ in range(9):
            r = op.wait_result_timeout()
            assert r.result == OperationRoundResultEnum.WAIT
        r = op.wait_result_timeout()
    assert not r.is_success
    assert r.status == '刷取结果不明'
