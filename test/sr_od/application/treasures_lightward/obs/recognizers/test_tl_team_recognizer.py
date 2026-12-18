"""忘却之庭-编队画面识别器测试(读数口径:没读到给 null,读了确实没有才给空列表)。

锁:
- nodes 锚行没读到是 null 不是空列表;节点内 weaknesses / members 没读到是 null;
- star_targets / character_grid / preset_teams 读不到是 null 不是空列表;
- 实机帧上读到了照给,映射不碰读到的值。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.treasures_lightward.obs.recognizers import tl_team_recognizer
from sr_od.application.treasures_lightward.obs.recognizers.tl_team_recognizer import (
    TlTeamRecognizer,
)
from sr_od.application.treasures_lightward.obs.tl_team_common import (
    MemberGuess,
    NodeInfo,
    TlTeamView,
)

_SCREEN = '忘却之庭-编队'


def _view(**overrides: object) -> TlTeamView:
    """构造整帧没读到的底版读数,按需覆盖单个字段。"""
    base: dict = dict(
        stage_name=None, environment_text=None, star_targets=[],
        left_tab=None, nodes=[], character_grid=[], preset_teams=[],
    )
    base.update(overrides)
    return TlTeamView(**base)


def test_all_unread_lists_map_to_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """整帧没读到:nodes 和三个页签键都是 null,没有空列表。"""
    monkeypatch.setattr(tl_team_recognizer, 'collect_tl_team_info',
                        lambda ctx, image: _view())
    result = TlTeamRecognizer().recognize(None, None, None)
    assert result['nodes'] is None
    assert result['star_targets'] is None
    assert result['character_grid'] is None
    assert result['preset_teams'] is None


def test_node_members_weaknesses_map_to_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """节点内弱点 / 成员没读到是 null;读到了照给、元素不变形。"""
    guess = MemberGuess(char=None, confident=False, candidates=[], empty=True)
    nodes = [
        NodeInfo(node_idx=1, weaknesses=[], members=[]),
        NodeInfo(node_idx=2, weaknesses=['雷'], members=[guess]),
    ]
    monkeypatch.setattr(tl_team_recognizer, 'collect_tl_team_info',
                        lambda ctx, image: _view(nodes=nodes, left_tab='角色列表'))
    result = TlTeamRecognizer().recognize(None, None, None)
    assert result['nodes'][0]['weaknesses'] is None
    assert result['nodes'][0]['members'] is None
    assert result['nodes'][1]['weaknesses'] == ['雷']
    assert result['nodes'][1]['members'][0]['empty'] is True


def test_read_frame_keeps_read_values(test_context: SrTestContext) -> None:
    """实机帧读到了照给:nodes 是列表不是 null(映射只动没读到的键)。"""
    state = '编队屏-物竞天择其十一'
    if not test_context.has_screen(_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{state}.webp')
    result = TlTeamRecognizer().recognize(
        test_context, test_context.load_screen(_SCREEN, state),
        test_context.screen_loader.screen_info_map[_SCREEN],
    )
    assert isinstance(result['nodes'], list) and result['nodes'], (
        f'编队帧应读到节点行:{result["nodes"]!r}')
    for node in result['nodes']:
        assert isinstance(node['node_idx'], int)
