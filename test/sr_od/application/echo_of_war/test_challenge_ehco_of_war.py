"""ChallengeEchoOfWar 入口开关测试(节点级,子操作单元桩掉,不连真游戏)。

锁设计约定(details/app-and-switch.md §2.4):
- enter_by_first_row 为真时「传送」节点委托 GuideEnterEchoOfWarFirstRow、
  不构造 GuideTransport(进面板走页签首行的「进入」,首次进入和阵亡后的重进走同一条路);
- 为假、mission 非空时照旧委托 GuideTransport;
- 为假、mission 为空时构造抛 ValueError(没有进法,构造期挡住);
- mission 为空时一场胜利的回调报的单次开拓力是 POWER_PER_RUN(没有指南数据可查)。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController

import sr_od.application.echo_of_war.challenge_ehco_of_war as challenge_module
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.echo_of_war import echo_of_war_const
from sr_od.application.echo_of_war.challenge_ehco_of_war import ChallengeEchoOfWar
from sr_od.context.sr_context import SrContext
from sr_od.interastral_peace_guide.guide_def import (
    GuideCategory,
    GuideMission,
    GuideTab,
)
from sr_od.screen_state import battle_screen_state

FRAME_WORLD = ('大世界', '普通')


def _war_mission(power: int = 30) -> GuideMission:
    """一本可控周本关卡。"""
    cate = GuideCategory(GuideTab('生存索引'), '历战余响')
    return GuideMission(cate, '坏灭的喜剧', power)


def _stub_entry_ops(monkeypatch: pytest.MonkeyPatch,
                    calls: list) -> None:
    """桩掉两个进面板子操作单元,记录构造调用。"""

    class _StubEnter:
        def __init__(self, ctx: SrContext) -> None:
            calls.append('enter')

        def execute(self) -> OperationResult:
            return OperationResult(success=True)

    class _StubTransport:
        def __init__(self, ctx: SrContext, mission: GuideMission) -> None:
            calls.append(('transport', mission))

        def execute(self) -> OperationResult:
            return OperationResult(success=True)

    monkeypatch.setattr(challenge_module, 'GuideEnterEchoOfWarFirstRow', _StubEnter)
    monkeypatch.setattr(challenge_module, 'GuideTransport', _StubTransport)


class TestChallengeEchoOfWarEnterSwitch:
    """入口开关:「传送」节点的两种进法、构造校验、单次开拓力取值。"""

    def test_enter_by_first_row_uses_first_row_entry(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开关为真:「传送」委托 GuideEnterEchoOfWarFirstRow,不构造 GuideTransport。"""
        calls: list = []
        _stub_entry_ops(monkeypatch, calls)
        op = ChallengeEchoOfWar(test_context, mission=None, team_num=0, plan_times=1,
                                enter_by_first_row=True)

        result = op.tp()

        assert result.is_success, f'替身子操作单元成功,传送节点应成功:{result.status}'
        assert calls == ['enter'], f'应只委托进首行的子操作单元:{calls}'

    def test_enter_by_transport_keeps_guide_transport(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开关为假、mission 非空:照旧委托 GuideTransport,关卡原样传入。"""
        calls: list = []
        _stub_entry_ops(monkeypatch, calls)
        mission = _war_mission()
        op = ChallengeEchoOfWar(test_context, mission=mission, team_num=0, plan_times=1)

        result = op.tp()

        assert result.is_success, f'替身子操作单元成功,传送节点应成功:{result.status}'
        assert calls == [('transport', mission)], f'应照旧按关卡传送且传同一关卡:{calls}'

    def test_empty_mission_requires_first_row_switch(
        self, test_context: SrTestContext,
    ) -> None:
        """开关为假、mission 为空:构造抛 ValueError。"""
        with pytest.raises(ValueError):
            ChallengeEchoOfWar(test_context, mission=None, team_num=0, plan_times=1)

    def test_empty_mission_power_per_run(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """mission 为空:一场胜利的回调报的单次开拓力是 POWER_PER_RUN。"""
        calls: list[tuple[int, int]] = []

        op = ChallengeEchoOfWar(test_context, mission=None, team_num=0, plan_times=1,
                                on_battle_success=lambda times, power: calls.append((times, power)),
                                enter_by_first_row=True)

        ctrl = FixtureController(
            ctx=test_context,
            standard_width=test_context.project_config.screen_standard_width,
            standard_height=test_context.project_config.screen_standard_height,
        )
        monkeypatch.setattr(test_context, 'controller', ctrl)
        ctrl.set_phases([{'frame': FRAME_WORLD}])
        if not test_context.has_screen(*FRAME_WORLD):
            pytest.skip('存档截图缺失:screens/大世界/普通.webp')

        monkeypatch.setattr(
            battle_screen_state, 'get_tp_battle_screen_state',
            lambda ctx, screen, battle_success=False, battle_fail=False:
            battle_screen_state.ScreenState.BATTLE_SUCCESS.value,
        )

        result = op._wait_battle_result()

        assert result.is_success, f'胜利状态应走成功分支:{result.status}'
        assert calls == [(1, echo_of_war_const.POWER_PER_RUN)], (
            f'回调应报成功 1 次、单次开拓力 POWER_PER_RUN:{calls}'
        )
        assert op.power_per_run == echo_of_war_const.POWER_PER_RUN, (
            f'mission 为空时单次开拓力属性应是 POWER_PER_RUN:{op.power_per_run}'
        )
