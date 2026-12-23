"""选择方程页识别器测试(fixture = screens/差分宇宙-选择方程/默认 帧)。

锁:识别器返回形态(slot/name/equation)与数据表对上(编号/星级/第一条
命途);识别器经包扫描自动发现,这条真实识别路径同时锁
category_key='path1'、match_key='equation'、卡名条「区域-方程名条」的接线。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.obs.recognizers.div_uni_choose_equation_recognizer import (
    DivUniChooseEquationRecognizer,
)

_SCREEN = '差分宇宙-选择方程'


def test_recognizer_returns_options_with_table_entries(
    test_context: SrTestContext,
) -> None:
    """默认帧 3 张卡:slot/name 齐,名字在数据表对上唯一条目(编号/星级/
    path1);对上条目是紧凑形态(id、rarity、path1、seasons、desc)。"""
    if not test_context.has_screen(_SCREEN, '默认'):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/默认.webp')
    view = DivUniChooseEquationRecognizer().recognize(
        test_context, test_context.load_screen(_SCREEN, '默认'),
        test_context.screen_loader.screen_info_map[_SCREEN],
    )
    assert view is not None, '识别器应返回读数'
    options = view['options']
    assert options is not None and len(options) == 3, view
    assert [(o['slot'], o['name']) for o in options] == [
        (1, '威乐曼号'), (2, '火与危险事物'), (3, '彗星调教师')]
    for option in options:
        assert set(option.keys()) == {'slot', 'name', 'equation'}, option
        matched = option['equation']
        assert matched is not None and len(matched) == 1, option
        assert set(matched[0].keys()) == {'id', 'rarity', 'path1', 'seasons', 'desc'}
    first = options[0]['equation'][0]
    assert (first['id'], first['rarity'], first['path1']) == (120, 2, '欢愉')
    assert first['seasons'] == ['乐园漫记']
