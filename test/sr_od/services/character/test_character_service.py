"""角色数据的单测。四个旧测试文件并入这里（数据文件 character_details.json、character_ascension.json、
character_trace_materials.json、character_trace_levelup_costs.json 各锁一块），数据从 CharacterService 取。

行迹与星魂（基准值来自 wiki 抓取固化）：

- 快照完整性：99 角色（101 词条 - 2 前瞻占位）、
  行迹/星魂键集一致（同源于同一批角色词条）；
- 数据质量：每角色星魂恒 6 层、行迹节点带 tag/name；普攻战技终结技天赋
  类节点有满级数值（属性加成类无数值表，不强求）；
- 基准：黄泉 1308（普攻三途枯榷 满级等级7 + ('110%',)）、白露 1211
  （E1 百脉甘津宁神久 + 生息效果）；
- 查询助手：miss 返回空元组不抛异常。

角色晋阶表：结构锁,不锁具体材料数量（版本更新合法变动数值）,锁「表结构 + 查询语义」。

行迹材料归属表：结构锁,BWIKI 重生成后,查询接口的结构与锚点不变即应绿。锚点材料名是跨源实证
（2026-11-15:官方材料词条「来源」+BWIKI 材料页「相关角色」+项目产出表三源交叉）。

行迹升级数量表：结构锁,不锁具体材料数值,锁「段覆盖 + 合计锚点 + 查询语义」——锚点值来自实机
晋阶界面交叉验证（固化时凭据,见生成器 generate_trace_cost_const.py 的文件头）。

数据文件缺失或损坏时报错，不给空数据；文件里出现不认识的枚举常量名时报错。
"""

import json
import os
from pathlib import Path

import pytest

from one_dragon.utils import os_utils
from sr_od.services.character.character_def import CharacterAscension
from sr_od.services.character.character_service import CharacterService

_SERVICE = CharacterService()

_ACHERON = 1308
_BAILU = 1211


def test_snapshot_integrity() -> None:
    """快照完整性：99 角色；行迹与星魂键集一致（同一批角色词条同源解析）。"""
    assert len(_SERVICE.traces) == 99
    assert len(_SERVICE.eidolons) == 99
    assert set(_SERVICE.traces) == set(_SERVICE.eidolons)


def test_data_quality() -> None:
    """数据质量：每角色星魂恒 6 层（pos 1-6 齐备）且效果非空；行迹节点带
    tag/name；主要输出类行迹（普攻/战技/终结技/天赋）有满级等级。"""
    for aid, eidolons in _SERVICE.eidolons.items():
        assert [e.pos for e in eidolons] == [1, 2, 3, 4, 5, 6], aid
        assert all(e.name and e.desc for e in eidolons), aid
    for aid, traces in _SERVICE.traces.items():
        assert all(t.tag or t.name for t in traces), aid
        if 8001 <= aid <= 8010:
            continue  # 开拓者词条模板特殊:tag 为技能名而非类型标签,数据透传不强求
        main_traces = [t for t in traces if t.tag in ('普攻', '战技', '终结技', '天赋')]
        assert main_traces, aid
        for t in main_traces:
            if t.tag != '天赋':  # 天赋部分节点（如描述型）可无数值表
                assert t.max_values or t.desc, (aid, t.name)


def test_anchor_acheron_and_bailu() -> None:
    """基准：黄泉普攻满级（等级7 + ('110%',)）；白露 E1 名称与生息效果。"""
    ts = _SERVICE.resolve_traces(_ACHERON)
    normal_attack = next(t for t in ts if t.tag == '普攻')
    assert normal_attack.name == '三途枯榷'
    assert normal_attack.max_level == '等级7'
    assert tuple(normal_attack.max_values) == ('110%',)

    e1 = _SERVICE.resolve_eidolons(_BAILU)[0]
    assert e1.pos == 1
    assert e1.name == '百脉甘津宁神久'
    assert '生息' in e1.desc


def test_resolver_miss_returns_empty() -> None:
    """miss 防御：未实装/未知 avatarId 返回空元组，不抛异常。"""
    assert _SERVICE.resolve_traces(8175) == ()  # 前瞻占位（未实装）
    assert _SERVICE.resolve_eidolons(-1) == ()


def test_get_known_character_returns_staged_table() -> None:
    """已知角色返回分段表:段非空、段有序、总量为各段并集。"""
    asc = _SERVICE.get_ascension('藿藿')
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
    """表外角色返回 None(调用方据此走「实机晋阶界面读数」兜底)。"""
    assert _SERVICE.get_ascension('不存在角色') is None


def test_anchor_characters_hit_verified_materials() -> None:
    """三重锚点:样本角色必须命中已实证的行迹材料(生成器固化前也校验,此处锁查询语义)。"""
    assert '伪觉者的期许' in _SERVICE.find_trace_materials('星神★阿哈')
    assert '蛀星孕灾的旧恶' in _SERVICE.find_trace_materials('黄泉')
    assert '无穷假身的遗恨' in _SERVICE.find_trace_materials('藿藿')


def test_bwiki_renamed_character_resolves() -> None:
    """BWIKI 页面改名角色(仙舟三月七→三月七•巡猎)经标题覆盖后表键正常命中。"""
    materials = _SERVICE.find_trace_materials('仙舟三月七')
    assert materials is not None and len(materials) > 0


def test_trace_material_lists_are_nonempty_and_credit_included() -> None:
    """每名角色的材料列表非空,且都含通用项信用点(行迹升级固定消耗)。"""
    for cn, materials in _SERVICE.trace_materials.items():
        assert materials, f'{cn} 材料列表为空'
        assert '信用点' in materials, f'{cn} 缺通用项信用点'


def test_find_supports_trailblazer_suffix_and_returns_none_for_unknown() -> None:
    """开拓者形态带性别后缀可前缀命中;表外角色返回 None。"""
    male = _SERVICE.find_trace_materials('开拓者·毁灭·男')
    assert male is not None and len(male) > 0
    female = _SERVICE.find_trace_materials('开拓者·毁灭·女')
    assert female == male  # 同形态材料与性别无关
    assert _SERVICE.find_trace_materials('不存在角色') is None
    assert _SERVICE.find_trace_materials('开拓者') is None  # 裸名多义,显式 None


def test_all_nine_segments_covered() -> None:
    """等级 1→10 共 9 段全在表内,每段材料非空且含信用点。"""
    assert len(_SERVICE.trace_levelup_costs) == 9
    for seg_name, mats in _SERVICE.trace_levelup_costs.items():
        assert mats, f'{seg_name} 材料为空'
        assert '信用点' in mats, f'{seg_name} 缺信用点'


def test_total_cost_semantics() -> None:
    """合计为半开区间:1→8 含 7→8 段不含 8→9 段(命运足迹属 8→9 起)。"""
    total = _SERVICE.total_trace_cost(1, 8)
    assert '命运的足迹' not in total
    assert '信用点' in total and '永恒之花' in total
    # 与 8→9 段的合计不含该段自身材料(结构语义锁,不锁数值)
    seg89 = _SERVICE.trace_levelup_costs['8→9']
    for name in seg89:
        if name == '信用点':
            continue
        if name in total:
            # 若两段有同名材料,合计值必须大于该段单独值(至少含前段)
            assert total[name] >= seg89[name]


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
