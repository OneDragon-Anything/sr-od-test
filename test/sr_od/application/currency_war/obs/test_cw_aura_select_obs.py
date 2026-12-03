"""货币战争 主角光环选择画面的读法测试(文件镜像 src cw_aura_select_obs.py)。

锁的设计约定:

- 左右两卡名从「卡-左光环」「卡-右光环」读,各自归一成名单(SPOT_LIGHTS)里的规范名;
  归档帧上两卡读得一字不差,归一走①段精确命中(归一结果和读数一致);
- 名字对不上名单、读空 = 该槽归一失败(''),调用方据此判整帧观察失败;
- 光环卡中心 = 档 area 中心(画面物理序:左, 右);
- 预览槽拖拽源点 = 槽位档 area 中心排表(键 'front'/'back',排内从左到右),
  产点含右半部抓取偏移;布局按后台格数选档(基线 6 / 7 / 9 档已建档;8 档等素材);
- 中央主角槽:先判有没有卡(占用判定),有卡认身份(备战认角色同一条 SIFT 链);空槽读空、
  不得被认成任何角色;有卡帧认出拖进去的角色;
- 给 agent 的结果由同一份读数拼出(纠不回的槽给画面上的原样名)。

真帧上的文字识别只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.obs.cw_aura_select_obs import (
    AURA_SELECT_SCREEN,
    AuraSelectFrameReading,
    back_slot_count,
    read_aura_select_frame,
    read_center_slot,
    read_preview_slot_points,
    standardize_aura_name,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_aura_select_observer import (
    aura_select_extras_of,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext

_READING: AuraSelectFrameReading | None = None


def _require_reading(test_context: SrTestContext) -> AuraSelectFrameReading:
    """加载光环屏存档图、认一遍;读数模块级缓存共用;缺图 skip。"""
    global _READING
    if _READING is not None:
        return _READING
    if not test_context.has_screen(AURA_SELECT_SCREEN, 'default'):
        pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/default.webp')
    _READING = read_aura_select_frame(
        test_context, test_context.load_screen(AURA_SELECT_SCREEN, 'default'))
    return _READING


def test_archive_frame_reads_names_centers_and_points_from_one_reading(
        test_context: SrTestContext) -> None:
    """归档帧(富翁的梦泡/闪耀蓝星双卡,中央槽有卡):两卡名读出来且归一就是原样(读得一字不差,精确命中);
    光环卡中心 = 档 area 中心(左, 右);拖拽源点 = 槽位档排表;中央槽有卡且认出身份。
    给 agent 的结果由同一份读数拼出。"""
    reading = _require_reading(test_context)

    assert reading.raw_left == '富翁的梦泡' and reading.aura_left == '富翁的梦泡'
    assert reading.raw_right == '闪耀蓝星' and reading.aura_right == '闪耀蓝星'
    assert reading.aura_centers == [(420, 485), (1500, 492)]
    assert reading.preview_points == read_preview_slot_points(test_context)
    assert reading.center_occupied is True and reading.center_char is not None
    extras = aura_select_extras_of(reading)
    expected_slot_points = {
        row: [{'slot': s, 'cx': pt[0], 'cy': pt[1]} for s, pt in enumerate(pts, 1)]
        for row, pts in reading.preview_points.items()
    }
    assert extras == {'aura_left': '富翁的梦泡', 'aura_right': '闪耀蓝星',
                      'protagonist': reading.center_char,
                      'slot_points': expected_slot_points}


_CENTER_READINGS: dict[str, tuple[bool | None, str | None] | None] = {}


def _center_reading(test_context: SrTestContext, state: str) -> tuple[bool | None, str | None]:
    """在光环屏某张存档图上读中央槽(模块级缓存共用,识别只跑一次);缺图 skip。"""
    if state not in _CENTER_READINGS:
        if not test_context.has_screen(AURA_SELECT_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/{state}.webp')
        frame = test_context.load_screen(AURA_SELECT_SCREEN, state)
        _CENTER_READINGS[state] = read_center_slot(test_context, frame)
    return _CENTER_READINGS[state]


def test_center_slot_identifies_dropped_character(
        test_context: SrTestContext) -> None:
    """中央槽有卡:实机帧认出槽里的角色——走备战认角色的同一条 SIFT 链,只认身份。
    两张实机帧槽里是不同的人(op 按 (front,1) 拖的那刻夏;手动从后排拖的长夜月),
    各认各的;认出来的人与预览区对应槽位的人一致。"""
    assert _center_reading(test_context, 'nakexia_selected_left') == (True, '那刻夏')
    assert _center_reading(test_context, 'back9_swap_slot1') == (True, '长夜月')


def test_center_slot_empty_frame_reads_empty(
        test_context: SrTestContext) -> None:
    """中央槽空(拖之前的帧):占用 False、角色 None——空槽不得被认成任何角色。
    ``default`` 存档帧槽里有人(不是空槽),占用 True 且认得出身份。"""
    assert _center_reading(test_context, 'back9_full') == (False, None)
    occupied, char = _center_reading(test_context, 'default')
    assert occupied is True and char is not None


def test_standardize_two_stage_conversion() -> None:
    """归一两段转换:名单里的名字原样通过;形变归一(空白剥离)后精确命中;读错一个字走相似门
    (命中或拒判,禁野值);名单外的名字、空读都是失败 '',不猜。"""
    assert standardize_aura_name('富翁的梦泡') == '富翁的梦泡'
    assert standardize_aura_name('闪耀蓝星') == '闪耀蓝星'
    assert standardize_aura_name(' 富翁的梦泡 ') == '富翁的梦泡'
    # 单字缺损,4 字名 3/4 = 0.75 过阈
    assert standardize_aura_name('富翁的梦') in ('富翁的梦泡', '')
    assert standardize_aura_name('完全不存在的光环名') == ''
    assert standardize_aura_name('') == ''


def test_preview_slot_points_rows_with_grab_offset(
        test_context: SrTestContext) -> None:
    """拖拽源点排表:前排 4 点、后排 6 点(当前基线布局,槽位档 area 中心),
    每点含右半部抓取偏移 +20;排内从左到右。"""
    assert read_preview_slot_points(test_context) == {
        'front': [(810, 621), (910, 621), (1010, 621), (1110, 621)],
        'back': [(715, 760), (815, 760), (915, 760), (1015, 760), (1115, 760),
                 (1215, 760)],
    }


def test_slot_points_follow_back_layout_and_unarchived_fails(
        test_context: SrTestContext) -> None:
    """后台格数选布局档:无对局上下文 = 6 基线(game state back_layout 开局
    种子同值),读「后排-N」;格数 8 选「后排8槽-」前缀,该档没建档 = 读出
    None,不回退 6 格基线(错档坐标骑真实槽边界,备战基线骑界事故同款)。"""
    assert back_slot_count(test_context) == 6
    assert read_preview_slot_points(test_context, 8) is None


def test_seven_slot_layout_points_land_in_cards(
        test_context: SrTestContext) -> None:
    """后台 7 格档(存档帧 back7):选「后排7槽-」前缀出 7 点,每点落在对应卡内
    (档中心 + 右半部抓取偏移);前排仍是 4 点且与 6 档同位(前排布局不随后台格数变)。"""
    if not test_context.has_screen(AURA_SELECT_SCREEN, 'back7'):
        pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/back7.webp')
    pts = read_preview_slot_points(test_context, 7)
    assert pts is not None
    assert pts['front'] == [(810, 621), (910, 621), (1010, 621), (1110, 621)]
    assert pts['back'] == [(682, 760), (781, 760), (880, 760), (980, 760),
                           (1079, 760), (1177, 760), (1276, 760)]


def test_nine_slot_layout_points_land_in_cards(
        test_context: SrTestContext) -> None:
    """后台 9 格档(满员帧 back9_full):选「后排9槽-」前缀出 9 点,每点落在对应卡的
    右半部(抓取偏移);前排仍是 4 点且与 6 档同位(前排布局不随后台格数变)。"""
    if not test_context.has_screen(AURA_SELECT_SCREEN, 'back9_full'):
        pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/back9_full.webp')
    pts = read_preview_slot_points(test_context, 9)
    assert pts is not None
    assert pts['front'] == [(810, 621), (910, 621), (1010, 621), (1110, 621)]
    assert pts['back'] == [(569, 760), (667, 760), (764, 760), (862, 760), (960, 760),
                           (1057, 760), (1155, 760), (1252, 760), (1350, 760)]
