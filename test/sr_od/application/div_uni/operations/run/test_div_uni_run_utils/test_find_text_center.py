"""find_text_center 找画面文字中心的真图测试。"""

from __future__ import annotations

from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _load_sample_screen,
)

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    AREA_CONFIRM_BTN,
    OPTIONS_SCREEN,
    find_event_options,
    find_text_center,
)


def test_find_text_center_of_confirm_on_real_frames(
    test_context: SrTestContext,
) -> None:
    """「按钮-确定」找文字中心:选中帧(3 个选项已选第 1 个)认出,中心落
    在第 1 个星标和第 2 个星标之间(第 1 行);没选的帧零命中返回 None。"""
    selected = _load_sample_screen(test_context, OPTIONS_SCREEN, '3个选项-已选第1个')
    options = find_event_options(test_context, selected)
    assert len(options) == 3, f'前置:选中帧应数出 3 个选项:{options}'
    center = find_text_center(test_context, selected, OPTIONS_SCREEN, AREA_CONFIRM_BTN)
    assert center is not None, '选中帧应认出「确定」'
    assert options[0].y <= center.y < options[1].y, (
        f'「确定」中心应落在第 1 行(第 1/2 颗星标之间):{center} vs {options}')
    unselected = _load_sample_screen(test_context, OPTIONS_SCREEN, '3个选项')
    assert find_text_center(
        test_context, unselected, OPTIONS_SCREEN, AREA_CONFIRM_BTN) is None, (
        '没选中的帧不应认出「确定」')
