"""cw_char_base_skills 单测:货币战争角色 → 常规玩法技能的对接(按需向官方 wiki 取)。

锁的内容:
- 取的是对的形态:常规玩法里不止一个形态的角色(三月七、开拓者),取货币战争对应的
  那个形态(样本 detail_3121 / detail_7047,只裁了行迹模块);
- 额外能力和基础技能一起给;
- 取不到时给空元组不报错:取行迹这一步抛 wiki 异常、或角色服务没传取数客户端
  (名单一侧的 ValueError),都被包住,只打告警,不连累调用方;
- 跨表互恰(不取数的版本):货币战争每个角色要么登记为「给不出」,要么能在角色名单里
  按名字对上数字编号——赛季适配加了新角色、常规技能这边没跟上时,在这里报出
  (出处 = cw_char_base_skills 模块 docstring)。

角色服务每条测试新建,取数走 test/harness/fake_wiki_fetch.py 的假回调(不联网)。
星期日、卡芙卡没有自己的样本,假回调现拼详情,行迹内容取自黄泉样本,
所以这两处断言不依赖他们本人的词条内容。
"""

from pathlib import Path

import pytest
from test.harness.fake_wiki_fetch import make_wiki_client

from sr_od.application.currency_war.knowledge.cw_char_base_skills import (
    _FORM_OVERRIDES,
    _normalize_name,
    chars_declared_without_base_skills,
    get_char_base_skills,
)
from sr_od.services.character.character_service import CharacterService
from sr_od.services.currency_war.currency_war_service import CurrencyWarService
from sr_od.services.wiki_client import WikiClient, WikiRequestError

_CW = CurrencyWarService()


@pytest.fixture(scope='module')
def wiki_service(tmp_path_factory: pytest.TempPathFactory) -> CharacterService:
    """带假取数客户端的角色服务;缓存目录模块级共用(本文件只断言查询结果,不断言缓存状态)。"""
    return CharacterService(wiki_client=make_wiki_client(tmp_path_factory.mktemp('cw_base_skills')))


def test_base_skills_come_from_the_matching_form(wiki_service: CharacterService) -> None:
    """三月七取巡猎形态(战技里【师父】),开拓者取欢愉形态(带欢愉技)。"""
    march = {s.tag: s.desc for s in get_char_base_skills('三月七', wiki_service)}
    assert '【师父】' in march['战技']

    assert '欢愉技' in {s.tag for s in get_char_base_skills('开拓者', wiki_service)}


def test_extra_abilities_are_included(wiki_service: CharacterService) -> None:
    """额外能力和基础技能一起给:星期日给得出战技;卡芙卡的返回里有技能类型是
    「额外能力」的条目(现拼详情的行迹取自黄泉样本,断言不依赖两人本人的词条内容)。"""
    sunday = get_char_base_skills('星期日', wiki_service)
    assert any(s.tag == '战技' and s.desc for s in sunday)

    kafka = get_char_base_skills('卡芙卡', wiki_service)
    assert any(s.tag == '额外能力' for s in kafka)


def test_fetch_failure_returns_empty_tuple(tmp_path: Path) -> None:
    """取行迹这一步失败不连累调用方:取数回调抛 wiki 异常、或角色服务没传取数客户端
    (名单一侧的 ValueError),都返回空元组(服务日志里有告警)。"""
    def broken_fetch(url: str, kind: str) -> tuple[object, bytes]:
        raise WikiRequestError('连接失败')

    broken = CharacterService(wiki_client=WikiClient(fetch=broken_fetch, cache_dir=tmp_path))
    assert get_char_base_skills('瓦尔特', broken) == ()

    assert get_char_base_skills('瓦尔特', CharacterService()) == ()


def test_every_cw_char_either_maps_or_is_declared() -> None:
    """不取数的互恰:每个货币战争角色要么登记为「给不出」,要么能在角色名单里按名字
    对上数字编号(形态覆盖表里的按 id 对)——只对名单,不发请求。"""
    roster = CharacterService()
    normalized_avatar_ids: dict[str, int] = {}
    for char in roster.characters:
        normalized_avatar_ids.setdefault(_normalize_name(char.cn), char.avatar_id)
    roster_ids = {c.id for c in roster.characters}

    declared = chars_declared_without_base_skills()
    unmapped = sorted(
        name for name in {c.name for c in _CW.characters}
        if name not in declared and not _maps_to_roster(name, normalized_avatar_ids, roster_ids)
    )
    assert unmapped == []


def _maps_to_roster(name: str, normalized_avatar_ids: dict[str, int], roster_ids: set[str]) -> bool:
    """按模块的取名规则对名单:形态覆盖表命中的对角色 id,其余对归一化中文名。"""
    override = _FORM_OVERRIDES.get(name)
    if override is not None:
        return override in roster_ids
    return _normalize_name(name) in normalized_avatar_ids
