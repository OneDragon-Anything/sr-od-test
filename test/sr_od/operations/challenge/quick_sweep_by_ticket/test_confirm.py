"""``confirm``(确认)的测试(镜像 quick_sweep_by_ticket.py)。

目录共用的帧名、打桩与设计约定出处见 harness.py。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController
from test.sr_od.operations.challenge.quick_sweep_by_ticket.harness import (
    _AREA_BTN_CONFIRM,
    _AREA_BTN_MAX,
    _AREA_BTN_SWEEP,
    _AREA_SWEEP_TEXT,
    _AREA_TITLE_RESTORE,
    _AREA_TITLE_SWEEP,
    _PANEL_FRAME,
    _POPUP_FRAME,
    _clicks_in_rect,
    _rect,
    _require_frames,
    _run,
    _stub_close_popup,
    _stub_cost_line,
    _stub_presence,
    _stub_read_times,
    _stub_top_bar,
    _WatchedSweep,
)

from one_dragon.base.geometry.point import Point
from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket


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
