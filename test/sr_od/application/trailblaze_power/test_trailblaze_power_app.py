"""TrailblazePowerApp 开拓力 check_task / execute_plan 测试(节点级,mock + 调节点 + 断言,对齐 echo_of_war)。

覆盖 ``check_task``(纯配置逻辑,不读截图):
- 有计划(``get_next_plan`` 非 None)→ ``STATUS_WITH_PLAN``。
- 无计划(``get_next_plan``=None)→ ``STATUS_NO_PLAN``。

覆盖 ``open_guide``(读数单元替身):
- 传给读数单元的 ``read_supplement`` 取自配置的 ``quick_restore``;读到的数存进应用。

覆盖 ``execute_plan``(派发替身,不碰游戏):
- 预算:开关关时派发次数只按当前开拓力(后备、燃料不计入);开关开时后备和燃料计入。
- 没有进展的保护:同一个计划连续 3 次派发无进展 → round_fail;
  清零记账(0 次完成)不算进展;中间一次真实完成(≥1 次)后计数重新数。
- 派发开关:标准副本传两个开关(use_fast_ticket/quick_restore)、饰品提取传一个(quick_restore),
  取值逐个来自配置的便捷属性。
- 饰品提取带着「开拓力不足」成功回来时,估算的开拓力和沉浸器都记成 0。

注:
- ``check_task`` 是纯配置节点(``is_start_node``),不读截图 —— 用 ``monkeypatch`` 替换
  ``TrailblazePowerConfig.get_next_plan`` 控制分支,不写 config(类级,测试后自动还原)。
- ``check_task`` 首行 ``ctx.power_config.check_plan_run_times(get_current_dt())`` 走**真实**代码路径
  (不再 monkeypatch):该函数曾对空 plan_list 死循环,已在
  ``TrailblazePowerConfig.check_plan_run_times`` 加空 list 守卫修复
  (见 ``.debug/temp/zzz/2026-07-29-check-plan-empty-infinite-loop.md``);本测试
  用 test 实例(99)跑,兼作该修复的回归守卫(谁回退修复就卡住暴露)。
- ``execute_plan`` 测试把 ``UseTrailblazePower`` / ``ChallengeOrnamentExtraction`` 换成替身、
  配置读写全部打桩(check_plan_run_times / add_run_times / quick_restore 及便捷属性),
  零 config 落盘;无进展保护靠直接重复调用节点函数推进(真实循环里每次派发成功后经 open_guide 回来)。
"""

import pytest
from test.conftest import SrTestContext

from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from sr_od.application.div_uni.operations.ornamenet_extraction import (
    ChallengeOrnamentExtraction,
)
from sr_od.application.trailblaze_power import trailblaze_power_app
from sr_od.application.trailblaze_power.trailblaze_power_app import TrailblazePowerApp
from sr_od.application.trailblaze_power.trailblaze_power_config import (
    FUEL_POWER,
    TrailblazePowerConfig,
    TrailblazePowerPlanItem,
)
from sr_od.interastral_peace_guide.guide_check_power import GuidePowerResult
from sr_od.interastral_peace_guide.guide_def import (
    GuideCategory,
    GuideMission,
    GuideTab,
)

_POWER_PER_RUN: int = 30  # 测试关卡单次消耗的开拓力

# 两个开关的取值组合:两项在两组间逐字段翻转,取值只锁「便捷属性的值透传给派发」,
# 不锁配置语义(语义归 test_trailblaze_power_config.py)
SWITCH_COMBOS: dict[str, dict[str, bool]] = {
    'a': {'use_fast_ticket': True, 'quick_restore': False},
    'b': {'use_fast_ticket': False, 'quick_restore': True},
}


def _make_mission() -> GuideMission:
    """造一个普通副本(非饰品提取)的关卡,单次消耗 ``_POWER_PER_RUN``。"""
    cate = GuideCategory(GuideTab('生存索引'), '拟造花萼·金')
    return GuideMission(cate, '拟造花萼·金', power=_POWER_PER_RUN, region_name='雅利洛-VI')


def _make_oe_mission() -> GuideMission:
    """造一个饰品提取的关卡,单次消耗 20。"""
    cate = GuideCategory(GuideTab('生存索引'), '饰品提取')
    return GuideMission(cate, '饰品提取', power=20, region_name='雅利洛-VI')


def _make_plan(mission: GuideMission) -> TrailblazePowerPlanItem:
    """造一条计划:计划 10 次,已跑 0 次。"""
    return TrailblazePowerPlanItem(mission.unique_id, team_num=0, support='none', plan_times=10)


class _FakeDispatchOp:
    """``UseTrailblazePower`` 的替身:记录构造与派发,execute 恒成功。"""

    def __init__(self, plan_times: int,
                 on_battle_success: object,
                 use_fast_ticket: bool = False,
                 quick_restore: bool = True) -> None:
        self.plan_times: int = plan_times
        self.on_battle_success: object = on_battle_success
        self.switches: dict[str, bool] = {
            'use_fast_ticket': use_fast_ticket,
            'quick_restore': quick_restore,
        }
        self.execute_calls: int = 0

    def execute(self) -> OperationResult:
        self.execute_calls += 1
        return OperationResult(success=True, status='完成')


class _FakeOeOp:
    """``ChallengeOrnamentExtraction`` 的替身:记录构造,按剧本返回状态。"""

    def __init__(self, ctx: object, mission: object, run_times: int,
                 diff: int, file_num: int, team_name: str,
                 support_character: str | None,
                 get_reward_callback: object = None,
                 quick_restore: bool = True,
                 result_status: str = '完成') -> None:
        self.mission: object = mission
        self.run_times: int = run_times
        self.get_reward_callback: object = get_reward_callback
        self.quick_restore: bool = quick_restore
        self.result_status: str = result_status
        self.execute_calls: int = 0

    def execute(self) -> OperationResult:
        self.execute_calls += 1
        return OperationResult(success=True, status=self.result_status)


def _patch_config(
    monkeypatch: pytest.MonkeyPatch,
    plan: TrailblazePowerPlanItem,
    quick_restore: bool,
) -> list[str]:
    """打桩配置读写:get_next_plan 恒返回 plan、check_plan_run_times 只记入参、
    add_run_times 不落盘、quick_restore 按给定值读。

    Returns:
        check_plan_run_times 收到的刷新日入参,按调用顺序。
    """
    checked_dts: list[str] = []
    monkeypatch.setattr(
        TrailblazePowerConfig, 'check_plan_run_times',
        lambda self, current_dt: checked_dts.append(current_dt),
    )
    monkeypatch.setattr(
        TrailblazePowerConfig, 'get_next_plan',
        lambda self, last_tried_plan=None: plan,
    )
    monkeypatch.setattr(
        TrailblazePowerConfig, 'add_run_times',
        lambda self, mission_id, run_times: None,
    )
    monkeypatch.setattr(
        TrailblazePowerConfig, 'quick_restore',
        property(lambda self: quick_restore),
    )
    return checked_dts


def _patch_switch_props(monkeypatch: pytest.MonkeyPatch,
                        combo: dict[str, bool]) -> None:
    """两个便捷属性换成给定组合,派发收到的开关取值就可控且确定。"""
    monkeypatch.setattr(TrailblazePowerConfig, 'use_fast_ticket_enabled',
                        property(lambda self: combo['use_fast_ticket']))
    monkeypatch.setattr(TrailblazePowerConfig, 'quick_restore',
                        property(lambda self: combo['quick_restore']))


def _patch_dispatch(monkeypatch: pytest.MonkeyPatch) -> list[_FakeDispatchOp]:
    """把 app 模块里的 ``UseTrailblazePower`` 换成替身,返回派发实例列表(按派发顺序)。"""
    dispatched: list[_FakeDispatchOp] = []

    def _factory(ctx: object, mission: object, team_num: int, plan_times: int,
                 support: str | None = None,
                 on_battle_success: object = None,
                 use_fast_ticket: bool = False,
                 quick_restore: bool = True) -> _FakeDispatchOp:
        op = _FakeDispatchOp(plan_times, on_battle_success,
                             use_fast_ticket=use_fast_ticket,
                             quick_restore=quick_restore)
        dispatched.append(op)
        return op

    monkeypatch.setattr(trailblaze_power_app, 'UseTrailblazePower', _factory)
    return dispatched


def _patch_oe_dispatch(monkeypatch: pytest.MonkeyPatch,
                       result_status: str = '完成') -> list[_FakeOeOp]:
    """把 app 模块里的 ``ChallengeOrnamentExtraction`` 换成替身,返回派发实例列表。

    替身构造参数不收 use_fast_ticket:app 多传它会当场 TypeError,顶住乱传。
    """
    dispatched: list[_FakeOeOp] = []

    def _factory(ctx: object, mission: object, run_times: int,
                 diff: int, file_num: int, team_name: str,
                 support_character: str | None,
                 get_reward_callback: object = None,
                 quick_restore: bool = True) -> _FakeOeOp:
        op = _FakeOeOp(ctx, mission, run_times, diff, file_num, team_name,
                       support_character, get_reward_callback=get_reward_callback,
                       quick_restore=quick_restore, result_status=result_status)
        dispatched.append(op)
        return op

    # app 在开拓力不足的判断里读状态常量,替身把常量也带上
    _factory.STATUS_POWER_INSUFFICIENT = ChallengeOrnamentExtraction.STATUS_POWER_INSUFFICIENT
    monkeypatch.setattr(trailblaze_power_app, 'ChallengeOrnamentExtraction', _factory)
    return dispatched


def _patch_mission(
    monkeypatch: pytest.MonkeyPatch,
    test_context: SrTestContext,
    mission: GuideMission,
) -> None:
    """指南数据按 mission_id 恒返回给定关卡。"""
    monkeypatch.setattr(
        test_context.guide_data, 'get_mission_by_unique_id',
        lambda mission_id: mission,
    )


class TestTrailblazePowerApp:
    """TrailblazePowerApp 开拓力 check_task 测试。"""

    def _make_op(self, test_context: SrTestContext) -> TrailblazePowerApp:
        """返回已就绪的 TrailblazePowerApp(check_task 不读图,无需 mock_screen)。"""
        return TrailblazePowerApp(test_context)

    def test_check_task_with_plan(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """有计划(get_next_plan 非 None)→ STATUS_WITH_PLAN。"""
        monkeypatch.setattr(
            TrailblazePowerConfig, 'get_next_plan', lambda self, last_tried_plan=None: object()
        )
        op = self._make_op(test_context)
        result = op.check_task()
        assert result.status == TrailblazePowerApp.STATUS_WITH_PLAN, (
            f'有计划应为 WITH_PLAN,实际 status={result.status}'
        )

    def test_check_task_no_plan(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """无计划(get_next_plan=None)→ STATUS_NO_PLAN。"""
        monkeypatch.setattr(
            TrailblazePowerConfig, 'get_next_plan', lambda self, last_tried_plan=None: None
        )
        op = self._make_op(test_context)
        result = op.check_task()
        assert result.status == TrailblazePowerApp.STATUS_NO_PLAN, (
            f'无计划应为 NO_PLAN,实际 status={result.status}'
        )

    @pytest.mark.parametrize('quick_restore', [True, False])
    def test_open_guide_passes_quick_restore(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        quick_restore: bool,
    ) -> None:
        """读数单元的 read_supplement 取自配置 quick_restore,读到的两个数存进应用。"""
        seen: dict[str, object] = {}

        class _FakeCheckPower:
            def __init__(self, ctx: object, read_supplement: bool = False) -> None:
                seen['read_supplement'] = read_supplement

            def execute(self) -> OperationResult:
                return OperationResult(
                    success=True, status='完成',
                    data=GuidePowerResult(23, 2, reserve_power=47, fuel_count=33),
                )

        monkeypatch.setattr(trailblaze_power_app, 'GuideCheckPower', _FakeCheckPower)
        monkeypatch.setattr(
            TrailblazePowerConfig, 'quick_restore', property(lambda self: quick_restore))
        op = self._make_op(test_context)
        op.open_guide()
        assert seen['read_supplement'] is quick_restore, (
            f'read_supplement 应传配置的 quick_restore={quick_restore},'
            f'实际 {seen["read_supplement"]}'
        )
        assert (op.reserve_power, op.fuel_count) == (47, 33)

    def test_execute_plan_budget_off_counts_power_only(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """开关关时派发次数只按当前开拓力:后备、燃料不计入预算。"""
        mission = _make_mission()
        plan = _make_plan(mission)
        _patch_config(monkeypatch, plan, quick_restore=False)
        dispatched = _patch_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 100
        op.qty = 0
        op.reserve_power = 500  # 开关关时不得计入
        op.fuel_count = 10

        result = op.execute_plan()

        assert result.is_success, f'应照常派发,实际 status={result.status}'
        assert len(dispatched) == 1, f'应派发 1 次,实际 {len(dispatched)}'
        assert dispatched[0].plan_times == 100 // _POWER_PER_RUN, (
            f'开关关时派发次数应只按开拓力(100//{_POWER_PER_RUN}),'
            f'实际 {dispatched[0].plan_times}'
        )

    def test_execute_plan_budget_on_counts_reserve_and_fuel(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """开关开时后备和燃料(按 FUEL_POWER 整份折算)都计入预算。"""
        mission = _make_mission()
        plan = _make_plan(mission)
        _patch_config(monkeypatch, plan, quick_restore=True)
        dispatched = _patch_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 20  # 只按开拓力 20//30 = 0,不会派发
        op.qty = 0
        op.reserve_power = 100
        op.fuel_count = 2

        result = op.execute_plan()

        assert result.is_success, f'开关开时应派发,实际 status={result.status}'
        assert len(dispatched) == 1, f'应派发 1 次,实际 {len(dispatched)}'
        expected = (20 + 100 + 2 * FUEL_POWER) // _POWER_PER_RUN
        assert dispatched[0].plan_times == expected, (
            f'开关开时派发次数应为 {expected},实际 {dispatched[0].plan_times}'
        )

    def test_execute_plan_no_progress_three_times_fails(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """同一个计划连续 3 次派发无进展(清零记账 0 次不算)→ round_fail;每次派发前传刷新日。"""
        mission = _make_mission()
        plan = _make_plan(mission)
        checked_dts = _patch_config(monkeypatch, plan, quick_restore=False)
        dispatched = _patch_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 90

        for _ in range(3):
            result = op.execute_plan()
            assert result.is_success, f'前 3 次应照常派发,实际 status={result.status}'
            dispatched[-1].on_battle_success(0, 0)  # 清零记账:0 次完成不算进展

        result = op.execute_plan()

        assert result.is_fail, f'连续 3 次无进展后应失败,实际 status={result.status}'
        assert result.status == '同一个计划连续 3 次没有进展', (
            f'失败状态应为「同一个计划连续 3 次没有进展」,实际 {result.status!r}'
        )
        dt = op.run_record.get_current_dt()
        assert len(checked_dts) == 4 and all(d == dt for d in checked_dts), (
            f'4 次进入节点都应传当前刷新日,实际 {checked_dts!r}'
        )

    def test_execute_plan_no_progress_resets_after_real_completion(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """中间一次真实完成(≥1 次)后,无进展计数重新数。"""
        mission = _make_mission()
        plan = _make_plan(mission)
        _patch_config(monkeypatch, plan, quick_restore=False)
        dispatched = _patch_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 90

        results: list[OperationRoundResult] = []
        results.append(op.execute_plan())
        dispatched[0].on_battle_success(0, 0)  # 清零记账
        results.append(op.execute_plan())
        dispatched[1].on_battle_success(1, 30)  # 真实完成 1 次,计数应清零
        for _ in range(3):  # 之后连续 3 轮无进展仍照常派发
            results.append(op.execute_plan())
            dispatched[-1].on_battle_success(0, 0)
        assert all(r.is_success for r in results), (
            f'真实完成后的 3 轮无进展不应触发失败,实际 '
            f'{[r.status for r in results]}'
        )

        result = op.execute_plan()

        assert result.is_fail, '重新数满 3 次无进展后才应失败'
        assert result.status == '同一个计划连续 3 次没有进展'

    @pytest.mark.parametrize('combo_name', list(SWITCH_COMBOS))
    def test_execute_plan_standard_dispatch_passes_switches(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        combo_name: str,
    ) -> None:
        """派发标准副本时两个开关传对:配置的两个便捷属性逐个传给 UseTrailblazePower。"""
        mission = _make_mission()
        plan = _make_plan(mission)
        _patch_config(monkeypatch, plan, quick_restore=False)
        _patch_switch_props(monkeypatch, SWITCH_COMBOS[combo_name])
        dispatched = _patch_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 90
        op.qty = 0

        result = op.execute_plan()

        assert result.is_success, f'应照常派发,实际 status={result.status}'
        assert len(dispatched) == 1, f'应派发 1 次,实际 {len(dispatched)}'
        assert dispatched[0].switches == SWITCH_COMBOS[combo_name], (
            f'两个开关应取自配置便捷属性,实际 {dispatched[0].switches}'
        )

    @pytest.mark.parametrize('combo_name', list(SWITCH_COMBOS))
    def test_execute_plan_oe_dispatch_passes_switch(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        combo_name: str,
    ) -> None:
        """派发饰品提取时 quick_restore 传对,来自配置便捷属性;替身不收
        use_fast_ticket,app 多传它会当场报错。"""
        mission = _make_oe_mission()
        plan = _make_plan(mission)
        _patch_config(monkeypatch, plan, quick_restore=False)
        _patch_switch_props(monkeypatch, SWITCH_COMBOS[combo_name])
        dispatched = _patch_oe_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 90
        op.qty = 0

        result = op.execute_plan()

        assert result.is_success, f'应照常派发,实际 status={result.status}'
        assert len(dispatched) == 1, f'应派发 1 次,实际 {len(dispatched)}'
        assert dispatched[0].quick_restore == SWITCH_COMBOS[combo_name]['quick_restore'], (
            f'quick_restore 应取自配置便捷属性,实际 {dispatched[0].quick_restore}'
        )

    def test_execute_plan_oe_power_insufficient_zeroes_estimates(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """饰品提取带着「开拓力不足」成功回来时:估算的开拓力和沉浸器都记成 0,节点照常
        转出该状态(经现有兜底成功边回「打开指南检查体力」在指南重读,换计划或结束)。"""
        mission = _make_oe_mission()
        plan = _make_plan(mission)
        _patch_config(monkeypatch, plan, quick_restore=False)
        dispatched = _patch_oe_dispatch(
            monkeypatch, result_status=ChallengeOrnamentExtraction.STATUS_POWER_INSUFFICIENT)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 45
        op.qty = 3

        result = op.execute_plan()

        assert result.is_success, f'开拓力不足是成功状态,实际 status={result.status}'
        assert result.status == ChallengeOrnamentExtraction.STATUS_POWER_INSUFFICIENT
        assert (op.power, op.qty) == (0, 0), (
            f'开拓力和沉浸器估算都应记成 0,实际 ({op.power}, {op.qty})'
        )
        assert len(dispatched) == 1 and dispatched[0].execute_calls == 1
