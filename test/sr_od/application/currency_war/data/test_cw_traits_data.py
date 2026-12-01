"""cw_traits_data 数据不变量与多源文案质量锁面。

出处 = skills/sr-od-dev-currency-war/scripts/gen_traits.py 模块头与 cw_traits_data
模块 docstring:锁骨架/成员与角色注册表互恰、全表无残留富文本或错括号、以及多源补齐后的
关键代表条目(梦境交织/幻月游戏/巡海游侠/奇兽花园/连击)。
"""

from __future__ import annotations

import re

from sr_od.application.currency_war.data.cw_chars import CHARACTERS
from sr_od.application.currency_war.data.cw_traits_data import TRAITS, trait_by_name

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


def test_registry_structure_and_member_consistency() -> None:
    """TRAITS 与 trait_by_name 双向一致,tiers 升序非空,members 均落在角色注册表,desc_source 合法。"""
    roster_names = {c.name for c in CHARACTERS if not c.is_hide}
    assert len(TRAITS) == len(trait_by_name) == 29
    for tid, t in TRAITS.items():
        assert t.trait_id == tid
        assert trait_by_name[t.trait_name] is t
        assert t.desc_source in _VALID_DESC_SOURCES
        assert t.simple_desc.strip() != ''
        assert t.layers and list(t.tiers) == sorted(t.tiers)
        assert set(t.members) <= roster_names


def test_all_trait_texts_clean_no_residual_markup() -> None:
    """29 条羁绊全部文本无残留富文本标签、wikitext 模板、错括号或图标紧邻重复词。"""
    for t in TRAITS.values():
        for txt in _iter_all_texts(t):
            for pat in _DIRTY_PATTERNS:
                assert not pat.search(txt), f'{t.trait_name} 文本含残留脏模式 {pat.pattern}: {txt!r}'


def test_multi_source_key_fixes_present() -> None:
    """锁多源补齐后的核心内容:梦境交织属性名与共舞细节、幻月游戏三套变体、巡海游侠新版、奇兽花园/连击非零真值。"""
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
