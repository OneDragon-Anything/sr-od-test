"""SimUniRunRespiteRouteV2._detect_screen 的识别入口测试(节点级 mock)。

期望表现:找黑塔/下层入口走检测器的 sim_uni_detect(经它按需建模型),
不直接拿模型对象;认到下层入口时返回「识别到下层入口」。
"""
from unittest.mock import MagicMock, Mock

from sr_od.application.sim_universe.operations.move_v2.sim_uni_run_respite_route_v2 import (
    SimUniRunRespiteRouteV2,
)
from sr_od.application.sim_universe.operations.move_v2.sim_uni_run_route_base_v2 import (
    SimUniRunRouteBaseV2,
)


def test_detect_screen_uses_detector_method() -> None:
    """_detect_screen 调 sim_uni_detect 且传当前画面;识别结果里只认类别,认到下层入口
    返回 WITH_ENTRY。假检测器没有 sim_uni_yolo 属性:哪处还直接拿模型对象,这里就红。"""
    ctx = MagicMock()
    fake_detector = Mock(spec=['sim_uni_detect'])
    ctx.yolo_detector = fake_detector
    frame = MagicMock()
    entry = MagicMock()
    entry.detect_class.class_category = '模拟宇宙下层入口'
    frame.results = [entry]
    fake_detector.sim_uni_detect.return_value = frame

    op = SimUniRunRespiteRouteV2(ctx)
    op._view_down = lambda: None
    screen = object()
    op.screenshot = lambda: screen

    result = op._detect_screen()

    fake_detector.sim_uni_detect.assert_called_once_with(screen)
    assert result.status == SimUniRunRouteBaseV2.STATUS_WITH_ENTRY
