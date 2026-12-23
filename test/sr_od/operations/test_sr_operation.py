"""SrOperation.close_popup(关窗小函数)的剧本测试。

锁的设计约定(关窗小函数,与 park_cursor 并列的操作单元基类方法):
- 弹窗不在画面上(标题区不命中):直接返回真,不点任何东西;
- 弹窗在:点一次取消、弹窗消失 → 返回真,只点过一次;
- 点满 3 次取消弹窗还在:返回假。

弹窗素材 = screens/挑战副本-历战余响/次数耗尽弹窗.webp(通用「提示」弹窗族,
标题「提示」与「取消」按钮都完整在场),无弹窗帧 = 同目录挑战面板帧;
标题/取消区域用建档「挑战副本」的「提示弹框-标题」「提示弹框-取消」。
"""
from __future__ import annotations

import pytest

from sr_od.operations.sr_operation import SrOperation
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    fast_sleep,
)

_POPUP_FRAME = ('挑战副本-历战余响', '次数耗尽弹窗')
_NO_POPUP_FRAME = ('挑战副本-历战余响', '挑战面板')

_SCREEN = '挑战副本'
_TITLE_AREA = '提示弹框-标题'
_CANCEL_AREA = '提示弹框-取消'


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


def _cancel_rect(test_context: SrTestContext) -> tuple[int, int, int, int]:
    area = test_context.screen_loader.get_area(_SCREEN, _CANCEL_AREA)
    assert area is not None, '建档缺少 提示弹框-取消'
    rect = area.pc_rect
    return rect.x1, rect.y1, rect.x2, rect.y2


def _clicks_in_rect(fixture_controller: FixtureController,
                    rect: tuple[int, int, int, int]) -> int:
    x1, y1, x2, y2 = rect
    return sum(
        1 for p in fixture_controller.recorded_clicks
        if x1 <= p.x <= x2 and y1 <= p.y <= y2
    )


def test_close_popup_absent_returns_true_without_clicks(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> None:
    """弹窗不在画面上(标题区不命中):直接返回真,不点任何东西。"""
    _require_frames(test_context, [_NO_POPUP_FRAME])
    fixture_controller.set_phases([{'frame': _NO_POPUP_FRAME}])
    op = SrOperation(test_context)
    with fast_sleep(op):
        closed = op.close_popup(_SCREEN, _TITLE_AREA, _CANCEL_AREA)
    assert closed is True
    assert fixture_controller.recorded_clicks == []


def test_close_popup_one_click_closes(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> None:
    """弹窗在:点一次取消、弹窗消失 → 返回真,只点过一次取消。"""
    _require_frames(test_context, [_POPUP_FRAME, _NO_POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', _SCREEN, _CANCEL_AREA)},
        {'frame': _NO_POPUP_FRAME},
    ])
    op = SrOperation(test_context)
    with fast_sleep(op):
        closed = op.close_popup(_SCREEN, _TITLE_AREA, _CANCEL_AREA)
    assert closed is True
    assert len(fixture_controller.recorded_clicks) == 1
    assert _clicks_in_rect(fixture_controller, _cancel_rect(test_context)) == 1


def test_close_popup_three_clicks_still_there_returns_false(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> None:
    """点满 3 次取消弹窗还在:返回假,点了 3 次取消、每次都点在取消按钮上。"""
    _require_frames(test_context, [_POPUP_FRAME])
    fixture_controller.set_phases([{'frame': _POPUP_FRAME}])
    op = SrOperation(test_context)
    with fast_sleep(op):
        closed = op.close_popup(_SCREEN, _TITLE_AREA, _CANCEL_AREA)
    assert closed is False
    assert len(fixture_controller.recorded_clicks) == 3
    assert _clicks_in_rect(fixture_controller, _cancel_rect(test_context)) == 3
