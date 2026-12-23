"""find_event_options 数事件选项的真图测试。"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _load_sample_screen,
)

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    AREA_STAR_MARK,
    OPTIONS_SCREEN,
    find_event_options,
)

# (样本 state, 图上实际选项个数;取样见标定口径——样本覆盖 1/2/3/4 个选项,
# 「首个不可选」那张的第 1 个星标是暗色的,漏认会选错行)
_EVENT_OPTION_SAMPLES: list[tuple[str, int]] = [
    ('1个选项', 1),
    ('2个选项', 2),
    ('3个选项', 3),
    ('3个选项-已选第1个', 3),
    ('4个选项', 4),
    ('4个选项-首个不可选', 4),
]


def test_find_event_options_counts_on_real_frames(
    test_context: SrTestContext,
) -> None:
    """「标志-选项星标」现数选项个数:1/2/3/4 个选项的归档帧都数得对
    (含 4 个选项首个不可选的暗色星标);星标从上往下排、横坐标都在星标
    竖条里。"""
    area = test_context.screen_loader.get_area(OPTIONS_SCREEN, AREA_STAR_MARK)
    if area is None:
        pytest.skip(f'画面档缺少区域 ({OPTIONS_SCREEN}, {AREA_STAR_MARK})')
    for state, expect in _EVENT_OPTION_SAMPLES:
        screen = _load_sample_screen(test_context, OPTIONS_SCREEN, state)
        options = find_event_options(test_context, screen)
        assert len(options) == expect, (
            f'{state} 应现数出 {expect} 个选项,实际 {len(options)}:{options}')
        for i, point in enumerate(options):
            assert area.rect.x1 <= point.x <= area.rect.x2, (
                f'{state} 第 {i + 1} 个星标横坐标应在竖条里:{point}')
            if i > 0:
                assert options[i - 1].y < point.y, (
                    f'{state} 星标应从上往下排:{options}')
