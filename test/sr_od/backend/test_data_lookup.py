"""data_lookup 的单测：角色与光锥两个查询的匹配与装配（原两个查询工具测试文件里的
四条各迁入到这里，函数名加 character_ / cone_ 前缀）。

养成详情经假取数回调吃 test/fixtures/wiki/ 里的官方详情与 BWIKI 页面样本，不发真实
网络请求（test/harness/fake_wiki_fetch.py）；只断言查询结果的用例共用一份磁盘缓存
目录，断言取数次数的用例各用各的临时目录。

锁的内容：数字 id 命中带详情；中文名精确；模糊单命中与多命中候选；not_found 形态；
过滤组合与 list_all 全量（条数从名单现算）、list_all 缺过滤拒绝；with_ascension=true
打通「角色→突破材料→所属副本」「光锥→晋阶材料→所属副本」的锚点与默认 false 不附带；
list_all、多候选、查无这三种只读名单的查询一次都不取数。
"""

from pathlib import Path

import pytest
from test.harness.fake_wiki_fetch import make_fake_wiki_fetch, make_wiki_client

from sr_od.backend.data_lookup import lookup_character, lookup_light_cone
from sr_od.services.character.character_service import CharacterService
from sr_od.services.light_cone.light_cone_service import LightConeService
from sr_od.services.material.material_service import MaterialService
from sr_od.services.wiki_client import WikiClient


@pytest.fixture(scope='module')
def wiki_cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """只断言查询结果的用例共用一份磁盘缓存目录：第一次用到时由假取数回调写入，其余读同一份。"""
    return tmp_path_factory.mktemp('wiki')


def _character_service(cache_dir: Path) -> CharacterService:
    """带假取数回调的角色查询服务，缓存目录由调用方给。"""
    return CharacterService(wiki_client=make_wiki_client(cache_dir))


def _light_cone_service(cache_dir: Path) -> LightConeService:
    """带假取数回调的光锥查询服务，缓存目录由调用方给。"""
    return LightConeService(wiki_client=make_wiki_client(cache_dir))


def test_character_lookup_by_avatar_id_and_name(wiki_cache: Path) -> None:
    """数字 id 命中带详情（1217 藿藿：丰饶 + traces/eidolons）；中文名精确。"""
    service = _character_service(wiki_cache)
    material_service = MaterialService()

    by_id = lookup_character(service, material_service, '1217')
    assert by_id['status'] == 'success'
    assert by_id['data']['cn'] == '藿藿'
    assert by_id['data']['path_cn'] == '丰饶'
    assert len(by_id['data']['traces']) > 0
    assert len(by_id['data']['eidolons']) == 6
    assert by_id['data']['match'] == 'avatar_id'

    by_name = lookup_character(service, material_service, '黄泉')
    assert by_name['status'] == 'success'
    assert by_name['data']['avatar_id'] == 1308
    assert by_name['data']['id'] == 'acheron'
    assert by_name['data']['eidolons'][0]['name'] == '高天寥落真言始'


def test_character_lookup_fuzzy_and_ambiguous(wiki_cache: Path) -> None:
    """模糊命中与多命中候选；not_found 形态（空串/未知数字/无关词）。"""
    service = _character_service(wiki_cache)
    material_service = MaterialService()

    single = lookup_character(service, material_service, '开拓者·毁灭·男')
    assert single['status'] == 'success'

    exact = lookup_character(service, material_service, '三月七')
    assert exact['status'] == 'success'  # 中文名精确命中存护三月七（非模糊）

    exact = lookup_character(service, material_service, '黑塔')
    assert exact['status'] == 'success'  # 「黑塔」是合法精确中文名（区别于「大黑塔」）

    ambiguous = lookup_character(service, material_service, '开拓者')
    assert ambiguous['status'] == 'ambiguous'  # 开拓者双性别×五命途拆分多条
    assert len(ambiguous['data']['candidates']) > 1

    assert lookup_character(service, material_service, '')['status'] == 'not_found'
    assert lookup_character(service, material_service, '不存在的角色')['status'] == 'not_found'
    assert lookup_character(service, material_service, '99999')['status'] == 'not_found'


def test_character_lookup_filter_and_list_all(wiki_cache: Path) -> None:
    """list_all 全量：5 星记忆命途的条数从名单按同一过滤条件现算；缺过滤条件拒绝。"""
    service = _character_service(wiki_cache)
    material_service = MaterialService()

    listed = lookup_character(service, material_service, '', rarity=5, path_cn='记忆', list_all=True)
    assert listed['status'] == 'success'
    expected_count = sum(1 for c in service.characters if c.level == 5 and c.path.cn == '记忆')
    assert listed['data']['count'] == expected_count
    assert all(item['rarity'] == 5 and item['path_cn'] == '记忆'
               for item in listed['data']['list'])
    assert 'traces' not in listed['data']['list'][0]  # 列表口径不带详情

    assert lookup_character(service, material_service, '', list_all=True)['status'] == 'not_found'


def test_character_lookup_with_ascension_link(wiki_cache: Path) -> None:
    """with_ascension=true 打通「角色→突破材料→所属副本」（常量快照定值锁）：

    藿藿分段表/满晋阶总量/材料→副本反查；开拓者带性别后缀的角色定义
    中文名归一化匹配到对应命途表；默认 false 不附带（向后兼容）。
    """
    service = _character_service(wiki_cache)
    material_service = MaterialService()

    huohuo = lookup_character(service, material_service, '藿藿', with_ascension=True)
    assert huohuo['status'] == 'success'
    asc = huohuo['data']['ascension']
    assert asc is not None
    # 分段口径与游戏内晋阶界面一致（20级晋阶在前）
    assert asc['stages'][0]['name'] == '20级晋阶'
    assert asc['stages'][0]['materials'] == {'永寿幼芽': 5, '信用点': 4000}
    # 满晋阶总量 = 各段合并（天人遗垢 3+7+20+35，永寿幼芽 5+10）
    assert asc['total']['天人遗垢'] == 65
    assert asc['total']['永寿幼芽'] == 15
    # 链路终点：材料 → 指南分类副本（键与指南 category_name 对齐）
    assert '凝滞虚影' in asc['dungeon_by_material']['天人遗垢']
    assert '拟造花萼（赤）' in asc['dungeon_by_material']['永寿幼芽']
    # 实例级映射：材料 → 具体副本（与指南 mission_name/region_name 同名对齐，可直接规划刷本）
    assert asc['missions_by_material']['天人遗垢'] == [
        {'category': '凝滞虚影', 'mission': '天人之形', 'region': '丹鼎司'}]
    # 副本外途径（合成机置换）与副本线并存
    assert '天人遗垢' in asc['extra_sources_by_material']

    # 开拓者：角色定义中文名带性别后缀（开拓者·毁灭·男），归一化后命中毁灭命途表
    trailblazer = lookup_character(service, material_service, '开拓者·毁灭·男', with_ascension=True)
    assert trailblazer['status'] == 'success'
    assert trailblazer['data']['ascension'] is not None
    assert trailblazer['data']['ascension']['total']['掠夺的本能'] > 0

    # 默认 false：不带 ascension 键（向后兼容）
    plain = lookup_character(service, material_service, '藿藿')
    assert plain['status'] == 'success'
    assert 'ascension' not in plain['data']


def test_cone_lookup_by_name(wiki_cache: Path) -> None:
    """名称精确命中：data 含结构化字段与 id 键图标模板路径。"""
    service = _light_cone_service(wiki_cache)
    material_service = MaterialService()

    by_name = lookup_light_cone(service, material_service, '银河铁道之夜')
    assert by_name['status'] == 'success'
    assert by_name['data']['name'] == '银河铁道之夜'
    assert by_name['data']['rarity'] == 5
    assert by_name['data']['path_cn'] == '智识'
    assert '流星群' in by_name['data']['skill']  # 特效全文随定义返回
    assert by_name['data']['icon'] == 'assets/template/light_cone_icon/nightonthemilkyway/raw.webp'
    assert by_name['data']['match'] == 'name_exact'


def test_cone_lookup_fuzzy_and_ambiguous(wiki_cache: Path) -> None:
    """模糊单命中（「于夜色」→ 于夜色中）；多命中返回 ambiguous 候选列表
    （不猜）；not_found 两形态（空串/无关词）。"""
    service = _light_cone_service(wiki_cache)
    material_service = MaterialService()

    single = lookup_light_cone(service, material_service, '于夜色')
    assert single['status'] == 'success'
    assert single['data']['name'] == '于夜色中'
    assert single['data']['match'] == 'fuzzy'

    ambiguous = lookup_light_cone(service, material_service, '的')
    assert ambiguous['status'] == 'ambiguous'
    assert len(ambiguous['data']['candidates']) > 1

    assert lookup_light_cone(service, material_service, '')['status'] == 'not_found'
    assert lookup_light_cone(service, material_service, '不存在的光锥')['status'] == 'not_found'


def test_cone_lookup_filter_and_list_all(wiki_cache: Path) -> None:
    """过滤组合：rarity/path_id 缩域命中；list_all 全量列表（条数从名单按同一过滤
    条件现算）；list_all 缺过滤条件拒绝。"""
    service = _light_cone_service(wiki_cache)
    material_service = MaterialService()

    filtered = lookup_light_cone(service, material_service, '银河铁道之夜', rarity=4)
    assert filtered['status'] == 'not_found'  # 名称命中但被星级过滤排除

    listed = lookup_light_cone(service, material_service, '', rarity=3, list_all=True)
    assert listed['status'] == 'success'
    expected_count = sum(1 for c in service.light_cones if c.rarity == 3)
    assert listed['data']['count'] == expected_count
    assert all(item['rarity'] == 3 for item in listed['data']['list'])

    by_path = lookup_light_cone(service, material_service, '', path_id='remembrance', list_all=True)
    assert by_path['status'] == 'success'
    assert all(item['path_cn'] == '记忆' for item in by_path['data']['list'])

    assert lookup_light_cone(service, material_service, '', list_all=True)['status'] == 'not_found'


def test_cone_lookup_with_ascension(wiki_cache: Path) -> None:
    """with_ascension=true 打通「光锥→晋阶材料→所属副本」（常量快照定值锁）：

    惊魂夜分段表（60+70 级突破段累计 永恒之花15/永寿荣枝14 = 2026-11-08
    实机计数条锚）、材料→副本实例映射；默认 false 不附带（向后兼容）。
    """
    service = _light_cone_service(wiki_cache)
    material_service = MaterialService()

    hit = lookup_light_cone(service, material_service, '惊魂夜', with_ascension=True)
    assert hit['status'] == 'success'
    asc = hit['data']['ascension']
    assert asc is not None
    # 突破段锚：60级/70级 材料与实机计数条一致（生成器锚点同源）
    stage_by_name = {s['name']: s['materials'] for s in asc['stages']}
    assert stage_by_name['60级'] == {'永恒之花': 5, '永寿荣枝': 6, '信用点': 100000}
    assert stage_by_name['70级'] == {'永恒之花': 10, '永寿荣枝': 8, '信用点': 200000}
    assert asc['total']['永恒之花'] == 15
    # 「总计」汇总行必须被排除(混入会使 total 双倍统计)
    assert '总计' not in stage_by_name
    assert asc['total']['稀薄以太'] == 1994
    # 链路终点：材料 → 具体副本实例（与指南关卡同名对齐）
    assert asc['missions_by_material']['永恒之花'] == [
        {'category': '拟造花萼（赤）', 'mission': '丰饶之蕾', 'region': '边缘通路'}]

    # 默认 false：不带 ascension 键（向后兼容）
    plain = lookup_light_cone(service, material_service, '惊魂夜')
    assert plain['status'] == 'success'
    assert 'ascension' not in plain['data']


def test_list_queries_never_fetch(tmp_path: Path) -> None:
    """list_all=true、多候选、查无这三种只读名单的查询，假取数回调一次都没被调用。"""
    fetch, calls = make_fake_wiki_fetch()
    cache_dir = tmp_path / 'wiki'
    character_service = CharacterService(wiki_client=WikiClient(fetch=fetch, cache_dir=cache_dir))
    light_cone_service = LightConeService(wiki_client=WikiClient(fetch=fetch, cache_dir=cache_dir))
    material_service = MaterialService()

    lookup_character(character_service, material_service, '', list_all=True, rarity=5)
    lookup_character(character_service, material_service, '开拓者')  # 模糊多命中
    lookup_character(character_service, material_service, '不存在的角色')
    lookup_light_cone(light_cone_service, material_service, '', list_all=True, rarity=3)
    lookup_light_cone(light_cone_service, material_service, '的')  # 模糊多命中
    lookup_light_cone(light_cone_service, material_service, '不存在的光锥')

    assert calls == []
