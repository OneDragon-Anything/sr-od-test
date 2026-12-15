"""TrailblazePowerConfig 缺省值、落盘、循环清零与预算纯函数测试。

锁的期望表现(出处:src/sr_od/application/trailblaze_power/trailblaze_power_config.py
的 restore_power / use_fast_ticket / plan_reset_dt / check_plan_run_times / compute_power_budget):
- 旧配置文件没有新键时,「补充开拓力」缺省 =「同时使用后备开拓力和燃料」、「快速刷取」缺省 =「不使用」、
  刷新日为空串(空串当成「和今天不同的日子」,升级后第一次全跑满照常清零)。
- save() 落盘数据多写 restore_power / use_fast_ticket / plan_reset_dt 三项,计划列表不丢。
- check_plan_run_times 四条规则:没有计划不动;没全跑满不动(保留进度);全部跑满时
  「循环执行」开着、或者到了新的游戏刷新日才清零并记下日子;开关关着且这一天已经清过不动。
- compute_power_budget:「不使用」只算当前开拓力;许后备加后备;许燃料再按 FUEL_POWER 整份折算。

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
    RestorePowerEnum,
    TrailblazePowerConfig,
    compute_power_budget,
)
from sr_od.interastral_peace_guide.guide_data import SrGuideData

CURRENT_DT = '2026-12-15'


@pytest.fixture(scope='session')
def plan_mission_id() -> str:
    """从提交进仓的指南资产里选一个体力计划关卡 id,保证计划项过得了 init_plan_list 的旧数据过滤。"""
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
                       plan_reset_dt: str | None = None) -> None:
    """写一份 trailblaze_power.yml;plan_reset_dt 不传 = 不写该键(升级前旧文件的样子)。"""
    data: dict = {'plan_list': plan_entries, 'loop': loop}
    if plan_reset_dt is not None:
        data['plan_reset_dt'] = plan_reset_dt
    config_dir = tmp_path / 'config'
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / 'trailblaze_power.yml').write_text(
        yaml.dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')


class TestTrailblazePowerConfig:
    """TrailblazePowerConfig 缺省值、落盘、便捷属性与循环清零。"""

    def test_defaults_on_old_file(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """旧文件没有新键:读到两档缺省与空刷新日,计划照常载入,适配器读到同一缺省。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop=False)
        config = make_config()

        assert config.restore_power == RestorePowerEnum.RESERVE_AND_FUEL.value.value
        assert config.use_fast_ticket == FastTicketEnum.OFF.value.value
        assert config.plan_reset_dt == ''
        assert config.loop is False
        assert [i.run_times for i in config.plan_list] == [1]
        assert config.restore_power_adapter.get_value() == RestorePowerEnum.RESERVE_AND_FUEL.value.value
        assert config.use_fast_ticket_adapter.get_value() == FastTicketEnum.OFF.value.value

    def test_save_writes_new_keys_and_keeps_plan_list(
        self, make_config: Callable[[], TrailblazePowerConfig],
        plan_mission_id: str, tmp_path: Path,
    ) -> None:
        """save() 后三项新键都在落盘数据里且计划列表不丢;重新载入后各键与计划还在。"""
        _write_config_file(tmp_path, [_entry(plan_mission_id, run_times=1)], loop=True)
        config = make_config()
        config.save()

        assert config.data['restore_power'] == RestorePowerEnum.RESERVE_AND_FUEL.value.value
        assert config.data['use_fast_ticket'] == FastTicketEnum.OFF.value.value
        assert config.data['plan_reset_dt'] == ''
        assert config.data['loop'] is True
        assert config.data['plan_list'][0]['run_times'] == 1

        reloaded = make_config()
        assert reloaded.restore_power == RestorePowerEnum.RESERVE_AND_FUEL.value.value
        assert reloaded.use_fast_ticket == FastTicketEnum.OFF.value.value
        assert reloaded.plan_reset_dt == ''
        assert [i.run_times for i in reloaded.plan_list] == [1]

    @pytest.mark.parametrize('option,allow_reserve,allow_fuel,quick_restore_on', [
        (RestorePowerEnum.NONE, False, False, False),
        (RestorePowerEnum.RESERVE_ONLY, True, False, False),
        (RestorePowerEnum.RESERVE_AND_FUEL, True, True, True),
    ])
    def test_restore_convenience_flags(
        self, make_config: Callable[[], TrailblazePowerConfig], option: RestorePowerEnum,
        allow_reserve: bool, allow_fuel: bool, quick_restore_on: bool,
    ) -> None:
        """三个便捷属性只由「补充开拓力」档位推出;quick_restore_on 仅「同时使用」一档为真。"""
        config = make_config()
        config.restore_power = option.value.value

        assert config.allow_reserve_power is allow_reserve
        assert config.allow_fuel is allow_fuel
        assert config.quick_restore_on is quick_restore_on

    def test_use_fast_ticket_enabled(
        self, make_config: Callable[[], TrailblazePowerConfig],
    ) -> None:
        """use_fast_ticket_enabled 仅「有券就用」一档为真。"""
        config = make_config()

        config.use_fast_ticket = FastTicketEnum.ON.value.value
        assert config.use_fast_ticket_enabled is True
        config.use_fast_ticket = FastTicketEnum.OFF.value.value
        assert config.use_fast_ticket_enabled is False

    def test_compute_power_budget(self) -> None:
        """预算按档位加资源:「不使用」与改前逐字相同;许后备加后备;许燃料再按 FUEL_POWER 整份折算。"""
        power, reserve, fuel = 100, 50, 2

        assert compute_power_budget(power, reserve, fuel, RestorePowerEnum.NONE.value.value) == power
        assert compute_power_budget(
            power, reserve, fuel, RestorePowerEnum.RESERVE_ONLY.value.value) == power + reserve
        assert compute_power_budget(
            power, reserve, fuel, RestorePowerEnum.RESERVE_AND_FUEL.value.value,
        ) == power + reserve + fuel * FUEL_POWER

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
