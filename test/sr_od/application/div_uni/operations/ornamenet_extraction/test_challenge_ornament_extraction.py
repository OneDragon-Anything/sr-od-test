"""ChallengeOrnamentExtraction 接调开关与弹窗取消的剧本测试。

锁的设计约定(出处 = src/sr_od/application/div_uni/operations/ornamenet_extraction.py 的
类型文档与节点实现):
- 进面板先调游戏的「快捷补充开拓力」开关(quick_restore 缺省为真并传给单元),
  单元失败这一轮按失败结束,后续节点一概不走;
- 「选择挑战次数」每次都调「选次数」操作单元,只要 1 次也一样
  (开关调成关时面板上的数大于够打的次数,不点挑战会被弹窗拦下);
- 「等待副本加载」探到开拓力弹框:点取消、确认窗口真的消失了,才按「开拓力不足」就地结束
  (应用层换下一个计划),不再在没有副本的画面上接着跑;连点 3 次取消窗口还在就按失败结束;
- 饰品提取的挑战面板(挪了、没挪)经框架画面判定认成「挑战副本」
  ——调开关单元的入口判定靠它(真实识别,不用剧本)。

流程素材 = screens/挑战副本/饰品提取-面板行*.webp;
开拓力弹框在面板上的帧测试仓没有,等待副本加载的区域命中由 screen_utils 桩按
识别轮次脚本控制(关窗小函数 close_popup 用的两个识别函数一并桩掉,走同一张表);
战斗链各子 op 全部打桩,锁的是节点图路由与参数传导。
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
from sr_od.operations import sr_operation as sr_operation_module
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
    # close_popup 直接调 sr_operation 模块里的两个识别函数,不走上面那份 screen_utils
    monkeypatch.setattr(sr_operation_module, 'find_area', fake_find_area)
    monkeypatch.setattr(sr_operation_module, 'find_and_click_area', fake_find_and_click)
    return clicks


def _stub_sub_ops(monkeypatch: pytest.MonkeyPatch) -> None:
    """桩全部子 op:传送/选存档/支援/选次数/调开关/走位/开战照常成功,
    等待战斗结果回战斗成功。"""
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


def _stub_op(result: OperationResult):
    stub = MagicMock()
    stub.execute.return_value = result
    return stub


def _make_mission() -> MagicMock:
    mission = MagicMock(spec=GuideMission)
    mission.power = _MISSION_POWER
    return mission


def test_skip_transport_starts_at_panel(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """skip_transport=True 时不跑 GuideTransport,「传送」节点直接成功,
    接着走到「调快捷补充开关」(起点已在位面饰品提取面板的路径)。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME}])
    _stub_screen_utils(monkeypatch, fixture_controller, {})
    _stub_sub_ops(monkeypatch)
    switch_cls = MagicMock(return_value=_stub_op(OperationResult(success=False, status='不在面板')))
    monkeypatch.setattr(oe_module, 'SetQuickRestoreSwitch', switch_cls)

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1,
                    skip_transport=True)
    result = _run(test_context, op)

    assert oe_module.GuideTransport.call_count == 0
    # 直接走到调开关:开关单元被调用(这里桩成失败,flow 在此处止步即可证明走到了)
    assert switch_cls.call_count == 1
    assert not result.success
    assert result.status == '游戏开关调不成：不在面板'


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
    _stub_sub_ops(monkeypatch)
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


def test_popup_ends_power_insufficient(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """探到开拓力弹框:点取消、窗口消失后按「开拓力不足」成功结束(应用层换下一个计划)。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _PANEL_FRAME, 'exit': ('on_action',)},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '挑战副本', '开拓力弹框-取消')},
        {'frame': _PANEL_FRAME},
    ])
    clicks = _stub_screen_utils(monkeypatch, fixture_controller,
                                {1: {_POWER_POPUP_TITLE}})
    _stub_sub_ops(monkeypatch)

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1)
    result = _run(test_context, op)

    assert result.success
    assert result.status == ChallengeOrnamentExtraction.STATUS_POWER_INSUFFICIENT
    assert ('挑战副本', '开拓力弹框-取消') in clicks
    assert ('饰品提取', '按钮-开始挑战') in clicks


def test_popup_cancel_not_closed_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点了取消窗口还在:连点 3 次仍不消失按失败结束,不按「开拓力不足」成功返回。"""
    _require_frames(test_context, [_PANEL_FRAME])
    fixture_controller.set_phases([{'frame': _PANEL_FRAME, 'exit': ('on_action',)},
                                   {'frame': _PANEL_FRAME}])
    clicks = _stub_screen_utils(monkeypatch, fixture_controller,
                                {1: {_POWER_POPUP_TITLE}})
    _stub_sub_ops(monkeypatch)

    op = _WatchedOe(test_context, mission=_make_mission(), run_times=1)
    result = _run(test_context, op)

    assert not result.success
    assert '关不掉' in result.status
    assert clicks.count(('挑战副本', '开拓力弹框-取消')) == 3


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
