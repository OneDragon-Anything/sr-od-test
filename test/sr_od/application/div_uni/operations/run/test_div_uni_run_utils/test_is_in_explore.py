"""is_in_explore 判在对局探索的真图测试。"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _fixtures_dir,
)

from one_dragon.base.screen.screen_utils import FindAreaResultEnum, find_area
from one_dragon.utils import cv2_utils
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    AREA_FLOOR_TYPE,
    EXPLORE_SCREEN,
    is_in_explore,
)


def test_is_in_explore_true_on_label_overlap_frame(
    test_context: SrTestContext,
) -> None:
    """铸造站立体地名牌压住左上角楼层文字的实机帧:「楼层类型」认不出,
    左面板两行(面具等级、方程名)读得出字,is_in_explore 仍判在对局探索。"""
    path = _fixtures_dir() / 'explore-label-overlap.webp'
    if not path.exists():
        pytest.skip('fixture 缺失:fixtures/div_uni/explore-label-overlap.webp')
    frame = cv2_utils.read_image(str(path))
    floor = find_area(ctx=test_context, screen=frame,
                      screen_name=EXPLORE_SCREEN, area_name=AREA_FLOOR_TYPE)
    assert floor != FindAreaResultEnum.TRUE, '前置:该帧楼层文字应认不出'
    assert is_in_explore(test_context, frame), '左面板两行认得出时应判还在对局探索'


def test_is_in_explore_false_on_non_explore_screens(
    test_context: SrTestContext,
) -> None:
    """非对局探索画面(选择下一站 / 事件对话 / 选择祝福):楼层文字与左面板
    两行都认不出,不误判还在对局探索。"""
    for screen_name, state in (('差分宇宙-选择下一站', '未选'),
                               ('差分宇宙-事件对话', '对话中'),
                               ('差分宇宙-选择祝福', '战后-未选')):
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
        frame = test_context.load_screen(screen_name, state)
        assert not is_in_explore(test_context, frame), (
            f'{screen_name}/{state} 不应判还在对局探索')
