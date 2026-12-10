"""TlAaTeamRecognizer 读数测试(fixture = screens/异相仲裁-编队/ 实机帧,任务 6.7)。

锁设计约定(`docs/develop/sr_od/application/treasures_lightward/design.md` 第 11 章):
- 骑士编队屏读到 3 行、每行 4 个成员位,三行弱点从上到下依次是
  虚数、量子 / 雷、火 / 冰、火(真值按官方元素图标定,任务 4.1 改正后的读法);
- 读不出的键给 None 不是空列表(选关帧上没有「建议属性」锚行)。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.treasures_lightward.obs.recognizers.tl_aa_team_recognizer import (
    SCREEN_NAME,
    TlAaTeamRecognizer,
)

_TEAM_STATE = '未填人'
_SELECT_STATE = '默认'  # 「异相仲裁-选关」的代表帧
_EXPECTED_WEAKNESSES = [['虚数', '量子'], ['雷', '火'], ['冰', '火']]


@pytest.fixture(scope='module')
def team_view(test_context: SrTestContext) -> dict:
    """骑士编队「未填人」帧的整体读数,一张帧只读一次,本文件各用例共用。"""
    if not test_context.has_screen(SCREEN_NAME, _TEAM_STATE):
        pytest.skip(f'存档截图缺失:screens/{SCREEN_NAME}/{_TEAM_STATE}.webp')
    return TlAaTeamRecognizer().recognize(
        test_context, test_context.load_screen(SCREEN_NAME, _TEAM_STATE),
        test_context.screen_loader.screen_info_map[SCREEN_NAME],
    )


def test_three_rows_four_members(team_view: dict) -> None:
    """三行队伍、每行四个成员位(「未填人」帧的槽位是空的,成员位仍在)。"""
    nodes = team_view['nodes']
    assert nodes is not None, '骑士编队屏应读到三行(nodes 是 None = 锚行没读到)'
    assert len(nodes) == 3, f'应读到三行:{nodes}'
    assert [node['node_idx'] for node in nodes] == [1, 2, 3]
    for node in nodes:
        assert len(node['members']) == 4, (
            f'每行应有四个成员位:{node["members"]}')


def test_weaknesses_by_row(team_view: dict) -> None:
    """三行弱点从上到下:虚数、量子 / 雷、火 / 冰、火(骑士三底色紫红,改后读法读得出)。"""
    nodes = team_view['nodes']
    assert [node['weaknesses'] for node in nodes] == _EXPECTED_WEAKNESSES


def test_left_tab(team_view: dict) -> None:
    """「未填人」帧左侧页签读得出「角色列表」。"""
    assert team_view['left_tab'] == '角色列表', f'页签读数:{team_view["left_tab"]!r}'


def test_select_frame_gives_none_nodes(test_context: SrTestContext) -> None:
    """换「异相仲裁-选关」帧读:nodes 是 None,不是空列表(选关屏没有建议属性锚行)。
    只锁设计定的这一条:left_tab 的亮度判定在非编队屏上无建档背书,
    生产路径里识别器只在命中本画面后才被调用,越权帧上的值不锁。"""
    if not test_context.has_screen('异相仲裁-选关', _SELECT_STATE):
        pytest.skip(f'存档截图缺失:screens/异相仲裁-选关/{_SELECT_STATE}.webp')
    view = TlAaTeamRecognizer().recognize(
        test_context, test_context.load_screen('异相仲裁-选关', _SELECT_STATE),
        test_context.screen_loader.screen_info_map['异相仲裁-选关'],
    )
    assert view['nodes'] is None, f'选关帧 nodes 应是 None:{view["nodes"]!r}'
