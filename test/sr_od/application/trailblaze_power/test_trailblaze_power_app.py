"""TrailblazePowerApp 开拓力 check_task / execute_plan 测试(节点级,mock + 调节点 + 断言,对齐 echo_of_war)。

覆盖 ``check_task``(纯配置逻辑,不读截图):
- 有计划(``get_next_plan`` 非 None)→ ``STATUS_WITH_PLAN``。
- 无计划(``get_next_plan``=None)→ ``STATUS_NO_PLAN``。
- 运行起点清掉计划项的「本次跳过」标记。

覆盖 ``open_guide``(读数单元替身):
- 传给读数单元的 ``read_supplement`` 取自配置的 ``quick_restore``;读到的数存进应用。

覆盖 ``execute_plan``(派发替身,不碰游戏):
- 预算:开关关时派发次数只按当前开拓力(后备、燃料不计入);开关开时后备和燃料计入。
- 没有进展的保护:同一个计划连续 3 次派发无进展 → round_fail;
  清零记账(0 次完成)不算进展;中间一次真实完成(≥1 次)后计数重新数。
- 派发开关:标准副本传两个开关(use_fast_ticket/quick_restore)、饰品提取传一个(quick_restore),
  取值逐个来自配置的便捷属性。
- 饰品提取带着「开拓力不足」成功回来时,估算的开拓力和沉浸器都记成 0。
- 入口型条目(出处:src/sr_od/application/trailblaze_power/trailblaze_power_app.py
  execute_plan 的入口型分派、跳过标记与记账):
  按本类型单次开拓力算次数并带 ``max_power``、不带 ornament(不看位面饰品推荐段);
  「饰品提取」的「按养成目标」交给刷本操作单元(不是位面饰品提取执行链)、
  沉浸器计入可跑次数、存档与预设编队与记账回调带进 ornament;
  「培养目标本次不刷」只给自己打跳过标记,后面的计划项照派、记账路径不动;
  从刷本操作单元透传回来的「开拓力不足」清空开拓力与沉浸器估算、不打跳过标记
  (``ChallengeOrnamentExtraction.STATUS_POWER_INSUFFICIENT`` 经入口型分派透传的应用侧处理);
  记账回调报的完成次数按次记进计划项。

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
- 需要 ``get_next_plan`` / ``add_run_times`` 走真实逻辑的用例(跳过标记、按次记账)改用
  落在 ``tmp_path`` 的独立配置注入 ``ctx``,配置类不打桩,落盘只进临时目录。
- 「循环执行」关着时一轮跑满即完成(整应用 ``execute``,TestTrailblazePowerRunOnceWhenLoopOff):
  一轮跑满回到「执行开拓力计划」开头清零 → 以已有的「完成计划」状态收尾,不再派第二轮;
  配置走独立实例(检查/取计划/记账全真实),读数/挑战/回大世界三个子操作单元用替身,
  运行记录状态更新置 no-op(零落盘)。
"""

from pathlib import Path

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from one_dragon.utils import os_utils
from sr_od.application.div_uni.operations.ornamenet_extraction import (
    ChallengeOrnamentExtraction,
)
from sr_od.application.trailblaze_power import trailblaze_power_app
from sr_od.application.trailblaze_power.quick_extract_ornament import (
    QuickExtractOrnament,
)
from sr_od.application.trailblaze_power.trailblaze_power_app import TrailblazePowerApp
from sr_od.application.trailblaze_power.trailblaze_power_config import (
    FUEL_POWER,
    TrailblazePowerConfig,
    TrailblazePowerPlanItem,
)
from sr_od.application.trailblaze_power.trailblaze_power_run_record import (
    TrailblazePowerRunRecord,
)
from sr_od.application.trailblaze_power.use_trailblaze_power import (
    OrnamentRowParams,
    UseTrailblazePower,
)
from sr_od.interastral_peace_guide.guide_check_power import GuidePowerResult
from sr_od.interastral_peace_guide.guide_def import (
    CultivationTargetBand,
    GuideCategory,
    GuideMission,
    GuideTab,
)

_POWER_PER_RUN: int = 30  # 测试关卡单次消耗的开拓力
_ENTRY_POWER_PER_RUN: int = 40  # 入口型条目单次消耗的开拓力,和侵蚀隧洞、饰品提取一致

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


def _make_oe_world_mission(name: str) -> GuideMission:
    """造一个饰品提取的具体世界关卡,单次消耗 40。"""
    cate = GuideCategory(GuideTab('生存索引'), '饰品提取')
    return GuideMission(cate, name, power=40, region_name='雅利洛-VI')


def _make_entry_mission(cate_cn: str,
                        bands: tuple[CultivationTargetBand, ...]) -> GuideMission:
    """造一个入口型条目(「按养成目标」),单次消耗 ``_ENTRY_POWER_PER_RUN``。"""
    cate = GuideCategory(GuideTab('生存索引'), cate_cn)
    return GuideMission(cate, '按养成目标', power=_ENTRY_POWER_PER_RUN,
                        target_page=cate_cn, target_bands=bands, target_cate=cate_cn)


def _make_plan(mission: GuideMission) -> TrailblazePowerPlanItem:
    """造一条计划:计划 10 次,已跑 0 次。"""
    return TrailblazePowerPlanItem(mission.unique_id, team_num=0, support='none', plan_times=10)


def _make_entry_plan(mission: GuideMission, plan_times: int,
                     file_num: int = 0, team_name: str = '') -> TrailblazePowerPlanItem:
    """造一条入口型计划:计划 ``plan_times`` 次,可带存档编号与预设编队名。"""
    item = TrailblazePowerPlanItem(mission.unique_id, team_num=0, support='none',
                                   plan_times=plan_times, file_num=file_num, team_name=team_name)
    item.mission = mission
    return item


def _make_isolated_config(test_context: SrTestContext, tmp_path: Path,
                          plans: list[TrailblazePowerPlanItem]) -> TrailblazePowerConfig:
    """造一份落在 ``tmp_path`` 的体力计划配置(构造期定死文件路径,之后的 save 只写临时目录),
    计划列表换成给定各项。"""
    os_utils.set_work_dir(tmp_path)
    try:
        config = TrailblazePowerConfig(test_context.guide_data, instance_idx=None)
    finally:
        os_utils.set_work_dir(None)
    config.plan_list = plans
    return config


class _FakeDispatchOp:
    """``UseTrailblazePower`` 的替身:记录构造与派发,execute 按构造时的剧本返回。"""

    def __init__(self, mission: object, plan_times: int,
                 on_battle_success: object,
                 use_fast_ticket: bool = False,
                 quick_restore: bool = True,
                 max_power: int = 0,
                 ornament: object = None,
                 result_status: str = '完成') -> None:
        self.mission: object = mission
        self.plan_times: int = plan_times
        self.on_battle_success: object = on_battle_success
        self.switches: dict[str, bool] = {
            'use_fast_ticket': use_fast_ticket,
            'quick_restore': quick_restore,
        }
        self.max_power: int = max_power
        self.ornament: object = ornament
        self.result_status: str = result_status
        self.execute_calls: int = 0

    def execute(self) -> OperationResult:
        self.execute_calls += 1
        return OperationResult(success=True, status=self.result_status)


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
    use_deep_immersifier: bool | None = None,
) -> list[str]:
    """打桩配置读写:get_next_plan 恒返回 plan、check_plan_run_times 只记入参、
    add_run_times 不落盘、quick_restore 按给定值读;
    use_deep_immersifier 给定时按给定值读,不给时用配置的缺省(旧文件读到开)。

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
    if use_deep_immersifier is not None:
        monkeypatch.setattr(
            TrailblazePowerConfig, 'use_deep_immersifier',
            property(lambda self: use_deep_immersifier),
        )
    return checked_dts


def _patch_switch_props(monkeypatch: pytest.MonkeyPatch,
                        combo: dict[str, bool]) -> None:
    """两个便捷属性换成给定组合,派发收到的开关取值就可控且确定。"""
    monkeypatch.setattr(TrailblazePowerConfig, 'use_fast_ticket_enabled',
                        property(lambda self: combo['use_fast_ticket']))
    monkeypatch.setattr(TrailblazePowerConfig, 'quick_restore',
                        property(lambda self: combo['quick_restore']))


def _patch_dispatch(monkeypatch: pytest.MonkeyPatch,
                    entry_result_status: str | None = None) -> list[_FakeDispatchOp]:
    """把 app 模块里的 ``UseTrailblazePower`` 换成替身,返回派发实例列表(按派发顺序)。

    entry_result_status 给定时,入口型条目的替身以它结束(其余条目仍以「完成」结束)。
    """
    dispatched: list[_FakeDispatchOp] = []

    def _factory(ctx: object, mission: object, team_num: int, plan_times: int,
                 support: str | None = None,
                 on_battle_success: object = None,
                 use_fast_ticket: bool = False,
                 quick_restore: bool = True,
                 max_power: int = 0,
                 ornament: object = None) -> _FakeDispatchOp:
        status = '完成'
        if entry_result_status is not None and mission.target_entry:
            status = entry_result_status
        op = _FakeDispatchOp(mission, plan_times, on_battle_success,
                             use_fast_ticket=use_fast_ticket,
                             quick_restore=quick_restore,
                             max_power=max_power, ornament=ornament,
                             result_status=status)
        dispatched.append(op)
        return op

    # app 在状态分支里读类常量,替身把常量也带上
    _factory.STATUS_TARGET_SKIPPED = UseTrailblazePower.STATUS_TARGET_SKIPPED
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


class _FakeQuickOp:
    """``QuickExtractOrnament`` 的替身:记录构造参数,execute 按构造时的剧本返回。"""

    def __init__(self, ctx: object, world: str, max_times: int,
                 on_extract_success: object = None,
                 result_status: str = '提取完成') -> None:
        self.world: str = world
        self.max_times: int = max_times
        self.on_extract_success: object = on_extract_success
        self.result_status: str = result_status
        self.execute_calls: int = 0

    def execute(self) -> OperationResult:
        self.execute_calls += 1
        return OperationResult(success=True, status=self.result_status)


def _patch_quick_dispatch(monkeypatch: pytest.MonkeyPatch,
                          result_status: str = '提取完成') -> list[_FakeQuickOp]:
    """把 app 模块里的 ``QuickExtractOrnament`` 换成替身,返回派发实例列表。

    替身把 app 在跑完以后判断里读的两个状态常量也带上。
    """
    dispatched: list[_FakeQuickOp] = []

    def _factory(ctx: object, world: str, max_times: int,
                 on_extract_success: object = None) -> _FakeQuickOp:
        op = _FakeQuickOp(ctx, world, max_times,
                          on_extract_success=on_extract_success,
                          result_status=result_status)
        dispatched.append(op)
        return op

    _factory.STATUS_WORLD_NOT_LISTED = QuickExtractOrnament.STATUS_WORLD_NOT_LISTED
    _factory.STATUS_DEEP_SHORT = QuickExtractOrnament.STATUS_DEEP_SHORT
    monkeypatch.setattr(trailblaze_power_app, 'QuickExtractOrnament', _factory)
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
        """读数单元的 read_supplement 取自配置 quick_restore、read_deep_immersifier 固定传真
        (每轮读数前选到「饰品提取」分类三个数一起读),读到的数存进应用。"""
        seen: dict[str, object] = {}

        class _FakeCheckPower:
            def __init__(self, ctx: object, read_supplement: bool = False,
                         read_deep_immersifier: bool = False) -> None:
                seen['read_supplement'] = read_supplement
                seen['read_deep_immersifier'] = read_deep_immersifier

            def execute(self) -> OperationResult:
                return OperationResult(
                    success=True, status='完成',
                    data=GuidePowerResult(23, 2, reserve_power=47, fuel_count=33,
                                          deep_qty=11),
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
        assert seen['read_deep_immersifier'] is True, (
            f'read_deep_immersifier 应固定传真,实际 {seen["read_deep_immersifier"]}'
        )
        assert (op.reserve_power, op.fuel_count, op.deep_qty) == (47, 33, 11)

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

    def test_execute_plan_entry_power_insufficient_zeroes_estimates(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """入口型位面饰品推荐行从刷本操作单元透传回「开拓力不足」:开拓力与沉浸器估算
        清零、不打跳过标记、已运行次数不动;清零后回开头(兜底成功边)在指南重读再派。
        该状态从 ``ChallengeOrnamentExtraction`` 经 ``UseTrailblazePower`` 原样透传,
        分派对象仍是刷本操作单元而不是执行链。"""
        mission = _make_entry_mission('饰品提取', (CultivationTargetBand.ORNAMENT,))
        plan = _make_entry_plan(mission, plan_times=4)
        _patch_config(monkeypatch, plan, quick_restore=False)
        dispatched = _patch_dispatch(
            monkeypatch, entry_result_status=ChallengeOrnamentExtraction.STATUS_POWER_INSUFFICIENT)
        dispatched_oe = _patch_oe_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 45
        op.qty = 2

        result = op.execute_plan()

        assert result.is_success, f'开拓力不足是成功状态,实际 status={result.status}'
        assert result.status == ChallengeOrnamentExtraction.STATUS_POWER_INSUFFICIENT
        assert len(dispatched) == 1 and len(dispatched_oe) == 0, (
            f'入口型应派刷本操作单元,实际 刷本 {len(dispatched)} 次、执行链 {len(dispatched_oe)} 次'
        )
        assert (op.power, op.qty) == (0, 0), (
            f'开拓力和沉浸器估算都应记成 0,实际 ({op.power}, {op.qty})'
        )
        assert plan.skipped is False, '开拓力不足不算「进行不下去」,不打跳过标记'
        assert plan.run_times == 0, '清估算不记已完成次数'

    def test_check_task_clears_skipped_marks(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """运行起点清掉所有计划项的「本次跳过」标记:上次运行跳过的项这次照常轮到。"""
        mission = _make_entry_mission('凝滞虚影', (CultivationTargetBand.MATERIAL,))
        plan = _make_entry_plan(mission, plan_times=2)
        plan.skipped = True
        config = _make_isolated_config(test_context, tmp_path, [plan])
        monkeypatch.setattr(test_context, 'power_config', config)

        op = TrailblazePowerApp(test_context)
        result = op.check_task()

        assert result.status == TrailblazePowerApp.STATUS_WITH_PLAN, (
            f'清掉标记后应取到计划,实际 status={result.status}'
        )
        assert plan.skipped is False, '起点节点应清掉跳过标记'

    def test_execute_plan_entry_dispatch_params(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """入口型条目按本类型单次开拓力算次数:交给刷本操作单元的 plan_times =
        min(可跑次数, 剩余计划次数),max_power 是可用开拓力;不看位面饰品推荐段的不带 ornament。"""
        mission = _make_entry_mission('侵蚀隧洞', (CultivationTargetBand.CAVERN,))
        plan = _make_entry_plan(mission, plan_times=6)
        _patch_config(monkeypatch, plan, quick_restore=False)
        dispatched = _patch_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 100
        op.qty = 0

        result = op.execute_plan()

        assert result.is_success, f'应照常派发,实际 status={result.status}'
        assert len(dispatched) == 1, f'应派发 1 次,实际 {len(dispatched)}'
        assert dispatched[0].plan_times == 2, (
            f'plan_times 应为 min(100//{_ENTRY_POWER_PER_RUN}, 6)=2,'
            f'实际 {dispatched[0].plan_times}'
        )
        assert dispatched[0].max_power == 100, (
            f'max_power 应为可用开拓力 100,实际 {dispatched[0].max_power}'
        )
        assert dispatched[0].ornament is None, '不看位面饰品推荐段的入口型不带 ornament'

    def test_execute_plan_entry_ornament_dispatch(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """「饰品提取」的「按养成目标」交给刷本操作单元而不是位面饰品提取执行链;
        沉浸器计入可跑次数,存档、预设编队和记账回调带进 ornament。"""
        mission = _make_entry_mission('饰品提取', (CultivationTargetBand.ORNAMENT,))
        plan = _make_entry_plan(mission, plan_times=4, file_num=2, team_name='配队1')
        _patch_config(monkeypatch, plan, quick_restore=False)
        dispatched = _patch_dispatch(monkeypatch)
        dispatched_oe = _patch_oe_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 45
        op.qty = 2

        result = op.execute_plan()

        assert result.is_success, f'应照常派发,实际 status={result.status}'
        assert len(dispatched) == 1 and len(dispatched_oe) == 0, (
            f'入口型分派应排在饰品提取分派前面,实际 刷本 {len(dispatched)} 次、'
            f'执行链 {len(dispatched_oe)} 次'
        )
        assert dispatched[0].plan_times == 3, (
            f'plan_times 应为 min(45//{_ENTRY_POWER_PER_RUN}+2, 4)=3,'
            f'实际 {dispatched[0].plan_times}'
        )
        ornament = dispatched[0].ornament
        assert isinstance(ornament, OrnamentRowParams), (
            f'应带 OrnamentRowParams,实际 {ornament!r}'
        )
        assert (ornament.qty, ornament.file_num, ornament.team_name) == (2, 2, '配队1'), (
            f'沉浸器数、存档、预设编队应取自应用读数与计划项,'
            f'实际 ({ornament.qty}, {ornament.file_num}, {ornament.team_name})'
        )
        assert ornament.on_reward == op.on_oe_get_reward, (
            '记账回调应是应用的 on_oe_get_reward'
        )

    def test_execute_plan_entry_skipped_only_marks_itself(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """进行不下去只跳过自己:入口型打标记、已运行次数与开拓力估算不动,
        后面的计划项照派;同一实例再跑一轮不再派入口型。"""
        entry_mission = _make_entry_mission('凝滞虚影', (CultivationTargetBand.MATERIAL,))
        normal_mission = _make_mission()
        entry_plan = _make_entry_plan(entry_mission, plan_times=2)
        normal_plan = _make_plan(normal_mission)
        config = _make_isolated_config(test_context, tmp_path, [entry_plan, normal_plan])
        monkeypatch.setattr(test_context, 'power_config', config)
        missions = {
            entry_mission.unique_id: entry_mission,
            normal_mission.unique_id: normal_mission,
        }
        monkeypatch.setattr(
            test_context.guide_data, 'get_mission_by_unique_id',
            lambda mission_id: missions.get(mission_id),
        )
        dispatched = _patch_dispatch(
            monkeypatch, entry_result_status=UseTrailblazePower.STATUS_TARGET_SKIPPED)

        op = TrailblazePowerApp(test_context)
        op.power = 100
        op.qty = 0

        result = op.execute_plan()
        assert result.is_success and result.status == UseTrailblazePower.STATUS_TARGET_SKIPPED, (
            f'入口型应以「本次不刷」成功结束,实际 status={result.status}'
        )
        assert entry_plan.skipped is True, '入口型那一项应打上本次跳过标记'
        assert entry_plan.run_times == 0, '跳过不记已完成次数'

        result = op.execute_plan()
        assert result.is_success, f'第二轮应照常派普通副本,实际 status={result.status}'
        assert len(dispatched) == 2, f'两轮共派 2 次,实际 {len(dispatched)}'
        assert dispatched[0].mission is entry_mission and dispatched[1].mission is normal_mission, (
            '第一轮派入口型、第二轮派普通副本,入口型不再被派'
        )
        assert entry_plan.run_times == 0 and op.power == 100, (
            '记账回调一次都没被调用:已完成次数与开拓力估算都不动'
        )

    def test_execute_plan_entry_records_run_times_by_battle_success(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """入口型按次记:记账回调报「完成 4 次、开拓力 40」后,计划项已完成次数加 4,
        开拓力估算扣 40。"""
        mission = _make_entry_mission('侵蚀隧洞', (CultivationTargetBand.CAVERN,))
        plan = _make_entry_plan(mission, plan_times=6)
        config = _make_isolated_config(test_context, tmp_path, [plan])
        monkeypatch.setattr(test_context, 'power_config', config)
        dispatched = _patch_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 100

        result = op.execute_plan()
        dispatched[0].on_battle_success(4, 40)

        assert result.is_success, f'应照常派发,实际 status={result.status}'
        assert plan.run_times == 4, f'已完成次数应加 4,实际 {plan.run_times}'
        assert op.power == 60, f'开拓力估算应扣 40,实际 {op.power}'


class TestTrailblazePowerQuickExtract:
    """快速提取分派与两种「什么都没花」状态的处置(深度沉浸器调度约定,
    出处 src/sr_od/application/trailblaze_power/trailblaze_power_app.py
    execute_plan 的 quick 分支、两个状态判断与 on_oe_quick_extract)。
    QuickExtractOrnament 用替身,挑战面板执行链的替身沿既有桩。
    """

    def test_quick_dispatch_when_enabled_and_listed(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """开关开、深度沉浸器 11、世界在窗口里:派的是 QuickExtractOrnament,
        max_times 不超过深度沉浸器数;回调来一次,deep_qty 减 1、计划项已运行次数加 1。"""
        mission = _make_oe_world_mission('戏剧中人')
        plan = _make_plan(mission)
        plan.plan_times = 2
        config = _make_isolated_config(test_context, tmp_path, [plan])
        monkeypatch.setattr(test_context, 'power_config', config)
        monkeypatch.setattr(
            TrailblazePowerConfig, 'use_deep_immersifier', property(lambda self: True))
        dispatched_oe = _patch_oe_dispatch(monkeypatch)
        dispatched_quick = _patch_quick_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 45
        op.qty = 0
        op.deep_qty = 11

        result = op.execute_plan()

        assert result.is_success, f'应照常派发,实际 status={result.status}'
        assert len(dispatched_quick) == 1 and len(dispatched_oe) == 0, (
            f'应派快速提取,实际 快速提取 {len(dispatched_quick)} 次、执行链 {len(dispatched_oe)} 次'
        )
        # 可跑次数 = 45//40 + 0 + 11 = 12,计划只剩 2 次 -> run_times=2;max_times=min(2,11)=2
        assert dispatched_quick[0].world == '戏剧中人'
        assert dispatched_quick[0].max_times == 2, (
            f'max_times 应为 min(2, 11)=2,实际 {dispatched_quick[0].max_times}'
        )
        assert dispatched_quick[0].max_times <= 11, 'max_times 不得超过深度沉浸器数'
        assert dispatched_quick[0].on_extract_success == op.on_oe_quick_extract, (
            '记账回调应是应用的 on_oe_quick_extract'
        )

        dispatched_quick[0].on_extract_success(1, 1)
        assert op.deep_qty == 10, f'回调一次后深度沉浸器估算应减 1,实际 {op.deep_qty}'
        assert plan.run_times == 1, f'计划项已运行次数应加 1,实际 {plan.run_times}'
        assert op.dispatch_has_progress is True, '完成 1 次应记有进展'

    def test_switch_off_dispatches_challenge(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开关关:派的是挑战面板执行链,可跑次数里没有深度沉浸器。"""
        mission = _make_oe_world_mission('戏剧中人')
        plan = _make_plan(mission)
        _patch_config(monkeypatch, plan, quick_restore=False, use_deep_immersifier=False)
        dispatched_oe = _patch_oe_dispatch(monkeypatch)
        dispatched_quick = _patch_quick_dispatch(monkeypatch)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 45
        op.qty = 1
        op.deep_qty = 11

        result = op.execute_plan()

        assert result.is_success, f'应照常派发,实际 status={result.status}'
        assert len(dispatched_quick) == 0 and len(dispatched_oe) == 1, (
            '开关关着应派挑战面板执行链,不派快速提取'
        )
        # 可跑次数 = 45//40 + 1 = 2,不含深度沉浸器
        assert dispatched_oe[0].run_times == 2, (
            f'可跑次数应为 45//40 + 1 = 2,实际 {dispatched_oe[0].run_times}'
        )

    def test_world_not_listed_status_marks_unavailable(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """快速提取回「窗口里没有这个世界」:日志报「指南数据过期」、世界记进
        quick_extract_unavailable;下一轮可跑次数里没有深度沉浸器,派挑战面板执行链。"""
        mission = _make_oe_world_mission('戏剧中人')
        plan = _make_plan(mission)
        _patch_config(monkeypatch, plan, quick_restore=False, use_deep_immersifier=True)
        dispatched_oe = _patch_oe_dispatch(monkeypatch)
        dispatched_quick = _patch_quick_dispatch(
            monkeypatch, result_status=QuickExtractOrnament.STATUS_WORLD_NOT_LISTED)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 45
        op.qty = 0
        op.deep_qty = 11

        with caplog.at_level(10):
            first = op.execute_plan()
        assert first.is_success, f'「窗口里没有这个世界」是成功状态,实际 status={first.status}'
        assert first.status == QuickExtractOrnament.STATUS_WORLD_NOT_LISTED
        assert '指南数据过期' in caplog.text
        assert op.quick_extract_unavailable == {'戏剧中人'}

        second = op.execute_plan()
        assert second.is_success, f'下一轮应照常派发,实际 status={second.status}'
        assert len(dispatched_quick) == 1 and len(dispatched_oe) == 1, (
            '下一轮应派挑战面板执行链,不再派快速提取'
        )
        assert dispatched_oe[0].run_times == 45 // 40, (
            f'下一轮可跑次数里没有深度沉浸器,应为 45//40,实际 {dispatched_oe[0].run_times}'
        )

    def test_deep_short_status_zeroes_and_stops(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """回「深度沉浸器不够」:deep_qty 记成 0、quick_extract_stopped 记成真,
        下一轮派的是挑战面板执行链。"""
        mission = _make_oe_world_mission('戏剧中人')
        plan = _make_plan(mission)
        _patch_config(monkeypatch, plan, quick_restore=False, use_deep_immersifier=True)
        dispatched_oe = _patch_oe_dispatch(monkeypatch)
        dispatched_quick = _patch_quick_dispatch(
            monkeypatch, result_status=QuickExtractOrnament.STATUS_DEEP_SHORT)
        _patch_mission(monkeypatch, test_context, mission)

        op = TrailblazePowerApp(test_context)
        op.power = 45
        op.qty = 0
        op.deep_qty = 11

        first = op.execute_plan()
        assert first.is_success, f'「深度沉浸器不够」是成功状态,实际 status={first.status}'
        assert first.status == QuickExtractOrnament.STATUS_DEEP_SHORT
        assert op.deep_qty == 0, f'deep_qty 应记成 0,实际 {op.deep_qty}'
        assert op.quick_extract_stopped is True, 'quick_extract_stopped 应记成真'

        second = op.execute_plan()
        assert second.is_success, f'下一轮应照常派发,实际 status={second.status}'
        assert len(dispatched_quick) == 1 and len(dispatched_oe) == 1, (
            '下一轮应派挑战面板执行链,不再派快速提取'
        )
        assert dispatched_oe[0].run_times == 45 // 40, (
            f'下一轮可跑次数里没有深度沉浸器,应为 45//40,实际 {dispatched_oe[0].run_times}'
        )


class _WatchedRunApp(WatchdogOperationMixin, TrailblazePowerApp):
    """带看门狗的 TrailblazePowerApp(跑完整 execute;游戏窗口前置关掉,
    MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext) -> None:
        TrailblazePowerApp.__init__(self, ctx)
        self.need_check_game_win = False


class TestTrailblazePowerRunOnceWhenLoopOff:
    """「循环执行」关着时,一轮跑满回到循环开头清零即完成,不再多跑一遍
    (整应用 execute;出处 trailblaze_power_app.py execute_plan 循环开头对
    check_plan_run_times 返回值的处理)。装配:harness + fast_sleep + 替身,
    配置走独立实例(check_plan_run_times / get_next_plan / add_run_times 全真实)。
    """

    def test_loop_off_completes_after_one_full_round(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """循环关着、一项计划 2 次、开头已跑 0 次(刷新日记在别的日子):
        挑战替身只被派出一轮、派满 2 次(跑满回到循环开头,清零后第二次进入
        「执行开拓力计划」即收尾,不再派发);应用成功收尾,循环开头清零记当天、
        次数归零。"""
        mission = _make_mission()
        plan = TrailblazePowerPlanItem(mission.unique_id, team_num=0, support='none',
                                       plan_times=2)
        config = _make_isolated_config(test_context, tmp_path, [plan])
        config.loop = False
        monkeypatch.setattr(test_context, 'power_config', config)
        monkeypatch.setattr(test_context.guide_data, 'get_mission_by_unique_id',
                            lambda mission_id: mission)
        # 运行记录状态更新不落盘(get_current_dt 走真实,handle_init/收尾零真实副作用)
        monkeypatch.setattr(TrailblazePowerRunRecord, 'update_status',
                            lambda self, new_status, only_status=False: None)

        check_power_count: list[int] = []

        class _FakeCheckPower:
            """读数替身:读到 100 开拓力;记录构造次数供断言。"""

            def __init__(self, ctx: object, read_supplement: bool = False,
                         read_deep_immersifier: bool = False) -> None:
                check_power_count.append(1)

            def execute(self) -> OperationResult:
                return OperationResult(success=True, status='完成',
                                       data=GuidePowerResult(100, 0))

        dispatched: list[object] = []

        class _FakeDispatchOp:
            """挑战替身:execute 模拟打满派发次数——按派发次数记账完成、扣开拓力。"""

            def __init__(self, ctx: object, mission: object, team_num: int,
                         plan_times: int, support: object = None,
                         on_battle_success: object = None,
                         use_fast_ticket: bool = False,
                         quick_restore: bool = True) -> None:
                self.plan_times: int = plan_times
                self.on_battle_success: object = on_battle_success
                dispatched.append(self)

            def execute(self) -> OperationResult:
                if self.on_battle_success is not None:
                    self.on_battle_success(self.plan_times, self.plan_times * _POWER_PER_RUN)
                return OperationResult(success=True, status='完成')

        class _FakeBackOp:
            """回大世界替身:恒成功。"""

            def __init__(self, ctx: object) -> None:
                pass

            def execute(self) -> OperationResult:
                return OperationResult(success=True, status='完成')

        monkeypatch.setattr(trailblaze_power_app, 'GuideCheckPower', _FakeCheckPower)
        monkeypatch.setattr(trailblaze_power_app, 'UseTrailblazePower', _FakeDispatchOp)
        monkeypatch.setattr(trailblaze_power_app, 'BackToNormalWorldPlus', _FakeBackOp)

        op = _WatchedRunApp(test_context)
        op._init_watchdog()  # type: ignore[attr-defined]
        enter_running_state(test_context)
        try:
            with fast_sleep(op):
                result = op.execute()
        finally:
            reset_running_state(test_context, op)

        assert result.success, f'应用应成功收尾:status={result.status!r}'
        assert len(dispatched) == 1 and dispatched[0].plan_times == 2, (
            f'应只为一轮派出且派满计划次数 2,没有第二轮:{len(dispatched)} 次'
        )
        assert check_power_count == [1, 1], (
            f'清零收尾应发生在第二次循环头,不再有第三次读数:{len(check_power_count)} 轮'
        )
        current_dt = op.run_record.get_current_dt()
        assert config.plan_reset_dt == current_dt, (
            f'循环开头应清零并记下当天:{config.plan_reset_dt}'
        )
        assert [i.run_times for i in config.plan_list] == [0], (
            f'清零后已运行次数应归零:{[i.run_times for i in config.plan_list]}'
        )
