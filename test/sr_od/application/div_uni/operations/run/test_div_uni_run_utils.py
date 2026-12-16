"""div_uni_run_utils 颜色找门板与白底现找站点卡的真图测试。

fixture 是实机截图按识别区域的裁片(webp 无损,fixtures/div_uni/):
- door-far / door-near / no-door-sign:探索 C 对局(战斗站地图)「区域-场景
  可寻」范围裁片;前两张门在画面里,第三张只有街对面的霓虹招牌;
- cards-4 / cards-3:选择下一站页「区域-站点卡带」范围裁片,分别是 4 张卡
  (未选)与 3 张卡(已选第 3 张);
- cards-grid-variant:选择站点卡页「区域-卡片网格」范围裁片(排法变体,
  只有两张完整卡排在靠下的行,实机验证后修改 S2)。
真值人工确认(依据 .debug/temp/app-explore/2026-12-15-差分宇宙/ 设计书 15、
17 与设计报告 §8 离线核对:门在画面里的帧最大粉色块都落在门板上,招牌帧
最大粉色块是扁的霓虹招牌、面积在门槛之下;卡带白底列投影分段的张数与
点击位置人工核对落在卡内)。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext

from one_dragon.utils import cv2_utils
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    AREA_CARD_GRID,
    CARD_SCREEN,
    SCAN_STEP_ANGLE,
    find_cards_in_grid,
    find_cards_in_grid_band,
    find_pink_door_in_region,
    find_station_cards_in_band,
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
    """近景两张(实机验证后修改 R2):门被窗框竖切两半的帧要把两半并成一块、
    中心回到画面正中(960)附近;没醒的门(近景)也要找得到门板。原有三张
    fixture 的结论不受影响(另两条测试锁)。fixture 由建档批裁,到位前跳过。"""
    split = find_pink_door_in_region(
        _load_fixture('door-very-near-split.webp'), *SEARCH_ORIGIN)
    assert split is not None, '竖切两半的近景门应并成一块找到'
    assert abs(split.deviation_x) <= 60, f'合并后中心应在 960 附近:{split}'
    sleeping = find_pink_door_in_region(
        _load_fixture('door-sleeping-near.webp'), *SEARCH_ORIGIN)
    assert sleeping is not None, f'近景没醒的门也应找到门板:{sleeping}'


def test_find_cards_in_grid_on_card_page(test_context: SrTestContext) -> None:
    """选择站点卡样本帧(实机验证后修改 S2):「区域-卡片网格」整片现找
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
    """排法变体(实机验证后修改 S2):只有两张完整卡排在靠下的行——按卡片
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
