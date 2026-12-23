"""TrailblazePowerConfig 缺省值、落盘、循环清零、预算纯函数与「本次跳过」测试。

锁的期望表现(出处:src/sr_od/application/trailblaze_power/trailblaze_power_config.py
的 quick_restore / use_fast_ticket / plan_reset_dt / check_plan_run_times / compute_power_budget
/ get_next_plan / add_plan):
- 旧配置文件没有新键时,「快捷补充开拓力」缺省 = 开、「快速刷取」缺省 =「不使用」、
  刷新日为空串(空串当成「和今天不同的日子」,升级后第一次全跑满照常清零)。
- save() 落盘数据多写 quick_restore / use_fast_ticket / plan_reset_dt 三项,计划列表不丢;
  关着「快捷补充开拓力」落盘重载后还是关。
- check_plan_run_times 四条规则:没有计划不动;没全跑满不动(保留进度);全部跑满时
  「循环执行」开着、或者到了新的游戏刷新日才清零并记下日子;开关关着且这一天已经清过不动;
  返回值=这一次检查有没有发生清零。
- compute_power_budget:开关关 = 只算当前开拓力;开 = 开拓力 + 后备 + 燃料按 FUEL_POWER 整份折算。
- 「本次跳过」(出处:src/sr_od/application/trailblaze_power/trailblaze_power_config.py
  的 get_next_plan / check_plan_run_times / add_plan):已跳过的项不被
  get_next_plan 取到;清零时已跳过的项算跑满、已运行次数置 0(不照旧减成负数);
  add_plan 的默认取第一个具体副本,不取排第一的「按养成目标」。

配置落盘一律经工作目录重定向进 pytest 的 tmp_path,不碰真实配置。
"""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import yaml

from one_dragon.utils import os_utils
from sr_od.application.trailblaze_power.trailblaze_power_config import (
    FUEL_POWER,
    FastTicketEnum,
    TrailblazePowerConfig,
    TrailblazePowerPlanItem,
    compute_ornament_capacity,
    compute_power_budget,
)
from sr_od.interastral_peace_guide.guide_data import SrGuideData
from sr_od.interastral_peace_guide.guide_def import GuideCategory, GuideMission

CURRENT_DT = '2026-12-15'


@pytest.fixture(scope='session')
def plan_mission_id() -> str:
    """从提交进仓的指南资产里选一个体力计划关卡 id,保证计划项过得了 init_plan_list 的旧数据过滤。

    取数排第一的是该分类的入口型条目「按养成目标」——它同样是可解析的合法关卡 id;
    需要具体副本的用例用 ``_concrete_mission`` 显式取,不要用本夹具。
    """
    data = SrGuideData()
    category = data.get_category_list_in_power_plan()[0].value
    mission = data.get_mission_list_in_power_plan(category)[0].value
    return mission.unique_id


@pytest.fixture()
def make_config(tmp_path: Path) -> Iterator[Callable[[], TrailblazePowerConfig]]:
    """把项目工作目录指到 tmp_path(配置落盘只进临时目录,结束恢复);
    给出配置构造工厂。指南数据在重定向前按真实资产加载(只读)。"""
    guide_data = SrGuideData()
    os_utils.set_work_dir(tmp_path)
    try:
        yield lambda: TrailblazePowerConfig(guide_data, instance_idx=None)
    finally:
        os_utils.set_work_dir(None)


def _entry(mission_id: str, run_times: int, plan_times: int = 2) -> dict:
    """一条计划条目,字段与 save() 落盘的结构一致。"""
    return {
        'mission_id': mission_id,
        'team_num': 0,
        'file_num': 0,
        'team_name': '',
        'support': 'none',
        'plan_times': plan_times,
        'run_times': run_times,
        'diff': 0,
    }


def _write_config_file(tmp_path: Path, plan_entries: list[dict], loop: bool,
                       plan_reset_dt: str | None = None,
                       quick_restore: bool | None = None) -> None:
    """写一份 trailblaze_power.yml;plan_reset_dt / quick_restore 不传 = 不写该键(旧文件的样子)。"""
    data: dict = {'plan_list': plan_entries, 'loop': loop}
    if plan_reset_dt is not None:
        data['plan_reset_dt'] = plan_reset_dt
    if quick_restore is not None:
        data['quick_restore'] = quick_restore
    config_dir = tmp_path / 'config'
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / 'trailblaze_power.yml').write_text(
        yaml.dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')


def _power_category(data: SrGuideData, cn: str) -> GuideCategory:
    """按中文名取体力计划分类。"""
    return next(i.value for i in data.get_category_list_in_power_plan() if i.value.cn == cn)


def _entry_mission(data: SrGuideData, cate_cn: str) -> GuideMission:
    """分类的「按养成目标」条目(真实数据取数排第一,由 test_guide_data 锁)。"""
    return data.get_mission_list_in_power_plan(_power_category(data, cate_cn))[0].value


def _concrete_mission(data: SrGuideData, cate_cn: str) -> GuideMission:
    """分类的第一个具体副本(排第一的是「按养成目标」,其后是具体副本)。"""
    return data.get_mission_list_in_power_plan(_power_category(data, cate_cn))[1].value


def _plan_item(mission: GuideMission, plan_times: int, run_times: int = 0,
               skipped: bool = False) -> TrailblazePowerPlanItem:
    """一条计划项,可带「本次跳过」标记(标记只在内存里,落盘结构没有它)。"""
    item = TrailblazePowerPlanItem(mission.unique_id, team_num=0, support='none',
                                   plan_times=plan_times, run_times=run_times)
    item.skipped = skipped
    return item


class TestTrailblazePowerConfig:
    """TrailblazePowerConfig 缺省值、落盘、便捷属性与循环清零。"""

    def test_defaults_on_old_file(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """旧文件没有新键:「快捷补充开拓力」缺省开、两档其余缺省与空刷新日,计划照常载入。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop=False)
        config = make_config()

        assert config.quick_restore is True
        assert config.use_fast_ticket == FastTicketEnum.OFF.value.value
        assert config.plan_reset_dt == ''
        assert config.loop is False
        assert [i.run_times for i in config.plan_list] == [1]
        assert config.use_fast_ticket_adapter.get_value() == FastTicketEnum.OFF.value.value

    def test_quick_restore_switch_and_persist(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """开关两档:关着落盘重载后还是关,适配器读到同一值;开着是缺省。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop=True,
                           quick_restore=False)
        config = make_config()
        assert config.quick_restore is False
        assert config.quick_restore_adapter.get_value() is False

        config.quick_restore = True
        reloaded = make_config()
        assert reloaded.quick_restore is True

    def test_save_writes_new_keys_and_keeps_plan_list(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """save() 后新键都在落盘数据里且计划列表不丢;重新载入后各键与计划还在。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop=True)
        config = make_config()
        config.quick_restore = False
        config.save()

        assert config.data['quick_restore'] is False
        assert config.data['use_fast_ticket'] == FastTicketEnum.OFF.value.value
        assert config.data['plan_reset_dt'] == ''
        assert config.data['loop'] is True
        assert config.data['plan_list'][0]['run_times'] == 1

        reloaded = make_config()
        assert reloaded.quick_restore is False
        assert reloaded.use_fast_ticket == FastTicketEnum.OFF.value.value
        assert reloaded.plan_reset_dt == ''
        assert [i.run_times for i in reloaded.plan_list] == [1]

    def test_use_fast_ticket_enabled(
        self, make_config: Callable[[], TrailblazePowerConfig],
    ) -> None:
        """use_fast_ticket_enabled 仅「有券就用」一档为真。"""
        config = make_config()

        config.use_fast_ticket = FastTicketEnum.ON.value.value
        assert config.use_fast_ticket_enabled is True
        config.use_fast_ticket = FastTicketEnum.OFF.value.value
        assert config.use_fast_ticket_enabled is False

    def test_use_deep_immersifier_default_on(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """旧文件没有 use_deep_immersifier:「位面饰品沉浸器」缺省开,适配器读到开。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop=True)
        config = make_config()

        assert config.use_deep_immersifier is True
        assert config.use_deep_immersifier_adapter.get_value() is True

    def test_use_deep_immersifier_switch_and_persist(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """拨成关、save()、重新加载还是关;落盘数据里有这一键。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop=True)
        config = make_config()
        config.use_deep_immersifier = False
        config.save()

        assert config.data['use_deep_immersifier'] is False
        reloaded = make_config()
        assert reloaded.use_deep_immersifier is False

    def test_compute_ornament_capacity(self) -> None:
        """可跑次数 = 开拓力够刷的次数 + 沉浸器数 + 深度沉浸器数(45//40=1,1+1+11=13)。"""
        assert compute_ornament_capacity(45, 40, 1, 11) == 13

    def test_compute_power_budget(self) -> None:
        """预算按开关两档算:关 = 只算当前开拓力;开 = 开拓力 + 后备 + 燃料按 FUEL_POWER 整份折算。"""
        power, reserve, fuel = 100, 50, 2

        assert compute_power_budget(power, reserve, fuel, False) == power
        assert compute_power_budget(
            power, reserve, fuel, True,
        ) == power + reserve + fuel * FUEL_POWER

    def test_loop_string_value_normalized(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """旧文件把 loop 存成文字:'true' 读成 True、'false' 读成 False(去空白、不分大小写);
        赋值落盘写回的是布尔。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop='true')
        config = make_config()
        assert config.loop is True

        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop='False')
        config = make_config()
        assert config.loop is False

        config.loop = True
        config.save()
        assert config.data['loop'] is True
        reloaded = make_config()
        assert reloaded.loop is True

    def test_check_no_plan_noop(
        self, make_config: Callable[[], TrailblazePowerConfig], tmp_path: Path,
    ) -> None:
        """规则1:没有计划时不动,不落盘、不记刷新日。"""
        _write_config_file(tmp_path, [], loop=True)
        config = make_config()
        config.check_plan_run_times(CURRENT_DT)

        reloaded = make_config()
        assert reloaded.plan_list == []
        assert 'plan_reset_dt' not in reloaded.data

    def test_check_incomplete_plan_progress_kept(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """规则2:没全跑满时保留进度(分几天刷完一个计划不受影响),不落盘、不记刷新日。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop=False)
        config = make_config()
        config.check_plan_run_times(CURRENT_DT)

        reloaded = make_config()
        assert [i.run_times for i in reloaded.plan_list] == [1]
        assert 'plan_reset_dt' not in reloaded.data

    def test_check_all_complete_loop_on_resets(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """规则3(循环执行开):全部跑满即清零,并记下当天的刷新日。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=2)], loop=True)
        config = make_config()
        config.check_plan_run_times(CURRENT_DT)

        reloaded = make_config()
        assert [i.run_times for i in reloaded.plan_list] == [0]
        assert reloaded.plan_reset_dt == CURRENT_DT

    @pytest.mark.parametrize('pre_reset_dt', [None, '2026-12-14'])
    def test_check_all_complete_new_day_resets(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path, pre_reset_dt: str | None,
    ) -> None:
        """规则3(新的一天):开关关着、刷新日变了 → 清零并记下日子;
        缺键(=空串,升级后第一次)也算变了,照常清零。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=2)], loop=False,
                           plan_reset_dt=pre_reset_dt)
        config = make_config()
        config.check_plan_run_times(CURRENT_DT)

        reloaded = make_config()
        assert [i.run_times for i in reloaded.plan_list] == [0]
        assert reloaded.plan_reset_dt == CURRENT_DT

    def test_check_all_complete_same_day_loop_off_noop(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """规则4:开关关着且这一天已经清过 → 不动,已运行次数与刷新日都留在原值。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=2)], loop=False,
                           plan_reset_dt=CURRENT_DT)
        config = make_config()
        config.check_plan_run_times(CURRENT_DT)

        reloaded = make_config()
        assert [i.run_times for i in reloaded.plan_list] == [2]
        assert reloaded.plan_reset_dt == CURRENT_DT

    def test_check_return_reports_whether_reset(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """返回值=这一次检查有没有清零:循环关着、清零日子是别的日子、有一项没跑满
        → 假、已运行次数不动;各项跑到计划次数再检查 → 真、清零;同一天再检查 → 假。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop=False)
        config = make_config()

        assert config.check_plan_run_times(CURRENT_DT) is False
        assert [i.run_times for i in config.plan_list] == [1]

        config.plan_list[0].run_times = 2
        assert config.check_plan_run_times(CURRENT_DT) is True
        assert [i.run_times for i in config.plan_list] == [0]
        assert config.plan_reset_dt == CURRENT_DT

        assert config.check_plan_run_times(CURRENT_DT) is False
        assert [i.run_times for i in config.plan_list] == [0]

    def test_check_all_zero_plan_times_terminates(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """plan_times=0 的计划不排产、永远算跑满;全列表都是它时清零照样记日子落盘,不死循环。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=0, plan_times=0)], loop=True)
        config = make_config()
        config.check_plan_run_times(CURRENT_DT)

        reloaded = make_config()
        assert [i.run_times for i in reloaded.plan_list] == [0]
        assert reloaded.plan_reset_dt == CURRENT_DT

    def test_get_next_plan_skips_skipped(
        self, make_config: Callable[[], TrailblazePowerConfig],
    ) -> None:
        """已跳过的项不被取到:列表头的入口型已跳过,不传上次计划取到的是后面的具体副本。"""
        config = make_config()
        data = config.guide_data
        config.plan_list = [
            _plan_item(_entry_mission(data, '侵蚀隧洞'), 6, run_times=2, skipped=True),
            _plan_item(_concrete_mission(data, '侵蚀隧洞'), 2, run_times=0),
        ]

        plan = config.get_next_plan()

        assert plan is config.plan_list[1]

    def test_check_skipped_item_counts_full_and_zeroed(
        self, make_config: Callable[[], TrailblazePowerConfig],
    ) -> None:
        """已跳过的项算跑满、不拖住清零;清零时它置 0、不照旧减成负数,落盘重载无负数。"""
        config = make_config()
        data = config.guide_data
        config.plan_list = [
            _plan_item(_entry_mission(data, '侵蚀隧洞'), 6, run_times=2, skipped=True),
            _plan_item(_concrete_mission(data, '侵蚀隧洞'), 2, run_times=2),
        ]

        config.check_plan_run_times(CURRENT_DT)

        assert [i.run_times for i in config.plan_list] == [0, 0]
        reloaded = make_config()
        assert [i.run_times for i in reloaded.plan_list] == [0, 0]

    def test_add_plan_defaults_to_concrete_mission(
        self, make_config: Callable[[], TrailblazePowerConfig],
    ) -> None:
        """「新增」的默认取第一个具体副本,不取排第一的「按养成目标」。"""
        config = make_config()

        config.add_plan()

        added = config.plan_list[-1]
        assert added.mission is not None
        assert not added.mission.target_entry
