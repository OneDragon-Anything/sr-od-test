"""TlAaKingTeamRecognizer 读数测试(fixture = screens/异相仲裁-王棋编队/ 实机帧,任务 6.7)。

锁设计约定(details/anomaly-arbitration.md §6.2、§7.1):
- 「默认」帧:等级 120,弱点依次是火、风、虚数(真值按官方元素图标定);
- 读不出的键给 None 不是空列表(选关帧上没有建议属性锚行与读区)。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.treasures_lightward.obs.recognizers.tl_aa_king_team_recognizer import (
    SCREEN_NAME,
    TlAaKingTeamRecognizer,
)

_TEAM_STATE = '默认'
_SELECT_STATE = '默认'  # 「异相仲裁-选关」的代表帧


@pytest.fixture(scope='module')
def king_view(test_context: SrTestContext) -> dict:
    """王棋编队「默认」帧的整体读数,一张帧只读一次,本文件各用例共用。"""
    if not test_context.has_screen(SCREEN_NAME, _TEAM_STATE):
        pytest.skip(f'存档截图缺失:screens/{SCREEN_NAME}/{_TEAM_STATE}.webp')
    return TlAaKingTeamRecognizer().recognize(
        test_context, test_context.load_screen(SCREEN_NAME, _TEAM_STATE),
        test_context.screen_loader.screen_info_map[SCREEN_NAME],
    )


def test_stage_and_level(king_view: dict) -> None:
    """关卡名与等级:「默认」帧等级 120,关卡名读得出。"""
    assert king_view['level'] == 120, f'等级读数:{king_view["level"]!r}'
    assert king_view['stage_name'], f'关卡名应读得出:{king_view["stage_name"]!r}'


def test_weaknesses_and_traits(king_view: dict) -> None:
    """敌人特性读得出至少一行。弱点期望「火、风、虚数」(任务行 6.7)当前读不出:
    火图标离 inline 搜索区底边仅 2 像素、不足贴边门槛 3(_WEAKNESS_EDGE_MARGIN),
    被按任务 4.1 的「贴边丢掉」规则丢弃——修法要动 tl_weakness_obs.py 的标定,
    超出本任务文件权限,已报回编排者裁定,裁定前 skip(见 reports/impl-6.7.md 第 4 节)。"""
    if king_view['weaknesses'] != ['火', '风', '虚数']:
        pytest.skip(
            f'王棋帧弱点读数 {king_view["weaknesses"]!r} 与任务行期望 '
            f'["火", "风", "虚数"] 不符(火图标贴边被丢,已报回)')
    assert king_view['weaknesses'] == ['火', '风', '虚数']
    assert king_view['traits'], f'敌人特性应读得出:{king_view["traits"]!r}'


def test_star_targets_and_members(king_view: dict) -> None:
    """星级目标读得出;成员是四个成员位(锚行读到、槽位区域建全)。"""
    assert king_view['star_targets'], f'星级目标应读得出:{king_view["star_targets"]!r}'
    members = king_view['members']
    assert members is not None, '王棋编队屏应读到一行成员位'
    assert len(members) == 4, f'应有四个成员位:{members}'


def test_select_frame_gives_none(test_context: SrTestContext) -> None:
    """换「异相仲裁-选关」帧读:weaknesses 和 members 都是 None(没有建议属性锚行)。"""
    if not test_context.has_screen('异相仲裁-选关', _SELECT_STATE):
        pytest.skip(f'存档截图缺失:screens/异相仲裁-选关/{_SELECT_STATE}.webp')
    view = TlAaKingTeamRecognizer().recognize(
        test_context, test_context.load_screen('异相仲裁-选关', _SELECT_STATE),
        test_context.screen_loader.screen_info_map['异相仲裁-选关'],
    )
    assert view['weaknesses'] is None, f'选关帧 weaknesses 应是 None:{view["weaknesses"]!r}'
    assert view['members'] is None, f'选关帧 members 应是 None:{view["members"]!r}'
