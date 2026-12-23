"""find_cards_in_grid_band 卡片网格带现找站点卡的真图测试。"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _fixtures_dir,
)

from one_dragon.utils import cv2_utils
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    AREA_CARD_GRID,
    CARD_SCREEN,
    find_cards_in_grid_band,
)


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
