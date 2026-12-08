"""SimUniMoveToEnemyByMiniMap 起始阶段的行为约定(节点级 mock)。

出处:饰品提取副本开战失败的诊断,设计见
docs/develop/sr_od/application/trailblaze_power/missions/ornament_extraction.md「节点链」——
走位操作从载入画面起跑时被当成被袭击;起始小地图无红点被当成「已到达」,
角色停在出生点攻击落空。
"""
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from test.harness.fixture_controller import fast_sleep

from one_dragon.base.geometry.point import Point
from sr_od.application.sim_universe.operations.move_v1.sim_uni_move_to_enemy_by_mm import (
    SimUniMoveToEnemyByMiniMap,
)

_MODULE = 'sr_od.application.sim_universe.operations.move_v1.sim_uni_move_to_enemy_by_mm'


def _make_op(**kwargs) -> SimUniMoveToEnemyByMiniMap:
    op = SimUniMoveToEnemyByMiniMap(MagicMock(), **kwargs)
    op.last_screenshot = MagicMock()
    return op


@contextmanager
def _in_world(op: SimUniMoveToEnemyByMiniMap, enemy_lists: list[list[Point]]):
    """大世界画面 + 逐轮的小地图红点;产出 (控制器桩, 小地图工具桩)。"""
    with patch(f'{_MODULE}.common_screen_state') as screen_state, \
            patch(f'{_MODULE}.mini_map_utils') as mm, fast_sleep(op):
        screen_state.is_normal_in_world.return_value = True
        mm.get_enemy_pos.side_effect = enemy_lists
        yield op.ctx.controller, mm


def test_start_not_in_world_waits_before_treating_as_ambush() -> None:
    """起始帧不在大世界:先等画面就绪,不立刻交给「进入战斗」;
    起始等待超时仍不在大世界,才按被袭击处理(模拟宇宙原有的出路不变)。"""
    op = _make_op()
    with patch(f'{_MODULE}.common_screen_state') as screen_state, \
            patch(f'{_MODULE}.SimUniEnterFight') as enter_fight_cls, fast_sleep(op):
        screen_state.is_normal_in_world.return_value = False
        assert not op.move().is_success
        enter_fight_cls.assert_not_called()

        op.start_time -= SimUniMoveToEnemyByMiniMap.START_WAIT_SECONDS + 1
        enter_fight_cls.return_value.execute.return_value = MagicMock(success=True)
        result = op.move()
    assert result.is_success
    assert result.status == SimUniMoveToEnemyByMiniMap.STATUS_FIGHT


def test_enemy_must_exist_searches_forward_then_homes() -> None:
    """声明敌人一定存在:起始小地图无红点不算到达,先向前找;
    红点出现后朝它走,贴近后红点消失才算到达。"""
    op = _make_op(no_attack=True, stop_after_arrival=True, enemy_must_exist=True)
    with _in_world(op, [[], [Point(0, -71)], []]) as (controller, _):
        assert not op.move().is_success
        controller.move.assert_called_once_with('w', SimUniMoveToEnemyByMiniMap.SEARCH_MOVE_SECONDS)
        assert not op.move().is_success
        controller.move_towards.assert_called_once()
        result = op.move()
    assert result.is_success
    assert result.status == SimUniMoveToEnemyByMiniMap.STATUS_ARRIVAL


def test_enemy_must_exist_fails_and_saves_screenshot_when_not_found() -> None:
    """向前找超时仍无红点:带「未发现敌人」失败,起始帧和超时帧各存一张图。"""
    op = _make_op(no_attack=True, enemy_must_exist=True)
    with _in_world(op, [[], []]), patch.object(op, 'save_screenshot', return_value='x.png') as save:
        op.move()
        save.assert_called_once()
        op.search_start_time -= SimUniMoveToEnemyByMiniMap.SEARCH_SECONDS + 1
        result = op.move()
    assert not result.is_success
    assert result.status == SimUniMoveToEnemyByMiniMap.STATUS_NO_ENEMY
    assert save.call_count == 2


def test_default_treats_no_red_dot_as_arrival() -> None:
    """未声明敌人一定存在(模拟宇宙调用方):起始无红点就是到达,不向前找。"""
    op = _make_op(no_attack=True)
    with _in_world(op, [[]]) as (controller, _):
        result = op.move()
    assert result.is_success
    assert result.status == SimUniMoveToEnemyByMiniMap.STATUS_ARRIVAL
    controller.move.assert_not_called()
