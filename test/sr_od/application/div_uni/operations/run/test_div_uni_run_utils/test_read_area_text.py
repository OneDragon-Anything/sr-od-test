"""read_area_text 读画面区域文字(交互提示)的真图测试。"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _fixtures_dir,
)

from one_dragon.utils import cv2_utils
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    EXPLORE_SCREEN,
    read_area_text,
)


def test_right_side_frame_reads_door_prompt(test_context: SrTestContext) -> None:
    """站在门的右侧、提示已出现的帧:「文本-交互对象」
    读到「随意门」——这是走到门前的到位判据。"""
    path = _fixtures_dir() / 'door-right-side-prompt.webp'
    if not path.exists():
        pytest.skip('fixture 缺失:fixtures/div_uni/door-right-side-prompt.webp')
    text = read_area_text(
        test_context, cv2_utils.read_image(str(path)),
        EXPLORE_SCREEN, '文本-交互对象')
    assert '随意门' in text, f'门右侧帧应读到「随意门」:{text!r}'


def test_event_asleep_frame_reads_event_prompt(test_context: SrTestContext) -> None:
    """事件站门前帧:门没醒时「文本-交互对象」读到的
    是「事件」——按随意门的 op 靠它拦住「把 F 按到事件上」。"""
    path = _fixtures_dir() / 'door-event-asleep-prompt.webp'
    if not path.exists():
        pytest.skip('fixture 缺失:fixtures/div_uni/door-event-asleep-prompt.webp')
    text = read_area_text(
        test_context, cv2_utils.read_image(str(path)),
        EXPLORE_SCREEN, '文本-交互对象')
    assert '事件' in text, f'事件站门前帧应读到「事件」:{text!r}'
