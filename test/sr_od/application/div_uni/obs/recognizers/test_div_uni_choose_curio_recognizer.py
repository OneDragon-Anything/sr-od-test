"""选择奇物页识别器测试(fixture = screens/差分宇宙-选择奇物/ 3 张实机帧)。

用例锁:各帧卡数、卡名读数、数据表对上(编号/星级/类别)、序号从 1 连续。
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.obs.recognizers.div_uni_choose_curio_recognizer import (
    DivUniChooseCurioRecognizer,
)

_SCREEN = '差分宇宙-选择奇物'

#: 各帧期望:卡数 / [(slot, name, id, rarity, category), ...]
_EXPECTS: dict[str, list[tuple[int, str, int, int | None, str]]] = {
    '未选': [(1, '危险记忆存储器', 171, 1, '普通'),
             (2, '无人通讯', 99, 2, '普通'),
             (3, '终末之音', 219, 1, '普通')],
    '已选': [(1, '危险记忆存储器', 171, 1, '普通'),
             (2, '无人通讯', 99, 2, '普通'),
             (3, '终末之音', 219, 1, '普通')],
    '精英后-未选': [(1, '和平箱', 81, 2, '普通'),
                    (2, '记忆火漆', 229, 1, '普通'),
                    (3, '有梦-0110', 199, 1, '普通')],
}


@pytest.fixture(scope='module')
def views(test_context: SrTestContext) -> Callable[[str], dict]:
    """按帧缓存识别结果:每张帧只识别一次,结果给本文件各用例共用。"""
    cache: dict[str, dict] = {}

    def view(state: str) -> dict:
        if state not in cache:
            if not test_context.has_screen(_SCREEN, state):
                pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{state}.webp')
            cache[state] = DivUniChooseCurioRecognizer().recognize(
                test_context, test_context.load_screen(_SCREEN, state),
                test_context.screen_loader.screen_info_map[_SCREEN],
            )
        return cache[state]

    return view


def test_all_samples_names_and_data(views: Callable[[str], dict]) -> None:
    """3 张帧的卡数、卡名、数据表对上(编号/星级/类别)、序号从 1 连续。"""
    for state, expect in _EXPECTS.items():
        options = views(state)['options']
        assert options is not None, state
        assert [(o['slot'], o['name']) for o in options] == [
            (e[0], e[1]) for e in expect], state
        for o, e in zip(options, expect, strict=True):
            matched = o['curio']
            assert matched is not None, f'{state} 卡{e[0]} {e[1]}'
            assert len(matched) == 1, f'{state} 卡{e[0]} 同名多条'
            brief = matched[0]
            assert (brief['id'], brief['rarity'], brief['category']) == (
                e[2], e[3], e[4])


def test_option_structure(views: Callable[[str], dict]) -> None:
    """未选首项结构:slot/name/curio(id、rarity、category、seasons、desc)齐。"""
    first = views('未选')['options'][0]
    assert set(first.keys()) == {'slot', 'name', 'curio'}
    brief = first['curio'][0]
    assert set(brief.keys()) == {'id', 'rarity', 'category', 'seasons', 'desc'}
    assert brief['id'] == 171
    assert brief['seasons'] == ['乐园漫记']
    assert brief['desc'].startswith('立即获得3次重抽次数')
