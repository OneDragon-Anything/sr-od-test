"""差分宇宙数据域 service 的单测。

锁的内容：
- 懒加载语义：构造不读文件，第一次访问才读，读一次后缓存；
- 按名称查的精确 / 相似行为、按编号查、按类别与星级筛；
- 数据文件自己的一致性（编号唯一、名称非空、星级范围、命途与赛季枚举）。
查询语义的用例用临时目录里的合成数据（锁定的是行为，不依赖线上数据的内容）；
一致性用例读仓库里提交的数据文件。
"""
import json
from pathlib import Path

import pytest

import sr_od.services.div_uni.div_uni_service as service_module
from sr_od.services.div_uni.div_uni_service import DivUniService

_BLESSING_FIXTURE = {
    'source': 'test', 'fetched_at': '2026-01-01',
    'blessings': [
        {'id': 1, 'name': '宿昔秉良弓', 'rarity': 2, 'path': '巡猎', 'seasons': ['乐园漫记'],
         'desc': '回复1点战技点。', 'desc_upgraded': None},
        {'id': 2, 'name': '绝对星等', 'rarity': 1, 'path': '毁灭', 'seasons': ['乐园漫记'],
         'desc': '回复量提高。', 'desc_upgraded': None},
    ],
}
_CURIO_FIXTURE = {
    'source': 'test', 'fetched_at': '2026-01-01',
    'curios': [
        {'id': 1, 'name': '塔奥牌', 'category': '普通', 'rarity': 2, 'negative': False,
         'type_family': '其他', 'seasons': ['乐园漫记'], 'desc': '揭示命运。', 'desc_upgraded': None},
        {'id': 2, 'name': '多重入口', 'category': '普通', 'rarity': None, 'negative': True,
         'type_family': None, 'seasons': ['乐园漫记'], 'desc': '负面。', 'desc_upgraded': None},
        {'id': 3, 'name': '进化改-拟月', 'category': '加权', 'rarity': None, 'negative': False,
         'type_family': None, 'seasons': ['乐园漫记'], 'desc': '加权。', 'desc_upgraded': None},
    ],
}


@pytest.fixture
def fixture_service(tmp_path: Path) -> DivUniService:
    """装了合成数据的 service(走真实读取路径,内容确定)。"""
    data_dir = tmp_path / 'div_uni'
    data_dir.mkdir()
    (data_dir / 'blessing.json').write_text(
        json.dumps(_BLESSING_FIXTURE, ensure_ascii=False), encoding='utf-8')
    (data_dir / 'curio.json').write_text(
        json.dumps(_CURIO_FIXTURE, ensure_ascii=False), encoding='utf-8')
    return DivUniService(data_dir=tmp_path)


def test_lazy_load_reads_on_first_access(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """构造不读文件;第一次访问读一次并缓存,后续访问不再读。"""
    calls: list[str] = []

    def spy_load(*parts: str, data_dir=None, **kw) -> dict:
        calls.append(parts[-1])
        return _BLESSING_FIXTURE

    monkeypatch.setattr(service_module, 'load_game_data', spy_load)
    service = DivUniService(data_dir=tmp_path)
    assert calls == [], '构造时不应读任何文件'

    _ = service.blessings
    _ = service.blessings
    assert calls == ['blessing.json'], '第一次访问读一次,之后命中缓存'


def test_get_blessing_by_name_exact_and_fuzzy(fixture_service: DivUniService) -> None:
    """精确名命中;脏名(缺字)在 fuzzy 下兜底命中同一条;默认不模糊。"""
    exact = fixture_service.get_blessing('宿昔秉良弓')
    assert exact is not None and exact['id'] == 1

    assert fixture_service.get_blessing('宿昔秉良') is None, '默认只精确匹配'
    fuzzy = fixture_service.get_blessing('宿昔秉良', fuzzy=True)
    assert fuzzy is not None and fuzzy['name'] == '宿昔秉良弓'

    assert fixture_service.get_blessing('毫不相干的词', fuzzy=True) is None
    assert fixture_service.get_curio('塔奥牌', fuzzy=True)['category'] == '普通'


def test_get_by_id_and_filters(fixture_service: DivUniService) -> None:
    """按编号查命中与落空;命途/星级与类别/星级筛。"""
    assert fixture_service.get_blessing_by_id(2)['name'] == '绝对星等'
    assert fixture_service.get_curio_by_id(3)['name'] == '进化改-拟月'
    assert fixture_service.get_blessing_by_id(99) is None

    assert [e['name'] for e in fixture_service.find_blessings(path='巡猎')] == ['宿昔秉良弓']
    assert [e['name'] for e in fixture_service.find_blessings(rarity=1)] == ['绝对星等']
    assert len(fixture_service.find_curios(category='加权')) == 1
    assert len(fixture_service.find_curios(rarity=2)) == 1


def test_real_data_consistency() -> None:
    """提交进仓的数据文件自身一致:编号唯一、名称非空、星级范围、命途与赛季枚举、事件表结构与来源枚举。"""
    service = DivUniService()
    known_seasons = {'人间喜剧', '千面英雄', '乐园漫记'}
    known_paths = {'存护', '记忆', '虚无', '丰饶', '巡猎', '毁灭', '欢愉', '繁育', '智识', '同谐'}

    for entries, label in ((service.blessings, '祝福'), (service.curios, '奇物'),
                           (service.equations, '方程'), (service.masks, '面具'),
                           (service.events, '事件')):
        ids = [e['id'] for e in entries]
        assert len(ids) == len(set(ids)), f'{label}编号重复'
        assert all(e['name'] for e in entries), f'{label}有空名称'

    for e in service.blessings:
        assert e['rarity'] in (1, 2, 3), f'祝福 {e["name"]} 星级越界 {e["rarity"]}'
        assert e['path'] in known_paths, f'祝福 {e["name"]} 命途 {e["path"]}'
        assert set(e['seasons']) <= known_seasons
        assert e['desc'], f'祝福 {e["name"]} 效果为空'

    for e in service.curios:
        assert e['category'] in ('普通', '加权'), f'奇物 {e["name"]} 类别 {e["category"]}'
        assert e['rarity'] is None or e['rarity'] in (1, 2, 3), f'奇物 {e["name"]} 星级越界'
        assert set(e['seasons']) <= known_seasons
        assert e['desc'], f'奇物 {e["name"]} 效果为空'

    for e in service.equations:
        assert e['rarity'] in (1, 2, 3, 4), f'方程 {e["name"]} 星级越界 {e["rarity"]}'
        assert e['path1'] in known_paths, f'方程 {e["name"]} 命途 {e["path1"]}'

    event_ids = [e['id'] for e in service.events]
    assert event_ids == list(range(1, len(event_ids) + 1)), '事件 id 不连续'
    for e in service.events:
        assert e['source'] in ('bwiki', 'manual'), f'事件 {e["name"]} 来源 {e["source"]}'
        assert e['options'], f'事件 {e["name"]} 没有选项'
        for o in e['options']:
            assert o['title'], f'事件 {e["name"]} 有空标题行'
            assert o['source'] in ('bwiki', 'manual', 'override'), \
                f'事件 {e["name"]} 选项 {o["title"]} 来源 {o["source"]}'
