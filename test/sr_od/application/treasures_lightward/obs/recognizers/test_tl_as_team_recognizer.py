"""末日幻影-编队画面识别器测试(列表展开态与读数口径)。

锁:
- 列表未展开(页签没命中)、一格也没读到时没有 character_cells 这个键;
- 列表已展开、一格也没读到时 character_cells 是 null;
- nodes / 节点内 weaknesses / members 没读到给 null 不给空列表。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.treasures_lightward.obs.recognizers import tl_as_team_recognizer
from sr_od.application.treasures_lightward.obs.recognizers.tl_as_team_recognizer import (
    SCREEN_NAME,
    TlAsTeamRecognizer,
)
from sr_od.application.treasures_lightward.obs.tl_team_common import (
    MemberGuess,
    NodeInfo,
)


def _recognize(test_context: SrTestContext, state: str) -> dict:
    return TlAsTeamRecognizer().recognize(
        test_context, test_context.load_screen(SCREEN_NAME, state),
        test_context.screen_loader.screen_info_map[SCREEN_NAME],
    )


def test_list_collapsed_has_no_cells_key(test_context: SrTestContext) -> None:
    """列表未展开、一格也没读到:character_cells 键不出现(范围外不返回)。"""
    state = '难度01-列表收起'
    if not test_context.has_screen(SCREEN_NAME, state):
        pytest.skip(f'存档截图缺失:screens/{SCREEN_NAME}/{state}.webp')
    result = _recognize(test_context, state)
    assert result['list_open'] is False
    assert 'character_cells' not in result


def test_list_expanded_cells_kept(test_context: SrTestContext) -> None:
    """列表已展开、格子读到了:character_cells 照给(list)。"""
    state = '难度01-列表展开'
    if not test_context.has_screen(SCREEN_NAME, state):
        pytest.skip(f'存档截图缺失:screens/{SCREEN_NAME}/{state}.webp')
    result = _recognize(test_context, state)
    assert result['list_open'] is True
    assert isinstance(result['character_cells'], list) and result['character_cells'], (
        f'展开帧应读到角色格:{result["character_cells"]!r}')


def test_list_expanded_no_cells_maps_to_none(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """列表已展开、一格也没读到:character_cells 是 null,键还在。"""
    state = '难度01-列表展开'
    if not test_context.has_screen(SCREEN_NAME, state):
        pytest.skip(f'存档截图缺失:screens/{SCREEN_NAME}/{state}.webp')
    monkeypatch.setattr(tl_as_team_recognizer, 'read_character_cells_by_level',
                        lambda ctx, image: [])
    result = _recognize(test_context, state)
    assert result['list_open'] is True
    assert result['character_cells'] is None


def test_nodes_and_members_map_to_none(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """锚行没读到 nodes 是 null 不是空列表;节点内弱点 / 成员没读到是 null。"""
    nodes = [
        NodeInfo(node_idx=1, weaknesses=[], members=[]),
        NodeInfo(node_idx=2, weaknesses=['雷'], members=[
            MemberGuess(char=None, confident=False, candidates=[], empty=True)]),
    ]
    monkeypatch.setattr(tl_as_team_recognizer, 'read_team_nodes',
                        lambda *args, **kwargs: nodes)
    monkeypatch.setattr(tl_as_team_recognizer, 'read_character_cells_by_level',
                        lambda ctx, image: [])
    result = _recognize(test_context, '难度01-列表展开')
    assert result['nodes'][0]['weaknesses'] is None
    assert result['nodes'][0]['members'] is None
    assert result['nodes'][1]['weaknesses'] == ['雷']
    assert result['character_cells'] is None
