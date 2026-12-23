"""cw_lookup 七工具(货币战争静态查询)单测。

锁的内容(模块 docstring 匹配策略 + 字段合并语义):

- 角色域:精确命中(瓦尔特=开拓银轨成员)、同名多档合并(星神★阿哈 costs=[4,5,7]
  单条)、系统赠送单位(costs=[0]+来源说明)、模糊多命中 ambiguous、not_found、
  技能原文(双技能一 front 一 back、各星级只给一份;系统单位空;list_all 同带)、
  常规技能 base_skills 只在按名字查到恰好一个角色时才带(内容来自注入的来源函数,
  内容本身归 test_cw_char_base_skills):列清单与模糊多命中为空、来源抛异常时为空且
  其余信息照常、空列表的几种来路只写在工具说明正文;
- 羁绊域:精确(欢愉逐档效果)、计数方式特例(千星商会 STAR3)、阵营过滤 list_all;
- 装备域:精确(配方拼接)、星徽类效果文本、分类过滤 list_all、多命中 ambiguous、
  统一比对键(圆点变体写法归对件、去掉后为空串的查询词两域皆查无、道具名不串进装备工具);
- 道具域:精确命中透传注册表条目(效果原文与注册表一致)、别名与圆点写法归一
  (「千星·特权赋予卡」认到「千星特权卡」;圆点变体同键)、「投影仪」多命中 ambiguous、
  分类过滤 list_all 与注册表该类条数一致、not_found;
- 投资域:精确命中带种类与稀有度(策略有/环境无)、同名重条(群攻概念股
  1015/2208)全部返回靠 id 区分、「爆晶矿」多命中 ambiguous(银/金/彩)、
  not_found、按种类 list_all 条数=注册表、缺过滤与非法种类拒绝;
- 主角光环节:精确命中透传注册表原文(特殊羁绊授予型 desc 带冒号后的正文:
  从师)、「收藏家」多命中 ambiguous、not_found、无过滤 list_all 条数=注册表;
- 词缀域:精确命中透传注册表原文(皮糙肉厚)、「熄火」多命中 ambiguous、
  not_found、无过滤 list_all 键集=注册表;
- 参数校验:list_all 缺过滤拒绝(带下一步提示文案);
- 注册冒烟:七工具注册、read_only_hint、docstring 首句「观察类」、
  outputSchema 存在且运行时返回过 schema 校验(序列化层冒烟)。
"""

import jsonschema
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from sr_od.application.currency_war.knowledge.cw_char_base_skills import (
    CharBaseSkill,
    get_char_base_skills,
)
from sr_od.backend.mcp.cw_lookup_tools import (
    lookup_cw_affix,
    lookup_cw_char,
    lookup_cw_equip,
    lookup_cw_invest,
    lookup_cw_item,
    lookup_cw_spot_light,
    lookup_cw_trait,
    register_cw_lookup_tools,
)
from sr_od.services.character.character_service import CharacterService
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_CW = CurrencyWarService()


def _stub_base_skills(name: str) -> tuple[CharBaseSkill, ...]:
    """返回固定内容的常规技能来源:这里只锁「接上了与没接上」,内容归 test_cw_char_base_skills。"""
    return (CharBaseSkill(tag='战技', name='桩技能', desc='固定内容'),)


class _FakeBackend:
    """带 char_base_skills 的假收敛层:注册冒烟与调用层测试用(真 backend 会经官方 wiki 取数)。"""

    def char_base_skills(self, cw_name: str) -> tuple[CharBaseSkill, ...]:
        return _stub_base_skills(cw_name)


def _registered_tools() -> dict[str, object]:
    mcp = MCPServer('test')
    register_cw_lookup_tools(mcp, backend=_FakeBackend())
    return dict(mcp._tool_manager._tools)


def test_char_exact_and_multi_cost_merge() -> None:
    """精确命中带羁绊所属;星神★阿哈同名多档合并为 costs=[4,5,7] 单条。"""
    walter = lookup_cw_char('瓦尔特', base_skills_of=_stub_base_skills)
    assert walter.status == 'success'
    entry = walter.matches[0]
    assert entry.costs == [1]
    assert '开拓银轨' in entry.factions
    assert entry.position in ('front', 'back', 'common')

    aha = lookup_cw_char('星神★阿哈', base_skills_of=_stub_base_skills)
    assert aha.status == 'success'
    assert len(aha.matches) == 1
    assert aha.matches[0].costs == [4, 5, 7]


def test_char_system_unit_and_hidden() -> None:
    """系统赠送单位 costs=[0] 带来源说明、skills 空;隐藏单位(丹恒·腾荒)带 is_hide 标记且技能块照给。"""
    peipei = lookup_cw_char('佩佩', base_skills_of=_stub_base_skills)
    assert peipei.status == 'success'
    assert peipei.matches[0].costs == [0]
    assert peipei.matches[0].system_note != ''
    assert peipei.matches[0].skills == []
    assert peipei.matches[0].base_skills == []

    tenghuang = lookup_cw_char('丹恒·腾荒', base_skills_of=_stub_base_skills)
    assert tenghuang.status == 'success'
    assert tenghuang.matches[0].is_hide is True
    assert tenghuang.matches[0].skills
    assert tenghuang.matches[0].base_skills


def test_char_skills_with_sides_on_every_path() -> None:
    """技能原文随 skills 返回:双技能角色两条同名技能分属 front/back、原文非空;
    list_all 条目同样带(形状单一,无开关)。出处 = CwSkillInfo 字段注释。"""
    walter = lookup_cw_char('瓦尔特', base_skills_of=_stub_base_skills).matches[0]
    assert {s.front_back for s in walter.skills} == {'front', 'back'}
    assert len({s.name for s in walter.skills}) == 1  # 前后台两技能常同名,靠 front_back 区分
    assert all(s.desc and s.category_tags for s in walter.skills)

    all_4cost = lookup_cw_char(cost=4, list_all=True, base_skills_of=_stub_base_skills).matches
    assert all(m.skills for m in all_4cost)


def test_char_bwiki_block_joined_on_every_path() -> None:
    """bwiki 数值块列表随条目返回:瓦尔特单档含两侧逐星百分数;GAPS 角色(克拉拉)与系统单位(佩佩)为空列表;
    星神★阿哈按 4/5/7 费各带一块且各自数值不同;list_all 条目恒带。出处 = cw_lookup_tools 模块 docstring 三块口径。"""
    walter = lookup_cw_char('瓦尔特', base_skills_of=_stub_base_skills).matches[0]
    assert len(walter.bwiki) == 1
    assert walter.bwiki[0].cost == 1
    assert [s.title for s in walter.bwiki[0].sides] == ['前台', '后台']
    assert '72%/90%/130%/202%' in walter.bwiki[0].sides[0].skills[0].desc
    assert walter.bwiki[0].page == '瓦尔特'

    assert lookup_cw_char('克拉拉', base_skills_of=_stub_base_skills).matches[0].bwiki == []  # GAPS 名单
    assert lookup_cw_char('佩佩', base_skills_of=_stub_base_skills).matches[0].bwiki == []  # 系统赠送单位

    aha = lookup_cw_char('星神★阿哈', base_skills_of=_stub_base_skills)
    assert len(aha.matches) == 1
    assert [b.cost for b in aha.matches[0].bwiki] == [4, 5, 7]
    assert '70%' in aha.matches[0].bwiki[0].sides[0].skills[1].desc
    assert '87%' in aha.matches[0].bwiki[1].sides[0].skills[1].desc
    assert '105%/131%/875%' in aha.matches[0].bwiki[2].sides[0].skills[1].desc

    all_4cost = lookup_cw_char(cost=4, list_all=True, base_skills_of=_stub_base_skills).matches
    assert all(all(b.sides for b in m.bwiki) for m in all_4cost)  # 恒带:非空列表每块必有内容


def test_char_fuzzy_ambiguous_and_not_found() -> None:
    """子串模糊恰好命中一个照常 success 且带常规技能;多命中返回全部条目(ambiguous)
    且常规技能为空;查无与空 query 均 not_found。"""
    result = lookup_cw_char('三月七', base_skills_of=_stub_base_skills)
    assert result.status == 'success'  # 精确名命中(区别于模糊)

    fuzzy = lookup_cw_char('饮月', base_skills_of=_stub_base_skills)
    assert fuzzy.status == 'success'
    assert fuzzy.matches[0].name == '丹恒·饮月'
    assert fuzzy.matches[0].base_skills  # 模糊恰好命中一个也算按名字单查

    ambiguous = lookup_cw_char('丹恒', base_skills_of=_stub_base_skills)
    assert ambiguous.status == 'ambiguous'
    assert {m.name for m in ambiguous.matches} == {'丹恒·饮月', '丹恒·腾荒'}
    assert all(m.base_skills == [] for m in ambiguous.matches)

    assert lookup_cw_char('不存在的角色', base_skills_of=_stub_base_skills).status == 'not_found'
    assert lookup_cw_char('', base_skills_of=_stub_base_skills).status == 'not_found'


def test_char_list_all_with_cost_filter() -> None:
    """list_all 按费用过滤返回全量(多档角色计入对应费档);缺过滤拒绝。"""
    all_4cost = lookup_cw_char(cost=4, list_all=True, base_skills_of=_stub_base_skills)
    assert all_4cost.status == 'success'
    assert len(all_4cost.matches) > 10
    assert all(any(c == 4 for c in m.costs) for m in all_4cost.matches)
    assert '星神★阿哈' in {m.name for m in all_4cost.matches}

    try:
        lookup_cw_char(list_all=True, base_skills_of=_stub_base_skills)
    except ValueError as e:
        assert 'cost' in str(e)
    else:
        raise AssertionError('list_all 缺过滤应 ValueError')


def test_char_base_skills_single_hit_only() -> None:
    """常规技能只在按名字查到恰好一个角色时才带(内容来自 base_skills_of);
    列清单与模糊多命中为空;空列表的几种来路只写在工具说明正文(对局里的 agent 读不到
    服务日志;有的客户端只把说明正文给 agent 看,看不到返回字段的说明,所以字段说明只留这个字段是什么)。
    出处 = cw_char_lookup 工具说明正文。"""
    walter = lookup_cw_char('瓦尔特', base_skills_of=_stub_base_skills)
    assert [(s.tag, s.name, s.desc) for s in walter.matches[0].base_skills] == [('战技', '桩技能', '固定内容')]

    all_4cost = lookup_cw_char(cost=4, list_all=True, base_skills_of=_stub_base_skills)
    assert all_4cost.status == 'success'
    assert all(m.base_skills == [] for m in all_4cost.matches)

    ambiguous = lookup_cw_char('丹恒', base_skills_of=_stub_base_skills)
    assert ambiguous.status == 'ambiguous'
    assert all(m.base_skills == [] for m in ambiguous.matches)

    tool_doc = _registered_tools()['cw_char_lookup'].description or ''
    assert '只有按名字查到恰好一个普通角色时才去取' in tool_doc
    assert '①这次是列清单,或者按包含关系找到了多个' in tool_doc
    assert '官方接口不通' in tool_doc and '官方词条还没做完' in tool_doc and '没登记对' in tool_doc


def test_char_base_skills_empty_when_source_fails() -> None:
    """来源抛异常时常规技能为空、整次查询照常成功:费用/羁绊/角色赋能不连坐。
    链路 = base_skills_of 接真 ``get_char_base_skills`` + 没传取数客户端的角色服务
    (取行迹那一步抛 ValueError,在 cw_char_base_skills 里被包住转空元组并打告警)。"""
    result = lookup_cw_char('瓦尔特',
                            base_skills_of=lambda name: get_char_base_skills(name, CharacterService()))
    assert result.status == 'success'
    assert result.matches[0].base_skills == []
    assert result.matches[0].skills  # 角色赋能照常给出
    assert result.matches[0].factions  # 羁绊所属照常给出


def test_trait_exact_and_star3() -> None:
    """羁绊精确带逐档效果、成员、备注、多规则变体与文案来源;千星商会计数方式=STAR3。"""
    joy = lookup_cw_trait('欢愉')
    assert joy.status == 'success'
    t = joy.matches[0]
    assert t.count_mode == 'TOTAL'
    assert '星神★阿哈' in t.members
    assert len(t.layers) >= 2
    assert all(ly.desc for ly in t.layers)
    assert t.desc_source in ('bwiki', 'miyoushe_wiki', 'plaza')

    qianxing = lookup_cw_trait('千星商会')
    assert qianxing.status == 'success'
    assert qianxing.matches[0].count_mode == 'STAR3'
    assert '砂金·戏浪' in qianxing.matches[0].members
    assert qianxing.matches[0].remarks

    dream = lookup_cw_trait('梦境交织').matches[0]
    assert '40%前/后台强度' in dream.layers[1].desc
    assert any('初始已计入6次行动' in r for r in dream.remarks)

    huanyue = lookup_cw_trait('幻月游戏').matches[0]
    assert [v.name for v in huanyue.variants] == ['幻月游戏·愿力', '幻月游戏·经验', '幻月游戏·唱名']
    assert huanyue.variants[0].layers[-1].layer == 9

    ranger = lookup_cw_trait('巡海游侠').matches[0]
    assert ranger.desc_source == 'plaza'
    assert [ly.layer for ly in ranger.layers] == [1, 2]


def test_trait_list_all_by_kind() -> None:
    """按类型过滤 list_all;非法类型值报错并列出可用值。"""
    factions = lookup_cw_trait(kind_cn='阵营', list_all=True)
    assert factions.status == 'success'
    assert len(factions.matches) >= 10
    assert all(m.kind == '阵营' for m in factions.matches)

    try:
        lookup_cw_trait(kind_cn='不存在', list_all=True)
    except ValueError as e:
        assert '阵营' in str(e) and '流派' in str(e) and '独立' in str(e)
    else:
        raise AssertionError('非法 kind_cn 应 ValueError 带可用值')


def test_equip_exact_and_recipes() -> None:
    """装备精确命中带效果/配方拼接(材料以+连接);星徽效果文本=加入羁绊。"""
    sail = lookup_cw_equip('蓄能帆')
    assert sail.status == 'success'
    e = sail.matches[0]
    assert e.effect != ''
    assert e.category == '进阶装备'
    assert (e.wear_only_by, e.wearable) == ([], True), '进阶装备登记了谁都能穿:名单空、能不能穿是 true'

    badge = lookup_cw_equip('开拓银轨星徽')
    assert badge.status == 'success'
    assert '开拓银轨' in badge.matches[0].effect
    assert badge.matches[0].category == '星徽'

    flag = lookup_cw_equip('领航旗帜').matches[0]
    assert (flag.wear_only_by, flag.wearable) == (['开拓银轨'], True)


def test_equip_fuzzy_ambiguous_and_list_all() -> None:
    """「星徽」子串多命中 ambiguous 全量返回;按分类 list_all 全列星徽。"""
    badges = lookup_cw_equip('星徽')
    assert badges.status == 'ambiguous'
    assert len(badges.matches) >= 15  # 注册表 21 件星徽,子串全命中

    all_badges = lookup_cw_equip(category='星徽', list_all=True)
    assert all_badges.status == 'success'
    assert len(all_badges.matches) == 21
    assert all(m.category == '星徽' for m in all_badges.matches)


def test_item_exact_passes_registry_through() -> None:
    """道具精确命中透传注册表条目(效果原文与注册表一致);查无与空 query 均 not_found。"""
    registry_effect = next(it.effect for it in _CW.items if it.name == '冶金炉')
    result = lookup_cw_item('冶金炉')
    assert result.status == 'success'
    assert result.matches[0].effect == registry_effect

    assert lookup_cw_item('不存在的道具').status == 'not_found'
    assert lookup_cw_item('').status == 'not_found'


def test_item_alias_and_dot_normalized() -> None:
    """别名(千星·特权赋予卡)命中规范名条目(千星特权卡);圆点写法差异(·/•)不挡命中。"""
    card = lookup_cw_item('千星·特权赋予卡')
    assert card.status == 'success'
    assert card.matches[0].name == '千星特权卡'

    projector = lookup_cw_item('开拓·员工投影仪')
    assert projector.status == 'success'
    assert projector.matches[0].name == '开拓•员工投影仪'
    assert projector.matches[0].scope == '仅【开拓银轨】角色'


def test_item_fuzzy_ambiguous_and_list_all() -> None:
    """「投影仪」子串多命中 ambiguous;list_all 按分类过滤且条数=注册表该类条数;缺过滤拒绝。"""
    fuzzy = lookup_cw_item('投影仪')
    assert fuzzy.status == 'ambiguous'
    assert len(fuzzy.matches) >= 7  # 员工/完美/实习生/奇美拉 + 开拓系 3 件,子串全命中
    assert all(m.name.replace('•', '').endswith('投影仪') for m in fuzzy.matches)

    consumables = lookup_cw_item(category='消耗品', list_all=True)
    assert consumables.status == 'success'
    expected = [it for it in _CW.items if it.category == '消耗品']
    assert len(consumables.matches) == len(expected)
    assert {m.name for m in consumables.matches} == {it.name for it in expected}

    try:
        lookup_cw_item(list_all=True)
    except ValueError as e:
        assert 'category' in str(e)
    else:
        raise AssertionError('list_all 缺过滤应 ValueError')


def test_invest_exact_and_rarity() -> None:
    """精确命中带种类与稀有度(策略有/环境无);同名重条(群攻概念股 1015/2208)全返。"""
    fund = lookup_cw_invest('特战资金')
    assert fund.status == 'success'
    assert len(fund.matches) == 1
    assert fund.matches[0].kind == '投资策略'
    assert fund.matches[0].rarity == '银'
    assert fund.matches[0].effect != ''

    portal = lookup_cw_invest('火药味')
    assert portal.status == 'success'
    assert portal.matches[0].kind == '投资环境'
    assert portal.matches[0].rarity == ''

    dup = lookup_cw_invest('群攻概念股')
    assert dup.status == 'success'
    assert {m.id for m in dup.matches} == {'1015', '2208'}
    assert all(m.kind == '投资环境' for m in dup.matches)


def test_invest_fuzzy_not_found_and_list_all() -> None:
    """「爆晶矿」多命中(银/金/彩)ambiguous;查无与空 query not_found;按种类 list_all
    条数=注册表;缺过滤与非法种类拒绝。"""
    fuzzy = lookup_cw_invest('爆晶矿')
    assert fuzzy.status == 'ambiguous'
    assert {m.rarity for m in fuzzy.matches} == {'银', '金', '棱彩'}

    assert lookup_cw_invest('不存在的投资').status == 'not_found'
    assert lookup_cw_invest('').status == 'not_found'

    portals = lookup_cw_invest(kind_cn='投资环境', list_all=True)
    assert portals.status == 'success'
    assert len(portals.matches) == len(_CW.plaza_portals)
    assert all(m.kind == '投资环境' and m.rarity == '' for m in portals.matches)

    augments = lookup_cw_invest(kind_cn='投资策略', list_all=True)
    assert augments.status == 'success'
    assert len(augments.matches) == len(_CW.plaza_augments)
    assert all(m.kind == '投资策略' and m.rarity for m in augments.matches)

    try:
        lookup_cw_invest(list_all=True)
    except ValueError as e:
        assert 'kind_cn' in str(e)
    else:
        raise AssertionError('list_all 缺过滤应 ValueError')

    try:
        lookup_cw_invest(kind_cn='不存在', list_all=True)
    except ValueError as e:
        assert '投资策略' in str(e) and '投资环境' in str(e)
    else:
        raise AssertionError('非法 kind_cn 应 ValueError 带可用值')


def test_spot_light_exact_passes_registry_through() -> None:
    """精确命中透传注册表原文;特殊羁绊授予型 desc = 官方半句 + 冒号后的正文(从师);
    查无与空 query not_found。"""
    registry = next(s for s in _CW.spot_lights if s.name == '从师')
    result = lookup_cw_spot_light('从师')
    assert result.status == 'success'
    entry = result.matches[0]
    assert entry.desc == registry.desc == '获得羁绊【从师】：①受益于师父的非独立羁绊效果。'
    assert entry.tags == list(registry.tags)
    assert entry.suitable_roles == list(registry.suitable_roles) == []

    assert lookup_cw_spot_light('不存在的光环').status == 'not_found'
    assert lookup_cw_spot_light('').status == 'not_found'


def test_spot_light_fuzzy_and_list_all() -> None:
    """「收藏家」子串多命中 ambiguous(刀具/枪炮/靴履);无过滤 list_all 条数=注册表。"""
    fuzzy = lookup_cw_spot_light('收藏家')
    assert fuzzy.status == 'ambiguous'
    assert {m.name for m in fuzzy.matches} == {'刀具收藏家', '枪炮收藏家', '靴履收藏家'}

    everything = lookup_cw_spot_light(list_all=True)
    assert everything.status == 'success'
    assert len(everything.matches) == len(_CW.spot_lights)
    assert all(m.desc for m in everything.matches)


def test_affix_exact_passes_registry_through() -> None:
    """精确命中透传注册表原文(皮糙肉厚);查无与空 query not_found。"""
    result = lookup_cw_affix('皮糙肉厚')
    assert result.status == 'success'
    assert result.matches[0].effect == _CW.affix_effects['皮糙肉厚']

    assert lookup_cw_affix('不存在的词缀').status == 'not_found'
    assert lookup_cw_affix('').status == 'not_found'


def test_affix_fuzzy_and_list_all() -> None:
    """「熄火」子串多命中 ambiguous(全族属性熄火);无过滤 list_all 键集=注册表。"""
    fuzzy = lookup_cw_affix('熄火')
    assert fuzzy.status == 'ambiguous'
    assert {m.name for m in fuzzy.matches} == {k for k in _CW.affix_effects if '熄火' in k}

    everything = lookup_cw_affix(list_all=True)
    assert everything.status == 'success'
    assert {m.name for m in everything.matches} == set(_CW.affix_effects)
    assert all(m.effect == _CW.affix_effects[m.name] for m in everything.matches)


def test_register_smoke_and_output_schema() -> None:
    """七工具注册 + read_only_hint + docstring 首句;outputSchema 校验运行时返回(序列化层冒烟)。"""
    tools = _registered_tools()
    assert set(tools) == {
        'cw_char_lookup', 'cw_trait_lookup', 'cw_equip_lookup', 'cw_item_lookup',
        'cw_invest_lookup', 'cw_spot_light_lookup', 'cw_affix_lookup',
    }

    samples: dict[str, BaseModel] = {
        'cw_char_lookup': lookup_cw_char('瓦尔特', base_skills_of=_stub_base_skills),
        'cw_trait_lookup': lookup_cw_trait('欢愉'),
        'cw_equip_lookup': lookup_cw_equip('蓄能帆'),
        'cw_item_lookup': lookup_cw_item('冶金炉'),
        'cw_invest_lookup': lookup_cw_invest('特战资金'),
        'cw_spot_light_lookup': lookup_cw_spot_light('从师'),
        'cw_affix_lookup': lookup_cw_affix('皮糙肉厚'),
    }
    for name, tool in tools.items():
        annotations: ToolAnnotations = tool.annotations
        assert annotations.read_only_hint is True
        assert tool.output_schema is not None, f'{name} 应有 outputSchema'
        doc = tool.description or ''
        assert doc.startswith('观察类'), f'{name} docstring 首句应标类别'
        # 运行时返回必须过自身 outputSchema(H1 教训:函数层测试绕过序列化层漏网)
        schema = _resolve_schema(tool.output_schema)
        jsonschema.validate(samples[name].model_dump(by_alias=True), schema)
    # 羁绊多规则变体(幻月游戏)与补充说明(梦境交织)同样过 outputSchema
    trait_schema = _resolve_schema(tools['cw_trait_lookup'].output_schema)
    for sample_name in ('梦境交织', '幻月游戏'):
        jsonschema.validate(lookup_cw_trait(sample_name).model_dump(by_alias=True), trait_schema)


def _resolve_schema(output_schema: dict) -> dict:
    """MCPServer 的 outputSchema 对 BaseModel 含 $defs 引用,直接返回原 schema 供校验。"""
    return output_schema


def test_char_matches_via_async_call() -> None:
    """经 MCPServer 调用层(非直调函数)取数,确认闭包注册与参数传递正常;
    常规技能经 backend.char_base_skills(假收敛层)接上。"""
    import asyncio

    tools = _registered_tools()
    fn = tools['cw_char_lookup'].fn
    result = asyncio.run(fn(query='砂金·戏浪')) if asyncio.iscoroutinefunction(fn) else fn(query='砂金·戏浪')
    assert result.status == 'success'
    assert result.matches[0].name == '砂金·戏浪'
    assert '千星商会' in result.matches[0].factions
    assert [(s.tag, s.name, s.desc) for s in result.matches[0].base_skills] == [('战技', '桩技能', '固定内容')]


def test_equip_alias_resolves_to_the_equipment() -> None:
    """装备名照游戏里的叫法(带符号),用别名查到同一件:精确、模糊都认别名,结果带装备名和别名。"""
    hand = lookup_cw_equip('管理员手套')
    assert hand.status == 'success' and hand.matches[0].name == '管理员手⬛？！'
    assert hand.matches[0].aliases == ['管理员手套']
    assert (hand.matches[0].wear_only_by, hand.matches[0].wearable) == (['银狼LV.999'], True)

    fuzzy = lookup_cw_equip('手套')
    assert fuzzy.status == 'success' and fuzzy.matches[0].name == '管理员手⬛？！'

    by_name = lookup_cw_equip('管理员手⬛？！')
    assert by_name.status == 'success' and by_name.matches[0].aliases == ['管理员手套']


def test_equip_dot_variants_empty_key_and_item_separation() -> None:
    """批 5 统一比对键锁:圆点变体写法查装备归到对的那件;查询词去掉圆点变体和空格
    之后是空串的两个工具都查不到;道具名串进装备查询工具照旧查无。"""
    dot_variant = lookup_cw_equip('武器大师•特权')
    assert dot_variant.status == 'success'
    assert dot_variant.matches[0].name == '武器大师·特权'

    assert lookup_cw_equip('·').status == 'not_found'
    assert lookup_cw_equip('・ ').status == 'not_found'
    assert lookup_cw_item('·').status == 'not_found'
    assert lookup_cw_item('\u3000 ').status == 'not_found'

    assert lookup_cw_equip('冶金炉').status == 'not_found'
