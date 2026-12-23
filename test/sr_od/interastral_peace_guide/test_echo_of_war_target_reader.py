"""历战余响页签读取测试(真实归档帧,一图一测)。

锁的期望表现(出处:src/sr_od/interastral_peace_guide/echo_of_war_target_reader.py
的 docstring 与 details/mark-reader.md §4 的读取步骤;帧素材 = 测试仓
screens/指南-生存索引/ 的实机归档帧,取证 34/42/38):

- 无目标帧:横幅在、左下角是「添加培养目标」→ NO_TARGET,boss_name 是空串(没读名字);
- 目标需要周本帧:横幅在、左下角是「更换培养目标」、首行名字「不死的神实」
  对上指南数据 → NEEDED,mission 是指南数据里那个关卡;
- 下滚到底帧:横幅不在 → UNREADABLE(右栏不在页顶),名字不读;
- match_war_boss_name:「贪欢的月亮」对上指南数据;识别错一个字仍对上(0.8 相似度),对不上任何周本名字返回空。
"""

from __future__ import annotations

import pytest

from sr_od.application.echo_of_war.echo_of_war_config import get_war_mission_list
from sr_od.interastral_peace_guide.echo_of_war_target_reader import (
    EchoOfWarTargetReading,
    EchoOfWarTargetState,
    match_war_boss_name,
    read_echo_of_war_target,
)
from test.conftest import SrTestContext

SCREEN_NAME: str = '指南-生存索引'


@pytest.fixture(scope='module')
def war_missions(test_context: SrTestContext) -> list:
    return get_war_mission_list(test_context.guide_data)


@pytest.fixture(scope='module')
def read_no_target(test_context: SrTestContext) -> EchoOfWarTargetReading:
    return read_echo_of_war_target(test_context, test_context.load_screen(SCREEN_NAME, '历战余响-无目标'))


@pytest.fixture(scope='module')
def read_needed(test_context: SrTestContext) -> EchoOfWarTargetReading:
    return read_echo_of_war_target(test_context, test_context.load_screen(SCREEN_NAME, '历战余响-目标需要周本'))


@pytest.fixture(scope='module')
def read_scrolled_bottom(test_context: SrTestContext) -> EchoOfWarTargetReading:
    return read_echo_of_war_target(test_context, test_context.load_screen(SCREEN_NAME, '历战余响-下滚到底'))


def test_no_target_frame(read_no_target: EchoOfWarTargetReading) -> None:
    """没设培养目标(取证 34):NO_TARGET,不读首行名字。"""
    assert read_no_target.state == EchoOfWarTargetState.NO_TARGET
    assert read_no_target.boss_name == ''
    assert read_no_target.mission is None


def test_needed_frame(read_needed: EchoOfWarTargetReading,
                      war_missions: list) -> None:
    """目标 = 藿藿(取证 42):首行「不死的神实」对上指南数据,NEEDED。"""
    assert read_needed.state == EchoOfWarTargetState.NEEDED
    assert read_needed.boss_name == '不死的神实'
    assert read_needed.mission is not None
    assert read_needed.mission in war_missions
    assert read_needed.mission.display_name == '不死的神实'


def test_scrolled_bottom_frame(read_scrolled_bottom: EchoOfWarTargetReading) -> None:
    """下滚到底(取证 38):横幅不在,UNREADABLE,名字不读。"""
    assert read_scrolled_bottom.state == EchoOfWarTargetState.UNREADABLE
    assert read_scrolled_bottom.boss_name == ''
    assert read_scrolled_bottom.mission is None
    assert read_scrolled_bottom.detail == '右栏不在页顶'


@pytest.mark.parametrize(('text', 'expected_name'), [
    ('贪欢的月亮', '贪欢的月亮'),
    ('蛀星的旧魇', '蛀星的旧魇'),
    ('不死的神寔', '不死的神实'),
    ('镜流', None),
])
def test_match_war_boss_name(text: str, expected_name: str | None,
                             war_missions: list) -> None:
    """识别文字对周本名字:「贪欢的月亮」对上指南数据;错一个字仍对上;不是周本名字的返回空。"""
    mission = match_war_boss_name(text, war_missions)
    if expected_name is None:
        assert mission is None
    else:
        assert mission is not None and mission.display_name == expected_name
