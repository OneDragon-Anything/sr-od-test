"""EchoOfWarApp 历战余响节点测试(节点级,mock + 调节点 + 断言,不连游戏)。

覆盖(details/app-and-switch.md §2.3、§3.3、§4.6):
- ``check_task``(起点,纯配置逻辑,不读截图):
  - 开关开着、账 0 → 「本周次数用完」直接结束;
  - 开关开着、计划列表全跑满、账 3 → 「有开拓力计划」(目标首领不打计划列表也能打);
  - 开关关着、计划列表全跑满 → 「没有开拓力计划」(现状)。
- ``read_target``:开关关着返回「开关关着不读」,读的操作单元没有被构造。
- ``challenge_target``(替身替掉子操作单元):
  - 首行名字对上指南数据:次数 = min(开拓力÷单次, 账)、关卡和配队支援取计划项、
    enter_by_first_row 为真;回调一场成功后计划项已运行次数加到计划次数为止、账减、开拓力减;
  - 首行名字对不上(关卡空):关卡空、配队 0、支援空;回调一场成功后只扣账和开拓力,计划列表不动;
  - 周本操作单元失败:不重试、节点以成功结束(状态字带失败原因),账/开拓力/计划列表不动。
- ``_use_power``(挑战计划):开拓力的账是负数时以「无足够体力 或 无挑战次数」结束,不构造周本操作单元。

注:
- 节点是纯逻辑/替身桩,直接调用节点方法(不走 op.execute(),无需 harness 帧)。
- ``check_task`` 首行 ``ctx.power_config.check_plan_run_times()`` 走真实代码路径
  (test 实例,同旧用例;该函数曾有对空 plan_list 死循环的回归守卫语义)。
- ``left_times`` 经类级 property 双向替身控制(可读可写,不碰共享 run_record、不落盘)。
- 回调里的 ``config.save()`` 置为计数 no-op(零落盘)。
"""

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

import sr_od.application.echo_of_war.echo_of_war_app as app_module
from sr_od.application.echo_of_war.echo_of_war_app import EchoOfWarApp
from sr_od.application.echo_of_war.echo_of_war_config import EchoOfWarConfig
from sr_od.application.echo_of_war.echo_of_war_run_record import EchoOfWarRunRecord
from sr_od.application.trailblaze_power.trailblaze_power_app import TrailblazePowerApp
from sr_od.interastral_peace_guide.echo_of_war_target_reader import (
    EchoOfWarTargetReading,
    EchoOfWarTargetState,
)
from sr_od.interastral_peace_guide.guide_def import (
    GuideCategory,
    GuideMission,
    GuideTab,
)
from sr_od.interastral_peace_guide.guide_read_echo_of_war_target import (
    GuideReadEchoOfWarTarget,
)


def _war_mission() -> GuideMission:
    """一本可控周本关卡(计划项的 mission_id 由它的 unique_id 生成,不依赖资产数据)。"""
    cate = GuideCategory(GuideTab('生存索引'), '历战余响')
    return GuideMission(cate, '不死的神实', 30)


def _needed_reading(mission: GuideMission | None, boss_name: str = '不死的神实') -> EchoOfWarTargetReading:
    """「培养目标需要周本」的读取结果;mission=None 模拟首行名字对不上指南数据。"""
    return EchoOfWarTargetReading(
        state=EchoOfWarTargetState.NEEDED, boss_name=boss_name, mission=mission, detail='测试')


def _patch_read_op(monkeypatch: pytest.MonkeyPatch,
                   reading: EchoOfWarTargetReading | None,
                   status: str, success: bool = True) -> list:
    """桩读培养目标的操作单元,记录构造调用。"""
    instances: list = []

    class _StubRead:
        def __init__(self, ctx) -> None:
            instances.append(self)
            self.reading = reading

        def execute(self) -> SimpleNamespace:
            return SimpleNamespace(success=success, status=status, data=None)

    monkeypatch.setattr(app_module, 'GuideReadEchoOfWarTarget', _StubRead)
    return instances


def _patch_challenge_op(monkeypatch: pytest.MonkeyPatch,
                        success: bool, status: str = '任意') -> dict:
    """桩周本挑战操作单元:记录构造参数;execute 时打一场成功回调。"""
    captured: dict = {}

    class _StubChallenge:
        def __init__(self, ctx, mission, team_num, plan_times,
                     support=None, on_battle_success=None, enter_by_first_row=False) -> None:
            captured['mission'] = mission
            captured['team_num'] = team_num
            captured['plan_times'] = plan_times
            captured['support'] = support
            captured['on_battle_success'] = on_battle_success
            captured['enter_by_first_row'] = enter_by_first_row
            captured['construct_count'] = captured.get('construct_count', 0) + 1

        def execute(self) -> SimpleNamespace:
            if success and captured['on_battle_success'] is not None:
                captured['on_battle_success'](1, 30)
            return SimpleNamespace(success=success, status=status, data=None)

    monkeypatch.setattr(app_module, 'ChallengeEchoOfWar', _StubChallenge)
    return captured


def _patch_left_times(monkeypatch: pytest.MonkeyPatch, initial: int) -> dict:
    """账的类级双向替身(可读可写,不碰共享 run_record、不落盘)。"""
    holder: dict = {'left': initial}
    monkeypatch.setattr(
        EchoOfWarRunRecord, 'left_times',
        property(lambda self: holder['left'],
                 lambda self, value: holder.__setitem__('left', value)))
    return holder


def _patch_plan_list(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                     mission: GuideMission, plan_times: int, team_num: int = 0,
                     support: str = 'none') -> list:
    """计划列表替身(单条,实例级 monkeypatch 自动还原)。"""
    from sr_od.application.trailblaze_power.trailblaze_power_config import (
        TrailblazePowerPlanItem,
    )
    items = [TrailblazePowerPlanItem(mission_id=mission.unique_id, team_num=team_num,
                                     support=support, plan_times=plan_times, run_times=0)]
    monkeypatch.setattr(test_context.echo_of_war_config, 'plan_list', items)
    return items


class TestEchoOfWarApp:
    """EchoOfWarApp 历战余响节点测试。"""

    def _make_op(self, test_context: SrTestContext) -> EchoOfWarApp:
        return EchoOfWarApp(test_context)

    # ---- 起点节点(一条用例、三条断言) ---- #

    def test_check_task_entry_dispatch(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """起点节点按开关和账分派:开关开着账 0 → 「本周次数用完」;
        开关开着、计划列表全跑满、账 3 → 「有开拓力计划」(目标首领不打计划列表也能打);
        开关关着、计划列表全跑满 → 「没有开拓力计划」(现状)。"""
        _patch_left_times(monkeypatch, initial=0)
        op = self._make_op(test_context)
        assert op.check_task().status == EchoOfWarApp.STATUS_NO_TIMES, (
            '开关开着账 0 应为本周次数用完'
        )

        _patch_left_times(monkeypatch, initial=3)
        monkeypatch.setattr(EchoOfWarConfig, 'next_plan_item', property(lambda self: None))
        assert op.check_task().status == TrailblazePowerApp.STATUS_WITH_PLAN, (
            '开关开着计划全跑满仍应为有开拓力计划'
        )

        monkeypatch.setattr(EchoOfWarConfig, 'prefer_cultivation_target',
                            property(lambda self: False))
        assert op.check_task().status == TrailblazePowerApp.STATUS_NO_PLAN, (
            '开关关着计划全跑满应为没有开拓力计划'
        )

    # ---- 读培养目标 ---- #

    def test_read_target_skipped_when_switch_off(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开关关着:「读培养目标」返回「开关关着不读」,读的操作单元没有被构造。"""
        monkeypatch.setattr(EchoOfWarConfig, 'prefer_cultivation_target',
                            property(lambda self: False))
        instances = _patch_read_op(monkeypatch, reading=None,
                                   status=GuideReadEchoOfWarTarget.STATUS_NO_TARGET)
        op = self._make_op(test_context)
        result = op.read_target()

        assert result.status == EchoOfWarApp.STATUS_READ_SKIPPED, (
            f'开关关着应为「开关关着不读」,实际 status={result.status}'
        )
        assert instances == [], f'开关关着不应构造读的操作单元:{instances}'
        assert op.target_reading is None, '不读时不应存读取结果'

    # ---- 挑战目标首领 ---- #

    def test_challenge_target_with_known_mission(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开关开着、首行对上指南数据:次数=min(开拓力÷单次,账)、取计划项配队支援、
        enter_by_first_row 真;一场成功后计划项加到计划次数为止、账减、开拓力减。"""
        mission = _war_mission()
        plan_items = _patch_plan_list(test_context, monkeypatch, mission,
                                      plan_times=1, team_num=2)
        _patch_left_times(monkeypatch, initial=3)
        _patch_read_op(monkeypatch, reading=_needed_reading(mission),
                       status=GuideReadEchoOfWarTarget.STATUS_NEEDED)
        captured = _patch_challenge_op(monkeypatch, success=True)

        save_calls: list[int] = []
        monkeypatch.setattr(type(test_context.echo_of_war_config), 'save',
                            lambda self: save_calls.append(1))

        op = self._make_op(test_context)
        op.power = 100

        read_result = op.read_target()
        assert read_result.status == GuideReadEchoOfWarTarget.STATUS_NEEDED
        result = op.challenge_target()

        assert captured['construct_count'] == 1
        assert captured['mission'] is mission, f'关卡应取读取结果对上的那一项:{captured["mission"]}'
        assert captured['plan_times'] == 3, (
            f'次数应为 min(100//30, 3)=3,实际 {captured["plan_times"]}')
        assert captured['team_num'] == 2, f'配队应取计划项:{captured["team_num"]}'
        assert captured['enter_by_first_row'] is True, '目标阶段应从页签首行进面板'
        assert captured['support'] is None, f'support=none 应翻译为不带支援:{captured["support"]}'

        # 回调(替身 execute 时打)一场成功:已运行次数 min(0+1, 1)=1、账 3-1=2、开拓力 100-30=70
        assert plan_items[0].run_times == 1, (
            f'计划项已运行次数应加到计划次数为止:{plan_items[0].run_times}')
        assert result.status is not None and '打了 1 次' in result.status, (
            f'成功状态字应带打成的场数:{result.status}')
        assert op.power == 70, f'开拓力应少 30:{op.power}'
        holder_left = EchoOfWarRunRecord.left_times.fget(op.run_record)
        assert holder_left == 2, f'账应减 1:{holder_left}'
        assert save_calls, '记回计划项应触发落盘'

    def test_challenge_target_with_unknown_mission(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开关开着、首行对不上指南数据(关卡空):关卡空、配队 0、支援空;
        一场成功后只扣账和开拓力,计划列表不动。"""
        mission = _war_mission()
        plan_items = _patch_plan_list(test_context, monkeypatch, mission,
                                      plan_times=2, team_num=2)
        _patch_left_times(monkeypatch, initial=3)
        _patch_read_op(monkeypatch, reading=_needed_reading(mission=None, boss_name='贪欢的月亮'),
                       status=GuideReadEchoOfWarTarget.STATUS_NEEDED)
        captured = _patch_challenge_op(monkeypatch, success=True)

        monkeypatch.setattr(type(test_context.echo_of_war_config), 'save', lambda self: None)

        op = self._make_op(test_context)
        op.power = 100
        op.read_target()
        op.challenge_target()

        assert captured['mission'] is None, f'对不上时关卡应为空:{captured["mission"]}'
        assert captured['team_num'] == 0, f'没有计划项时配队应为 0:{captured["team_num"]}'
        assert captured['support'] is None, f'支援应为空:{captured["support"]}'
        assert captured['plan_times'] == 3, f'次数仍应为 min(100//30, 3)=3:{captured["plan_times"]}'

        assert all(i.run_times == 0 for i in plan_items), '计划列表哪一项都没变'
        assert op.power == 70, f'开拓力应少 30:{op.power}'
        assert EchoOfWarRunRecord.left_times.fget(op.run_record) == 2, '账应减 1'

    def test_challenge_target_op_fail_success_anyway(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开关开着、周本操作单元失败(进不了面板):不重试、节点以成功结束(带失败原因),
        账、开拓力、计划列表都不变。"""
        mission = _war_mission()
        plan_items = _patch_plan_list(test_context, monkeypatch, mission,
                                      plan_times=2, team_num=2)
        _patch_left_times(monkeypatch, initial=3)
        _patch_read_op(monkeypatch, reading=_needed_reading(mission),
                       status=GuideReadEchoOfWarTarget.STATUS_NEEDED)
        captured = _patch_challenge_op(monkeypatch, success=False, status='点了首行进入没落到挑战画面')

        monkeypatch.setattr(type(test_context.echo_of_war_config), 'save', lambda self: None)

        op = self._make_op(test_context)
        op.power = 100
        op.read_target()
        result = op.challenge_target()

        assert captured['construct_count'] == 1, (
            f'失败不重试,替身只应被构造一次:{captured["construct_count"]}')
        assert result.is_success, f'周本操作单元失败时节点应以成功结束:{result.status}'
        assert '目标首领这次没打成' in result.status and '照计划列表打' in result.status, (
            f'成功状态字应带失败原因和跳过语义:{result.status}')
        assert all(i.run_times == 0 for i in plan_items), '计划列表不动'
        assert op.power == 100, '一场没打成,开拓力不动'
        assert EchoOfWarRunRecord.left_times.fget(op.run_record) == 3, '账不动'

    # ---- 挑战计划 ---- #

    def test_use_power_ends_when_power_negative(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开拓力的账是负数(开拓力读多了、被「开拓力不足」弹窗那一路减 200 减成负数):
        「挑战计划」以「无足够体力 或 无挑战次数」结束,不构造周本挑战操作单元。"""
        mission = _war_mission()
        _patch_plan_list(test_context, monkeypatch, mission, plan_times=1)
        _patch_left_times(monkeypatch, initial=3)
        captured = _patch_challenge_op(monkeypatch, success=True)
        monkeypatch.setattr(test_context.guide_data, 'get_mission_by_unique_id',
                            lambda unique_id: mission)
        monkeypatch.setattr(type(test_context.echo_of_war_config), 'save', lambda self: None)

        op = self._make_op(test_context)
        op.power = -145

        result = op._use_power()

        assert result.is_success and result.status == '无足够体力 或 无挑战次数', (
            f'开拓力是负数时应以「无足够体力 或 无挑战次数」结束,实际 success={result.success} status={result.status}')
        assert captured.get('construct_count', 0) == 0, (
            f'开拓力是负数时不应再去挑战:{captured}')

    # ---- 现有两条:开关关着时的两个分支(显式置假;开关缺省是开) ---- #

    def test_check_task_with_plan(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开关关着:有计划 + 周限次数>0 → STATUS_WITH_PLAN。"""
        monkeypatch.setattr(EchoOfWarConfig, 'prefer_cultivation_target',
                            property(lambda self: False))
        monkeypatch.setattr(
            EchoOfWarConfig, 'next_plan_item', property(lambda self: object())
        )
        _patch_left_times(monkeypatch, initial=3)
        op = self._make_op(test_context)
        result = op.check_task()
        assert result.status == TrailblazePowerApp.STATUS_WITH_PLAN, (
            f'有计划+有次数应为 WITH_PLAN,实际 status={result.status}'
        )

    def test_check_task_no_plan(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """开关关着:无计划(next_plan_item=None)→ STATUS_NO_PLAN。"""
        monkeypatch.setattr(EchoOfWarConfig, 'prefer_cultivation_target',
                            property(lambda self: False))
        monkeypatch.setattr(
            EchoOfWarConfig, 'next_plan_item', property(lambda self: None)
        )
        op = self._make_op(test_context)
        result = op.check_task()
        assert result.status == TrailblazePowerApp.STATUS_NO_PLAN, (
            f'无计划应为 NO_PLAN,实际 status={result.status}'
        )
