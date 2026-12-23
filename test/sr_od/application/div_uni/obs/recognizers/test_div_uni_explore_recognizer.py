"""对局探索识别器测试(fixture = screens/差分宇宙-探索/ 4 张实机帧)。

用例锁(识别器设计:门状态读数 + 攻击框读数,和 bot 同一次识别):三帧的
门状态读数(睡着 / 醒着 / 门板找不到时三键交空不补默认值);假识别模型
给出贴边低分框时 attack_boxes 按过滤规则交出来(贴边得分下限 0.3)。
识别模型在测试里是假的,门状态判据与攻击框过滤走生产代码。
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.obs.recognizers.div_uni_explore_recognizer import (
    DivUniExploreRecognizer,
)

if TYPE_CHECKING:
    from cv2.typing import MatLike

_SCREEN = '差分宇宙-探索'


class _StubDetector:
    """识别模型替身:每次调用交同一批原始检测(类别 + 可见框 + 得分)。"""

    def __init__(self, boxes: list[SimpleNamespace]) -> None:
        self.boxes: list[SimpleNamespace] = boxes

    def sim_uni_combat_detect(self, screen: MatLike, screenshot_time: float,
                              conf: float = 0.6) -> SimpleNamespace:
        return SimpleNamespace(results=list(self.boxes))


def _raw_box(x1: int, y1: int, x2: int, y2: int, score: float) -> SimpleNamespace:
    """模型的一条原始检测结果(类别恒「界面提示可攻击」)。"""
    return SimpleNamespace(detect_class=SimpleNamespace(class_category='界面提示可攻击'),
                           x1=x1, y1=y1, x2=x2, y2=y2, score=score)


def test_explorer_door_state_and_attack_boxes(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """三帧门状态读数;贴边低分框按过滤规则交出。"""
    info = test_context.screen_loader.screen_info_map[_SCREEN]
    monkeypatch.setattr(test_context, 'yolo_detector', _StubDetector([]))

    def recognize(state: str) -> dict:
        return DivUniExploreRecognizer().recognize(
            test_context, test_context.load_screen(_SCREEN, state), info)

    asleep = recognize('战斗站-出生点-门睡着')
    assert asleep['door_state'] == '睡着'
    assert isinstance(asleep['door_box'], list) and len(asleep['door_box']) == 4
    assert asleep['attack_boxes'] == []

    awake = recognize('战斗站-打完最后一只-门醒着-远处')
    assert awake['door_state'] == '醒着'
    assert awake['door_box'] is not None
    assert awake['attack_boxes'] == []

    # 首领挡住门板:门板框找不到,门状态与门板框交空、不补默认值
    boss = recognize('首领站出生点')
    assert boss['door_state'] is None
    assert boss['door_box'] is None
    assert boss['attack_boxes'] == []
    assert boss['door_state_evidence'] == '画面上没找到门板'

    # 贴边半个准星:模型得分 0.32 过贴边下限 0.3(不贴边要 0.6);
    # 帧上该框亮红占比 0.496 过颜色线,过滤后按过滤规则交出
    monkeypatch.setattr(test_context, 'yolo_detector',
                        _StubDetector([_raw_box(0, 498, 28, 558, 0.32)]))
    edge = recognize('战斗站-准星压在画面左边缘-低分')
    boxes = edge['attack_boxes']
    assert len(boxes) == 1
    assert boxes[0]['box'] == [0, 498, 28, 558]
    assert boxes[0]['center'] == [14, 528]
    assert boxes[0]['score'] == 0.32
    assert boxes[0]['at_edge'] is True
    assert boxes[0]['category'] == '界面提示可攻击'
