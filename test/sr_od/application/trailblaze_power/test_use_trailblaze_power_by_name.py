"""UseTrailblazePowerByName 按名字刷开拓力的包装测试。

锁设计约定(出处:UseTrailblazePowerByName 类说明文档;
docs/develop/sr_od/application/trailblaze_power/README.md「按名字刷本」节;
迭代 2026-12-15-tb-power-ticket-restore 详设 details/dungeon-routes.md §3.7):
- 三项对一个关卡:解出来的关卡、配队编号、次数原样交给内层;
- 构造校验:分类不在四种之内、三项对不上关卡、次数小于 1 各抛 ValueError,消息带指路或候选;
- 结局不透传:内层成功时按刷成次数、记账回调、失败场次分「刷完」「开拓力不足」「连败放弃」,
  成功状态的数据带刷成次数、失败场次、实际消耗的开拓力;
- 失败:内层没跑完、收尾回不了大世界、内层成功但未刷满且既非开拓力不足也非连败放弃;
- 四个开关取自体力计划配置的便捷属性,原样传给内层;
- 返回数据带 tickets_used(读内层同名属性);内层带券刷出错原因时失败文字带上它。

内层 UseTrailblazePower 换成记构造参数的桩,桩按剧本报告刷成次数、失败场次、用券数、
券刷出错原因并调记账回调;回大世界也换成桩。被测的三个节点都不读屏,不需要存档截图。
"""

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.trailblaze_power import (
    use_trailblaze_power_by_name as by_name_mod,
)
from sr_od.application.trailblaze_power.trailblaze_power_config import (
    TrailblazePowerConfig,
)
from sr_od.application.trailblaze_power.use_trailblaze_power import UseTrailblazePower
from sr_od.application.trailblaze_power.use_trailblaze_power_by_name import (
    UseTrailblazePowerByName,
)
from sr_od.interastral_peace_guide.guide_def import (
    GuideCategory,
    GuideMission,
    GuideTab,
)

CATEGORY: str = '拟造花萼（赤）'
MISSION: str = '丰饶之蕾'
REGION: str = '边缘通路'
POWER: int = 10
PLAN_TIMES: int = 6
TEAM_NUM: int = 2

# 内层碰到开拓力弹框时调记账回调用的固定参数(use_trailblaze_power.py 的两处弹框分支)
POWER_INSUFFICIENT_CALLBACK: tuple[int, int] = (0, 200)

# 内层券刷没跑或没出错时 sweep_error 的缺省值
INNER_SWEEP_ERROR_DEFAULT: str = UseTrailblazePower.SWEEP_ERROR_UNKNOWN

# 四个开关的取值组合:「同时使用后备开拓力和燃料」+不使用券刷 是交付缺省
SWITCH_COMBOS: dict[str, dict[str, bool]] = {
    'reserve_and_fuel': {'use_fast_ticket': False, 'allow_reserve': True,
                         'allow_fuel': True, 'quick_restore': True},
    'none_with_ticket': {'use_fast_ticket': True, 'allow_reserve': False,
                         'allow_fuel': False, 'quick_restore': False},
    'reserve_only': {'use_fast_ticket': False, 'allow_reserve': True,
                     'allow_fuel': False, 'quick_restore': False},
}
DEFAULT_COMBO: str = 'reserve_and_fuel'

# 失败的三种触发:内层没跑完 / 收尾回不了大世界 / 内层成功但未刷满且既非开拓力不足也非连败放弃
FAILURE_SCRIPTS: dict[str, dict] = {
    'inner_failed': {
        'inner_success': False, 'inner_status': '未支持的副本画面', 'finish_times': 0,
    },
    'back_failed': {
        'back_success': False, 'back_status': '未支持的副本画面',
        'finish_times': PLAN_TIMES,
    },
    'not_full': {
        'finish_times': 1, 'battle_fail_times': 1, 'inner_status': '退出关卡按钮',
    },
}
FAILURE_EXPECTED_PARTS: dict[str, list[str]] = {
    'inner_failed': ['内层未跑完', '未支持的副本画面', '已刷 0 次'],
    'back_failed': ['未支持的副本画面'],
    'not_full': ['未刷满', '退出关卡按钮', f'已刷 1/{PLAN_TIMES} 次'],
}


def _patch_mission_list(test_context: SrTestContext,
                        monkeypatch: pytest.MonkeyPatch) -> GuideMission:
    """指南关卡换成两条自造的,真实的按三项查找照常跑;返回三项能对上的那一关。"""
    cate = GuideCategory(GuideTab('生存索引'), CATEGORY)
    target = GuideMission(cate, MISSION, POWER, region_name=REGION)
    other = GuideMission(cate, '存护之蕾', POWER, region_name='克劳克影视乐园')
    monkeypatch.setattr(test_context.guide_data, 'mission_list', [target, other])
    return target


def _patch_switches(monkeypatch: pytest.MonkeyPatch, combo: dict[str, bool]) -> None:
    """配置的四个便捷属性换成给定组合,四个开关的取值就可控且确定。"""
    monkeypatch.setattr(TrailblazePowerConfig, 'use_fast_ticket_enabled',
                        property(lambda self: combo['use_fast_ticket']))
    monkeypatch.setattr(TrailblazePowerConfig, 'allow_reserve_power',
                        property(lambda self: combo['allow_reserve']))
    monkeypatch.setattr(TrailblazePowerConfig, 'allow_fuel',
                        property(lambda self: combo['allow_fuel']))
    monkeypatch.setattr(TrailblazePowerConfig, 'quick_restore_on',
                        property(lambda self: combo['quick_restore']))


def _install_stub_inner(monkeypatch: pytest.MonkeyPatch, finish_times: int,
                        battle_fail_times: int, callback_calls: list[tuple[int, int]],
                        success: bool, status: str, tickets_used: int = 0,
                        sweep_error: str = INNER_SWEEP_ERROR_DEFAULT) -> dict:
    """内层换成记构造参数的桩:execute 时按剧本调记账回调并返回。"""
    captured: dict = {}

    class _StubInner:
        def __init__(self, ctx, mission, team_num, plan_times, support=None,
                     on_battle_success=None, skip_transport=False,
                     use_fast_ticket=False, allow_reserve=False,
                     allow_fuel=False, quick_restore=True):
            captured['mission'] = mission
            captured['team_num'] = team_num
            captured['plan_times'] = plan_times
            captured['switches'] = {
                'use_fast_ticket': use_fast_ticket,
                'allow_reserve': allow_reserve,
                'allow_fuel': allow_fuel,
                'quick_restore': quick_restore,
            }
            self.finish_times = finish_times
            self.battle_fail_times = battle_fail_times
            self.tickets_used = tickets_used
            self.sweep_error = sweep_error
            self._on_battle_success = on_battle_success

        def execute(self) -> OperationResult:
            for call in callback_calls:
                self._on_battle_success(*call)
            return OperationResult(success=success, status=status)

    monkeypatch.setattr(by_name_mod, 'UseTrailblazePower', _StubInner)
    return captured


def _install_stub_back(monkeypatch: pytest.MonkeyPatch, success: bool,
                       status: str) -> list[str]:
    """回大世界换成桩,记下被构造的次数。"""
    calls: list[str] = []

    class _StubBack:
        def __init__(self, ctx):
            calls.append('back')

        def execute(self) -> OperationResult:
            return OperationResult(success=success, status=status)

    monkeypatch.setattr(by_name_mod, 'BackToNormalWorldPlus', _StubBack)
    return calls


def _run(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, *,
         finish_times: int, battle_fail_times: int = 0,
         callback_calls: list[tuple[int, int]] | None = None,
         inner_success: bool = True, inner_status: str = '退出关卡按钮',
         back_success: bool = True, back_status: str = '成功',
         switches: dict[str, bool] | None = None,
         tickets_used: int = 0,
         sweep_error: str = INNER_SWEEP_ERROR_DEFAULT) -> SimpleNamespace:
    """按剧本跑完整流程,返回最终结果、内层收到的构造参数、回大世界的调用记录。"""
    _patch_switches(monkeypatch, switches or SWITCH_COMBOS[DEFAULT_COMBO])
    target = _patch_mission_list(test_context, monkeypatch)
    captured = _install_stub_inner(monkeypatch, finish_times, battle_fail_times,
                                   callback_calls or [], inner_success, inner_status,
                                   tickets_used=tickets_used, sweep_error=sweep_error)
    back_calls = _install_stub_back(monkeypatch, back_success, back_status)
    op = UseTrailblazePowerByName(test_context, CATEGORY, MISSION, REGION,
                                  PLAN_TIMES, TEAM_NUM)
    # FixtureController 的游戏窗口恒就绪,绕过框架「检测游戏窗口→打开游戏」前置链
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)
    return SimpleNamespace(result=result, captured=captured,
                           back_calls=back_calls, target=target)


class TestResolveAndValidate:
    """三项找关卡与构造校验。"""

    def test_finished_passes_resolved_mission_and_reports_power(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """三项对一个关卡:解出来的关卡、配队编号、次数原样交给内层;刷满返回「刷完」,
        数据里的刷成次数和实际消耗对得上。"""
        run = _run(test_context, monkeypatch, finish_times=PLAN_TIMES)

        assert run.result.success, f'刷满应成功,实际 {run.result.status}'
        assert run.result.status == UseTrailblazePowerByName.STATUS_FINISHED
        assert run.captured == {'mission': run.target, 'team_num': TEAM_NUM,
                                'plan_times': PLAN_TIMES,
                                'switches': SWITCH_COMBOS[DEFAULT_COMBO]}
        assert run.result.data == {
            'finish_times': PLAN_TIMES,
            'battle_fail_times': 0,
            'power_used': POWER * PLAN_TIMES,
            'tickets_used': 0,
        }
        assert run.back_calls == ['back'], f'刷完要回大世界,实际 {run.back_calls}'

    @pytest.mark.parametrize(('bad_args', 'expected_parts'), [
        ({'category': '历战余响'},
         ['ChallengeEchoOfWarByName', '饰品提取']),
        ({'region': '不存在的区域'},
         [f'{MISSION}({REGION})', '存护之蕾(克劳克影视乐园)']),
        ({'plan_times': 0}, ['计划挑战次数']),
    ], ids=['category_is_echo_of_war', 'triple_matches_no_mission', 'plan_times_zero'])
    def test_invalid_args_raise_value_error(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            bad_args: dict, expected_parts: list[str]) -> None:
        """构造校验:各抛 ValueError,消息里带着指路或候选。"""
        _patch_mission_list(test_context, monkeypatch)
        args: dict = {'category': CATEGORY, 'mission': MISSION, 'region': REGION,
                      'plan_times': PLAN_TIMES, 'team_num': TEAM_NUM}
        args.update(bad_args)

        with pytest.raises(ValueError) as exc_info:
            UseTrailblazePowerByName(test_context, **args)

        message = str(exc_info.value)
        for part in expected_parts:
            assert part in message, f'报错消息应带 {part!r}:{message}'


class TestOutcome:
    """结局不透传:按内层的刷成次数、记账回调、失败场次定最终状态。"""

    def test_power_insufficient_midway(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """内层刷成 2 次后碰到开拓力弹框:返回「开拓力不足」,和「刷完」区分得开,
        数据里的刷成次数是 2,收尾回大世界的那一步被调过。"""
        run = _run(test_context, monkeypatch, finish_times=2,
                   callback_calls=[(2, POWER * 2), POWER_INSUFFICIENT_CALLBACK])

        assert run.result.success, f'开拓力不足是成功状态,实际 {run.result.status}'
        assert run.result.status == UseTrailblazePowerByName.STATUS_POWER_INSUFFICIENT
        assert run.result.data['finish_times'] == 2
        assert run.back_calls == ['back'], f'开拓力不足也要回大世界,实际 {run.back_calls}'

    def test_give_up_on_losing_streak(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """内层连败 5 场放弃、刷成 0 次:返回「连败放弃」。"""
        run = _run(test_context, monkeypatch, finish_times=0, battle_fail_times=5)

        assert run.result.success, f'连败放弃是成功状态,实际 {run.result.status}'
        assert run.result.status == UseTrailblazePowerByName.STATUS_GIVE_UP_ON_LOSING_STREAK

    @pytest.mark.parametrize('case', list(FAILURE_SCRIPTS))
    def test_failure_outcomes(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            case: str) -> None:
        """三种失败:内层没跑完 / 收尾回不了大世界 / 内层成功但未刷满且既非开拓力不足
        也非连败放弃(如战斗超时收尾提前退出)。内层没跑完和未刷满两种,状态文字带
        内层状态和已刷次数;收尾失败时状态是回大世界那一步的原样状态。三种情况
        内层跑完以后都走了一次收尾。"""
        run = _run(test_context, monkeypatch, **FAILURE_SCRIPTS[case])

        assert not run.result.success, f'{case} 应失败,实际 {run.result.status}'
        for part in FAILURE_EXPECTED_PARTS[case]:
            assert part in run.result.status, f'{case} 的状态应带 {part!r}:{run.result.status}'
        assert run.back_calls == ['back'], f'{case} 内层跑完都要走一次收尾,实际 {run.back_calls}'


class TestSwitchesAndAccounting:
    """四个开关取自配置、tickets_used 进返回数据、券刷出错原因进失败文字。"""

    @pytest.mark.parametrize('combo_name', list(SWITCH_COMBOS))
    def test_switches_come_from_config(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch, combo_name: str) -> None:
        """四个开关取自配置:「快速刷取」开关决定 use_fast_ticket,「补充开拓力」三档
        决定 allow_reserve / allow_fuel / quick_restore,原样传给内层。"""
        combo = SWITCH_COMBOS[combo_name]
        run = _run(test_context, monkeypatch, finish_times=PLAN_TIMES, switches=combo)

        assert run.captured['switches'] == combo, (
            f'{combo_name} 组合应原样传给内层,实际 {run.captured["switches"]}'
        )

    def test_tickets_used_in_return_data(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """tickets_used 在返回数据里:读内层同名属性,券刷用掉的券照实带出。"""
        run = _run(test_context, monkeypatch, finish_times=PLAN_TIMES, tickets_used=7)

        assert run.result.success, f'刷满应成功,实际 {run.result.status}'
        assert run.result.data['tickets_used'] == 7, (
            f'返回数据应带内层的用券数,实际 {run.result.data}'
        )

    def test_sweep_error_in_failure_message(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """sweep_error 进失败文字:内层没跑完、状态不透明时,失败文字带上券刷的出错原因,
        排查时看得出是券刷出错。"""
        run = _run(test_context, monkeypatch, finish_times=0,
                   inner_success=False, inner_status='异常',
                   sweep_error='快速刷取出错：拦路的弹窗关不掉')

        assert not run.result.success, f'应失败,实际 {run.result.status}'
        assert '快速刷取出错：拦路的弹窗关不掉' in run.result.status, (
            f'失败文字应带券刷出错原因,实际 {run.result.status}'
        )

    def test_sweep_error_not_appended_when_no_sweep_error(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """券刷没出错(内层 sweep_error 还是初始值)时,失败文字不带「快速刷取出错」字样,
        免得没跑券刷的失败被误导。"""
        run = _run(test_context, monkeypatch, **FAILURE_SCRIPTS['inner_failed'])

        assert not run.result.success
        assert '快速刷取出错' not in run.result.status, (
            f'券刷没出错时失败文字不应带券刷字样,实际 {run.result.status}'
        )
