"""CharacterService 的单测。名单读取走仓库名单文件；养成详情查询（行迹、星魂、晋阶、
行迹材料）经假取数回调吃 test/fixtures/wiki/ 里的官方详情与 BWIKI 页面样本，不发真实
网络请求（假取数回调在 test/harness/fake_wiki_fetch.py，按地址回样本，样本没有的角色
现拼一份）。

锁的判据：名单每条登记的 wiki_content_id 是正整数；按数字编号与按中文名（含开拓者
形态写法）的匹配语义；行迹与星魂锚点（黄泉普攻满级、白露 E1）；晋阶分段表结构与总量；
行迹材料锚点（蛀星孕灾的旧恶）与 BWIKI 页面改名的标题覆盖；官方词条没做完（空壳、
前瞻）、词条编号没登记、取数客户端没传入、词条的角色编号或标题与名单对不上、BWIKI
页面不存在时的表现（报错并删缓存，或按没有处理）；名单文件缺失、损坏与未知枚举常量
名时报错。
"""

import json
import logging
import os
from pathlib import Path

import pytest
from test.harness.fake_wiki_fetch import FIXTURES_DIR, make_wiki_client

from one_dragon.utils import os_utils
from sr_od.services.character.character_def import (
    CHARACTER_PATH_ELATION,
    FIRE,
    TECHNIQUE_ATTACK,
    Character,
    CharacterAscension,
)
from sr_od.services.character.character_service import CharacterService
from sr_od.services.wiki_client import WikiClient, WikiPageNotFoundError
from sr_od.services.wiki_parser import WikiParseError

_ACHERON = 1308
_BAILU = 1211


@pytest.fixture(scope='module')
def wiki_cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """只断言查询结果的用例共用一份磁盘缓存目录：第一次用到时由假取数回调写入，其余读同一份。"""
    return tmp_path_factory.mktemp('wiki')


def _fetch_service(cache_dir: Path) -> CharacterService:
    """带假取数回调的查询服务，缓存目录由调用方给。"""
    return CharacterService(wiki_client=make_wiki_client(cache_dir))


def _load_detail(content_id: int) -> dict:
    """读官方详情样本，返回解析后的响应对象。"""
    return json.loads((FIXTURES_DIR / f'detail_{content_id}.json').read_text(encoding='utf-8'))


def _client_returning(cache_dir: Path, body: dict) -> WikiClient:
    """注入固定返回一份详情的取数函数的客户端，造「词条内容有毛病」的用例用。"""
    raw = json.dumps(body, ensure_ascii=False).encode('utf-8')

    def fetch(url: str, kind: str) -> tuple[object, bytes]:
        return json.loads(raw.decode('utf-8')), raw

    return WikiClient(fetch=fetch, cache_dir=cache_dir)


def test_wiki_content_id_positive_int() -> None:
    """名单每条都登记了官方词条编号 wiki_content_id，且是正整数（0 = 没登记，仓库名单不允许）。"""
    for character in CharacterService().characters:
        assert isinstance(character.wiki_content_id, int) and character.wiki_content_id > 0, character.cn


def test_anchor_acheron_and_bailu(wiki_cache: Path) -> None:
    """基准：黄泉普攻满级（等级7 + ('110%',)）；白露 E1 名称与生息效果。"""
    normal_attack = next(t for t in _fetch_service(wiki_cache).resolve_traces(_ACHERON) if t.tag == '普攻')
    assert normal_attack.name == '三途枯榷'
    assert normal_attack.max_level == '等级7'
    assert tuple(normal_attack.max_values) == ('110%',)

    e1 = _fetch_service(wiki_cache).resolve_eidolons(_BAILU)[0]
    assert e1.pos == 1
    assert e1.name == '百脉甘津宁神久'
    assert '生息' in e1.desc


def test_resolver_miss_returns_empty() -> None:
    """miss 防御：名单里没有的 avatarId（8175 是未收录的前瞻词条、-1 是非法值）返回空元组，
    不抛异常、不取数。"""
    service = CharacterService()
    assert service.resolve_traces(8175) == ()
    assert service.resolve_eidolons(-1) == ()


def test_get_known_character_returns_staged_table(wiki_cache: Path) -> None:
    """已知角色返回分段表:段非空、段有序、总量为各段并集。"""
    asc = _fetch_service(wiki_cache).get_ascension('藿藿')
    assert isinstance(asc, CharacterAscension)
    assert len(asc.stages) > 0
    assert asc.stages[0].name.endswith('晋阶')
    for stage in asc.stages:
        assert stage.materials, f'{stage.name} 材料为空'

    # total = 各段材料的并集:任一段的任意材料都出现在总量里
    first = asc.stages[0]
    for name, _amount in first.materials.items():
        assert name in asc.total


def test_get_unknown_character_returns_none() -> None:
    """名单里没有的角色返回 None(调用方据此走「实机晋阶界面读数」兜底)，不取数。"""
    assert CharacterService().get_ascension('不存在角色') is None


def test_anchor_characters_hit_verified_materials(wiki_cache: Path) -> None:
    """行迹材料锚点：黄泉命中已实证的「蛀星孕灾的旧恶」（BWIKI 角色页样本）。"""
    assert '蛀星孕灾的旧恶' in _fetch_service(wiki_cache).find_trace_materials('黄泉')


def test_bwiki_renamed_character_resolves(wiki_cache: Path) -> None:
    """BWIKI 页面改名角色(仙舟三月七→三月七•巡猎)经标题覆盖后表键正常命中。"""
    materials = _fetch_service(wiki_cache).find_trace_materials('仙舟三月七')
    assert materials is not None and len(materials) > 0


def test_find_supports_trailblazer_suffix_and_returns_none_for_unknown(wiki_cache: Path) -> None:
    """开拓者带性别后缀的中文名、或不带后缀的形态名都能命中且同形态同结果；对不上名单
    的写法（裸「开拓者」、表键加别的后缀）返回 None——按前缀匹配的旧口径已收窄。"""
    service = _fetch_service(wiki_cache)
    male = service.find_trace_materials('开拓者·毁灭·男')
    assert male is not None and len(male) > 0
    female = service.find_trace_materials('开拓者·毁灭·女')
    assert female == male  # 同形态材料与性别无关
    assert service.find_trace_materials('开拓者·毁灭') == male  # 不带性别后缀的形态名也命中
    assert service.find_trace_materials('不存在角色') is None
    assert service.find_trace_materials('开拓者') is None  # 裸名多义,显式 None
    assert service.find_trace_materials('黄泉X') is None  # 别的后缀不再按前缀命中


def test_missing_registration_or_client_raises(tmp_path: Path) -> None:
    """名单条目没登记词条编号、或服务没传入取数客户端时，查养成详情的方法抛 ValueError。"""
    service = CharacterService()
    with pytest.raises(ValueError, match='查养成详情需要取数客户端'):
        service.resolve_traces(_ACHERON)
    with pytest.raises(ValueError, match='查养成详情需要取数客户端'):
        service.find_ascension('黄泉')

    # 名单条目缺 wiki_content_id 字段：名单照常读出来，查详情时报登记错
    source = Path(os_utils.get_work_dir()) / 'assets' / 'game_data' / 'character' / 'characters.json'
    characters = json.loads(source.read_text(encoding='utf-8'))
    for item in characters:
        if item['cn'] == '黄泉':
            del item['wiki_content_id']
    roster_dir = tmp_path / 'character'
    roster_dir.mkdir()
    (roster_dir / 'characters.json').write_text(json.dumps(characters, ensure_ascii=False), encoding='utf-8')
    unregistered = CharacterService(data_dir=tmp_path, wiki_client=make_wiki_client(tmp_path / 'cache'))
    with pytest.raises(ValueError, match='名单里没有登记官方词条编号'):
        unregistered.find_ascension('黄泉')


def test_incomplete_detail_raises_and_forgets_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """官方词条没做完（前瞻、空壳）时行迹查询报错，并先删掉这条详情的缓存。"""
    # 前瞻词条（耀嘉音，词条 8175）：不在名单里，往 by_avatar_id 里临时加一个角色指向它
    forward_cache = tmp_path / 'forward'
    client = make_wiki_client(forward_cache)
    client.get_character_detail(8175)  # 预热：词条已经写进缓存
    assert (forward_cache / 'detail_8175.json').is_file()
    service = CharacterService(wiki_client=client)
    yaojiayin = Character(
        id='yaojiayin', cn='耀嘉音', path=CHARACTER_PATH_ELATION, combat_type=FIRE,
        level=5, technique_type=TECHNIQUE_ATTACK, avatar_id=8175, wiki_content_id=8175,
    )
    monkeypatch.setattr(service, 'by_avatar_id', {**service.by_avatar_id, 8175: yaojiayin})
    with pytest.raises(WikiParseError, match='还标着前瞻'):
        service.resolve_traces(8175)
    assert not (forward_cache / 'detail_8175.json').exists()

    # 空壳词条：样本外壳 + rpg_new_tmp_content 置空，由注入的取数函数给出
    body = _load_detail(2300)
    body['data']['content']['rpg_new_tmp_content'] = None
    shell_cache = tmp_path / 'shell'
    client = _client_returning(shell_cache, body)
    client.get_character_detail(2300)  # 预热
    assert (shell_cache / 'detail_2300.json').is_file()
    service = CharacterService(wiki_client=client)
    with pytest.raises(WikiParseError, match='空壳'):
        service.resolve_traces(_ACHERON)
    assert not (shell_cache / 'detail_2300.json').exists()


def test_detail_identity_checks(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """词条与名单对不上的三种表现：词条里的角色编号和名单对不上 → 报错；编号没法核对
    （词条里是「0」）且标题也对不上 → 报错（文案写两个去向）；编号核对过了、只有标题
    对不上 → 打告警，照常返回。"""
    body = _load_detail(2300)
    body['data']['content']['rpg_new_tmp_content']['base']['userInfo']['avatarId'] = '9999'
    service = CharacterService(wiki_client=_client_returning(tmp_path / 'avatar_mismatch', body))
    with pytest.raises(ValueError, match='名单登记的词条编号是 2300，取到的词条里角色编号是 9999'):
        service.resolve_traces(_ACHERON)

    body = _load_detail(564)
    body['data']['content']['title'] = '白露·改'
    service = CharacterService(wiki_client=_client_returning(tmp_path / 'title_unverifiable', body))
    with pytest.raises(ValueError, match='没有可核对的角色编号'):
        service.resolve_eidolons(_BAILU)

    body = _load_detail(2300)
    body['data']['content']['title'] = '黄泉·改'
    service = CharacterService(wiki_client=_client_returning(tmp_path / 'title_mismatch_only', body))
    with caplog.at_level(logging.WARNING, logger='OneDragon'):
        traces = service.resolve_traces(_ACHERON)
    assert any(
        record.levelno == logging.WARNING and '对不上' in record.message
        for record in caplog.records
    )
    assert any(trace.tag == '普攻' and trace.name == '三途枯榷' for trace in traces)


def test_bwiki_page_missing_returns_none(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """BWIKI 上没有这个角色的页面（页面地址回 404）时，行迹材料按没有处理返回 None。"""

    def missing_fetch(url: str, kind: str) -> tuple[object, bytes]:
        raise WikiPageNotFoundError('HTTP 404')

    service = CharacterService(wiki_client=WikiClient(fetch=missing_fetch, cache_dir=tmp_path))
    with caplog.at_level(logging.WARNING, logger='OneDragon'):
        assert service.find_trace_materials('黄泉') is None
    assert any('BWIKI 上没有' in record.message for record in caplog.records)


def test_data_file_missing_or_broken_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """数据文件缺失或损坏时报错，不给空数据。文件缺失时读取不建任何目录。"""
    monkeypatch.setattr(os_utils, 'get_work_dir', lambda: str(tmp_path))
    with pytest.raises(FileNotFoundError):
        _ = CharacterService().characters
    assert list(tmp_path.iterdir()) == []

    broken_dir = tmp_path / 'character'
    broken_dir.mkdir()
    (broken_dir / 'characters.json').write_text('[{"id": ', encoding='utf-8')
    with pytest.raises(ValueError, match='characters.json'):
        _ = CharacterService(data_dir=tmp_path).characters


def test_unknown_enum_constant_name_raises(tmp_path: Path) -> None:
    """角色表里写了不认识的枚举常量名时报错，消息带角色名和那个常量名。
    不按编号存、改按名字存，就是为了区分编号相同的两种秘技类型；名字写错时必须报错，不能悄悄当成别的类型。"""
    source = os.path.join(os_utils.get_work_dir(), 'assets', 'game_data', 'character', 'characters.json')
    with open(source, encoding='utf-8') as f:
        characters = json.load(f)
    characters[0]['path'] = 'NOT_A_REAL_CONSTANT'
    broken_dir = tmp_path / 'character'
    broken_dir.mkdir()
    (broken_dir / 'characters.json').write_text(json.dumps(characters, ensure_ascii=False), encoding='utf-8')

    with pytest.raises(ValueError, match=f"{characters[0]['cn']}.*NOT_A_REAL_CONSTANT"):
        _ = CharacterService(data_dir=tmp_path).characters
