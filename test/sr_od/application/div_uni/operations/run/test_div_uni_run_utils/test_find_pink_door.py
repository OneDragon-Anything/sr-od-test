"""find_pink_door 找门板(含只被它用的内部判据)的真图测试。

已知缺口:街尽头警戒线上的红色「!」三角牌(原始填充比 0.13~0.15)过得了
原始填充比门槛,会被当成门板;真门最低 0.156,门槛不能再提,等识别模型挡。
"""

from __future__ import annotations

import numpy as np
import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _fixtures_dir,
    _load_fixture,
    _load_sample_screen,
)

from one_dragon.utils import cv2_utils
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    AREA_DOOR_TOP_STRIP,
    AREA_SEARCH_REGION,
    EXPLORE_SCREEN,
    NEAR_DOOR_HALF_WIDTH_PX,
    SCREEN_CENTER_X,
    DoorTarget,
    door_lateral_deviation,
    find_pink_door,
    find_pink_door_in_region,
    is_door_bottom_shrinking,
    read_door_state,
)

# fixture 裁片对应的画面坐标系原点(裁片 = 画面档区域 rect 的裁片)
SEARCH_ORIGIN: tuple[int, int] = (470, 115)  # 区域-场景可寻


def test_find_door_on_far_and_near_frames() -> None:
    """门远的(出生点)与门近的(战后)两帧:都找到门板,门板中心离画面中心
    在对准容差附近(两帧人工核对门都基本在正前)。"""
    far = find_pink_door_in_region(_load_fixture('door-far.webp'), *SEARCH_ORIGIN)
    near = find_pink_door_in_region(_load_fixture('door-near.webp'), *SEARCH_ORIGIN)
    assert far is not None, '出生点帧应找到粉色门板'
    assert near is not None, '战后帧应找到粉色门板'
    # 两帧门板都在画面中部偏中(人工核对:偏差 -9 / +6),外接框在场景可寻范围内
    for door, name in ((far, 'door-far'), (near, 'door-near')):
        assert SEARCH_ORIGIN[0] <= door.x1 < door.x2, f'{name} 外接框应在裁片范围内'
        assert abs(door.deviation_x) <= 100, (
            f'{name} 门板中心离画面中心过远(人工核对应在 ±10 上下):{door.deviation_x}')
    # 门近的帧门板明显更大(离得近)
    assert (near.x2 - near.x1) > (far.x2 - far.x1), '近帧门板应比远帧宽'


def test_no_door_frame_returns_none() -> None:
    """只有霓虹招牌的帧:最大粉色块是招牌,面积在门板门槛之下,判「没看到门」。"""
    door = find_pink_door_in_region(_load_fixture('no-door-sign.webp'), *SEARCH_ORIGIN)
    assert door is None, '只有霓虹招牌的帧不应判成门板'


def test_slant_narrow_door_found_and_neon_pole_blocked() -> None:
    """斜着看的门是一条窄竖条(实机:画面边上被截掉一半认得出、转到中间
    整条露出反而认不出,找门来回打转的源头就是它):148×666、宽高比 0.22,
    要认出门板,框与实机核对的一致。门旁的红紫色霓虹灯柱(44×238,宽高比
    0.18)过得了宽高比门槛,原始填充只有 0.17,由细竖条填充门槛拦掉,
    不该认成门板。"""
    door = find_pink_door_in_region(
        _load_fixture('door-slant-narrow.webp'), *SEARCH_ORIGIN)
    assert door is not None, '斜着看的窄条门应认出门板'
    assert (door.x1, door.y1, door.x2, door.y2) == (962, 115, 1110, 781), (
        f'斜看门的门板框应与实机核对的一致:{door}')
    pole = find_pink_door_in_region(
        _load_fixture('no-door-neon-pole.webp'), *SEARCH_ORIGIN)
    assert pole is None, f'霓虹灯柱不应认成门板:{pole}'


def test_merge_split_near_door_and_find_sleeping_door() -> None:
    """近景两张:门被窗框竖切两半的帧要把两半并成一块、
    中心回到画面正中(960)附近;没醒的门(近景)也要找得到门板。原有三张
    fixture 的结论不受影响(另两条测试锁)。fixture 由建档批裁,到位前跳过。"""
    split = find_pink_door_in_region(
        _load_fixture('door-very-near-split.webp'), *SEARCH_ORIGIN)
    assert split is not None, '竖切两半的近景门应并成一块找到'
    assert abs(split.deviation_x) <= 60, f'合并后中心应在 960 附近:{split}'
    sleeping = find_pink_door_in_region(
        _load_fixture('door-sleeping-near.webp'), *SEARCH_ORIGIN)
    assert sleeping is not None, f'近景没醒的门也应找到门板:{sleeping}'


def _load_full_frame(test_context: SrTestContext, name: str) -> MatLike:
    """读第六轮整帧 fixture,按画面档「区域-场景可寻」现裁出识别区域。"""
    path = _fixtures_dir() / name
    if not path.exists():
        pytest.skip(f'fixture 缺失:fixtures/div_uni/{name}')
    area = test_context.screen_loader.get_area(EXPLORE_SCREEN, AREA_SEARCH_REGION)
    if area is None:
        pytest.skip(f'画面档缺少区域 ({EXPLORE_SCREEN}, {AREA_SEARCH_REGION})')
    frame = cv2_utils.read_image(str(path))
    return frame[area.rect.y1:area.rect.y2, area.rect.x1:area.rect.x2]


def test_billboard_frame_is_not_door(test_context: SrTestContext) -> None:
    """高处粉紫色广告牌帧(曾被认成门、把人物带到位面边界):合并后最大粉块
    横扁(约 240×92),竖长门槛把它拒掉,判「没看到门」。"""
    door = find_pink_door_in_region(
        _load_full_frame(test_context, 'door-billboard-ahead.webp'), *SEARCH_ORIGIN)
    assert door is None, f'横扁的广告牌不应判成门板:{door}'


def test_tall_smaller_blob_wins_over_wide_bigger_blob() -> None:
    """同屏有一块横扁的大粉块(广告牌)和一块竖长的小粉块(门板):先剔掉
    横扁的再取最大,返回的是竖长的那块,不因广告牌更大而判「没看到门」。"""
    pink = (235, 120, 200)
    region = np.zeros((675, 1170, 3), dtype=np.uint8)
    region[0:92, 300:540] = pink  # 横扁:240×92
    region[200:390, 800:890] = pink  # 竖长:90×190
    door = find_pink_door_in_region(region, *SEARCH_ORIGIN)
    assert door is not None, '竖长的门板够格,不应因广告牌更大而判没看到门'
    assert (door.x1 - SEARCH_ORIGIN[0], door.y1 - SEARCH_ORIGIN[1],
            door.x2 - SEARCH_ORIGIN[0], door.y2 - SEARCH_ORIGIN[1]) == (800, 200, 890, 390), (
        f'应返回竖长的那块:{door}')


def test_full_height_wide_blob_found_and_flat_blob_still_blocked() -> None:
    """上下顶满搜索区边界的宽块不再被「高不小于宽」挡掉(贴着门板正面时框
    高被边界截断封顶、宽度带着发光带会比它大,实机贴门帧 687×675);没顶满
    的横扁块仍被挡(高处的广告牌 240×92)。合成小图,两案例各一张。"""
    pink = (235, 120, 200)
    full = np.zeros((675, 1170, 3), dtype=np.uint8)
    full[0:675, 300:987] = pink  # 顶满上下、宽 687 > 高 675
    door = find_pink_door_in_region(full, *SEARCH_ORIGIN)
    assert door is not None, '顶满上下边界的宽块应认出门板'
    assert (door.x1 - SEARCH_ORIGIN[0], door.y1 - SEARCH_ORIGIN[1],
            door.x2 - SEARCH_ORIGIN[0], door.y2 - SEARCH_ORIGIN[1]) == (300, 0, 987, 675), (
        f'应返回整块:{door}')
    flat = np.zeros((675, 1170, 3), dtype=np.uint8)
    flat[200:292, 300:540] = pink  # 横扁 240×92,没顶满上下
    assert find_pink_door_in_region(flat, *SEARCH_ORIGIN) is None, (
        '没顶满上下边界的横扁块仍应被挡掉')


def test_vertical_split_merges_within_narrower_width() -> None:
    """门板被竖切成两块(人物、门缝挡在中间):空隙不超过较窄一块的宽度时
    并成一块认出;超过时不并,两块各自 90×675 过不了宽高比门槛(90/675
    低于下限 0.15)、判没看到门(并的空隙上限就是较窄一块的宽度)。"""
    pink = (235, 120, 200)
    join = np.zeros((675, 1170, 3), dtype=np.uint8)
    join[0:675, 300:390] = pink  # 左块宽 90
    join[0:675, 480:570] = pink  # 右块宽 90,空隙 90 = 较窄一块的宽度
    door = find_pink_door_in_region(join, *SEARCH_ORIGIN)
    assert door is not None, '空隙不超过较窄一块宽度应并成一块认出'
    assert ((door.x1 - SEARCH_ORIGIN[0], door.x2 - SEARCH_ORIGIN[0])
            == (300, 570)), f'并起来应覆盖两块:{door}'
    apart = np.zeros((675, 1170, 3), dtype=np.uint8)
    apart[0:675, 300:390] = pink
    apart[0:675, 510:600] = pink  # 空隙 120 > 较窄一块的宽度 90
    assert find_pink_door_in_region(apart, *SEARCH_ORIGIN) is None, (
        '空隙超过较窄一块宽度不应并;两块各自 90×675 过不了宽高比门槛')


def test_pressed_door_frames_are_tall(test_context: SrTestContext) -> None:
    """贴着门的帧:门板都要竖长。贴门正中帧识别到的粉色区约 174×609(颜色
    范围只咬住门板露出的一条,不足贴门判据的 400 宽——真值照实锁);事件站
    贴门帧约 567×600,宽过了 400,正是贴门判据要拦的形态。"""
    center = find_pink_door_in_region(
        _load_full_frame(test_context, 'door-pressed-center-no-prompt.webp'),
        *SEARCH_ORIGIN)
    assert center is not None, '贴门正中帧应找到门板'
    assert (center.y2 - center.y1) >= (center.x2 - center.x1), (
        f'贴门正中帧的门板应竖长:{center}')
    wide = find_pink_door_in_region(
        _load_full_frame(test_context, 'door-pressed-event-wide.webp'),
        *SEARCH_ORIGIN)
    assert wide is not None, '事件站贴门帧应找到门板'
    assert (wide.x2 - wide.x1) >= 400, (
        f'事件站贴门帧的门板框应不小于 400 宽:{wide}')
    assert (wide.y2 - wide.y1) >= (wide.x2 - wide.x1), (
        f'事件站贴门帧的门板应竖长:{wide}')


def test_door_bottom_shrinking_needs_consecutive_shrinks() -> None:
    """下沿上缩判据:地上的门走近时下沿不变或变大,不放;
    高处的东西连续两步各缩 20 像素以上,放;只缩一步、缩不足量、观测不足
    三次,都不放。"""
    assert not is_door_bottom_shrinking([600, 600, 600]), '下沿不变不应判上缩'
    assert not is_door_bottom_shrinking([600, 620, 640]), '下沿变大不应判上缩'
    assert is_door_bottom_shrinking([600, 550, 500]), '连续两步缩 50 应判上缩'
    assert not is_door_bottom_shrinking([600, 550, 540]), '只连缩一步不应判上缩'
    assert not is_door_bottom_shrinking([600, 590, 575]), '每步缩不足 20 不应判上缩'
    assert not is_door_bottom_shrinking([600, 550]), '观测不足三次不应判上缩'


def test_door_lateral_deviation_by_cut_side() -> None:
    """贴门偏差纯函数:框两边都没被截用框中心偏差;一边被搜索区边界截住
    时框中心不能信,用没被截住的边减半个门宽还原门板中心再算偏差
    (左截:右边缘 − 半宽;右截对称)。"""
    free = DoorTarget(880, 115, 1160, 790)  # 两边都没截:中心 1020
    assert door_lateral_deviation(free, NEAR_DOOR_HALF_WIDTH_PX) == 60, (
        f'没被截应返回框中心偏差:{door_lateral_deviation(free, NEAR_DOOR_HALF_WIDTH_PX)}')
    cut_left = DoorTarget(470, 115, 991, 790, cut_left=True)
    assert door_lateral_deviation(cut_left, NEAR_DOOR_HALF_WIDTH_PX) == (
        991 - NEAR_DOOR_HALF_WIDTH_PX - SCREEN_CENTER_X), (
        f'左截应按右边缘减半宽算:{door_lateral_deviation(cut_left, NEAR_DOOR_HALF_WIDTH_PX)}')
    cut_right = DoorTarget(820, 115, 1640, 790, cut_right=True)
    assert door_lateral_deviation(cut_right, NEAR_DOOR_HALF_WIDTH_PX) == (
        820 + NEAR_DOOR_HALF_WIDTH_PX - SCREEN_CENTER_X), (
        f'右截应按左边缘加半宽算:{door_lateral_deviation(cut_right, NEAR_DOOR_HALF_WIDTH_PX)}')
    both_cut = DoorTarget(470, 115, 1640, 790, cut_left=True, cut_right=True)
    assert door_lateral_deviation(both_cut, NEAR_DOOR_HALF_WIDTH_PX) == 0, (
        '两边都被截住时人在门板范围里,应返回 0 不纠偏')


def _load_full_frame_raw(name: str) -> MatLike:
    """读第十六轮整帧 fixture(不裁,供 find_pink_door 两片搜索区用)。"""
    path = _fixtures_dir() / name
    if not path.exists():
        pytest.skip(f'fixture 缺失:fixtures/div_uni/{name}')
    return cv2_utils.read_image(str(path))


# 第十六轮实机帧的新判据结论(帧名 → 设计报告 §2.3 表核过的结论):
#   True = 应认出门板,False = 不应认出(主区「区域-场景可寻」口径)
_DOOR16_FRAMES: list[tuple[str, bool]] = [
    ('door16-close-endpage.webp', True),    # 关结束页正对门:整块门板,宽 248
    ('door16-after-sidestep.webp', True),   # 让开战利品箱后门在右侧(右缘被 1640 截)
    ('door16-back-spawn.webp', True),       # 出生点远处醒着的门
    ('door16-at-door-front.webp', True),    # 门前正视(框占满搜索区高度)
    ('door16-near-door-side.webp', True),   # 门前斜看(右缘被 1640 截)
    ('door16-st06-at-door.webp', False),    # 第 6 站走到门前失败后镜头转回的画面:
                                            # 没有门,只有红色感叹号投影
    ('proj-red-cordon-side.webp', False),   # 投影,从侧面看(原始填充 0.076)
    ('proj-red-cordon-far.webp', False),    # 投影,远处的小投影(原始填充 0.089)
    ('door16-st10-spawn.webp', True),       # 第 10 站出生点睡着的门(最窄 94)
    ('door16-st10-at-door.webp', True),     # 第 10 站到位后(旧判据只认亮边)
    ('door16-sleep-near-0deg.webp', True),  # 游乐园图睡着的门(旧判据认不出)
    ('door-low-fill-38deg.webp', True),     # 原始填充低的真门(0.174,亮场景睡门,
                                            # 防门槛被调高把真门挡掉)
    ('door16-nodoor-sleep-far-46deg.webp', False),   # 训练图清单写明画面里没有门
    ('door16-nodoor-sleep-near-41deg.webp', False),  # 同上(横扁块由宽高比门槛拦)
]


def test_new_door_criteria_on_round16_frames(test_context: SrTestContext) -> None:
    """第十六轮实机帧上新找门判据的结果与设计核对结论一致:该认出的认出
    (门板框都是整块板面,不再是只咬亮边的窄条),写明没有门的不认出
    (负样本:训练图清单写明画面里没有门的两张、红色感叹号警告投影三张
    ——投影线条加点阵拼的,靠外接框内原始颜色命中占比门槛挡掉);
    原始填充比例低的真门(亮场景 38 度睡门)仍要认出。"""
    for name, expect_door in _DOOR16_FRAMES:
        door = find_pink_door_in_region(
            _load_full_frame(test_context, name), *SEARCH_ORIGIN)
        if expect_door:
            assert door is not None, f'{name} 应认出门板'
            assert door.area >= 5000, f'{name} 门板色块面积应过门槛:{door}'
        else:
            assert door is None, f'{name} 画面里没有门,不应认出:{door}'


def test_find_pink_door_searches_left_bottom_region(
    test_context: SrTestContext,
) -> None:
    """扫描转到侧面、门板落在画面左下的帧(door16-door-left-edge):门板
    横坐标 20~390,「区域-场景可寻」的左边界 470 把它整个截掉(主区认不出);
    find_pink_door 在「区域-场景可寻-左下」里补找,返回左下找到的那块。"""
    path = _fixtures_dir() / 'door16-door-left-edge.webp'
    if not path.exists():
        pytest.skip('fixture 缺失:fixtures/div_uni/door16-door-left-edge.webp')
    main_only = find_pink_door_in_region(
        _load_full_frame(test_context, 'door16-door-left-edge.webp'), *SEARCH_ORIGIN)
    assert main_only is None, '前置:该帧门板在主搜索区左边界之外,主区应认不出'
    door = find_pink_door(test_context, _load_full_frame_raw('door16-door-left-edge.webp'))
    assert door is not None, f'左下搜索区应找到门板:{door}'
    assert door.x1 < 470, f'找到的门板应在画面左下(横坐标过 470 线左边):{door}'


def test_door_target_carries_blob_area() -> None:
    """DoorTarget 带色块面积(find_pink_door_in_region 传出),供两片搜索区
    取大;手造的 DoorTarget 不传时面积按 0。"""
    pink = (235, 120, 200)
    region = np.zeros((675, 1170, 3), dtype=np.uint8)
    region[200:390, 800:890] = pink  # 竖长:90×190
    door = find_pink_door_in_region(region, *SEARCH_ORIGIN)
    assert door is not None and door.area > 0, f'应带正的色块面积:{door}'
    bare = DoorTarget(930, 115, 1050, 600)
    assert bare.area == 0, '构造不传 area 时应为 0'


def test_find_pink_door_top_strip_on_person_blocked_frames(
    test_context: SrTestContext,
) -> None:
    """门在正前方被人物挡住大半时按顶条规则找得到(出处:`find_pink_door`
    的顶条兜底):出生点帧两片搜索区都没有结果(露在人物头上的顶条面积
    不到门板门槛),顶条规则交整块的框(139×107,上沿、左沿都伸出
    「区域-门板顶条」位置框外,不按它裁),照常读门状态;首领出生点、事件站
    的帧顶条规则也没有结果,不认错。

    这帧的真值是睡着,但过门槛的洋红块只有 1 个(另一只眼面积比 0.0038,
    在 0.005 的门槛之下),睡眼要两块的门槛拦下,退成读不到;这是出生点的
    帧,层操作单元一场没打过时对读不到和睡着都是接着往前走(出处:
    `DivUniRunCombatRegion` 的说明)。"""
    frame = _load_sample_screen(test_context, EXPLORE_SCREEN, '战斗站-出生点-门被人物挡住')
    door = find_pink_door(test_context, frame)
    assert door is not None, '门被人物挡住的帧应按顶条规则找到门板'
    assert (door.x1, door.y1, door.x2, door.y2) == (856, 320, 995, 427), (
        f'顶条规则应交整块的框:{door}')
    top_area = test_context.screen_loader.get_area(EXPLORE_SCREEN, AREA_DOOR_TOP_STRIP)
    assert top_area is not None, '前置:画面档应有「区域-门板顶条」'
    assert door.y1 < top_area.rect.y1 and door.x1 < top_area.rect.x1, (
        f'框不按「区域-门板顶条」裁,上沿、左沿可伸出区域外:{door}')
    got_state, got_evidence = read_door_state(frame, door)
    assert (got_state, got_evidence) == (None, '门板上的记号都没找到'), (
        f'顶条框应照常读门状态(只剩一只过门槛的睡眼,读不到):'
        f'({got_state}, {got_evidence})')
    for name in ('首领站出生点', '事件站'):
        assert find_pink_door(
            test_context, _load_sample_screen(test_context, EXPLORE_SCREEN, name)) is None, (
            f'{name} 顶条规则也不应有结果')
