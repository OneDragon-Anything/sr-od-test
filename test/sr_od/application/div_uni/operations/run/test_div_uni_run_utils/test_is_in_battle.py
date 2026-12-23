"""is_in_battle 判在战斗画面的真图测试。"""

from __future__ import annotations

from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _load_sample_screen,
)

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    BATTLE_SCREEN,
    EXPLORE_SCREEN,
    is_in_battle,
)


def test_is_in_battle_on_battle_and_explore_frames(
    test_context: SrTestContext,
) -> None:
    """is_in_battle 按两个全程图标判:两张战斗帧(自动战斗中、无状态条的
    事件战斗,轮到方行动的两行字后者不在)都是真,对局探索帧是假。"""
    battle_states = ['自动战斗中', '事件战斗中-无状态条']
    for state in battle_states:
        frame = _load_sample_screen(test_context, BATTLE_SCREEN, state)
        assert is_in_battle(test_context, frame), (
            f'战斗帧 {state} 应判在战斗画面上')
    explore = _load_sample_screen(test_context, EXPLORE_SCREEN, '默认')
    assert not is_in_battle(test_context, explore), (
        '对局探索帧不应判在战斗画面上')


def test_is_in_battle_hits_any_single_icon(
    test_context: SrTestContext,
) -> None:
    """战斗画面任一图标命中就算(出处:`is_in_battle` 的说明):两个图标在
    战斗里不是同时稳定的——只有暂停按钮的帧、只有波次小旗的帧都判在
    战斗画面上,自动战斗中(两个都在)也判;对局探索帧(门口F提示)两个
    图标都不在,不判。"""
    for state in ('战斗中-只有暂停按钮', '战斗中-只有波次小旗', '自动战斗中'):
        frame = _load_sample_screen(test_context, BATTLE_SCREEN, state)
        assert is_in_battle(test_context, frame), (
            f'战斗帧 {state} 任一图标命中就应判在战斗画面上')
    assert not is_in_battle(
        test_context, _load_sample_screen(test_context, EXPLORE_SCREEN, '门口F提示')), (
        '对局探索帧不应判在战斗画面上')
