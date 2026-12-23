"""快速刷取券刷本(``QuickSweepByTicket``)剧本测试的目录内共用装置。

同目录的测试文件按被测方法拆开,共用的帧名、区域名、跑 op 的辅助和打桩放在这里;
夹具 ``fixture_controller`` 在 ``conftest.py``,各测试文件只放自己的用例。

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
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import sr_od.operations.challenge.quick_sweep_by_ticket as qs_module
from sr_od.interastral_peace_guide.power_resource_reader import ResourceBarReadings
from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket

_PANEL_FRAME: tuple[str, str] = ('拟造花萼-金', '挑战面板')
_TEAM_FRAME: tuple[str, str] = ('拟造花萼-金', '编队')
_POPUP_FRAME: tuple[str, str] = ('快速刷取弹窗', '默认')

_AREA_SWEEP_TEXT: tuple[str, str] = ('挑战副本', '文本-快速刷取')
_AREA_BTN_SWEEP: tuple[str, str] = ('挑战副本', '按钮-快速刷取副本')
_AREA_TITLE_SWEEP: tuple[str, str] = ('快速刷取弹窗', '标题-快速刷取弹窗')
_AREA_TITLE_RESTORE: tuple[str, str] = ('开拓力补充弹窗', '标题-开拓力补充弹窗')
_AREA_BTN_CONFIRM: tuple[str, str] = ('快速刷取弹窗', '按钮-确认快速刷取')
_AREA_BTN_MAX: tuple[str, str] = ('快速刷取弹窗', '按钮-刷取次数拉满')
_AREA_BTN_MINUS: tuple[str, str] = ('快速刷取弹窗', '按钮-刷取次数减')
_AREA_BTN_RESULT_AGAIN: tuple[str, str] = ('快速刷取结果弹窗', '按钮-再来一次')
_AREA_BTN_RESULT_CLOSE: tuple[str, str] = ('快速刷取结果弹窗', '按钮-关闭刷取结果')
_AREA_TITLE_RESULT: tuple[str, str] = ('快速刷取结果弹窗', '标题-快速刷取弹窗')


class _WatchedSweep(WatchdogOperationMixin, QuickSweepByTicket):
    """带看门狗 + 免游戏窗口检查(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 150

    def __init__(self, ctx, unit_power: int, max_times: int, quick_restore: bool = False,
                 on_sweep_success: Callable[[int, int, int], None] | None = None) -> None:
        QuickSweepByTicket.__init__(self, ctx, unit_power=unit_power, max_times=max_times,
                                    quick_restore=quick_restore, on_sweep_success=on_sweep_success)
        self.need_check_game_win = False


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
