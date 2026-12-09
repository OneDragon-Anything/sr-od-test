"""逐光捡金编队屏弱点属性(建议属性)识别测试(fixture = screens/忘却之庭-编队/、screens/末日幻影-编队/ 实机帧)。

弱点真值:人眼看存档帧的放大图认形状,名字按官方元素图标定(环形的紫色图标是量子,尖形的是雷)。
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from test.conftest import SrTestContext

from sr_od.application.treasures_lightward.obs.recognizers.tl_as_team_recognizer import (
    TlAsTeamRecognizer,
)
from sr_od.application.treasures_lightward.obs.tl_team_common import NodeInfo
from sr_od.application.treasures_lightward.obs.tl_weakness_obs import read_team_nodes

_FH_SCREEN = '忘却之庭-编队'
_AS_SCREEN = '末日幻影-编队'

# (末日幻影-编队的存档帧名, 行号, 该行的弱点)
_AS_ROWS = [
    ('编队屏-星启满编', 1, ['虚数', '风', '火', '物理']),
    ('编队屏-星启满编', 2, ['虚数', '雷', '火', '物理']),
    ('编队屏-星启满编', 3, ['量子', '风', '火', '物理']),
    ('编队屏-星启空编', 1, ['虚数', '风', '火', '物理']),
    ('编队屏-星启空编', 2, ['虚数', '雷', '火', '物理']),
    ('编队屏-星启空编', 3, ['量子', '风', '火', '物理']),
    ('编队屏-有队伍', 1, ['虚数', '风', '火', '物理']),
    ('编队屏-有队伍', 2, ['虚数', '雷', '火', '物理']),
    ('默认', 1, ['虚数', '风', '火', '物理']),
    ('默认', 2, ['虚数', '雷', '火', '物理']),
    ('难度01-列表收起', 1, ['虚数', '量子', '火', '物理']),
    ('难度01-列表收起', 2, ['虚数', '量子', '风', '冰']),
    ('难度01-列表展开', 1, ['虚数', '量子', '火', '物理']),
    ('难度01-列表展开', 2, ['虚数', '量子', '风', '冰']),
    ('难度02-列表收起', 1, ['虚数', '量子', '火', '物理']),
    ('难度02-列表收起', 2, ['虚数', '量子', '风', '冰']),
    ('难度02-列表展开', 1, ['虚数', '量子', '火', '物理']),
    ('难度02-列表展开', 2, ['虚数', '量子', '风', '冰']),
]


def _read(ctx: SrTestContext, screen_name: str, state: str, layout: str) -> list[NodeInfo]:
    """读一张存档帧的节点列表;缺帧时跳过。"""
    if not ctx.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    return read_team_nodes(ctx, ctx.load_screen(screen_name, state), screen_name=screen_name,
                           weakness_layout=layout)


@pytest.fixture(scope='module')
def as_nodes(test_context: SrTestContext) -> Callable[[str], list[NodeInfo]]:
    """末日幻影-编队(同行布局)的读数,按帧缓存:每张帧只读一次,结果给本文件各用例共用。"""
    cache: dict[str, list[NodeInfo]] = {}

    def read(state: str) -> list[NodeInfo]:
        if state not in cache:
            cache[state] = _read(test_context, _AS_SCREEN, state, 'inline')
        return cache[state]

    return read


def test_red_background_rows(test_context: SrTestContext) -> None:
    """红底的行读得出来:物竞天择其十一帧两行都读到弱点(节点二带「污染等级」标记,底色偏红)。"""
    state = '编队屏-物竞天择其十一'
    if not test_context.has_screen(_FH_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{_FH_SCREEN}/{state}.webp')
    nodes = read_team_nodes(test_context, test_context.load_screen(_FH_SCREEN, state))
    assert [n.weaknesses for n in nodes] == [['风', '物理'], ['量子', '冰']]


@pytest.mark.parametrize(('state', 'row', 'expected'), _AS_ROWS,
                         ids=[f'{state}-行{row}' for state, row, _ in _AS_ROWS])
def test_inline_four_icons(as_nodes: Callable[[str], list[NodeInfo]], state: str, row: int,
                           expected: list[str]) -> None:
    """同行布局一行四个图标都读得出来,名字全对(末日幻影的图标小,相邻的只隔 1 到 2 个像素)。"""
    assert as_nodes(state)[row - 1].weaknesses == expected


def test_three_rows_members_by_constants(as_nodes: Callable[[str], list[NodeInfo]]) -> None:
    """三行布局的成员位不退步:星启满编帧三行各四个成员位,且认得出角色名。
    末日幻影-编队的画面档没建「行N槽位头像-i」,三行仍按星启的标定常量裁片。"""
    nodes = as_nodes('编队屏-星启满编')
    assert len(nodes) == 3
    assert [len(n.members) for n in nodes] == [4, 4, 4]
    assert any(m.char for n in nodes for m in n.members)


@pytest.mark.parametrize(('state', 'expected_difficulty', 'expected_list_open'), [
    ('难度01-列表收起', '难度01', False),
    ('难度01-列表展开', None, True),
    ('难度02-列表收起', '难度02', False),
    ('难度02-列表展开', None, True),
])
def test_difficulty_badge(test_context: SrTestContext, state: str,
                          expected_difficulty: str | None,
                          expected_list_open: bool) -> None:
    """难度徽章与列表展开态(经画面识别器整体读数):01-04 徽章区域都在画面档,
    收起态读得出难度,展开态列表面板遮住徽章读不出(见识别器 extras_doc)。"""
    if not test_context.has_screen(_AS_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{_AS_SCREEN}/{state}.webp')
    view = TlAsTeamRecognizer().recognize(
        test_context, test_context.load_screen(_AS_SCREEN, state),
        test_context.screen_loader.screen_info_map[_AS_SCREEN],
    )
    assert view['difficulty'] == expected_difficulty
    assert view['list_open'] is expected_list_open
