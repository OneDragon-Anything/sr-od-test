"""SimUniRunLevel 的两种寻路模式交棒,和 force_yolo 往路线的传递。

期望表现(出处:docs/develop/sr_od/application/sim_universe.md「move v1 vs v2」节):
战斗层匹配到预录路线、路线配置用新算法时,新算法以「开场未发现目标」结束 →
楼层指令改按预录路线走;预录路线走不了(无法识别坐标 / 未找到下一层入口)→
换回新算法,且本层试过预录路线以后新算法不再交棒。
楼层指令带了 force_yolo 时,它建出的战斗层路线和事件层路线都带 force_yolo。
"""
from __future__ import annotations

from unittest.mock import MagicMock

import numpy as np
import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import sr_od.application.sim_universe.operations.auto_run.sim_uni_run_level as level_module
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.sim_universe.operations.auto_run.sim_uni_run_level import (
    SimUniRunLevel,
)
from sr_od.application.sim_universe.operations.move_v1.move_to_next_level import (
    MoveToNextLevel,
)
from sr_od.application.sim_universe.operations.move_v2.sim_uni_run_combat_route_v2 import (
    SimUniRunCombatRouteV2,
)
from sr_od.application.sim_universe.sim_uni_data import SimUniLevelTypeEnum
from sr_od.operations.move.move_directly import MoveDirectly


class _WatchedLevel(WatchdogOperationMixin, SimUniRunLevel):
    """带看门狗的楼层指令;跳过游戏窗口前置节点和配队检测。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx: SrTestContext, config: MagicMock) -> None:
        SimUniRunLevel.__init__(self, ctx, world_num=8, config=config, skip_check_members=True)
        self.need_check_game_win = False


class _OkOp:
    """进路线之前的那几个子指令的替身:直接成功。"""

    def __init__(self, *args, **kwargs) -> None:
        pass

    def execute(self) -> OperationResult:
        return OperationResult(True)


def _drive_level(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    recorded_results: list[OperationResult],
) -> tuple[_WatchedLevel, list[dict], list[dict], MagicMock, OperationResult]:
    """跑一遍楼层指令。新算法第一次以「开场未发现目标」结束、第二次成功;
    预录路线算法按 recorded_results 依次返回。
    返回 (楼层指令, 新算法调用, 预录路线调用, 匹配到的路线, 运行结果)。"""
    route = MagicMock(uid='combat_002', algo=2)
    v2_calls: list[dict] = []
    recorded_calls: list[dict] = []

    class _FakeV2:
        def __init__(self, ctx, level_type, exit_if_nothing_at_start: bool = False,
                     force_yolo: bool = False) -> None:
            v2_calls.append({'level_type': level_type, 'exit_if_nothing_at_start': exit_if_nothing_at_start})

        def execute(self) -> OperationResult:
            if len(v2_calls) == 1:
                return OperationResult(False, SimUniRunCombatRouteV2.STATUS_NOTHING_AT_START)
            return OperationResult(True)

    class _FakeRecorded:
        def __init__(self, ctx, world_num, level_type, route_, config=None) -> None:
            recorded_calls.append({'world_num': world_num, 'level_type': level_type, 'route': route_})

        def execute(self) -> OperationResult:
            return recorded_results.pop(0)

    monkeypatch.setattr(level_module, 'SimUniWaitLevelStart', _OkOp)
    monkeypatch.setattr(level_module, 'SwitchMember', _OkOp)
    monkeypatch.setattr(level_module, 'SimUniRunCombatRouteV2', _FakeV2)
    monkeypatch.setattr(level_module, 'SimUniRunCombatRoute', _FakeRecorded)
    monkeypatch.setattr(
        level_module.sim_uni_screen_state, 'get_level_type',
        lambda ctx, screen: SimUniLevelTypeEnum.COMBAT.value,
    )
    monkeypatch.setattr(
        test_context.sim_uni_route_data, 'match_best_sim_uni_route',
        lambda world_num, level_type, mm: route,
    )
    # 匹配路线那一步会裁小地图,给一张空画面即可(路线匹配已替换,不读内容)
    monkeypatch.setattr(
        test_context.controller, 'mock_screenshot', np.zeros((1080, 1920, 3), dtype=np.uint8),
    )

    op = _WatchedLevel(test_context, MagicMock())
    op._init_watchdog()  # type: ignore[attr-defined]
    enter_running_state(test_context)
    try:
        with fast_sleep():
            result = op.execute()
    finally:
        reset_running_state(test_context, op)
    return op, v2_calls, recorded_calls, route, result


def test_nothing_at_start_runs_recorded_route(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """新算法开场未发现目标(且调用方允许交棒)→ 按匹配到的预录路线走完本层。"""
    _op, v2_calls, recorded_calls, route, result = _drive_level(
        test_context, monkeypatch, [OperationResult(True)],
    )

    assert result.success, f'预录路线走完应成功:status={result.status}'
    assert [call['exit_if_nothing_at_start'] for call in v2_calls] == [True], (
        '第一次应运行允许交棒的新算法'
    )
    assert [call['route'] for call in recorded_calls] == [route], '应按匹配到的那条预录路线走一次'


@pytest.mark.parametrize(
    'recorded_status',
    [MoveDirectly.STATUS_NO_POS, MoveToNextLevel.STATUS_ENTRY_NOT_FOUND],
)
def test_recorded_route_failure_falls_back_to_v2_without_hand_over(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, recorded_status: str,
) -> None:
    """预录路线定位不了 / 找不到下层入口 → 换回新算法,之后新算法不再交棒。"""
    op, v2_calls, recorded_calls, _route, result = _drive_level(
        test_context, monkeypatch, [OperationResult(False, recorded_status)],
    )

    assert result.success, f'换回新算法后应成功:status={result.status}'
    assert len(recorded_calls) == 1
    assert [call['exit_if_nothing_at_start'] for call in v2_calls] == [True, False], (
        '换回的新算法不应再交棒,否则两套算法来回踢'
    )
    # 本层试过预录路线以后,再回到选算法那一步也不能再交棒
    op._get_route_op()
    assert v2_calls[-1]['exit_if_nothing_at_start'] is False


def test_force_yolo_is_passed_to_route_ops(test_context: SrTestContext) -> None:
    """楼层指令传了 force_yolo → 它建出的战斗层路线和事件层路线都带 force_yolo,
    排查画面识别的问题时才会只用画面目标检测。"""
    op = SimUniRunLevel(test_context, world_num=8, config=MagicMock(), skip_check_members=True,
                        force_yolo=True)
    op.route = None

    op.level_type = SimUniLevelTypeEnum.COMBAT.value
    assert op._get_route_op().force_yolo is True
    op.level_type = SimUniLevelTypeEnum.EVENT.value
    assert op._get_route_op().force_yolo is True
