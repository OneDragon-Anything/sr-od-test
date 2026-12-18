"""CurrencyWarService 数据不变量(合并原 data/ 下七份测试的锁面;模块与 service 等价已由迭代等价检查另行锁定)。

锁面沿用原测试(出处见各节 docstring):
- 角色注册表技能块不变量 + 同名多档一致(原 test_cw_chars);
- BWIKI 数值层键集/站位互恰 + GAPS 分打名册(原 test_cw_chars_bwiki_data);
- 羁绊结构/成员互恰、文本干净、多源关键代表条目(原 test_cw_traits_data);
- 装备基础名称 ↔ 注册表 ↔ 图标/角标目录一致 + basic_names_of 算法(原 test_cw_equipment_basic_names_data);
- 装备类别常量 = 注册表类别集 = 名录类别集(原 test_cw_equipment_categories);
- 投资/光环效果文本无字面 \n 残留 + 条数稳定(原 test_cw_invest_data);
- 道具注册表一致 + 来源与投资注册表互恰(原 test_cw_item_data);
- 统一名字查询口:比对键归一、两表索引完备、返回契约、两本表撞名守卫(新增);
- 数据文件缺失/损坏时报错且不建目录(新增,设计明确处理的边界)。
"""
from __future__ import annotations

import re

from one_dragon.utils.file_utils import get_project_root
from sr_od.services.currency_war import currency_war_def as cw_def
from sr_od.services.currency_war.currency_war_service import (
    CurrencyWarService,
    registry_name_key,
)

_SVC = CurrencyWarService()

# ===== 角色注册表(原 test_cw_chars) =====

def test_every_character_has_valid_skills_and_multi_tier_consistent() -> None:
    """全部纯角色技能块合法;同名多档(如星神★阿哈 4/5/7)各档 skills 全等。"""
    for c in _SVC.characters:
        assert c.skills, f'{c.name}({c.source}) 无技能块'
        for s in c.skills:
            assert s.name and s.desc, (c.name, s)
            assert s.front_back in ('front', 'back'), (c.name, s.front_back)

    by_name: dict[str, list] = {}
    for c in _SVC.characters:
        by_name.setdefault(c.name, []).append(c)
    for name, group in by_name.items():
        if len(group) > 1:
            assert len({c.skills for c in group}) == 1, f'{name}: 同名多档 skills 不一致'


# ===== BWIKI 数值层(原 test_cw_chars_bwiki_data) =====

# 与生成器同口径的站位相容表(gen_bwiki_chars._POSITION_ALLOWED;此处独立复制,防测试依赖脚本加载)
_POSITION_ALLOWED = {'front': ('前台',), 'back': ('后台',), 'common': ('前台', '后台')}


def test_bwiki_keys_and_gaps_subset_of_roster() -> None:
    roster = {(c.name, c.cost) for c in _SVC.characters}
    assert set(_SVC.bwiki_chars) <= roster
    assert set(_SVC.bwiki_gaps) <= roster  # GAPS 也必须是规范 (name, cost) 对


def test_bwiki_keys_and_gaps_partition_roster() -> None:
    """键集 ∪ GAPS == 名册 (name, cost) 且互斥:每条要么有数据要么在 GAPS,不落第三态。"""
    roster = {(c.name, c.cost) for c in _SVC.characters}
    keys = set(_SVC.bwiki_chars)
    assert not (keys & set(_SVC.bwiki_gaps))
    assert keys | set(_SVC.bwiki_gaps) == roster


def test_bwiki_sides_nonempty_and_position_compatible() -> None:
    position_by_key = {(c.name, c.cost): c.position for c in _SVC.characters}
    for (name, cost), char in _SVC.bwiki_chars.items():
        assert char.name == name and char.cost == cost
        assert char.sides, f'{name}({cost}费): 键集条目必须至少一块已填侧(全空 = 该进 GAPS)'
        allowed = _POSITION_ALLOWED[position_by_key[(name, cost)]]
        assert all(s.title in allowed for s in char.sides), \
            f'{name}({cost}费): 已填侧 {sorted({s.title for s in char.sides})} 与注册表站位 {position_by_key[(name, cost)]} 不相容'


def test_bwiki_fetched_at_nonempty() -> None:
    assert _SVC.bwiki_fetched_at


# ===== 羁绊(原 test_cw_traits_data) =====

_VALID_DESC_SOURCES = frozenset({'bwiki', 'miyoushe_wiki', 'plaza'})
_DIRTY_PATTERNS = (
    re.compile(r'<property\b'),
    re.compile(r'<variable'),
    re.compile(r'</?color'),
    re.compile(r'\{\{|\}\}'),
    re.compile(r'\[\[|\]\]'),
    re.compile(r'\[[^\]\n]*】|【[^】\n]*\]'),
    re.compile(r'【(身高|召唤力)】\1'),
)


def _iter_all_texts(trait) -> list[str]:
    """收集单条羁绊全部面向读者的文本字段(含多规则变体)。"""
    texts = [trait.simple_desc, *(ly.trait_desc for ly in trait.layers), *trait.remarks]
    for v in trait.variants:
        texts.extend([v.name, v.simple_desc, *(vly.trait_desc for vly in v.layers), *v.remarks])
    return texts


def test_traits_registry_structure_and_member_consistency() -> None:
    """TRAITS 与 trait_by_name 双向一致,tiers 升序非空,members 均落在角色注册表,desc_source 合法。"""
    roster_names = {c.name for c in _SVC.characters if not c.is_hide}
    traits = _SVC.traits
    trait_by_name = _SVC.trait_by_name
    assert len(traits) == len(trait_by_name) == 29
    for tid, t in traits.items():
        assert t.trait_id == tid
        assert trait_by_name[t.trait_name] is t
        assert t.desc_source in _VALID_DESC_SOURCES
        assert t.simple_desc.strip() != ''
        assert t.layers and list(t.tiers) == sorted(t.tiers)
        assert set(t.members) <= roster_names


def test_traits_all_texts_clean_no_residual_markup() -> None:
    """29 条羁绊全部文本无残留富文本标签、wikitext 模板、错括号或图标紧邻重复词。"""
    for t in _SVC.traits.values():
        for txt in _iter_all_texts(t):
            for pat in _DIRTY_PATTERNS:
                assert not pat.search(txt), f'{t.trait_name} 文本含残留脏模式 {pat.pattern}: {txt!r}'


def test_traits_multi_source_key_fixes_present() -> None:
    """锁多源补齐后的核心内容:梦境交织属性名与共舞细节、幻月游戏三套变体、巡海游侠新版、奇兽花园/连击非零真值。"""
    trait_by_name = _SVC.trait_by_name
    dream = trait_by_name['梦境交织']
    assert '40%前/后台强度' in dream.layers[1].trait_desc and '20%速度增幅' in dream.layers[1].trait_desc
    assert '80%前/后台强度' in dream.layers[2].trait_desc and '40%速度增幅' in dream.layers[2].trait_desc
    assert '120%前/后台强度' in dream.layers[3].trait_desc and '60%速度增幅' in dream.layers[3].trait_desc
    joined_dream_remarks = '\n'.join(dream.remarks)
    assert '初始已计入6次行动' in joined_dream_remarks
    assert '获得16点【忆质】' in joined_dream_remarks
    assert all(k in joined_dream_remarks for k in ('【黑天鹅】', '【长夜月】', '【花火】', '【大丽花】', '【黄泉】', '【星徽】'))

    huanyue = trait_by_name['幻月游戏']
    assert huanyue.tiers == (3, 5, 7, 10)
    assert [v.name for v in huanyue.variants] == ['幻月游戏·愿力', '幻月游戏·经验', '幻月游戏·唱名']
    assert huanyue.variants[0].layers[-1].layer == 9
    assert all(ly.trait_desc != '幻月游戏' for ly in huanyue.layers)

    ranger = trait_by_name['巡海游侠']
    assert ranger.desc_source == 'plaza'
    assert ranger.tiers == (1, 2)
    assert '2/4/8倍' in ranger.layers[1].trait_desc

    garden = trait_by_name['奇兽花园']
    assert '以200速度行动' in '\n'.join(garden.remarks)
    assert '150%倍率' in garden.layers[2].trait_desc

    combo = trait_by_name['连击']
    assert '获得15%普攻/战技伤害增幅' in '\n'.join(combo.remarks)


# ===== 装备基础名称(原 test_cw_equipment_basic_names_data) =====

_TEMPLATE = 'assets/template'
#: 装备图标库：每件装备一张图，文件名是装备名或它的别名
_ICON_DIR = 'cw_equip'


def _names(sub: str) -> list[str]:
    base = get_project_root() / _TEMPLATE / sub
    return sorted(p.stem for p in base.glob('*.png')) if base.is_dir() else []


def test_icon_dirs_match_registry() -> None:
    """图标库里的每个文件名都是装备名或它的别名；是别名的（装备名带符号时按别名命名），认装备的代码要能换成装备名。"""
    names = _names(_ICON_DIR)
    assert names, f'{_ICON_DIR} 没有图标'
    assert [n for n in names if n not in _SVC.equipments and n not in _SVC.equip_aliases] == [], f'{_ICON_DIR} 里有图标不在装备表里'
    assert all(_SVC.get_equip(n) is not None for n in names), f'{_ICON_DIR} 里有图标对不上装备'


def test_train_mod_family_has_icon_for_every_member() -> None:
    """注册表里类别是列车改件的装备，每件都在图标库里有图——开拓商店按这些图认「是不是列车改件」，少一张那种卡就认不出。"""
    from sr_od.application.currency_war.obs import cw_equipment as ce
    from sr_od.application.currency_war.obs.cw_trainshop_obs import _TRAIN_MOD_CATEGORY

    icons = ce.load_equip_icons_by_category(ce.equip_icon_dir(), _TRAIN_MOD_CATEGORY)
    assert sorted(icons) == sorted(n for n, e in _SVC.equipments.items() if e.category == _TRAIN_MOD_CATEGORY)


def test_basic_names_consistent_with_registry_and_badges() -> None:
    from sr_od.application.currency_war.obs import cw_equipment as ce

    basic_names = {t for e in _SVC.equipments.values() for t in e.basic_names}
    assert basic_names <= set(_SVC.equip_basic_names)
    assert {e.category for e in _SVC.equipments.values()} <= set(_SVC.category_basic_names)
    assert _SVC.get_equip('管理员手套').name == '管理员手⬛？！'
    corner = get_project_root() / _TEMPLATE / 'cw_equip_corner'
    for basic_name in _SVC.equip_basic_names.values():
        if basic_name.badge:
            assert basic_name.badge in ce._EQUIP_CORNER_BADGES, f'识别层的角标表不认「{basic_name.badge}」'
            png = ce._EQUIP_CORNER_BADGES[basic_name.badge]
            assert (corner / png).is_file(), f'基础名称「{basic_name.name}」的角标图 {png} 不存在'


def test_material_categories_follow_official_data() -> None:
    assert [(n, _SVC.equipments[n].category) for n in ('红钻', '蓝钻', '垃圾袋')] == [
        ('红钻', '钻石'), ('蓝钻', '钻石'), ('垃圾袋', '?')]


def test_basic_names_of_name_and_badge() -> None:
    from sr_od.application.currency_war.obs import cw_equipment as ce

    assert _SVC.basic_names_of('领航旗帜') == ['列车改件']
    assert _SVC.basic_names_of('随便骰子', '欢愉') == ['进阶装备', '阿哈装备']
    assert _SVC.basic_names_of('领航旗帜', '三瓣形') == ['列车改件']
    assert _SVC.basic_names_of(ce.EQUIP_UNKNOWN, '月牙') == ['骇客改件']
    assert _SVC.basic_names_of(ce.EQUIP_UNKNOWN) == []


# ===== 装备类别常量(原 test_cw_equipment_categories) =====

def test_category_constants_equal_registry_categories() -> None:
    """注册表里出现过的类别和这里的常量一一对应：换赛季类别名变了、常量漏改或多改都红。"""
    registry = {e.category for e in _SVC.equipments.values()}
    assert registry == cw_def.EQUIP_CATEGORIES


def test_category_constants_equal_basic_name_catalog() -> None:
    """名录里种类是「类别」的基础名称和这里的常量一一对应（两处写的是同一批名字，只改一处会红）。"""
    catalog = {name for name, item in _SVC.equip_basic_names.items()
               if item.kind == cw_def.BASIC_NAME_CATEGORY}
    assert catalog == cw_def.EQUIP_CATEGORIES


# ===== 投资/光环(原 test_cw_invest_data) =====

def test_effect_texts_have_no_literal_newline_escape() -> None:
    """策略/环境/主角光环全部效果文本不含字面 ``\\n`` 两字串(应为真换行或无换行)。"""
    literal = chr(92) + 'n'
    offenders = [a.name for a in _SVC.plaza_augments if literal in a.effect]
    offenders += [p.name for p in _SVC.plaza_portals if literal in p.effect]
    offenders += [s.name for s in _SVC.spot_lights if literal in s.desc]
    assert offenders == []


def test_registry_counts_and_keys_stable() -> None:
    """298 策略 / 73 环境 / 82 光环;id 无重复(V4.7 基准;版本更新重跑后有变再更新)。"""
    assert len(_SVC.plaza_augments) == 298
    assert len(_SVC.plaza_portals) == 73
    assert len(_SVC.spot_lights) == 82
    assert len({a.id for a in _SVC.plaza_augments}) == 298
    assert len({p.id for p in _SVC.plaza_portals}) == 73
    assert len({s.id for s in _SVC.spot_lights}) == 82


# ===== 道具(原 test_cw_item_data) =====

_SCOPES: frozenset[str] = frozenset({'通用', '仅【开拓银轨】角色', '仅阿哈装备'})


def test_item_registry_consistency() -> None:
    """规范名唯一、别名不撞规范名、字段值在全集内、来源名可在投资注册表反查;道具类别常量 = 注册表类别全集。"""
    items = _SVC.items
    names = {it.name for it in items}
    assert len(items) == len(names), '规范名重复'
    assert {it.category for it in items} == cw_def.ITEM_CATEGORIES, '道具类别常量与注册表类别全集不一致'

    augment_names = {a.name for a in _SVC.plaza_augments}
    portal_names = {p.name for p in _SVC.plaza_portals}
    for it in items:
        assert it.category in cw_def.ITEM_CATEGORIES, (it.name, it.category)
        assert it.scope in _SCOPES, (it.name, it.scope)
        for alias in it.aliases:
            assert alias not in names, (it.name, alias, '别名与规范名重复')
        for source in it.sources:
            if source.startswith('投资策略「'):
                assert source[len('投资策略「'):-1] in augment_names, (it.name, source)
            elif source.startswith('投资环境「'):
                assert source[len('投资环境「'):-1] in portal_names, (it.name, source)
            else:
                assert source.startswith('羁绊「'), (it.name, source)


def _norm(text: str) -> str:
    """去掉圆点和空格,配置效果文字和道具名的写法才对得上。"""
    for ch in ('•', '·', ' '):
        text = text.replace(ch, '')
    return text


def _mentions(effect: str, item: cw_def.Item) -> bool:
    """官方效果文字有没有提到这件道具。

    先把比它名字更长的别的道具名换成占位符:「拆装扳手」才不会在「精密拆装扳手」
    「阿哈•拆装扳手」里被当成提到了。
    """
    text = _norm(effect)
    key = _norm(item.name)
    for other in _SVC.items:
        other_key = _norm(other.name)
        if len(other_key) > len(key):
            text = text.replace(other_key, '□')
    return key in text


def test_item_sources_match_invest_registry() -> None:
    """登记的来源和官方效果全文对得上:两边的投资策略、投资环境名单完全一致。"""
    entries = [('投资策略', a.name, a.effect) for a in _SVC.plaza_augments]
    entries += [('投资环境', p.name, p.effect) for p in _SVC.plaza_portals]
    for it in _SVC.items:
        expected = {f'{kind}「{name}」' for kind, name, effect in entries if _mentions(effect, it)}
        actual = {s for s in it.sources if not s.startswith('羁绊「')}
        assert actual == expected, (it.name, sorted(expected - actual), sorted(actual - expected))


# ===== 统一名字查询口(出处 = currency_war_service 的 registry_name_key / get_equip_or_item / is_consumable / get_equip 契约) =====

#: 文字识别会把间隔号「·」读成的圆点变体,加间隔号本体共五种(与生产 _NAME_DOT_CHARS 同组)。
_DOT_VARIANTS: tuple[str, ...] = ('·', '•', '‧', '∙', '・')


def test_registry_name_key_strips_dots_and_spaces() -> None:
    """比对键 = 去掉五种圆点变体和空格(半角/全角);不是字符串、或去掉以后是空的输入返回空串(空串查不到任何条目)。"""
    for dot in _DOT_VARIANTS:
        assert registry_name_key(f'阿哈{dot}冶金炉') == '阿哈冶金炉', dot
    assert registry_name_key('武器 大师') == registry_name_key('武器\u3000大师') == '武器大师'
    for not_str in (None, 123, 1.5, ['冶金炉'], ('冶金炉',)):
        assert registry_name_key(not_str) == '', repr(not_str)
    for empty in ('', ' ', '\u3000', '·', '•　∙'):
        assert registry_name_key(empty) == '', repr(empty)


def test_registry_name_index_covers_both_registries() -> None:
    """两本表的每条规范名和每个别名都经统一口查得到,查回的就是那条条目(类型跟着表走:装备名回 Equipment、道具名回 Item)。"""
    for equipment in _SVC.equipments.values():
        assert isinstance(_SVC.get_equip_or_item(equipment.name), cw_def.Equipment), equipment.name
        assert _SVC.get_equip_or_item(equipment.name) is equipment
        for alias in equipment.aliases:
            assert _SVC.get_equip_or_item(alias) is equipment, alias
    for item in _SVC.items:
        assert isinstance(_SVC.get_equip_or_item(item.name), cw_def.Item), item.name
        assert _SVC.get_equip_or_item(item.name) is item
        for alias in item.aliases:
            assert _SVC.get_equip_or_item(alias) is item, alias


def test_unified_lookup_contract() -> None:
    """统一口返回契约:装备名/别名 → Equipment;消耗品及其别名、圆点变体写法 → Item 且 is_consumable 真;
    别的类别的道具不是消耗品;未登记名、空键(含只有圆点空格)、非字符串一律「没有」。get_equip 是装备侧投影,道具一律 None。"""
    eq = _SVC.equipments
    items = {it.name: it for it in _SVC.items}

    assert _SVC.get_equip_or_item('量产型装甲') is eq['量产型装甲']
    assert _SVC.get_equip('量产型装甲') is eq['量产型装甲']
    assert _SVC.is_consumable('量产型装甲') is False

    assert _SVC.get_equip('管理员手套') is eq['管理员手⬛？！']
    assert _SVC.is_consumable('管理员手套') is False

    assert _SVC.get_equip_or_item('冶金炉') is items['冶金炉']
    assert _SVC.is_consumable('冶金炉') is True
    assert _SVC.get_equip('冶金炉') is None
    assert _SVC.get_equip_or_item('千星·特权赋予卡') is items['千星特权卡']
    assert _SVC.is_consumable('千星·特权赋予卡') is True
    assert _SVC.get_equip_or_item('开拓·员工投影仪') is items['开拓•员工投影仪']
    assert _SVC.get_equip_or_item('阿哈·冶金炉') is items['阿哈•冶金炉']

    assert _SVC.get_equip_or_item('简易武装箱') is items['简易武装箱']
    assert _SVC.is_consumable('简易武装箱') is False
    assert _SVC.get_equip('简易武装箱') is None

    for absent in ('不存在的名字', '', '·', '　 ', None, 123):
        assert _SVC.get_equip_or_item(absent) is None, repr(absent)
        assert _SVC.is_consumable(absent) is False, repr(absent)
        assert _SVC.get_equip(absent) is None, repr(absent)

    # get_equip 与统一口同一套名字规则:圆点、空格写法不同也命中(改基后的行为,别退回原样比对)
    assert _SVC.get_equip('武器大师•特权') is eq['武器大师·特权']
    assert _SVC.get_equip('量产 型装甲') is eq['量产型装甲']


def test_two_registries_no_name_collisions() -> None:
    """一个名字或别名只许属于一条条目,装备内、道具内、跨表都算;圆点、空格写法不同算同一个名字。

    按条目算不按名字算:同一条自己的名字和别名比对键相同不算撞。比对键口径盖住原样口径
    (原样相同 → 比对键相同)。撞了以后按名字会查到别的条目,判据全错。
    """
    owner: dict[str, tuple[str, str]] = {}
    dupes: list[str] = []
    groups = [(('装备表', e.name), e.name, e.aliases) for e in _SVC.equipments.values()]
    groups += [(('道具表', it.name), it.name, it.aliases) for it in _SVC.items]
    for entry_id, name, aliases in groups:
        for raw in (name, *aliases):
            key = registry_name_key(raw)
            if key in owner and owner[key] != entry_id:
                dupes.append(f'{raw!r}: {owner[key]} 与 {entry_id}')
            owner.setdefault(key, entry_id)
    assert dupes == []


# ===== 数据文件缺失/损坏报错(新增;锁 load_game_data 边界) =====

def test_missing_data_file_raises_and_makes_no_dirs(tmp_path, monkeypatch) -> None:
    """文件缺失抛 FileNotFoundError;读取函数不建任何目录(tmp_path 下零新增)。"""
    import one_dragon.utils.os_utils as os_utils
    from sr_od.services.game_data_loader import load_game_data

    monkeypatch.setattr(os_utils, 'get_work_dir', lambda: str(tmp_path))
    try:
        load_game_data('cw_character', 'characters.json')
    except FileNotFoundError:
        pass
    else:
        raise AssertionError('缺失文件未抛 FileNotFoundError')
    assert list(tmp_path.rglob('*')) == [], '读取函数建了目录'


def test_corrupt_data_file_raises_value_error(tmp_path) -> None:
    """内容不是合法 JSON 抛 ValueError,消息带文件路径。"""
    from sr_od.services.game_data_loader import load_game_data

    bad_dir = tmp_path / 'assets' / 'game_data'
    bad_dir.mkdir(parents=True)
    target = bad_dir / 'cw_character'
    target.mkdir()
    (target / 'characters.json').write_text('{not-json', encoding='utf-8')
    try:
        load_game_data('cw_character', 'characters.json', data_dir=bad_dir)
    except ValueError as e:
        assert 'characters.json' in str(e)
    else:
        raise AssertionError('损坏文件未抛 ValueError')
