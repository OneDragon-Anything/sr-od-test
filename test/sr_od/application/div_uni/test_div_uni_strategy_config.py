"""差分宇宙策略配置的测试:加载校验、to_strategy、出厂样本一致性。

锁的设计约定(开发 skill ``sr-od-dev-div-uni`` 的 ``SKILL.md`` §3、§3.1):
- 加载即校验,不对抛 ValueError 且文字点出第几条:事件清单结构/条目/重复/
  跨档位相近标题、商店种类、三个开关、黑名单重复与和优先级互斥、楼层类型
  优先级的类型名与重复、三份优先级名单(祝福/奇物/方程)的条目类型与重复;
- 名字在数据表里对不上不在加载时报错;
- to_strategy() 生成与配置一一对应的纯数据;
- 复制取目录里不重名的新名字(原名-副本、原名-副本2)并立刻存盘;
- 改名的名字校验:空、文件名非法字符、.sample 结尾都拦下且名字保持原样;
- 上下文的策略属性用时现取:改账号配置里记的名字,再取属性就是新那份;
- 楼层类型优先级缺键读到默认顺序;
- 出厂样本:事件清单每条能在事件表找到同事件同标题行(统一写法后比),
  祝福/奇物/方程名字对得上数据表且乐园漫记可用,curio_priority 不含负面
  和加权奇物,黑名单名字对得上,楼层类型优先级与默认顺序一致。
配置对象用 mock 或临时目录构造,不往项目目录写文件。
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from one_dragon.utils import os_utils
from sr_od.application.div_uni.div_uni_config import DivUniConfig
from sr_od.application.div_uni.div_uni_strategy_config import (
    DEFAULT_LEVEL_TYPE_PRIORITY,
    DivUniStrategyConfig,
    validate_div_uni_strategy_data,
)
from sr_od.application.div_uni.operations.run.div_uni_strategy import (
    normalize_text,
)
from sr_od.context.sr_context import SrContext
from sr_od.services.div_uni.div_uni_service import DivUniService

FACTORY_SAMPLE_NAMES = ['默认-通用', '默认-耀变流', '默认-逆会心流', '默认-基础伤害流']


def _valid_data() -> dict:
    """一份通过校验的最小配置数据(十个字段齐全)。"""
    return {
        'event_option_priority': {
            'prefer': [{'event': '事件甲', 'option': '选项甲'}],
            'avoid': [{'event': '事件乙', 'option': '选项乙'}],
        },
        'shop_type_priority': ['祝福商店'],
        'level_type_priority': ['财富', '战斗'],
        'bless_priority': ['祝福甲'],
        'curio_priority': ['奇物甲'],
        'curio_blacklist': ['奇物乙'],
        'equation_priority': ['方程甲'],
        'bless_buy_priority_only': True,
        'curio_buy_priority_only': True,
        'equation_buy_priority_only': True,
    }


def _make_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                 data: dict, name: str = '测试配置') -> DivUniStrategyConfig:
    """在临时目录写一份配置文件并走真实加载路径构造(校验在构造里发生)。"""
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path))
    _write_config_file(tmp_path, name, data)
    return DivUniStrategyConfig(name)


def _write_config_file(tmp_path: Path, name: str, data: dict) -> None:
    """只在临时目录写一份配置文件,不构造对象。"""
    (tmp_path / f'{name}.yml').write_text(
        yaml.dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')


# ---- 加载校验:事件选项优先级的四种报错 ----


def test_event_priority_requires_exactly_prefer_and_avoid(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """事件清单不是正好有 prefer、avoid 两个键 → ValueError。"""
    data = _valid_data()
    data['event_option_priority'] = {'prefer': []}
    with pytest.raises(ValueError, match='prefer、avoid'):
        _make_config(tmp_path, monkeypatch, data)


def test_event_entry_requires_event_and_option_keys(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """条目缺 option 键 → ValueError,且报错点出第几条。"""
    data = _valid_data()
    data['event_option_priority'] = {'prefer': [{'event': '事件甲'}], 'avoid': []}
    with pytest.raises(ValueError, match='第 1 条.*event、option'):
        _make_config(tmp_path, monkeypatch, data)


def test_event_entry_rejects_empty_value(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """条目的 option 是空串 → ValueError,且报错点出第几条。"""
    data = _valid_data()
    data['event_option_priority'] = {
        'prefer': [{'event': '事件甲', 'option': '选项甲'},
                   {'event': '事件乙', 'option': ''}],
        'avoid': []}
    with pytest.raises(ValueError, match='第 2 条'):
        _make_config(tmp_path, monkeypatch, data)


def test_event_entry_duplicate_in_same_list_rejected(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """同一个名单里重复 → ValueError,且报错点出第几条。"""
    data = _valid_data()
    data['event_option_priority'] = {
        'prefer': [{'event': '事件甲', 'option': '选项甲'},
                   {'event': '事件甲', 'option': '选项甲'}],
        'avoid': []}
    with pytest.raises(ValueError, match='第 2 条.*重复'):
        _make_config(tmp_path, monkeypatch, data)


def test_event_entry_in_both_lists_rejected(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """同一条同时出现在两个名单 → ValueError。"""
    data = _valid_data()
    data['event_option_priority'] = {
        'prefer': [{'event': '事件甲', 'option': '选项甲'}],
        'avoid': [{'event': '事件甲', 'option': '选项甲'}]}
    with pytest.raises(ValueError, match='同时出现在'):
        _make_config(tmp_path, monkeypatch, data)


def test_similar_titles_across_tiers_rejected(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """同一事件两条标题行两个方向都相近却分在两个档位 → ValueError。"""
    data = _valid_data()
    data['event_option_priority'] = {
        'prefer': [{'event': '事件甲', 'option': '打不开的门。'}],
        'avoid': [{'event': '事件甲', 'option': '打不开的门!'}]}
    with pytest.raises(ValueError, match='档位不同'):
        _make_config(tmp_path, monkeypatch, data)


# ---- 加载校验:商店种类、开关、黑名单 ----


def test_shop_type_priority_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """商店种类只允许三种,且不重复。"""
    data = _valid_data()
    data['shop_type_priority'] = ['福袋商店']
    with pytest.raises(ValueError, match='只能是'):
        _make_config(tmp_path, monkeypatch, data)

    data['shop_type_priority'] = ['祝福商店', '祝福商店']
    with pytest.raises(ValueError, match='重复'):
        _make_config(tmp_path, monkeypatch, data)


@pytest.mark.parametrize('bad_value, message_part', [
    ('战斗', '必须是名单'),
    (['战斗', '天外飞仙'], '只能是'),
    (['战斗', '战斗'], '重复'),
])
def test_level_type_priority_rejected(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        bad_value: object, message_part: str) -> None:
    """楼层类型优先级不是名单、有读卡面名单外的类型名、有重复 → ValueError。"""
    data = _valid_data()
    data['level_type_priority'] = bad_value
    with pytest.raises(ValueError, match=message_part):
        _make_config(tmp_path, monkeypatch, data)


def test_level_type_priority_defaults_when_missing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """配置里没写 level_type_priority 键:读到的是默认顺序(构造即校验,
    默认顺序本身合法这条也在这一步锁住)。"""
    data = _valid_data()
    del data['level_type_priority']
    config = _make_config(tmp_path, monkeypatch, data)
    assert config.level_type_priority == list(DEFAULT_LEVEL_TYPE_PRIORITY)


def test_buy_switch_must_be_bool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """「只购买优先级」开关必须是真或假。"""
    data = _valid_data()
    data['curio_buy_priority_only'] = 'yes'
    with pytest.raises(ValueError, match='true 或 false'):
        _make_config(tmp_path, monkeypatch, data)


def test_curio_blacklist_rules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """黑名单不重复,也不能和奇物优先级是同一个奇物。"""
    data = _valid_data()
    data['curio_blacklist'] = ['奇物乙', '奇物乙']
    with pytest.raises(ValueError, match='重复'):
        _make_config(tmp_path, monkeypatch, data)

    data['curio_blacklist'] = ['奇物甲']
    with pytest.raises(ValueError, match='不能是同一个奇物'):
        _make_config(tmp_path, monkeypatch, data)


# ---- 加载校验:三份优先级名单 ----


@pytest.mark.parametrize('prop, bad_value, message_part', [
    ('bless_priority', ['祝福甲', 2], '必须是文字'),
    ('curio_priority', ['奇物甲', 2], '必须是文字'),
    ('equation_priority', ['方程甲', 2], '必须是文字'),
    ('bless_priority', ['祝福甲', '祝福甲'], '重复'),
    ('curio_priority', ['奇物甲', '奇物甲'], '重复'),
    ('equation_priority', ['方程甲', '方程甲'], '重复'),
])
def test_priority_list_rules(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        prop: str, bad_value: object, message_part: str) -> None:
    """三份优先级名单和黑名单走同一套校验:条目必须是文字、不重复,
    不对加载抛 ValueError(名单里的条目之后要拿去拼警告文字,非文字条目
    在加载时拦下)。"""
    data = _valid_data()
    data[prop] = bad_value
    with pytest.raises(ValueError, match=message_part):
        _make_config(tmp_path, monkeypatch, data)


# ---- 名字对不上数据表不在加载时报错 ----


def test_unknown_names_do_not_fail_loading(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """名单里的名字数据表查无(写错字)不报错:那份配置照常打开,
    对不上的条目只是不生效。"""
    data = _valid_data()
    data['bless_priority'] = ['写错字的祝福名']
    config = _make_config(tmp_path, monkeypatch, data)
    assert config.bless_priority == ['写错字的祝福名']


# ---- to_strategy ----


def test_to_strategy_maps_all_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """to_strategy() 生成与配置一一对应的纯数据。"""
    config = _make_config(tmp_path, monkeypatch, _valid_data())
    strategy = config.to_strategy()
    assert [(e.event, e.option) for e in strategy.event_option_priority['prefer']] \
        == [('事件甲', '选项甲')]
    assert [(e.event, e.option) for e in strategy.event_option_priority['avoid']] \
        == [('事件乙', '选项乙')]
    assert strategy.shop_type_priority == ['祝福商店']
    assert strategy.level_type_priority == ['财富', '战斗']
    assert strategy.bless_priority == ['祝福甲']
    assert strategy.curio_priority == ['奇物甲']
    assert strategy.curio_blacklist == ['奇物乙']
    assert strategy.equation_priority == ['方程甲']
    assert strategy.bless_buy_priority_only is True
    assert strategy.curio_buy_priority_only is True
    assert strategy.equation_buy_priority_only is True


# ---- 复制、改名、删除 ----


def test_copy_new_then_rename_keeps_source_file(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """复制一份用户配置后改名:复制来源那份文件还在,新名字那份是复制后的内容。"""
    config = _make_config(tmp_path, monkeypatch, _valid_data(), name='我的配置')
    config.copy_new()
    config.update_module_name('新名字')
    assert (tmp_path / '我的配置.yml').exists(), '复制来源的用户文件不能被删'
    assert (tmp_path / '新名字.yml').exists()
    assert not (tmp_path / '我的配置_copy.yml').exists()
    assert yaml.safe_load(
        (tmp_path / '新名字.yml').read_text(encoding='utf-8')) == _valid_data()


def test_rename_to_existing_name_rejected(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """改成一个已存在的配置名 → ValueError:不写盘、那份已有配置不动、
    对象的名字保持原来的。"""
    _make_config(tmp_path, monkeypatch, _valid_data(), name='已有配置')
    config = _make_config(tmp_path, monkeypatch, _valid_data(), name='要改名的')
    with pytest.raises(ValueError, match='已经有一份叫「已有配置」的配置'):
        config.update_module_name('已有配置')
    assert yaml.safe_load(
        (tmp_path / '已有配置.yml').read_text(encoding='utf-8')) == _valid_data()
    assert (tmp_path / '要改名的.yml').exists()
    assert config.module_name == '要改名的'


def test_delete_rejects_sample_and_deletes_user_file(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """出厂预设不能删(ValueError、文件还在);用户配置照常删。"""
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path))
    sample_path = tmp_path / '默认-测试.sample.yml'
    sample_path.write_text(
        yaml.dump(_valid_data(), allow_unicode=True, sort_keys=False), encoding='utf-8')
    sample = DivUniStrategyConfig('默认-测试')
    with pytest.raises(ValueError, match='出厂预设不能删'):
        sample.delete()
    assert sample_path.exists(), '出厂样本文件不能被删'

    user = _make_config(tmp_path, monkeypatch, _valid_data(), name='用户配置')
    user.delete()
    assert not (tmp_path / '用户配置.yml').exists()


def test_copy_twice_gets_two_files(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """连续复制两次得到两份不同的文件:「原名-副本」「原名-副本2」,复制完
    磁盘上就有文件,先复制的那份没被后一次复制盖掉。"""
    source = _make_config(tmp_path, monkeypatch, _valid_data(), name='我的配置')
    source.copy_new()
    assert source.module_name == '我的配置-副本'
    assert (tmp_path / '我的配置-副本.yml').exists(), '复制完文件就在磁盘上'
    assert yaml.safe_load(
        (tmp_path / '我的配置-副本.yml').read_text(encoding='utf-8')) == _valid_data()

    second = _make_config(tmp_path, monkeypatch, _valid_data(), name='我的配置')
    second.copy_new()
    assert second.module_name == '我的配置-副本2'
    assert (tmp_path / '我的配置-副本2.yml').exists()
    assert yaml.safe_load(
        (tmp_path / '我的配置-副本.yml').read_text(encoding='utf-8')) == _valid_data(), \
        '先复制的那份不能被后一次复制盖掉'
    assert yaml.safe_load(
        (tmp_path / '我的配置-副本2.yml').read_text(encoding='utf-8')) == _valid_data()


@pytest.mark.parametrize('bad_name', [
    '', '   ',
    '带\\反斜杠', '带/斜杠', '带:冒号', '带*星号', '带?问号',
    '带"引号', '带<尖括号', '带>尖括号', '带|竖线',
    '默认.sample',
])
def test_rename_rejects_invalid_name(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_name: str) -> None:
    """改名为空、含文件名非法字符或以 .sample 结尾 → ValueError,
    对象的名字和磁盘上的文件都保持原样。"""
    config = _make_config(tmp_path, monkeypatch, _valid_data(), name='原名')
    with pytest.raises(ValueError):
        config.update_module_name(bad_name)
    assert config.module_name == '原名'
    assert (tmp_path / '原名.yml').exists()


class _StrategyPropertyContext(SrContext):
    """测策略属性的轻量替身:借用 SrContext 的属性和查找方法,不走真实构造
    (真实构造要读游戏配置、建识别服务);属性读取只会用到 div_uni_config。"""

    def __init__(self) -> None:
        self.div_uni_config: DivUniConfig = DivUniConfig()


def test_strategy_config_property_reads_fresh_name(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """「当前生效的策略」是属性:改了账号配置里记的名字,再取属性拿到的是
    新那份,不用重新加载。"""
    monkeypatch.setattr(os_utils, 'get_path_under_work_dir', lambda *parts: str(tmp_path))
    _write_config_file(tmp_path, '默认-通用', _valid_data())
    other_data = _valid_data()
    other_data['shop_type_priority'] = ['奇物商店']
    _write_config_file(tmp_path, '另一份', other_data)

    ctx = _StrategyPropertyContext()
    ctx.div_uni_config.strategy = '另一份'
    got = SrContext.div_uni_strategy_config.fget(ctx)
    assert got is not None
    assert got.module_name == '另一份'
    assert got.shop_type_priority == ['奇物商店']

    ctx.div_uni_config.strategy = '默认-通用'
    again = SrContext.div_uni_strategy_config.fget(ctx)
    assert again is not None
    assert again.module_name == '默认-通用'


# ---- 出厂样本一致性 ----


def test_factory_samples_pass_validation() -> None:
    """四份出厂样本能通过配置类的加载校验(读样本数据走同一套校验)。"""
    for sample_name in FACTORY_SAMPLE_NAMES:
        data = _load_factory_sample(sample_name)
        validate_div_uni_strategy_data(data)


def test_factory_samples_level_type_priority_is_default_order() -> None:
    """四份出厂样本的 level_type_priority:都带这个键、顺序与默认一致
    (默认顺序的每个名字都在读卡面那份名单里,等值断言一并锁住)。"""
    for sample_name in FACTORY_SAMPLE_NAMES:
        data = _load_factory_sample(sample_name)
        assert data['level_type_priority'] == list(DEFAULT_LEVEL_TYPE_PRIORITY), (
            f'{sample_name} 楼层类型优先级不是默认顺序')


def test_factory_samples_match_game_data() -> None:
    """出厂样本名单和游戏数据表对得上:事件清单每条能在事件表找到同事件
    同标题行(统一写法后比);祝福/奇物/方程名字对得上、乐园漫记可用;
    curio_priority 不是负面也不是加权;黑名单名字对得上。"""
    service = DivUniService()
    event_titles: dict[str, set[str]] = {}
    for event in service.events:
        event_titles.setdefault(normalize_text(event['name']), set()).update(
            normalize_text(option['title']) for option in event['options'])
    blessings = {entry['name']: entry for entry in service.blessings}
    curios = {entry['name']: entry for entry in service.curios}
    equations = {entry['name']: entry for entry in service.equations}

    def check_names(names: list[str], table: dict, label: str) -> None:
        for name in names:
            assert name in table, f'{label}名字查无:{name}'
            assert '乐园漫记' in table[name]['seasons'], \
                f'{label}不在乐园漫记:{name}'

    for sample_name in FACTORY_SAMPLE_NAMES:
        data = _load_factory_sample(sample_name)
        for tier in ('prefer', 'avoid'):
            for entry in data['event_option_priority'][tier]:
                titles = event_titles.get(normalize_text(entry['event']))
                assert titles is not None, f'{sample_name} 事件查无:{entry["event"]}'
                assert normalize_text(entry['option']) in titles, \
                    f'{sample_name} 选项标题查无:{entry["event"]} / {entry["option"]}'
        check_names(data['bless_priority'], blessings, f'{sample_name} 祝福')
        check_names(data['equation_priority'], equations, f'{sample_name} 方程')
        check_names(data['curio_priority'], curios, f'{sample_name} 奇物')
        check_names(data['curio_blacklist'], curios, f'{sample_name} 黑名单')
        for name in data['curio_priority']:
            assert curios[name]['category'] != '加权', f'{sample_name} 奇物优先级含加权:{name}'
            assert not curios[name]['negative'], f'{sample_name} 奇物优先级含负面:{name}'


def _load_factory_sample(sample_name: str) -> dict:
    """读仓库里的出厂样本文件(始终读 .sample.yml,不受用户副本影响)。"""
    dir_path = os_utils.get_path_under_work_dir('config', 'div_uni', 'strategy')
    sample_path = Path(dir_path) / f'{sample_name}.sample.yml'
    data = yaml.safe_load(sample_path.read_text(encoding='utf-8'))
    assert isinstance(data, dict), f'出厂样本不是 YAML 表:{sample_path}'
    return data
