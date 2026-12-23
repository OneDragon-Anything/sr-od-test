"""SimUniRunEventRouteV2「识别小地图事件」的小地图图标分支。

期望表现(出处:docs/develop/sr_od/application/sim_universe.md「move v1 vs v2」节):
小地图上认到事件图标时不传 force_yolo → 按小地图朝事件走;传了 → 当没有图标,
去画面上找事件。调试开关(is_debug)开着也不改变走法。
"""
from unittest.mock import MagicMock, Mock, patch

import pytest

from sr_od.application.sim_universe.operations.move_v2.sim_uni_run_event_route_v2 import (
    SimUniRunEventRouteV2,
)
from sr_od.application.sim_universe.operations.move_v2.sim_uni_run_route_base_v2 import (
    SimUniRunRouteBaseV2,
)

_EVENT = 'sr_od.application.sim_universe.operations.move_v2.sim_uni_run_event_route_v2'


@pytest.mark.parametrize(
    ('force_yolo', 'expected_status'),
    [
        (False, SimUniRunRouteBaseV2.STATUS_WITH_MM_EVENT),
        (True, SimUniRunRouteBaseV2.STATUS_NO_MM_EVENT),
    ],
)
def test_force_yolo_ignores_mini_map_event_icon(force_yolo: bool, expected_status: str) -> None:
    """小地图上认到事件图标:不传 force_yolo → 按图标走;传了 → 当没有图标。调试开关开着也一样。"""
    op = SimUniRunEventRouteV2(MagicMock(), force_yolo=force_yolo)
    op.last_screenshot = object()
    op.ctx.env_config.is_debug = True

    with patch(f'{_EVENT}.mini_map_utils'):
        result = op._check_mm_icon()

    assert result.status == expected_status


def test_detect_screen_uses_detector_method() -> None:
    """_detect_screen 调检测器的 sim_uni_detect 且传当前画面;识别结果里只认类别,
    认到下层入口返回「识别到下层入口」。假检测器没有 sim_uni_yolo 属性:哪处还直接
    拿模型对象识别,这里就 AttributeError 红。"""
    ctx = MagicMock()
    fake_detector = Mock(spec=['sim_uni_detect'])
    ctx.yolo_detector = fake_detector
    frame = MagicMock()
    entry = MagicMock()
    entry.detect_class.class_category = '模拟宇宙下层入口'
    frame.results = [entry]
    fake_detector.sim_uni_detect.return_value = frame

    op = SimUniRunEventRouteV2(ctx)
    op._view_down = lambda: None
    screen = object()
    op.screenshot = lambda: screen

    result = op._detect_screen()

    fake_detector.sim_uni_detect.assert_called_once_with(screen)
    assert result.status == SimUniRunRouteBaseV2.STATUS_WITH_ENTRY
