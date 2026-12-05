"""小地图定位的缩放搜索范围测试。

锁的是真实故障：角色跑动中转向、变速时，小地图缩放会停在中途（小于疾跑稳定后的值）。
搜索范围若不含这一档，整帧定位失败，角色原地停住。

- ``xzq_f1_turning.png``：角色跑动转向途中截取的小地图，所属区域「仙舟「罗浮」」星槎海中枢·1 层，
  真实缩放约 1.21；配套的校验条件（上一点、可移动距离、移动直线）取自同一次运行。
  位置经叠图核对：小地图上传送点、商店图标相对箭头的方位与大地图一致。
- 静止样本取 ``cal_pos_utils/test_world_patrol/test_cases.yml`` 里第一条「未在移动」的用例，带人工真值。
- ``lyd_f2_tied_scales.png``：实机定位失败时存下的小地图，所属区域「仙舟「罗浮」」流云渡·2 层。
  它在两个缩放档上各有一个得分几乎一样的位置，只有其中一个落在角色这一步走得到的范围内。

道路掩码法的匹配有两个实现（拆成无掩码相关的快速实现、图像库的带掩码匹配），定位结果依赖两者等价，
用同一张转向样本逐档比对锁住。
"""
from __future__ import annotations

from pathlib import Path

import cv2
import yaml

from one_dragon.base.geometry.point import Point
from one_dragon.utils import cal_utils, cv2_utils
from sr_od.operations.move import cal_pos_utils
from sr_od.operations.move.cal_pos_utils import VerifyPosInfo
from sr_od.sr_map import large_map_utils, mini_map_utils

TURNING_REGION_ID = 'P02_YLL6_R01_XZQ_F1'
TURNING_LAST_POS = (518, 811)  # 上一次定位到的坐标
TURNING_MAX_DISTANCE = 30  # 距上一次定位最多走了这么远（大地图像素）
TURNING_LINE_P1, TURNING_LINE_P2 = (501, 801), (630, 900)  # 这段移动的起终点连线
STABLE_RUN_SCALE = 1.25  # 持续直线疾跑稳定后的缩放，转向途中到不了这一档
STILL_SCALE_LIMIT = 1.10  # 角色静止时缩放在最小档附近
TIED_REGION_ID = 'P03_XZLF_R02_LYD_F2'
TIED_LAST_POS = (706, 471)  # 上一次定位到的坐标
TIED_MAX_DISTANCE = 37.2  # 距上一次定位最多走了这么远（大地图像素）
TIED_LINE_P1, TIED_LINE_P2 = (700, 462), (692, 565)  # 这段移动的起终点连线
MATCHED_SCALES = [1.00, 1.07, 1.21, 1.30, 1.35]  # 搜索范围的两端和中间各取几档
SCORE_TOLERANCE = 0.02  # 两个实现走不同的数值路径，分数允许的小差


def _turning_mini_map():
    return cv2_utils.read_image(str(Path(__file__).parent / 'test_cal_pos_utils' / 'xzq_f1_turning.png'))


def _lm_info_and_rect(test_context, region_id, mm, last_pos, max_distance):
    region = next(r for r in test_context.map_data.region_list if r.prl_id == region_id)
    lm_info = test_context.map_data.get_large_map_info(region)
    lm_rect = large_map_utils.get_large_map_rect_by_pos(lm_info.gray.shape, mm.shape[:2], (*last_pos, max_distance))
    return lm_info, lm_rect


def test_cal_character_pos_finds_scale_below_stable_run(test_context) -> None:
    """转向途中的小地图能定位出来，且用的是 1.25 以下的缩放。"""
    mm = _turning_mini_map()
    lm_info, lm_rect = _lm_info_and_rect(test_context, TURNING_REGION_ID, mm, TURNING_LAST_POS, TURNING_MAX_DISTANCE)
    verify = VerifyPosInfo(last_pos=Point(*TURNING_LAST_POS), max_distance=TURNING_MAX_DISTANCE,
                           line_p1=Point(*TURNING_LINE_P1), line_p2=Point(*TURNING_LINE_P2))

    result = cal_pos_utils.cal_character_pos(
        test_context, lm_info, mini_map_utils.analyse_mini_map(mm), lm_rect=lm_rect, verify=verify)

    assert result is not None
    assert cal_pos_utils.is_valid_result(result, verify)
    assert result.template_scale < STABLE_RUN_SCALE


def test_cal_character_pos_finds_scale_when_still(test_context) -> None:
    """角色静止时缩放在最小档附近，同样在搜索范围内（防止范围下限被改高）。"""
    case_dir = Path(__file__).parent / 'cal_pos_utils' / 'test_world_patrol'
    case = next(c for c in yaml.safe_load((case_dir / 'test_cases.yml').read_text(encoding='utf-8'))['cases']
                if not c['running'])
    mm = cv2_utils.read_image(str(case_dir / f"{case['region']}_{case['num']:02d}.png"))
    lm_info, lm_rect = _lm_info_and_rect(test_context, case['region'], mm, case['possible_pos'][:2], case['possible_pos'][2])
    verify = VerifyPosInfo(last_pos=Point(case['possible_pos'][0], case['possible_pos'][1]),
                           max_distance=case['possible_pos'][2])

    result = cal_pos_utils.cal_character_pos(
        test_context, lm_info, mini_map_utils.analyse_mini_map(mm), lm_rect=lm_rect, verify=verify)

    assert result is not None
    assert cal_utils.distance_between(result.center, Point(*case['pos'])) < case.get('tol', 5)
    assert result.template_scale < STILL_SCALE_LIMIT


def test_road_mask_matcher_equals_opencv_masked_match(test_context) -> None:
    """道路掩码法的快速匹配与图像库带掩码匹配等价：每一档选中的位置相同，分数接近。"""
    mm = _turning_mini_map()
    lm_info, lm_rect = _lm_info_and_rect(test_context, TURNING_REGION_ID, mm, TURNING_LAST_POS, TURNING_MAX_DISTANCE)
    mm_info = mini_map_utils.analyse_mini_map(mm)
    mini_map_utils.init_road_mask_for_world_patrol(mm_info, another_floor=lm_info.region.another_floor)
    template = cv2.bitwise_or(mm_info.road_mask, mm_info.arrow_mask)
    source, _ = cv2_utils.crop_image(lm_info.mask, lm_rect)
    matcher = cal_pos_utils.RoadMaskScaleMatcher(source, template, mm_info.circle_mask)

    for scale in MATCHED_SCALES:
        expected = cal_pos_utils.template_match_with_scale(source, template, mm_info.circle_mask, scale, -1.0)
        actual = matcher.match(scale, -1.0)

        assert (actual.x, actual.y) == (expected.x, expected.y)
        assert abs(actual.confidence - expected.confidence) < SCORE_TOLERANCE


def test_road_mask_match_prefers_tied_result_passing_position_check(test_context) -> None:
    """几个缩放档的位置得分几乎一样时，取通过位置校验的那一个，不取被校验拒绝的最高分。"""
    mm = cv2_utils.read_image(str(Path(__file__).parent / 'test_cal_pos_utils' / 'lyd_f2_tied_scales.png'))
    lm_info, lm_rect = _lm_info_and_rect(test_context, TIED_REGION_ID, mm, TIED_LAST_POS, TIED_MAX_DISTANCE)
    verify = VerifyPosInfo(last_pos=Point(*TIED_LAST_POS), max_distance=TIED_MAX_DISTANCE,
                           line_p1=Point(*TIED_LINE_P1), line_p2=Point(*TIED_LINE_P2))

    result = cal_pos_utils.cal_character_pos(
        test_context, lm_info, mini_map_utils.analyse_mini_map(mm), lm_rect=lm_rect, verify=verify)

    assert result is not None
    assert cal_pos_utils.is_valid_result(result, verify)
