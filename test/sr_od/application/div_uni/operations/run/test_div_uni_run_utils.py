"""div_uni_run_utils 颜色找门板与白底现找站点卡的真图测试。

fixture 是实机截图按识别区域的裁片(webp 无损,fixtures/div_uni/):
- door-far / door-near / no-door-sign:战斗站地图对局「区域-场景
  可寻」范围裁片;前两张门在画面里,第三张只有街对面的霓虹招牌;
- cards-4 / cards-3:选择下一站页「区域-站点卡带」范围裁片,分别是 4 张卡
  (未选)与 3 张卡(已选第 3 张);
- cards-grid-variant:选择站点卡页「区域-卡片网格」范围裁片(排法变体,
  只有两张完整卡排在靠下的行);
- door-billboard-ahead / door-pressed-center-no-prompt / door-right-side-prompt /
  door-event-asleep-prompt / door-pressed-event-wide:实机整帧截图,
  识别时按画面档「区域-场景可寻」现裁。
真值人工确认(离线核对:门在画面里的帧最大粉色块都落在门板上,招牌帧
最大粉色块是扁的霓虹招牌、面积在门槛之下;卡带白底列投影分段的张数与
点击位置人工核对落在卡内;新增帧的读数见各测试的注释)。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext

from one_dragon.base.screen.screen_utils import FindAreaResultEnum, find_area
from one_dragon.utils import cv2_utils
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    AREA_CARD_GRID,
    AREA_CONFIRM_BTN,
    AREA_FLOOR_TYPE,
    AREA_SEARCH_REGION,
    AREA_STAR_MARK,
    CARD_SCREEN,
    EXPLORE_SCREEN,
    OPTIONS_SCREEN,
    SCAN_STEP_ANGLE,
    DoorTarget,
    find_cards_in_grid,
    find_cards_in_grid_band,
    find_event_options,
    find_pink_door,
    find_pink_door_in_region,
    find_station_cards_in_band,
    find_text_center,
    is_door_bottom_shrinking,
    is_event_options_page,
    is_in_explore,
    read_area_text,
    scan_turn_angle,
)

# fixture 裁片对应的画面坐标系原点(裁片 = 画面档区域 rect 的裁片)
SEARCH_ORIGIN: tuple[int, int] = (470, 115)  # 区域-场景可寻
BAND_ORIGIN: tuple[int, int] = (200, 660)  # 区域-站点卡带


def _fixtures_dir() -> Path:
    """从本测试文件向上找测试仓的 fixtures/div_uni 目录。"""
    p = Path(__file__).resolve().parent
    for _ in range(8):
        cand = p / 'fixtures' / 'div_uni'
        if cand.is_dir():
            return cand
        p = p.parent
    raise RuntimeError('未找到 fixtures/div_uni 目录')


def _load_fixture(name: str) -> MatLike:
    path = _fixtures_dir() / name
    if not path.exists():
        pytest.skip(f'fixture 缺失:fixtures/div_uni/{name}')
    return cv2_utils.read_image(str(path))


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


def test_find_cards_in_band_with_four_and_three_cards() -> None:
    """4 张卡与 3 张卡的卡带裁片:张数分对,每张卡的点击点落在自己的段里、
    纵坐标在卡带中心(段与段不重叠、按从左往右排)。"""
    band_h = 790 - 660
    for name, expected_count in (('cards-4.webp', 4), ('cards-3.webp', 3)):
        cards = find_station_cards_in_band(_load_fixture(name), *BAND_ORIGIN)
        assert len(cards) == expected_count, (
            f'{name} 应现找出 {expected_count} 张卡,实际 {len(cards)}')
        for i, card in enumerate(cards):
            assert card.x1 <= card.click_x <= card.x2, (
                f'{name} 第 {i + 1} 张卡的点击横坐标应落在自己的段里:{card}')
            assert card.click_y == BAND_ORIGIN[1] + band_h // 2, (
                f'{name} 点击纵坐标应取卡带范围中心:{card.click_y}')
        for a, b in zip(cards, cards[1:], strict=False):
            assert a.x2 <= b.x1, f'{name} 卡段应从左往右排且不重叠:{a} / {b}'


def test_scan_turn_sequence_alternates_near_to_far() -> None:
    """扫描转镜序列:左右交替、由近及远(+30、-30、+60、-60……)。"""
    expected = [SCAN_STEP_ANGLE, -SCAN_STEP_ANGLE,
                2 * SCAN_STEP_ANGLE, -2 * SCAN_STEP_ANGLE]
    actual = [scan_turn_angle(step) for step in range(1, 5)]
    assert actual == expected, f'扫描序列应为左右交替由近及远:{actual}'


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


def test_find_cards_in_grid_on_card_page(test_context: SrTestContext) -> None:
    """选择站点卡样本帧:「区域-卡片网格」整片现找
    13 张(5/5/3),每张卡的点击点落它自己外接框的中心(横纵都在框内);
    同行卡从左往右排且不重叠,行间从上往下排。"""
    frame = ('差分宇宙-选择站点卡', '指定区域附加信标')
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    cards = find_cards_in_grid(test_context, test_context.load_screen(*frame))
    assert len(cards) == 13, f'应现找出 13 张卡(5/5/3):实际 {len(cards)}'
    for i, card in enumerate(cards):
        assert card.x1 <= card.click_x <= card.x2 and card.y1 <= card.click_y <= card.y2, (
            f'第 {i + 1} 张的点击应落在自己外接框的中心:{card}')
    for a, b in zip(cards, cards[1:], strict=False):
        if a.click_y == b.click_y:
            assert a.x2 <= b.x1, f'同行卡段应从左往右排且不重叠:{a} / {b}'
        else:
            assert a.click_y < b.click_y, f'不同行应按从上往下排:{a} / {b}'


def test_find_cards_in_grid_on_variant_layout(
    test_context: SrTestContext,
) -> None:
    """排法变体:只有两张完整卡排在靠下的行——按卡片
    行自己的上下沿现找,张数分对、点击点落在各自卡框里。fixture 是「区域-
    卡片网格」rect 的裁片,原点取画面档 rect 左上角(单一真相源)。"""
    fixture = _fixtures_dir() / 'cards-grid-variant.webp'
    if not fixture.exists():
        pytest.skip('fixture 缺失:fixtures/div_uni/cards-grid-variant.webp')
    area = test_context.screen_loader.get_area(CARD_SCREEN, AREA_CARD_GRID)
    if area is None:
        pytest.skip(f'画面档缺少区域 ({CARD_SCREEN}, {AREA_CARD_GRID})')
    cards = find_cards_in_grid_band(
        cv2_utils.read_image(str(fixture)), area.rect.x1, area.rect.y1)
    assert len(cards) == 2, f'变体帧应现找出 2 张卡:实际 {[repr(c) for c in cards]}'
    for i, card in enumerate(cards):
        assert card.x1 <= card.click_x <= card.x2 and card.y1 <= card.click_y <= card.y2, (
            f'第 {i + 1} 张的点击应落在自己外接框的中心:{card}')
    assert cards[0].x2 <= cards[1].x1, f'两张卡应从左往右排:{cards[0]} / {cards[1]}'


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


def _load_sample_screen(test_context: SrTestContext, screen_name: str, state: str) -> MatLike:
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    return test_context.load_screen(screen_name, state)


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


def test_is_event_options_page_by_bless_mark_and_stars(
    test_context: SrTestContext,
) -> None:
    """事件选项页判定:「查看祝福与方程」在且选项列里至少一颗星标才算;
    选项页帧(3 个选项)成立;对话页帧(「查看祝福与方程」不在)与选择祝福
    页帧(星标不在)都不成立——对话页左下角也有「事件」字,不再拿它当标志。"""
    if not test_context.has_screen(OPTIONS_SCREEN, '3个选项'):
        pytest.skip('存档截图缺失:screens/差分宇宙-事件选项/3个选项.webp')
    assert is_event_options_page(
        test_context, test_context.load_screen(OPTIONS_SCREEN, '3个选项')), (
        '选项页帧应成立')
    for screen_name, state, why in (
            ('差分宇宙-事件对话', '对话中', '对话页无「查看祝福与方程」'),
            ('差分宇宙-选择祝福', '战后-未选', '选择祝福页无选项星标')):
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
        assert not is_event_options_page(
            test_context, test_context.load_screen(screen_name, state)), (
            f'{why},不应认成事件选项页')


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
