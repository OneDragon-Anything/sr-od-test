"""find_cards_in_grid 卡片网格整片现找站点卡的真图测试。"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    find_cards_in_grid,
)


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
