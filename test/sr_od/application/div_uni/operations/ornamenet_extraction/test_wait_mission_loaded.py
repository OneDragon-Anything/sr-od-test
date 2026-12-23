"""ChallengeOrnamentExtraction.wait_mission_loaded 的完成判据(节点级 mock)。

点击辅助函数走框架真实的 round_by_find_and_click_area,只桩识别层。
出处:docs/develop/sr_od/application/trailblaze_power/missions/ornament_extraction.md
「节点链」——弹窗点完确认副本还在载入,看到「大世界」的「角色图标」才算加载完成。
"""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from test.harness.fixture_controller import fast_sleep

import one_dragon.base.operation.operation as operation_module
from one_dragon.base.screen.screen_utils import FindAreaResultEnum, OcrClickResultEnum
from sr_od.application.div_uni.operations.ornamenet_extraction import (
    ChallengeOrnamentExtraction,
)
from sr_od.interastral_peace_guide.guide_def import GuideMission

_POPUP: tuple[str, str] = ('挑战副本', '提示弹框-标题')
_POPUP_CONFIRM: tuple[str, str] = ('挑战副本', '提示弹框-确认')
_WORLD_ICON: tuple[str, str] = ('大世界', '角色图标')
# 每轮节点的第一个识别查询,桩以它计轮
_ROUND_START: tuple[str, str] = ('挑战副本', '开拓力弹框-标题')


def _make_op() -> ChallengeOrnamentExtraction:
    ctx = MagicMock()
    mission = MagicMock(spec=GuideMission)
    op = ChallengeOrnamentExtraction(ctx, mission=mission, run_times=1, diff=0,
                                     file_num=0, team_name='', support_character='')
    op.last_screenshot = object()
    return op


def _install_scenes(monkeypatch: pytest.MonkeyPatch,
                    scenes: list[set[tuple[str, str]]]) -> list[tuple[str, str]]:
    """按轮给出识别命中集合(一次节点函数调用 = 一轮);返回点击记录。"""
    state = {'round': 0}
    clicks: list[tuple[str, str]] = []

    def _find_area(ctx, screen, screen_name, area_name, **kwargs) -> FindAreaResultEnum:
        if (screen_name, area_name) == _ROUND_START:
            state['round'] += 1
        scene = scenes[state['round'] - 1]
        return FindAreaResultEnum.TRUE if (screen_name, area_name) in scene else FindAreaResultEnum.FALSE

    def _find_and_click_area(ctx, screen, screen_name, area_name, **kwargs) -> OcrClickResultEnum:
        clicks.append((screen_name, area_name))
        return OcrClickResultEnum.OCR_CLICK_SUCCESS

    monkeypatch.setattr(operation_module, 'screen_utils',
                        SimpleNamespace(find_area=_find_area, find_and_click_area=_find_and_click_area))
    return clicks


def test_popup_confirm_not_done_until_world_icon(monkeypatch: pytest.MonkeyPatch) -> None:
    """弹窗点确认后副本还在载入:点完确认那一轮、仍在载入的下一轮都不算完成,
    直到「大世界」的「角色图标」出现才成功;确认只点一次。"""
    op = _make_op()
    clicks = _install_scenes(monkeypatch, [{_POPUP}, set(), {_WORLD_ICON}])
    with fast_sleep(op):
        done = [op.wait_mission_loaded().is_success for _ in range(3)]
    assert done == [False, False, True]
    assert clicks == [_POPUP_CONFIRM]
