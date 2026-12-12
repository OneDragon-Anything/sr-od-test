"""位置丢失那一帧的真实小地图重放:平时的 35 格找不到真值,被困重找第 1 级的 70 格找回。

期望表现(用生产匹配入口 sim_uni_cal_pos,位置检查传 None):
- 按平时的 30 格截查找范围(允许 35 格):找到的位置离真值 20 格以上 —— 位置确实丢了;
- 按被困重找第 1 级的 65 格截查找范围(允许 70 格):找到的位置离真值 10 格以内,
  把握不低于 refind_min_confidence —— 重找第 1 级能把位置找回来。
出处:MoveDirectly.refind_radii 第 1 级 65 格、MoveDirectly.refind_min_confidence 0.85、
MoveDirectly.refind_near_distance 20 格(被困重找的结论线);真值 = 整张大地图上的最佳位置,
当时程序记下的位置离它 70 格。
样本来源:2026-12-12 第八世界第二局第 6 层,预录路线 combat 018 太卜司 1层 第三段移动、
人物位置丢了的时候留下的小地图(存为本目录 P03_XZLF_R06_TBS_F1_lost_01.webp)。
与旧测试的关系:2026-09-15 提交 1851d6f3 删过同一片的三个测试文件(理由是环境不自足),
本测试不是旧文件搬回 —— 旧测试锁正常样本算得准,本测试锁位置丢了的那一帧(故障样本)。
本测试不读 cal_pos_utils/ 目录。
"""

import math
from pathlib import Path

from one_dragon.utils import cv2_utils, os_utils
from sr_od.operations.move import cal_pos_utils
from sr_od.operations.move.move_directly import MoveDirectly
from sr_od.sr_map import large_map_utils, mini_map_utils
from sr_od.sr_map.large_map_info import LargeMapInfo

REGION_PRL_ID = 'P03_XZLF_R06_TBS_F1'  # 太卜司 1层 大地图的区域编号
LOST_MM_FILE = 'P03_XZLF_R06_TBS_F1_lost_01.webp'
NORMAL_MOVE_DISTANCE = 30  # 平时的查找距离:跑速 30 格/秒 × 移动时长最少 1 秒
REFOUND_MAX_DISTANCE = 10  # 重找找回的判定:算出的位置离真值 10 格以内算找回
BELIEVED = (1014, 486)  # 当时程序记下的人物位置(打完架后第一次算错的那次,来自运行日志)
TRUTH = (1014, 556)  # 人工核对的真值 = 整张大地图上的最佳位置(离错位置 70 格,2026-12-12 离线复核)


def _load_large_map(test_context) -> LargeMapInfo:
    """读本区域的大地图资产。不走 map_data.get_large_map_info:测试进程的模板目录快照对
    第三级混合大小写目录名的 exists 判 False,那条路会在确保目录存在时抛 FileExistsError。"""
    region = [r for r in test_context.map_data.region_list if r.prl_id == REGION_PRL_ID][0]
    dir_path = Path(os_utils.get_work_dir()) / 'assets' / 'template' / 'large_map' / region.planet.np_id / region.rl_id
    info = LargeMapInfo()
    info.region = region
    info.raw = cv2_utils.read_image(str(dir_path / 'raw.webp'))
    info.mask = cv2_utils.read_image(str(dir_path / 'mask.png'))
    return info


def test_lost_position_refound_at_refind_level_1(test_context, test_image_dir) -> None:
    """平时的范围找到的是错位置,重找第 1 级的范围找回真位置且把握过线。"""
    mm = cv2_utils.read_image(str(test_image_dir / LOST_MM_FILE))
    assert mm is not None, '样本图读不到'
    mm_info = mini_map_utils.analyse_mini_map(mm)
    lm_info = _load_large_map(test_context)

    normal_rect = large_map_utils.get_large_map_rect_by_pos(
        lm_info.gray.shape, mm.shape[:2], (BELIEVED[0], BELIEVED[1], NORMAL_MOVE_DISTANCE))
    normal = cal_pos_utils.sim_uni_cal_pos(test_context, lm_info, mm_info, lm_rect=normal_rect, verify=None)
    assert normal is not None, '平时的范围应该挑出范围内分数最高的一处'
    assert math.hypot(normal.center.x - TRUTH[0], normal.center.y - TRUTH[1]) >= MoveDirectly.refind_near_distance

    level1_radius = MoveDirectly.refind_radii[0]
    level1_rect = large_map_utils.get_large_map_rect_by_pos(
        lm_info.gray.shape, mm.shape[:2], (BELIEVED[0], BELIEVED[1], level1_radius))
    refound = cal_pos_utils.sim_uni_cal_pos(test_context, lm_info, mm_info, lm_rect=level1_rect, verify=None)
    assert refound is not None, '重找第 1 级的范围应该找回位置'
    assert math.hypot(refound.center.x - TRUTH[0], refound.center.y - TRUTH[1]) <= REFOUND_MAX_DISTANCE
    assert refound.confidence >= MoveDirectly.refind_min_confidence
