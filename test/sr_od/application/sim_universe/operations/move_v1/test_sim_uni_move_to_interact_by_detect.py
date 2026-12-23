"""SimUniMoveToInteractByDetect.get_interact_pos 的识别入口测试(节点级 mock)。

期望表现:找交互目标走检测器的 sim_uni_detect(经它按需建模型),不直接拿
模型对象;从全部识别结果里只留类别等于构造参数 interact_class 的。
"""
from unittest.mock import MagicMock, Mock

from sr_od.application.sim_universe.operations.move_v1.sim_uni_move_to_interact_by_detect import (
    SimUniMoveToInteractByDetect,
)


def test_get_interact_pos_uses_detector_method() -> None:
    """get_interact_pos 调 sim_uni_detect 且传当前画面;返回只剩类别匹配的结果。
    假检测器没有 sim_uni_yolo 属性:哪处还直接拿模型对象,这里就 AttributeError 红。"""
    ctx = MagicMock()
    fake_detector = Mock(spec=['sim_uni_detect'])
    ctx.yolo_detector = fake_detector
    frame = MagicMock()
    matched = MagicMock()
    matched.detect_class.class_category = '模拟宇宙事件'
    other = MagicMock()
    other.detect_class.class_category = '模拟宇宙下层入口'
    frame.results = [matched, other]
    fake_detector.sim_uni_detect.return_value = frame
    ctx.env_config.is_debug = False

    op = SimUniMoveToInteractByDetect(ctx, interact_class='模拟宇宙事件', interact_word='事件')

    screen = object()
    pos_list = op.get_interact_pos(screen)

    fake_detector.sim_uni_detect.assert_called_once_with(screen)
    assert pos_list == [matched]
