"""商店画面识别器测试(兑换商店三件套读数,visible 口径现状)。

锁:
- 月限三件套三个键恒在;卡在当前视口 visible=true 带角标读数;
- 卡不在当前视口(售罄沉底)visible=false 且其余字段不塞。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.operations.store.store_exchange_recognizer import StoreExchangeRecognizer

_SCREEN = '商店'


def _recognize(test_context: SrTestContext, state: str) -> dict:
    return StoreExchangeRecognizer().recognize(
        test_context, test_context.load_screen(_SCREEN, state),
        test_context.screen_loader.screen_info_map[_SCREEN],
    )


def test_monthly_trio_visible_on_embers_page(test_context: SrTestContext) -> None:
    """余烬兑换首屏:三件套键都在,选中 tab 是 embers,视口内的卡 visible=true。"""
    state = '余烬兑换-首屏通票'
    if not test_context.has_screen(_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{state}.webp')
    result = _recognize(test_context, state)
    assert set(result['goods']) == {'special_pass', 'pass', 'tracks_of_destiny'}
    assert result['active_tab'] == 'embers'
    assert any(item['visible'] for item in result['goods'].values()), (
        f'首屏应有三件套在视口内:{result["goods"]!r}')


def test_goods_badge_fields_follow_visibility(
        test_context: SrTestContext) -> None:
    """余烬兑换底部帧:visible=false 的三件套项角标读数不塞(remaining/sold_out 恒 null)。"""
    state = '余烬兑换-底部'
    if not test_context.has_screen(_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{state}.webp')
    result = _recognize(test_context, state)
    assert set(result['goods']) == {'special_pass', 'pass', 'tracks_of_destiny'}
    for goods_id, item in result['goods'].items():
        if not item['visible']:
            assert item['remaining'] is None and item['sold_out'] is None, (
                f'{goods_id} 不在视口却带了角标读数:{item!r}')
