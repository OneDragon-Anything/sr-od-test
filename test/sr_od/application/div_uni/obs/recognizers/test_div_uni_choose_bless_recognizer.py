"""选择祝福页识别器测试(fixture = screens/差分宇宙-选择祝福/ 5 张实机帧)。

用例锁:各帧卡数、卡名读数(含「·→•」修正)、数据表对上(编号/星级/命途)、
序号从 1 连续;结构用例锁返回项的完整字段形态。
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.obs.recognizers.div_uni_choose_bless_recognizer import (
    DivUniChooseBlessRecognizer,
)

_SCREEN = '差分宇宙-选择祝福'

#: 各帧期望:卡数 / [(slot, name, id, rarity, path), ...]
_EXPECTS: dict[str, list[tuple[int, str, int, int, str]]] = {
    '战后-未选': [(1, '激箭流星远', 123, 2, '巡猎'),
                  (2, '唇须', 238, 1, '繁育'),
                  (3, '感知：白发与珍珠', 51, 1, '记忆')],
    '战后-已选': [(1, '激箭流星远', 123, 2, '巡猎'),
                  (2, '唇须', 238, 1, '繁育'),
                  (3, '感知：白发与珍珠', 51, 1, '记忆')],
    '首领后-2卡-第2页-未选': [(1, 'TR-303式海马体', 257, 3, '智识'),
                                (2, '《甘草披萨•薄荷刨冰》', 185, 3, '欢愉')],
    's02-普通战后': [(1, '致密型闪焰', 160, 2, '毁灭'),
                     (2, '宿昔秉良弓', 119, 2, '巡猎'),
                     (3, '绝对星等', 179, 1, '毁灭')],
    'st01-技能树额外祝福': [(1, '领悟：深渊礼赞', 33, 2, '记忆'),
                             (2, '最后的言者', 67, 2, '虚无'),
                             (3, '新星爆发', 173, 1, '毁灭')],
}


@pytest.fixture(scope='module')
def views(test_context: SrTestContext) -> Callable[[str], dict]:
    """按帧缓存识别结果:每张帧只识别一次,结果给本文件各用例共用。"""
    cache: dict[str, dict] = {}

    def view(state: str) -> dict:
        if state not in cache:
            if not test_context.has_screen(_SCREEN, state):
                pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{state}.webp')
            cache[state] = DivUniChooseBlessRecognizer().recognize(
                test_context, test_context.load_screen(_SCREEN, state),
                test_context.screen_loader.screen_info_map[_SCREEN],
            )
        return cache[state]

    return view


def test_all_samples_names_and_data(views: Callable[[str], dict]) -> None:
    """5 张帧的卡数、卡名(含「·→•」修正)、数据表对上、序号从 1 连续。"""
    for state, expect in _EXPECTS.items():
        options = views(state)['options']
        assert options is not None, state
        assert [(o['slot'], o['name']) for o in options] == [
            (e[0], e[1]) for e in expect], state
        for o, e in zip(options, expect, strict=True):
            matched = o['blessing']
            assert matched is not None, f'{state} 卡{e[0]} {e[1]}'
            assert len(matched) == 1, f'{state} 卡{e[0]} 同名多条'
            brief = matched[0]
            assert (brief['id'], brief['rarity'], brief['path']) == (e[2], e[3], e[4])


def test_option_structure(views: Callable[[str], dict]) -> None:
    """战后-未选首项结构:slot/name/blessing(id、rarity、path、seasons、desc)齐。"""
    first = views('战后-未选')['options'][0]
    assert set(first.keys()) == {'slot', 'name', 'blessing'}
    brief = first['blessing'][0]
    assert set(brief.keys()) == {'id', 'rarity', 'path', 'seasons', 'desc'}
    assert brief['id'] == 123
    assert brief['seasons'] == ['千面英雄', '乐园漫记']
    assert brief['desc'].startswith('我方目标速度提高')
