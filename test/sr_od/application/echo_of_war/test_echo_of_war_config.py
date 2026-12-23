"""EchoOfWarConfig「优先养成目标」开关的缺省、落盘、保存测试。

锁设计约定(details/app-and-switch.md §4.1、§4.2):
- 旧配置文件没有这个字段时读进来是开(缺省真)。
- 关掉以后重新载入还是关,适配器读到同一个值。
- save() 以后落盘数据里有这个字段,计划列表不丢。

配置落盘一律经工作目录重定向进 pytest 的 tmp_path,不碰真实配置。
"""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import yaml

from one_dragon.utils import os_utils
from sr_od.application.echo_of_war.echo_of_war_config import (
    EchoOfWarConfig,
    get_war_mission_list,
)
from sr_od.interastral_peace_guide.guide_data import SrGuideData


@pytest.fixture(scope='session')
def war_mission_id() -> str:
    """从提交进仓的指南资产里选一个历战余响关卡 id,旧文件的计划条目要能过 init_plan_list 的旧数据过滤。

    用生产代码同款取法,不写死关卡个数(游戏版本更新加关卡不受影响)。
    """
    data = SrGuideData()
    war_list = get_war_mission_list(data)
    assert war_list, '指南资产里应有历战余响关卡'
    return war_list[0].unique_id


@pytest.fixture()
def make_config(tmp_path: Path, war_mission_id: str) -> Iterator[Callable[[], EchoOfWarConfig]]:
    """把项目工作目录指到 tmp_path(配置落盘只进临时目录,结束恢复);
    给出配置构造工厂。指南数据在重定向前按真实资产加载(只读)。"""
    guide_data = SrGuideData()
    os_utils.set_work_dir(tmp_path)
    try:
        yield lambda: EchoOfWarConfig(guide_data, instance_idx=None)
    finally:
        os_utils.set_work_dir(None)


def _write_config_file(tmp_path: Path, plan_entries: list[dict]) -> None:
    """写一份 echo_of_war.yml;不写 prefer_cultivation_target(旧文件的样子)。"""
    data: dict = {'plan_list': plan_entries}
    config_dir = tmp_path / 'config'
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / 'echo_of_war.yml').write_text(
        yaml.dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')


def _entry(mission_id: str, run_times: int = 1) -> dict:
    """一条计划条目,字段与 save() 落盘的结构一致。"""
    return {
        'mission_id': mission_id,
        'team_num': 0,
        'support': 'none',
        'plan_times': 2,
        'run_times': run_times,
        'diff': 0,
    }


def test_prefer_cultivation_target_default_switch_and_save(
    make_config: Callable[[], EchoOfWarConfig],
    war_mission_id: str, tmp_path: Path,
) -> None:
    """旧文件没有这个字段读进来是开;关掉重载还是关、适配器同值;save() 落盘含字段且计划列表不丢。"""
    _write_config_file(tmp_path, [_entry(war_mission_id)])
    config = make_config()
    assert config.prefer_cultivation_target is True, '旧文件没有字段应缺省开'
    assert config.prefer_cultivation_target_adapter.get_value() is True, '适配器缺省应同值'

    config.prefer_cultivation_target = False
    reloaded = make_config()
    assert reloaded.prefer_cultivation_target is False, '关掉落盘重载后应还是关'
    assert config.prefer_cultivation_target_adapter.get_value() is False, '适配器应读到同一个值'

    config.save()
    assert config.data['prefer_cultivation_target'] is False, 'save() 落盘数据应含这个字段'
    assert config.data['plan_list'][0]['run_times'] == 1, 'save() 后计划列表不丢'
    reloaded2 = make_config()
    assert reloaded2.prefer_cultivation_target is False
    # init_plan_list 全量补齐:旧条目之外还会补齐其余周本,这里只断言旧条目还在
    assert reloaded2.plan_list[0].mission_id == war_mission_id, '重新载入后旧条目还在'
    assert reloaded2.plan_list[0].run_times == 1, '重新载入后旧条目的次数还在'
