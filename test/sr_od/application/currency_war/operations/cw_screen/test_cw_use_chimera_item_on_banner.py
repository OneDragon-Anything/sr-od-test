"""拖道具到奇兽花园横幅 op 测试(fixture harness 剧本)。

锁设计约定(``CwUseChimeraItemOnBanner``):拖拽 = 道具坐标 → 横幅 area 中心
(+落点偏移),时序 = 工具族三常量;越界坐标构造期 ValueError。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.operations.cw_screen.cw_use_chimera_item_on_banner import (
    BANNER_DROP_OFFSET,
    CwUseChimeraItemOnBanner,
)
from sr_od.application.currency_war.prep_actions import (
    PREP_DRAG_SETTLE_WAIT_S,
    TOOL_DRAG_MOVE_DURATION_S,
    TOOL_DRAG_POST_WAIT_S,
    TOOL_DRAG_PRESS_WAIT_S,
)

_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'shop_closed')


class _RecordingController(FixtureController):
    """记录型 controller:mouse_move 记录(op 拖前先移光标)+ drag_to 全参(含 timing)。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.events: list[tuple] = []
        self.drags: list[dict] = []

    def mouse_move(self, pos) -> None:
        self.events.append(('mouse_move', (int(pos.x), int(pos.y))))

    def drag_to(self, end, start=None, duration: float = 0.5,
                timing=None) -> None:
        self.events.append(('drag_to', (int(start.x), int(start.y)) if start else None,
                            (int(end.x), int(end.y))))
        self.drags.append({'start': (int(start.x), int(start.y)) if start else None,
                           'end': (int(end.x), int(end.y)),
                           'press': timing.press_wait if timing else None,
                           'move': timing.move_duration if timing else None})


def test_drag_item_to_banner_center_with_tool_drag_timing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """拖道具:起点 = 传入坐标,终点 = 横幅 area 中心 + 落点偏移;时序 = 工具族三常量;
    越界坐标构造期 ValueError。"""
    from sr_od.application.currency_war.kernel.cw_obs_core import _area_rect

    banner = _area_rect(test_context, '区域-奇兽花园横幅', '货币战争-备战')
    assert banner is not None, '备战画面档缺 area「区域-奇兽花园横幅」'
    ctrl = _RecordingController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _PREP_FRAME}])
    op = CwUseChimeraItemOnBanner(test_context, 1611, 164, item_name='奇巧零食')
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert result.success, result.status
    c = banner.center
    assert ctrl.drags == [{
        'start': (1611, 164),
        'end': (c.x + BANNER_DROP_OFFSET[0], c.y + BANNER_DROP_OFFSET[1]),
        'press': TOOL_DRAG_PRESS_WAIT_S, 'move': TOOL_DRAG_MOVE_DURATION_S}]
    assert result.data['post_wait'] == TOOL_DRAG_POST_WAIT_S
    with pytest.raises(ValueError, match='画面内'):
        CwUseChimeraItemOnBanner(test_context, -1, 164)
    # 常量值不随抽取漂移(穿装/工具两 op 同用)。
    assert (TOOL_DRAG_PRESS_WAIT_S, TOOL_DRAG_MOVE_DURATION_S, TOOL_DRAG_POST_WAIT_S,
            PREP_DRAG_SETTLE_WAIT_S) == (0.5, 1.3, 1.5, 0.5)
