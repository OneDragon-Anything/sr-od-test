"""SimUniRunCombatRouteV2 的小地图红点分支和「转动找目标」的开场交棒。

期望表现(出处:docs/develop/sr_od/application/sim_universe.md「move v1 vs v2」节):
调用方允许交棒时,新算法开场第一次识别不到内容、人物还没移动过、画面上没有
「点击空白处关闭」弹窗 → 复原视角,以「开场未发现目标」结束,不移动人物。
其它情况(调用方没留退路 / 人物移动过 / 已经找过多次 / 开场有弹窗)照原逻辑找。
小地图上有红点时不传 force_yolo → 朝红点走;传了 → 当没有红点,去画面上找敌人。
调试开关(is_debug)开着也不改变走法。
"""
from unittest.mock import MagicMock, patch

import pytest

from one_dragon.base.geometry.point import Point
from sr_od.application.sim_universe.operations.move_v2.sim_uni_run_combat_route_v2 import (
    SimUniRunCombatRouteV2,
)
from sr_od.application.sim_universe.operations.move_v2.sim_uni_run_route_base_v2 import (
    SimUniRunRouteBaseV2,
)

_BASE = 'sr_od.application.sim_universe.operations.move_v2.sim_uni_run_route_base_v2'
_COMBAT = 'sr_od.application.sim_universe.operations.move_v2.sim_uni_run_combat_route_v2'


def _make_op(**kwargs) -> SimUniRunCombatRouteV2:
    # 不用 spec=SrContext:yolo_detector 为运行时挂载属性
    op = SimUniRunCombatRouteV2(MagicMock(), **kwargs)
    op.last_screenshot = object()
    op.nothing_times = 0
    op.moved_to_target = False
    op.turn_direction_when_nothing = 1
    return op


def test_nothing_at_start_hands_over_without_moving() -> None:
    """开场识别不到内容 → 以「开场未发现目标」结束,不盲走、不转视角。
    交棒前人物不能动:预录路线算法把路线起点当成人物当前位置。"""
    op = _make_op(exit_if_nothing_at_start=True)
    with patch.object(op, 'round_by_find_area', return_value=MagicMock(is_success=False)), \
         patch.object(op, '_view_up') as view_up:
        result = op.turn_when_nothing()

    assert not result.is_success
    assert result.status == SimUniRunCombatRouteV2.STATUS_NOTHING_AT_START
    view_up.assert_called_once()
    op.ctx.controller.move.assert_not_called()
    op.ctx.controller.turn_by_angle.assert_not_called()


@pytest.mark.parametrize(
    ('exit_if_nothing_at_start', 'nothing_times', 'moved_to_target', 'expected_action'),
    [
        (False, 0, False, 'move'),  # 调用方没留退路:照原逻辑先盲走 1 秒
        (True, 0, True, 'turn_by_angle'),  # 「移动到下层」失败会把次数清零,但人物走过就不算开场
        (True, 3, True, 'turn_by_angle'),  # 已经找过多次
    ],
)
def test_not_at_start_or_no_fallback_runs_normal_search(
    exit_if_nothing_at_start: bool, nothing_times: int, moved_to_target: bool, expected_action: str,
) -> None:
    """不满足开场交棒的条件 → 走基类原逻辑,不以「开场未发现目标」结束。"""
    op = _make_op(exit_if_nothing_at_start=exit_if_nothing_at_start)
    op.nothing_times = nothing_times
    op.moved_to_target = moved_to_target
    with patch.object(op, 'round_by_find_area', return_value=MagicMock(is_success=False)), \
         patch.object(op, '_view_up') as view_up, \
         patch(f'{_BASE}.time') as _time:
        result = op.turn_when_nothing()

    assert result.is_success
    assert result.status != SimUniRunCombatRouteV2.STATUS_NOTHING_AT_START
    assert op.nothing_times == nothing_times + 1
    getattr(op.ctx.controller, expected_action).assert_called_once()
    view_up.assert_not_called()


def test_start_popup_is_closed_before_hand_over() -> None:
    """开场有「点击空白处关闭」弹窗盖着画面:先点掉弹窗,这一轮不交棒。"""
    op = _make_op(exit_if_nothing_at_start=True)
    with patch.object(op, 'round_by_find_area', return_value=MagicMock(is_success=True)), \
         patch.object(op, 'round_by_click_area') as click_area, \
         patch.object(op, 'round_wait', return_value='WAIT') as round_wait, \
         patch.object(op, '_view_up') as view_up:
        result = op.turn_when_nothing()

    assert result == 'WAIT'
    click_area.assert_called_once()
    round_wait.assert_called_once()
    view_up.assert_not_called()
    assert op.nothing_times == 0


@pytest.mark.parametrize(
    ('force_yolo', 'expected_status'),
    [
        (False, SimUniRunRouteBaseV2.STATUS_WITH_RED),
        (True, SimUniRunRouteBaseV2.STATUS_NO_RED),
    ],
)
def test_force_yolo_ignores_mini_map_red(force_yolo: bool, expected_status: str) -> None:
    """小地图上有红点:不传 force_yolo → 朝红点走;传了 → 当没有红点。调试开关开着也一样。"""
    op = _make_op(force_yolo=force_yolo)
    op.ctx.env_config.is_debug = True
    with patch(f'{_COMBAT}.mini_map_utils') as mm_utils:
        mm_utils.get_closest_enemy_pos.return_value = (Point(5, 0), 0)
        result = op._handle_in_world(object())

    assert result.status == expected_status
