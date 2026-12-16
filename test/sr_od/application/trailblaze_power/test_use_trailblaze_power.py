"""UseTrailblazePower 副本路线分流的剧本测试(调开关、券刷、弹窗取消三条路接入后)。

锁设计约定(src/sr_od/application/trailblaze_power/use_trailblaze_power.py 节点图):
- 进面板先调游戏的「快捷补充开拓力」开关(含培养目标,实机核过它的面板就是普通挑战副本面板、有这个开关),调不成就不打;调不成这一轮失败,不点「挑战」也不回大世界收尾;
- 开了快速刷取先券刷:全完成去完成后退出;没刷够(七个「没刷」状态都在单元成功里)
  接回战斗路;点了确认以后出错先回大世界、再带着 sweep_error 按失败结束;
- 券刷单元拿到的是 quick_restore(开关档位)原样传导;
- 「选择次数」只要 1 次也调「选次数」操作单元和面板对数(面板上的数可能留着上次的值);
- 游戏开关关着时点「挑战」弹「开拓力补充」窗:清零记账、点弹窗上的「开拓力弹框-取消」,
  窗口真的消失才带状态「开拓力弹框-取消」去完成后退出,不进战斗;
  连点 3 次取消窗口还在,按「开拓力补充弹窗关不掉」失败返回(照这个节点既有的兜底去完成后退出);
- 「再来一次」后的弹窗同样处理,取消后去完成后退出,不回等待战斗结果重复记账。
游戏事实:快捷补充开拓力是全局、会记住的开关,关着时开拓力不够点挑战游戏弹窗拦截。
剧本素材 = sr-od-test/screens/ 的存档帧(开拓力补充弹窗/默认 实机帧)。
"""

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.trailblaze_power import use_trailblaze_power as use_tp_module
from sr_od.application.trailblaze_power.use_trailblaze_power import UseTrailblazePower
from sr_od.interastral_peace_guide.guide_def import (
    GuideCategory,
    GuideMission,
    GuideTab,
)
from sr_od.operations.challenge.quick_sweep_by_ticket import QuickSweepByTicket

_PANEL = ('挑战副本', '拟造花萼-金-面板行未上移')
_POPUP = ('开拓力补充弹窗', '默认')
_BATTLE = ('战斗画面', '战斗中')
_SUCCESS = ('战斗画面', '挑战成功')
_WORLD = ('大世界', '普通')

_CANCEL_RECT = (590, 707, 905, 755)
"""「开拓力补充」弹窗的取消按钮区,断言取消按钮的点击落点用"""

# 战斗打完一场退出的完整剧本:面板点挑战 → 确认无弹窗重试耗尽 → 编队两桩 → 开始挑战
# 点击推进 → 战斗轮询到结算 → 点退出关卡 → 大世界
_BATTLE_EXIT_PHASES = [
    {'frame': _PANEL, 'exit': ('on_click_in', '挑战副本', '挑战按钮')},
    {'frame': _PANEL, 'exit': ('on_click_in', '挑战副本', '开始挑战按钮')},
    {'frame': _BATTLE, 'exit': ('on_polls', 6)},
    {'frame': _SUCCESS, 'exit': ('on_click_in', '战斗画面', '退出关卡按钮')},
    {'frame': _WORLD},
]

# 打完一场点「再来一次」的剧本前半段
_AGAIN_BASE_PHASES = _BATTLE_EXIT_PHASES[:3] + [
    {'frame': _SUCCESS, 'exit': ('on_click_in', '战斗画面', '再来一次按钮')},
]


def _make_mission(cate_cn: str = '拟造花萼（赤）') -> GuideMission:
    """最小关卡对象(op 构造只用到分类/名字/体力)。"""
    cate = GuideCategory(GuideTab('生存索引'), cate_cn)
    return GuideMission(cate, '虚无之蕾', power=10)


class _WatchedUseTP(WatchdogOperationMixin, UseTrailblazePower):
    """流程测试用 op:轮次超限自动停,免游戏窗口检查。"""

    watchdog_max_rounds: int = 300

    def __init__(self, ctx: SrTestContext, mission: GuideMission, *,
                 plan_times: int, on_battle_success=None,
                 use_fast_ticket: bool = False, quick_restore: bool = True) -> None:
        UseTrailblazePower.__init__(self, ctx, mission, team_num=1, plan_times=plan_times,
                                    on_battle_success=on_battle_success,
                                    use_fast_ticket=use_fast_ticket,
                                    quick_restore=quick_restore)
        self.need_check_game_win = False


def _stub_op_click(screen_name: str, area_name: str):
    """子 op 桩:execute 时点击指定 area 中心(驱动 fixture 帧推进)后返回成功。"""

    class _StubOp:
        def __init__(self, ctx, *args, **kwargs):
            self._ctx = ctx

        def execute(self):
            area = self._ctx.screen_loader.get_area(screen_name, area_name)
            self._ctx.controller.click(area.rect.center)
            return SimpleNamespace(success=True, status='成功', data=None)

    return _StubOp


def _noop_op_stub():
    """子 op 桩:execute 直接返回成功,不点击。"""

    class _StubOp:
        def __init__(self, ctx, *args, **kwargs):
            pass

        def execute(self):
            return SimpleNamespace(success=True, status='成功', data=None)

    return _StubOp


def _install_flow_stubs(monkeypatch: pytest.MonkeyPatch) -> None:
    """桩掉导航/编队子 op,保留点击(驱动 fixture 帧推进)。"""
    monkeypatch.setattr(use_tp_module, 'GuideTransport',
                        _stub_op_click('挑战副本', '标题-拟造花萼'))
    monkeypatch.setattr(use_tp_module, 'ChooseChallengeTimes', _noop_op_stub())
    monkeypatch.setattr(use_tp_module, 'ClickChallenge', _stub_op_click('挑战副本', '挑战按钮'))
    monkeypatch.setattr(use_tp_module, 'ChooseTeam', _noop_op_stub())
    monkeypatch.setattr(use_tp_module, 'ClickStartChallenge',
                        _stub_op_click('挑战副本', '开始挑战按钮'))
    monkeypatch.setattr(use_tp_module, 'BackToNormalWorldPlus', _noop_op_stub())


def _install_back_stub(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """回大世界桩,记录被构造执行几次(「先回大世界再失败」的断言用)。"""
    calls: list[int] = []

    class _StubBack:
        def __init__(self, ctx, *args, **kwargs):
            pass

        def execute(self):
            calls.append(1)
            return SimpleNamespace(success=True, status='成功', data=None)

    monkeypatch.setattr(use_tp_module, 'BackToNormalWorldPlus', _StubBack)
    return calls


def _install_switch_stub(monkeypatch: pytest.MonkeyPatch,
                         success: bool = True, status: str = '已调好') -> dict:
    """调开关单元桩:记录构造参数,execute 按给定结果返回。"""
    captured: dict = {}

    class _StubSwitch:
        def __init__(self, ctx, turn_on: bool):
            captured['turn_on'] = turn_on

        def execute(self):
            return SimpleNamespace(success=success, status=status, data=None)

    monkeypatch.setattr(use_tp_module, 'SetQuickRestoreSwitch', _StubSwitch)
    return captured


def _install_sweep_stub(monkeypatch: pytest.MonkeyPatch, *,
                        times_swept: int = 0,
                        status: str = QuickSweepByTicket.STATUS_FINISHED,
                        fail: bool = False) -> dict:
    """券刷单元桩:记录构造参数;刷成时照真单元的口径先调记账回调再返回。"""
    captured: dict = {}

    class _StubSweep:
        def __init__(self, ctx, unit_power: int, max_times: int, quick_restore: bool,
                     on_sweep_success=None):
            captured.update(unit_power=unit_power, max_times=max_times,
                            quick_restore=quick_restore, on_sweep_success=on_sweep_success)

        def execute(self):
            if fail:
                return SimpleNamespace(success=False, status=status, data=None)
            if times_swept > 0 and captured['on_sweep_success'] is not None:
                # 券数按每刷 1 次用 2 张给,只作记账断言的区分用
                captured['on_sweep_success'](times_swept, times_swept * captured['unit_power'],
                                             times_swept * 2)
            return SimpleNamespace(success=True, status=status,
                                   data={'times': times_swept, 'tickets_left': None})

    monkeypatch.setattr(use_tp_module, 'QuickSweepByTicket', _StubSweep)
    return captured


def _install_choose_times_stub(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, str]]:
    """「选次数」操作单元桩:记录每次构造的 (total_times, mission_type)。"""
    constructed: list[tuple[int, str]] = []

    class _StubChoose:
        def __init__(self, ctx, total_times: int, mission_type: str):
            constructed.append((total_times, mission_type))

        def execute(self):
            return SimpleNamespace(success=True, status='成功', data=None)

    monkeypatch.setattr(use_tp_module, 'ChooseChallengeTimes', _StubChoose)
    return constructed


def _run_flow(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
              op: UseTrailblazePower, phases: list[dict]):
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases(phases)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)
    return ctrl, result


def _require_frames(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _clicks_in_rect(ctrl: FixtureController, rect: tuple[int, int, int, int]) -> int:
    x1, y1, x2, y2 = rect
    return sum(1 for p in ctrl.recorded_clicks if x1 <= p.x <= x2 and y1 <= p.y <= y2)


class TestSwitchNode:
    """「调快捷补充开关」节点的分流。"""

    def _make_op(self, test_context: SrTestContext, cate_cn: str = '拟造花萼（赤）',
                 quick_restore: bool = True) -> UseTrailblazePower:
        return UseTrailblazePower(test_context, _make_mission(cate_cn), team_num=1,
                                  plan_times=1, quick_restore=quick_restore)

    def test_success_routes_on_and_default_passes_turn_on(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """开关单元成功 → 节点带「已调好」往下走;quick_restore 缺省传给单元的是调成开。"""
        captured = _install_switch_stub(monkeypatch)
        op = self._make_op(test_context)

        result = op._adjust_quick_restore_switch()

        assert result.is_success
        assert result.status == '已调好'
        assert captured['turn_on'] is True

    def test_unit_fail_round_fails(self, test_context: SrTestContext,
                                   monkeypatch: pytest.MonkeyPatch) -> None:
        """开关单元失败 → 节点失败,状态带上单元的失败状态。"""
        _install_switch_stub(monkeypatch, success=False, status='不在挑战副本面板')
        op = self._make_op(test_context)

        result = op._adjust_quick_restore_switch()

        assert not result.is_success
        assert result.status == '游戏开关调不成：不在挑战副本面板'

    def test_goal_adjusts_when_turn_on(self, test_context: SrTestContext,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
        """培养目标要调成开(缺省) → 照常调单元(它的面板就是普通挑战副本面板,有这个开关)。"""
        captured = _install_switch_stub(monkeypatch)
        op = self._make_op(test_context, cate_cn='培养目标')

        result = op._adjust_quick_restore_switch()

        assert result.is_success
        assert result.status == '已调好'
        assert captured['turn_on'] is True

    def test_goal_adjusts_when_turn_off(self, test_context: SrTestContext,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
        """培养目标要调成关 → 照常调单元。"""
        captured = _install_switch_stub(monkeypatch)
        op = self._make_op(test_context, cate_cn='培养目标', quick_restore=False)

        result = op._adjust_quick_restore_switch()

        assert result.is_success
        assert result.status == '已调好'
        assert captured['turn_on'] is False


class TestSwitchFailFlow:
    """调开关不成的整轮行为(剧本)。"""

    @pytest.mark.parametrize('cate_cn, quick_restore', [
        ('拟造花萼（赤）', True),
        ('培养目标', True),
    ])
    def test_switch_fail_stops_before_challenge(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            cate_cn: str, quick_restore: bool) -> None:
        """调开关不成(普通副本 / 培养目标) → 这一轮失败:不点挑战、不回大世界。"""
        _install_switch_stub(monkeypatch, success=False, status='不在挑战副本面板')
        _install_flow_stubs(monkeypatch)
        back_calls = _install_back_stub(monkeypatch)
        op = _WatchedUseTP(test_context, _make_mission(cate_cn), plan_times=1,
                           quick_restore=quick_restore)

        ctrl, result = _run_flow(test_context, monkeypatch, op, [{'frame': _PANEL}])

        assert not result.success
        assert result.status == '游戏开关调不成：不在挑战副本面板'
        assert back_calls == []
        assert not ctrl.click_hit_area('挑战副本', '挑战按钮')


class TestSweepRouting:
    """券刷路的三种结局。"""

    def test_sweep_all_done_completes(self, test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
        """券刷全完成 → 完成后退出;记账走战斗同款回调,不进战斗。"""
        _install_flow_stubs(monkeypatch)
        switch_captured = _install_switch_stub(monkeypatch)
        sweep_captured = _install_sweep_stub(monkeypatch, times_swept=2)
        back_calls = _install_back_stub(monkeypatch)
        calls: list[tuple[int, int]] = []
        op = _WatchedUseTP(test_context, _make_mission(), plan_times=2,
                           on_battle_success=lambda t, p: calls.append((t, p)),
                           use_fast_ticket=True)

        ctrl, result = _run_flow(test_context, monkeypatch, op, [{'frame': _PANEL}])

        assert result.success, f'status={result.status};phase={ctrl.phase_idx}'
        assert switch_captured['turn_on'] is True
        assert sweep_captured['quick_restore'] is True  # 开关档位原样传给券刷单元
        assert sweep_captured['max_times'] == 2
        assert sweep_captured['unit_power'] == 10
        assert op.finish_times == 2
        assert op.tickets_used == 4  # 桩按每刷 1 次用 2 张券记账
        assert calls == [(2, 20)]
        assert back_calls == [1]
        assert not ctrl.click_hit_area('挑战副本', '挑战按钮')

    def test_sweep_partial_then_battle(self, test_context: SrTestContext,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
        """券刷刷了一部分 → 接回战斗路打完剩下的次数。"""
        _install_flow_stubs(monkeypatch)
        _install_switch_stub(monkeypatch)
        _install_sweep_stub(monkeypatch, times_swept=1)
        calls: list[tuple[int, int]] = []
        op = _WatchedUseTP(test_context, _make_mission(), plan_times=2,
                           on_battle_success=lambda t, p: calls.append((t, p)),
                           use_fast_ticket=True)

        ctrl, result = _run_flow(test_context, monkeypatch, op, _BATTLE_EXIT_PHASES)

        assert result.success, f'status={result.status};phase={ctrl.phase_idx}'
        assert op.finish_times == 2
        assert calls == [(1, 10), (1, 10)]  # 券刷一场 + 战斗一场

    @pytest.mark.parametrize('no_sweep_status', [
        QuickSweepByTicket.STATUS_NO_TICKETS,
        QuickSweepByTicket.STATUS_POWER_SHORT,
        QuickSweepByTicket.STATUS_NOT_SUPPORTED,
        QuickSweepByTicket.STATUS_DIALOG_NOT_OPEN,
        QuickSweepByTicket.STATUS_UNREADABLE,
        QuickSweepByTicket.STATUS_TIMES_NOT_SET,
        QuickSweepByTicket.STATUS_CONFIRM_NOT_CLICKED,
    ])
    def test_no_sweep_status_falls_back_to_battle(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            no_sweep_status: str) -> None:
        """券刷七个「没刷」状态都在单元成功里 → 刷完分流按「还有次数」接回战斗路。"""
        _install_sweep_stub(monkeypatch, times_swept=0, status=no_sweep_status)
        op = UseTrailblazePower(test_context, _make_mission(), team_num=1,
                                plan_times=2, use_fast_ticket=True)

        sweep_result = op._quick_sweep()
        dispatch_result = op._dispatch_after_sweep()

        assert sweep_result.is_success
        assert dispatch_result.is_success
        assert dispatch_result.status == '还有次数'

    def test_sweep_fail_back_to_world_then_fail(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """券刷点了确认以后出错 → 先回大世界,再带着 sweep_error 按失败结束。"""
        _install_flow_stubs(monkeypatch)
        _install_switch_stub(monkeypatch)
        _install_sweep_stub(monkeypatch, status='确认三次都没生效', fail=True)
        back_calls = _install_back_stub(monkeypatch)
        calls: list[tuple[int, int]] = []
        op = _WatchedUseTP(test_context, _make_mission(), plan_times=1,
                           on_battle_success=lambda t, p: calls.append((t, p)),
                           use_fast_ticket=True)

        ctrl, result = _run_flow(test_context, monkeypatch, op, [{'frame': _PANEL}])

        assert not result.success
        assert result.status == '快速刷取出错：确认三次都没生效'
        assert op.sweep_error == '快速刷取出错：确认三次都没生效'
        assert back_calls == [1]
        assert calls == []
        assert not ctrl.click_hit_area('挑战副本', '挑战按钮')


class TestDecideAndChooseTimes:
    """「判断走不走券」与「选择次数」每次都对数。"""

    def test_choose_times_called_even_for_one_time(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """只要 1 次也调「选次数」操作单元,和面板对数。"""
        constructed = _install_choose_times_stub(monkeypatch)
        op = UseTrailblazePower(test_context, _make_mission(), team_num=1, plan_times=1)

        result = op._before_click_challenge()

        assert result.is_success
        assert constructed == [(1, '其他')]

    def test_cultivation_goal_never_sweeps(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """培养目标即使开了快速刷取也不走券。"""
        _install_sweep_stub(monkeypatch, times_swept=1)
        op = UseTrailblazePower(test_context, _make_mission('培养目标'), team_num=1,
                                plan_times=1, use_fast_ticket=True)

        result = op._decide_use_fast_ticket()

        assert result.is_success
        assert result.status == '不走券'

    def test_fast_ticket_off_never_sweeps(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """use_fast_ticket 为假时不走券。"""
        op = UseTrailblazePower(test_context, _make_mission(), team_num=1, plan_times=1)

        result = op._decide_use_fast_ticket()

        assert result.is_success
        assert result.status == '不走券'


class TestConfirmPopupBranch:
    """两个「确认」节点探到「开拓力补充」弹窗时的处理。"""

    def _install_popup_found(self, monkeypatch: pytest.MonkeyPatch,
                             op: UseTrailblazePower) -> list[str]:
        """桩掉弹窗识别(恒命中)与关窗(记录点的取消、恒算关掉),返回点击记录。"""
        clicked: list[str] = []

        def _fake_find(screen, screen_name, area_name, **kwargs):
            return SimpleNamespace(is_success=True)

        def _fake_close_popup(screen_name, title_area, cancel_area):
            clicked.append(cancel_area)
            return True

        monkeypatch.setattr(op, 'round_by_find_area', _fake_find)
        monkeypatch.setattr(op, 'close_popup', _fake_close_popup)
        return clicked

    @pytest.mark.parametrize('confirm_method', ['confirm_after_click_challenge',
                                                'confirm_after_challenge_again'])
    def test_popup_cancels_and_clears_account(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            confirm_method: str) -> None:
        """弹窗在时:清零记账、点取消、状态「开拓力弹框-取消」。"""
        calls: list[tuple[int, int]] = []
        op = UseTrailblazePower(test_context, _make_mission(), team_num=1, plan_times=1,
                                on_battle_success=lambda t, p: calls.append((t, p)))
        clicked = self._install_popup_found(monkeypatch, op)

        result = getattr(op, confirm_method)()

        assert result.is_success
        assert result.status == '开拓力弹框-取消'
        assert calls == [(0, 200)]
        assert clicked == ['开拓力弹框-取消']

    def test_cancel_statuses_route_to_finish(self, test_context: SrTestContext) -> None:
        """两条取消路径都通「完成后退出」。"""
        op = UseTrailblazePower(test_context, _make_mission(), team_num=1, plan_times=1)
        op._init_network()
        for from_node in ('点击挑战后确认', '再来一次后确认'):
            edges = [e for e in op._node_edges_map.get(from_node, [])
                     if e.success and e.status == '开拓力弹框-取消']
            assert len(edges) == 1, f'{from_node} 应有且仅有一条「开拓力弹框-取消」的边'
            assert edges[0].node_to.cn == '完成后退出'


class TestPopupCancelFlow:
    """游戏开关关着、点「挑战」弹「开拓力补充」窗时的取消路(剧本)。"""

    def test_popup_cancel_goes_to_finish_with_zero_account(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """弹窗拦下:清零记账、点弹窗上的取消、去完成后退出,不进战斗、不再点挑战。"""
        _require_frames(test_context, [_PANEL, _POPUP, _WORLD])
        _install_flow_stubs(monkeypatch)
        _install_switch_stub(monkeypatch)
        back_calls = _install_back_stub(monkeypatch)
        calls: list[tuple[int, int]] = []
        op = _WatchedUseTP(test_context, _make_mission(), plan_times=1,
                           on_battle_success=lambda t, p: calls.append((t, p)),
                           quick_restore=False)
        phases = [
            {'frame': _PANEL, 'exit': ('on_click_in', '挑战副本', '挑战按钮')},
            {'frame': _POPUP, 'exit': ('on_click_in', '挑战副本', '开拓力弹框-取消')},
            {'frame': _WORLD},
        ]

        ctrl, result = _run_flow(test_context, monkeypatch, op, phases)

        assert result.success, f'status={result.status};phase={ctrl.phase_idx}'
        assert calls == [(0, 200)]
        assert back_calls == [1]
        assert ctrl.click_hit_area('挑战副本', '开拓力弹框-取消')
        # 取消是最后一次点击:点完取消没有再点挑战推进战斗(开始挑战按钮区与挑战按钮区重叠,
        # 不能用「没点到开始挑战」做断言)
        assert len(ctrl.recorded_clicks) >= 1
        last = ctrl.recorded_clicks[-1]
        x1, y1, x2, y2 = _CANCEL_RECT
        assert x1 <= last.x <= x2 and y1 <= last.y <= y2

    def test_again_popup_cancel_no_double_accounting(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """再来一次后弹窗拦下:取消后去完成后退出,刚打完的一场不重复记账。

        plan 48 / 上限 24:第一场记 24 次后还差,点「再来一次」;这是真实节点图里
        能走到「再来一次」的构造(plan 等于两倍单场上限)。
        """
        _require_frames(test_context, [_PANEL, _POPUP, _BATTLE, _SUCCESS, _WORLD])
        _install_flow_stubs(monkeypatch)
        _install_switch_stub(monkeypatch)
        back_calls = _install_back_stub(monkeypatch)
        calls: list[tuple[int, int]] = []
        op = _WatchedUseTP(test_context, _make_mission(), plan_times=48,
                           on_battle_success=lambda t, p: calls.append((t, p)))
        phases = _AGAIN_BASE_PHASES + [
            {'frame': _POPUP, 'exit': ('on_click_in', '挑战副本', '开拓力弹框-取消')},
            {'frame': _WORLD},
        ]

        ctrl, result = _run_flow(test_context, monkeypatch, op, phases)

        assert result.success, f'status={result.status};phase={ctrl.phase_idx}'
        assert calls == [(24, 240), (0, 200)]
        assert back_calls == [1]
        assert _clicks_in_rect(ctrl, _CANCEL_RECT) >= 1  # 取消按钮确实被点过

    def test_popup_cancel_not_closed_fails(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """点了取消窗口还在:连点 3 次仍不消失,按「开拓力补充弹窗关不掉」失败返回
        (这个节点的失败照既有兜底去完成后退出),不带「开拓力弹框-取消」的成功状态。"""
        _require_frames(test_context, [_PANEL, _POPUP])
        _install_flow_stubs(monkeypatch)
        _install_switch_stub(monkeypatch)
        back_calls = _install_back_stub(monkeypatch)
        op = _WatchedUseTP(test_context, _make_mission(), plan_times=1,
                           quick_restore=False)
        cancel_statuses: list[str] = []
        real_cancel = op._cancel_power_popup

        def _record_cancel():
            result = real_cancel()
            cancel_statuses.append(result.status)
            return result

        monkeypatch.setattr(op, '_cancel_power_popup', _record_cancel)
        phases = [
            {'frame': _PANEL, 'exit': ('on_click_in', '挑战副本', '挑战按钮')},
            {'frame': _POPUP},
        ]

        ctrl, result = _run_flow(test_context, monkeypatch, op, phases)

        assert cancel_statuses == ['开拓力补充弹窗关不掉']
        assert _clicks_in_rect(ctrl, _CANCEL_RECT) == 3
        assert back_calls == [1]
        assert result.success
