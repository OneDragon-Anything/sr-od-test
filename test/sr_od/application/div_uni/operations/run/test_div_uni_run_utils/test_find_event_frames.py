"""find_event_frames 找事件画框的真图测试。"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    EXPLORE_SCREEN,
    find_event_frames,
)


def test_find_event_frames_empty_on_real_station_frames(
    test_context: SrTestContext,
) -> None:
    """找画框函数的真样本约定(出处:`find_event_frames` 的说明):五类真样本
    图各调一次——远(事件站出生点)、中(事件站-中等距离)、近(事件站-画框
    跟前F事件)、两个画框同框(事件站两框-出生点)、没有画框(事件站-做完
    最后一个门醒)——认不出交空列表,不交空值。识别模型的「事件画框」类
    训出来以前恒交空列表;训出来以后本条的期望改成各帧上真认出的框,帧不变。"""
    frame_states = ('事件站', '事件站-中等距离', '事件站-画框跟前F事件',
                    '事件站两框-出生点', '事件站-做完最后一个门醒')
    for state in frame_states:
        if not test_context.has_screen(EXPLORE_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{EXPLORE_SCREEN}/{state}.webp')
        frame = test_context.load_screen(EXPLORE_SCREEN, state)
        frames = find_event_frames(test_context, frame)
        assert isinstance(frames, list), f'{state} 应交列表不交空值:{frames!r}'
        assert frames == [], f'{state} 现在应交空列表(事件画框类没训):{frames!r}'
