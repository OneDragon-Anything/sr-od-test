"""is_event_options_page 判事件选项页的真图测试。"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    OPTIONS_SCREEN,
    is_event_options_page,
)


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
