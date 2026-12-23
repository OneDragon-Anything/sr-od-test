"""find_station_cards_in_band 白底卡带现找站点卡的真图测试。"""

from __future__ import annotations

from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _load_fixture,
)

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    find_station_cards_in_band,
)

BAND_ORIGIN: tuple[int, int] = (200, 660)  # 区域-站点卡带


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
