"""ChallengeOrnamentExtraction 接调开关与补充处理的剧本测试。

锁的设计约定(出处 = 类型文档 docs/develop/sr_od/application/trailblaze_power/missions/ornament_extraction.md,落地见
src/sr_od/application/div_uni/operations/ornamenet_extraction.py):
- 进面板先调游戏的「快捷补充开拓力」开关(quick_restore 缺省为真并传给单元),
  单元失败这一轮按失败结束,后续节点一概不走;
- 「选择挑战次数」每次都调「选次数」操作单元,只要 1 次也一样
  (开关调成关时面板上的数大于够打的次数,不点挑战会被弹窗拦下);
- 「等待副本加载」探到开拓力弹框:不允许补充点取消后按「开拓力不足」就地结束,
  补充单元不被调;允许补充交「补充开拓力」;
- 补充落点分流:已开打接战斗链、在面板重新点挑战、补不了按「开拓力不足」结束;
- 缺口 = 单次开拓力 × max(0, 次数 − 沉浸器),沉浸器读不到按 0(缺口只会估大);
- 饰品提取的挑战面板(挪了、没挪)经框架画面判定认成「挑战副本」
  ——调开关单元的入口判定靠它(真实识别,不用剧本)。

流程素材 = screens/挑战副本/饰品提取-面板行*.webp、screens/拟造花萼-金/编队.webp;
开拓力弹框在面板上的帧测试仓没有,等待副本加载的区域命中由 screen_utils 桩按
识别轮次脚本控制;补充单元、战斗链各子 op 全部打桩,锁的是节点图路由与参数传导。
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import one_dragon.base.operation.operation as operation_module
from one_dragon.base.operation.operation import OperationResult
from one_dragon.base.screen import screen_utils
from one_dragon.base.screen.screen_utils import FindAreaResultEnum, OcrClickResultEnum
from sr_od.application.div_uni.operations import ornamenet_extraction as oe_module
from sr_od.application.div_uni.operations.ornamenet_extraction import (
    ChallengeOrnamentExtraction,
)
from sr_od.interastral_peace_guide.guide_def import GuideMission
from sr_od.interastral_peace_guide.power_resource_reader import ResourceBarReadings
from sr_od.operations.challenge.restore_trailblaze_power import RestoreTrailblazePower
from sr_od.screen_state import battle_screen_state

_PANEL_FRAME = ('挑战副本', '饰品提取-面板行未上移')
_MOVED_FRAME = ('挑战副本', '饰品提取-面板行上移')

_POWER_POPUP_TITLE = ('挑战副本', '开拓力弹框-标题')
_WORLD_ICON = ('大世界', '角色图标')
_BTN_EXIT = ('战斗画面', '退出关卡按钮')
_FIGHT_SCENE: set[tuple[str, str]] = {_WORLD_ICON, _BTN_EXIT}
"""战斗链收尾(处理战斗结果→等待退出)需要的区域命中。"""

_MISSION_POWER = 10
"""MagicMock 副本的单次开拓力消耗"""


class _WatchedOe(WatchdogOperationMixin, ChallengeOrnamentExtraction):
    """带看门狗 + 免游戏窗口检查(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx, mission, run_times: int = 1, **kwargs) -> None:
        ChallengeOrnamentExtraction.__init__(
            self, ctx, mission=mission, run_times=run_times, diff=0,
            file_num=0, team_name='', support_character='', **kwargs)
        self.need_check_game_win = False


@pytest.fixture()
def fixture_controller(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> FixtureController:
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    return ctrl


def _require_frames(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run(test_context: SrTestContext, op: ChallengeOrnamentExtraction):
    """跑完整 op,返回运行结果。"""
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _stub_screen_utils(monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
                       scenes: dict[int, set[tuple[str, str]]]) -> list[tuple[str, str]]:
    """桩 operation 模块的 screen_utils:find_area 按 (phase_idx, 画面, 区域) 查表
    (识别轮次由点击推进的 phase 界定),find_and_click 一律点区域中心成功并记录。
    """
    clicks: list[tuple[str, str]] = []

    def fake_find_area(ctx, screen, screen_name: str, area_name: str, **kwargs):
        scene = scenes.get(ctrl.phase_idx, set())
        return (FindAreaResultEnum.TRUE if (screen_name, area_name) in scene
                else FindAreaResultEnum.FALSE)

    def fake_find_and_click(ctx, screen, screen_name: str, area_name: str, **kwargs):
        clicks.append((screen_name, area_name))
        area = ctx.screen_loader.get_area(screen_name, area_name)
        ctx.controller.click(area.center)
        return OcrClickResultEnum.OCR_CLICK_SUCCESS

    monkeypatch.setattr(operation_module, 'screen_utils',
                        SimpleNamespace(find_area=fake_find_area,
                                        find_and_click_area=fake_find_and_click))
    return clicks


def _stub_sub_ops(monkeypatch: pytest.MonkeyPatch,
                  restore_status: str | None = None) -> MagicMock:
    """桩全部子 op:传送/选存档/支援/选次数/调开关/走位/开战照常成功,
    等待战斗结果回战斗成功;补充单元桩返回 restore_status,返回其 MagicMock 供断言。"""
    ok = OperationResult(success=True)
    monkeypatch.setattr(oe_module, 'GuideTransport', MagicMock(return_value=_stub_op(ok)))
    monkeypatch.setattr(oe_module, 'ChooseOeFile', MagicMock(return_value=_stub_op(ok)))
    monkeypatch.setattr(oe_module, 'ChooseOeSupport', MagicMock(return_value=_stub_op(ok)))
    monkeypatch.setattr(oe_module, 'ChooseChallengeTimes', MagicMock(return_value=_stub_op(ok)))
    monkeypatch.setattr(oe_module, 'SetQuickRestoreSwitch', MagicMock(return_value=_stub_op(ok)))
    monkeypatch.setattr(oe_module, 'SimUniMoveToEnemyByMiniMap',
                        MagicMock(return_value=_stub_op(ok)))
    monkeypatch.setattr(oe_module, 'StartFightForElite', MagicMock(return_value=_stub_op(ok)))
    battle_ok = OperationResult(success=True,
                                status=battle_screen_state.ScreenState.BATTLE_SUCCESS.value)
    monkeypatch.setattr(oe_module, 'WaitBattleResult', MagicMock(return_value=_stub_op(battle_ok)))
    # 节点按 RestoreTrailblazePower.STATUS_* 类常量做状态分流,裸桩会读成自动属性,把常量赋回桩
    restore_cls = MagicMock()
    for name in ('STATUS_RESTORED_TEAM', 'STATUS_RESTORED_PANEL',
                 'STATUS_RESTORED_FIGHTING', 'STATUS_CANNOT_RESTORE'):
        setattr(restore_cls, name, getattr(RestoreTrailblazePower, name))
    restore_cls.return_value = _stub_op(OperationResult(success=True, status=restore_status))
    monkeypatch.setattr(oe_module, 'RestoreTrailblazePower', restore_cls)
    return restore_cls


def _stub_op(result: OperationResult):
    stub = MagicMock()
    stub.execute.return_value = result
    return stub


def _stub_read_bar(monkeypatch: pytest.MonkeyPatch, immersifier: int | None) -> None:
    """桩顶栏读数:immersifier 传 None 表示沉浸器读不到。"""
    def fake(ctx, screen, screen_name: str, ticket_leading: bool = False) -> ResourceBarReadings:
        return ResourceBarReadings(power=_MISSION_POWER, immersifier=immersifier)
    monkeypatch.setattr(oe_module, 'read_resource_bar', fake)


def _make_mission() -> MagicMock:
    mission = MagicMock(spec=GuideMission)
    mission.power = _MISSION_POWER
    return mission


def test_choose_times_called_for_single_run_and_default_quick_restore(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """quick_restore 缺省为真并传给调开关单元;只要 1 次也调了「选次数」操作单元
    (total_times=1、mission_type='饰品提取'),之后照常点挑战开打、打满次数成功结束。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME, 'exit': ('on_action',)},
                                   {'frame': _PANEL_FRAME}])
    _stub_screen_utils(monkeypatch, fixture_controller, {1: _FIGHT_SCENE})
    _stub_sub_ops(monkeypatch, restore_status=RestoreTrailblazePower.STATUS_RESTORED_FIGHTING)
    _stub_read_bar(monkeypatch, immersifier=0)
    switch_cls = MagicMock(return_value=_stub_op(OperationResult(success=True)))
    monkeypatch.setattr(oe_module, 'SetQuickRestoreSwitch', switch_cls)
    choose_cls = MagicMock(return_value=_stub_op(OperationResult(success=True)))
    monkeypatch.setattr(oe_module, 'ChooseChallengeTimes', choose_cls)

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1)
    assert op.quick_restore is True
    result = _run(test_context, op)

    assert result.success
    switch_cls.assert_called_once()
    assert switch_cls.call_args.kwargs['turn_on'] is True
    choose_cls.assert_called_once()
    assert choose_cls.call_args.kwargs['total_times'] == 1
    assert choose_cls.call_args.kwargs['mission_type'] == '饰品提取'


def test_switch_adjust_failure_fails_dispatch(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """调开关单元失败:这一轮按失败结束,失败文字带单元的状态,不再点挑战、不调选次数。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME}])
    clicks = _stub_screen_utils(monkeypatch, fixture_controller, {})
    _stub_sub_ops(monkeypatch)
    switch_cls = MagicMock(return_value=_stub_op(
        OperationResult(success=False, status='开关调不动')))
    monkeypatch.setattr(oe_module, 'SetQuickRestoreSwitch', switch_cls)

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1,
                    quick_restore=False)
    result = _run(test_context, op)

    assert not result.success
    assert result.status == '游戏开关调不成：开关调不动'
    assert switch_cls.call_args.kwargs['turn_on'] is False
    assert oe_module.ChooseChallengeTimes.call_count == 0
    assert clicks == []


def test_popup_without_allow_ends_power_insufficient(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """不允许补充(缺省)时探到开拓力弹框:点取消后按「开拓力不足」成功结束,
    补充单元不被调。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME, 'exit': ('on_action',)},
                                   {'frame': _PANEL_FRAME}])
    clicks = _stub_screen_utils(monkeypatch, fixture_controller,
                                {1: {_POWER_POPUP_TITLE}})
    restore_cls = _stub_sub_ops(monkeypatch)

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1)
    result = _run(test_context, op)

    assert result.success
    assert result.status == ChallengeOrnamentExtraction.STATUS_POWER_INSUFFICIENT
    restore_cls.assert_not_called()
    assert ('挑战副本', '开拓力弹框-取消') in clicks
    assert ('饰品提取', '按钮-开始挑战') in clicks


def test_restore_then_fighting_continues_battle_chain(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """允许补充且补上、画面已开打:缺口扣掉沉浸器能覆盖的部分,补充单元带
    「已补充-已开打」回来后直接接向红点移动,战斗链走到成功结束。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME, 'exit': ('on_action',)},
                                   {'frame': _PANEL_FRAME}])
    _stub_screen_utils(monkeypatch, fixture_controller,
                       {1: _FIGHT_SCENE | {_POWER_POPUP_TITLE}})
    restore_cls = _stub_sub_ops(
        monkeypatch, restore_status=RestoreTrailblazePower.STATUS_RESTORED_FIGHTING)
    _stub_read_bar(monkeypatch, immersifier=1)
    move_cls = oe_module.SimUniMoveToEnemyByMiniMap

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1,
                    allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)

    assert result.success
    assert restore_cls.call_args.kwargs['cost'] == 0
    assert restore_cls.call_args.kwargs['allow_reserve'] is True
    assert restore_cls.call_args.kwargs['allow_fuel'] is True
    assert move_cls.call_count == 1


def test_immersifier_unreadable_full_gap_on_power(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """顶栏读不到沉浸器:缺口按全用开拓力算(单次 × 次数),缺口只会估大。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME, 'exit': ('on_action',)},
                                   {'frame': _PANEL_FRAME}])
    _stub_screen_utils(monkeypatch, fixture_controller,
                       {1: _FIGHT_SCENE | {_POWER_POPUP_TITLE}})
    restore_cls = _stub_sub_ops(
        monkeypatch, restore_status=RestoreTrailblazePower.STATUS_RESTORED_FIGHTING)
    _stub_read_bar(monkeypatch, immersifier=None)

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1,
                    allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)

    assert result.success
    assert restore_cls.call_args.kwargs['cost'] == _MISSION_POWER * 1


def test_restore_to_panel_reclicks_challenge(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """补充后落回面板:带「要重新开始挑战」回「点击挑战」再点一次,
    第二次等待副本加载无弹窗,照常开打打满次数成功结束。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME, 'exit': ('on_action',)},
                                   {'frame': _PANEL_FRAME, 'exit': ('on_action',)},
                                   {'frame': _PANEL_FRAME}])
    scenes = {1: {_POWER_POPUP_TITLE}, 2: _FIGHT_SCENE}
    clicks = _stub_screen_utils(monkeypatch, fixture_controller, scenes)
    restore_cls = _stub_sub_ops(
        monkeypatch, restore_status=RestoreTrailblazePower.STATUS_RESTORED_PANEL)
    _stub_read_bar(monkeypatch, immersifier=0)
    move_cls = oe_module.SimUniMoveToEnemyByMiniMap

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1,
                    allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)

    assert result.success
    assert restore_cls.call_count == 1
    assert move_cls.call_count == 1
    challenge_clicks = [c for c in clicks if c == ('饰品提取', '按钮-开始挑战')]
    assert len(challenge_clicks) == 2


def test_restore_cannot_restore_ends_power_insufficient(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """补不了:按「开拓力不足」就地结束,不走战斗路,挑战只点过一次。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME, 'exit': ('on_action',)},
                                   {'frame': _PANEL_FRAME}])
    clicks = _stub_screen_utils(monkeypatch, fixture_controller,
                                {1: {_POWER_POPUP_TITLE}})
    restore_cls = _stub_sub_ops(
        monkeypatch, restore_status=RestoreTrailblazePower.STATUS_CANNOT_RESTORE)
    _stub_read_bar(monkeypatch, immersifier=0)
    move_cls = oe_module.SimUniMoveToEnemyByMiniMap

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1,
                    allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)

    assert result.success
    assert result.status == ChallengeOrnamentExtraction.STATUS_POWER_INSUFFICIENT
    assert restore_cls.call_count == 1
    assert move_cls.call_count == 0
    challenge_clicks = [c for c in clicks if c == ('饰品提取', '按钮-开始挑战')]
    assert len(challenge_clicks) == 1


@pytest.mark.parametrize('state', ['饰品提取-面板行上移', '饰品提取-面板行未上移'])
def test_oe_challenge_panel_recognized_as_challenge_screen(
    test_context: SrTestContext, state: str,
) -> None:
    """饰品提取的挑战面板(挪了、没挪)经框架画面判定认成「挑战副本」
    ——调开关单元的入口判定靠它(真实识别,不用剧本)。"""
    if not test_context.has_screen('挑战副本', state):
        pytest.skip(f'存档截图缺失:screens/挑战副本/{state}.webp')
    img = test_context.load_screen('挑战副本', state)
    assert screen_utils.get_match_screen_name(test_context, img) == '挑战副本'
