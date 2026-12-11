"""wiki_parser 解析函数单测：官方详情三模块的关键字段、前瞻/空壳/角色编号判定、
BWIKI 片段解析、奇缘星魂、结构异常转 WikiParseError。

锁的内容（解析规则按数据维护生成脚本原样搬入，行为与迁移前口径一致）：

- 官方详情：行迹取 tableData 末行做满级、空点跳过；星魂按【N】（N=1..6）分段；
  晋阶只留「N级晋阶」段、空名/转不了的数量跳过；模块或组件不存在返回 None；
- 前瞻词条：行迹模块名带前瞻 → trace_is_forward 真、find_traces 返回 None
  （只认模块名恰好「角色行迹」的模块）；晋阶没有带材料的段返回 None；
- 空壳词条：rpg_new_tmp_content 缺失判 shell；
- 角色编号 avatarId："0"、空、缺失取 None，正常取正整数；
- BWIKI 角色页片段 → 行迹材料名列表（锚点：黄泉 → 蛀星孕灾的旧恶）；
- BWIKI 光锥页片段 → 13 段、无「总计」行；60 级段与晋阶画面实读一致
  （{'永恒之花': 5, '永寿荣枝': 6, '信用点': 100000}，2026-11-08 惊魂夜晋阶画面实读）；
- 星魂 richText 里的【奇缘星魂】不是层号，不另开层，文字并入本层 desc；
- 结构对不上（组件 data 非法 JSON、行迹 points 非列表）抛 WikiParseError，
  不漏 KeyError、TypeError、json.JSONDecodeError。
"""

import json
from pathlib import Path

import pytest

from sr_od.services.wiki_parser import (
    WikiParseError,
    detail_avatar_id,
    detail_is_shell,
    find_ascension,
    find_eidolons,
    find_traces,
    parse_bwiki_cone_ascension,
    parse_bwiki_trace_materials,
    trace_is_forward,
)

_FIXTURE_DIR = Path(__file__).resolve().parents[2] / 'fixtures' / 'wiki'
_ERROR_PREFIX = '米游社官方 wiki 词条解析不了：'

_TEXT_CACHE: dict[str, str] = {}


def _load_detail(name: str) -> dict:
    """读一份官方详情样本（文本缓存，每次返回新的对象树，改动互不影响）。"""
    if name not in _TEXT_CACHE:
        _TEXT_CACHE[name] = (_FIXTURE_DIR / f'{name}.json').read_text(encoding='utf-8')
    return json.loads(_TEXT_CACHE[name])


def _component_entry(detail: dict, module_name: str, component_id: str) -> dict:
    """样本里「模块名 + 组件标识」对应的组件条目，测试手工改样本用。"""
    modules = detail['data']['content']['rpg_new_tmp_content']['modules']
    for module in modules:
        if module.get('name') != module_name:
            continue
        for comp in module['components']:
            if comp.get('componentId') == component_id:
                return comp
    raise AssertionError(f'样本里没有「{module_name}」/{component_id} 组件')


def test_find_traces_parses_acheron_sample():
    """黄泉样本：21 个点里空行/装饰点跳过剩 18 条；首条满级字段取 tableData 末行。"""
    detail = _load_detail('detail_2300')
    traces = find_traces(detail)
    assert traces is not None
    assert len(traces) == 18
    first = traces[0]
    assert first['tag'] == '普攻'
    assert first['name'] == '三途枯榷'
    assert first['max_level'] == '等级7'
    assert first['max_values'] == ['110%']
    assert '雷属性伤害' in first['desc']


def test_find_eidolons_parses_acheron_sample():
    """黄泉样本：星魂恰好 6 层（pos 1..6），首层名与描述按【1】分段。"""
    detail = _load_detail('detail_2300')
    eidolons = find_eidolons(detail)
    assert eidolons is not None
    assert [e['pos'] for e in eidolons] == [1, 2, 3, 4, 5, 6]
    assert eidolons[0]['name'] == '高天寥落真言始'
    assert eidolons[0]['desc'].startswith('对处于负面效果的敌方目标造成伤害时暴击率提高18%')


def test_find_ascension_parses_huohuo_sample():
    """藿藿样本：8 个 tab 只留 6 个「N级晋阶」段（属性/总量 tab 跳过）；
    20级晋阶与游戏内晋阶界面一致（现有工具测试同值）。"""
    detail = _load_detail('detail_1712')
    stages = find_ascension(detail)
    assert stages is not None
    assert list(stages.keys()) == ['20级晋阶', '30级晋阶', '40级晋阶', '50级晋阶', '60级晋阶', '70级晋阶']
    assert stages['20级晋阶'] == {'永寿幼芽': 5, '信用点': 4000}


def test_forward_detail_judged_and_unparsed():
    """耀嘉音（前瞻词条）：trace_is_forward 真、find_traces 返回 None、
    晋阶没有带材料的段返回 None、星魂 1 层占位；正常词条 trace_is_forward 假。"""
    forward = _load_detail('detail_8175')
    assert trace_is_forward(forward) is True
    assert find_traces(forward) is None
    assert find_ascension(forward) is None
    eidolons = find_eidolons(forward)
    assert eidolons is not None
    assert len(eidolons) == 1
    assert trace_is_forward(_load_detail('detail_2300')) is False


def test_detail_is_shell():
    """空壳词条（rpg_new_tmp_content 为 None）判真；正常词条判假。"""
    shell = {'retcode': 0, 'message': 'ok',
             'data': {'content': {'title': '椒丘', 'rpg_new_tmp_content': None}}}
    assert detail_is_shell(shell) is True
    assert detail_is_shell(_load_detail('detail_2300')) is False


def test_detail_avatar_id():
    """avatarId：白露样本填 "0"、空串、缺失都取 None；黄泉样本 1308 取正整数。"""
    assert detail_avatar_id(_load_detail('detail_564')) is None
    assert detail_avatar_id(_load_detail('detail_2300')) == 1308
    empty = {'data': {'content': {'rpg_new_tmp_content': {'base': {'userInfo': {'avatarId': ''}}}}}}
    assert detail_avatar_id(empty) is None
    missing = {'data': {'content': {}}}
    assert detail_avatar_id(missing) is None


def test_parse_bwiki_trace_materials():
    """黄泉角色页片段：「技能晋阶材料」表的材料名列表（保序去重，锚点 蛀星孕灾的旧恶）。"""
    html = (_FIXTURE_DIR / 'bwiki_char_黄泉.html').read_text(encoding='utf-8')
    names = parse_bwiki_trace_materials(html)
    assert names == ['蓄梦元件', '信用点', '炽情之灵', '星火之精', '流梦阀门', '焚天之魔',
                     '造梦马达', '蛀星孕灾的旧恶', '命运的足迹']


def test_parse_bwiki_cone_ascension():
    """惊魂夜页面片段：13 段、没有「总计」行；60 级段与晋阶画面实读一致。"""
    html = (_FIXTURE_DIR / 'bwiki_cone_惊魂夜.html').read_text(encoding='utf-8')
    stages = parse_bwiki_cone_ascension(html)
    assert stages is not None
    assert len(stages) == 13
    assert '总计' not in stages
    assert stages['60级'] == {'永恒之花': 5, '永寿荣枝': 6, '信用点': 100000}


def test_qiyuan_eidolon_is_not_new_layer():
    """星魂 richText 末尾的【奇缘星魂】不是 1-6 层号：不另开层，文字并入第 6 层 desc。"""
    detail = _load_detail('detail_2300')
    comp = _component_entry(detail, '角色星魂', 'character_rich')
    rich = json.loads(comp['data'])
    rich['richText'] += '<td><p>【奇缘星魂】_EXTRA_TEXT</p></td>'
    comp['data'] = json.dumps(rich, ensure_ascii=False)
    eidolons = find_eidolons(detail)
    assert [e['pos'] for e in eidolons] == [1, 2, 3, 4, 5, 6]
    assert eidolons[-1]['desc'].endswith('【奇缘星魂】_EXTRA_TEXT')


def test_structure_mismatch_raises_wiki_parse_error():
    """组件 data 不是合法 JSON、行迹 points 不是列表：都抛 WikiParseError（文案带词条标题），
    不漏 KeyError、TypeError、json.JSONDecodeError。"""
    broken_json = _load_detail('detail_2300')
    comp = _component_entry(broken_json, '角色行迹', 'trace_graph')
    comp['data'] = '{"points":'
    with pytest.raises(WikiParseError) as exc_info:
        find_traces(broken_json)
    assert str(exc_info.value).startswith(_ERROR_PREFIX + '词条「黄泉」的结构和约定对不上（')

    bad_points = _load_detail('detail_2300')
    comp = _component_entry(bad_points, '角色行迹', 'trace_graph')
    rich = json.loads(comp['data'])
    rich['points'] = {'not': 'a list'}
    comp['data'] = json.dumps(rich, ensure_ascii=False)
    with pytest.raises(WikiParseError):
        find_traces(bad_points)
