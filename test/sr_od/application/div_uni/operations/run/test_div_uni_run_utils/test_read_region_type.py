"""read_region_type / read_station_progress 读楼层一行的真图测试。"""

from __future__ import annotations

import numpy as np
import pytest
from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _load_fixture,
)

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    AREA_READ_FLOOR_TYPE,
    EXPLORE_SCREEN,
    STATIONS_PER_GAME,
    read_region_type,
    read_station_progress,
)

#: 各层左上角一行的实机裁片(fixture 名 → 应认出的类型、应读出的站数):
#: 裁片 = 画面档「读数-楼层类型」位置框的裁片,来自各轮实机验证的证据
#: 截图;站数真值人工核对裁片上的括号进度,总站断言用常量锁「总站等于
#: 一局的站数」;休整、储蓄间没有实机截图,没有裁片
_FLOOR_LINE_FIXTURES: list[tuple[str, str, int]] = [
    ('floor-type-战斗.webp', '战斗', 10),
    ('floor-type-精英.webp', '精英', 7),
    ('floor-type-首领.webp', '首领', 9),
    ('floor-type-事件.webp', '事件', 8),
    ('floor-type-奖励.webp', '奖励', 11),
    ('floor-type-异常.webp', '异常', 11),
    ('floor-type-财富.webp', '财富', 5),
    ('floor-type-商店.webp', '商店', 6),
    ('floor-type-冒险.webp', '冒险', 7),
    ('floor-type-铸造.webp', '铸造', 2),
    ('floor-type-空白.webp', '空白', 6),
]


@pytest.mark.parametrize('fixture_name, expected_type, current_station', _FLOOR_LINE_FIXTURES)
def test_read_region_type_on_floor_line_crops(
        test_context: SrTestContext, fixture_name: str, expected_type: str,
        current_station: int) -> None:
    """各层左上角一行的实机裁片,一片一条:裁片贴回黑底画面的同一位置
    (只留这一行附近,行内像素与实机逐像素一致),走真实识别链——画面档
    「读数-楼层类型」位置框、带检测的文字识别——认出对应的区域类型,
    同一片顺带读出括号里的站数进度(当前站, 总站)。"""
    area = test_context.screen_loader.get_area(EXPLORE_SCREEN, AREA_READ_FLOOR_TYPE)
    if area is None:
        pytest.skip(f'画面档缺少区域 ({EXPLORE_SCREEN}, {AREA_READ_FLOOR_TYPE})')
    crop = _load_fixture(fixture_name)
    canvas = np.zeros((60, 400, 3), dtype=np.uint8)
    canvas[area.rect.y1:area.rect.y1 + crop.shape[0],
           area.rect.x1:area.rect.x1 + crop.shape[1]] = crop
    assert read_region_type(test_context, canvas) == expected_type, (
        f'{fixture_name} 应认出 {expected_type}')
    assert read_station_progress(test_context, canvas) == (current_station, STATIONS_PER_GAME), (
        f'{fixture_name} 应读出站数 ({current_station}, {STATIONS_PER_GAME})')


#: 整张存档截图的整帧样本(帧名 → 应认出的类型):帧名能看出是哪一种层,
#: 一种层留一张代表帧;裁片贴回黑底的测法验不出读数区域位置框本身偏移,
#: 整帧走真实画面档区域才验得出
_FULL_FRAME_SAMPLES: list[tuple[str, str]] = [
    ('事件站', '事件'),
    ('挑战倒计时', '冒险'),
    ('第二位面战斗站战后', '战斗'),
    ('首领站出生点', '首领'),
]


def test_read_region_type_on_full_archive_frames(test_context: SrTestContext) -> None:
    """整张存档截图走真实读数区域读层类型:四种层的帧各自认出对应类型,
    位置框偏了会在这里现形。"""
    for state, expected_type in _FULL_FRAME_SAMPLES:
        if not test_context.has_screen(EXPLORE_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{EXPLORE_SCREEN}/{state}.webp')
        frame = test_context.load_screen(EXPLORE_SCREEN, state)
        assert read_region_type(test_context, frame) == expected_type, (
            f'{state} 应认出 {expected_type}')
