"""羁绊计数单一算法(kernel/cw_bond_equips.py ``_recount_board``)的口径锁。

用户裁定 = 羁绊计数按上阵单位身份计算,全项目只留一份算法。

1. 按上场人数数,不看星级:实测 1 星的千星商会成员在场,画面面板写
   「千星商会 1」,计数与它同口径;
2. 未知身份的单位(char_id 空 / '?' / 不在注册表)零贡献,同表其余单位照计;
3. 装备授予的羁绊计入(``unit_bond_tags`` 的既有规则,board 依赖它):星徽
   「已有不重复」、卡带「无条件加一」。锁的是真实故障形态——缺计曾让带
   星徽的对局档位系统性低估。例外:只数三星的羁绊上星徽带来的成员要
   穿着者自己到 3 星才计数(实机:千星商会星徽戴在非 3 星单位上,面板
   人数与激活计数都不含它;出身成员任意星级都算人数);
4. 激活计数(``recount_activation`` 等,和面板人数分开):人数型羁绊到档位就亮;千星商会
   (只数三星)上场至少 2 个带标签的单位、其中有 3 星的才算激活(2 个以上没有 3 星,
   画面上那一行档位是暗的),激活后每个 3 星一档;少女乐队恰好 1 人或 4 人才亮。
   依据写在 ``docs/game/currency_war/research/bond_traits.md``。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel import cw_bond_equips
from sr_od.application.currency_war.kernel.cw_bond_equips import (
    _recount_board,
    achieved_tiers,
    count_activated_bonds,
    equip_bond_grants,
    recount_activation,
    recount_activation_tagged,
    unit_bond_tags,
)
from sr_od.application.currency_war.kernel.cw_game_state import Unit
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_CW = CurrencyWarService()
_GUILD = '千星商会'


def test_count_ignores_star_level() -> None:
    """按上场人数数,不看星级:实测 1 星的千星商会成员在场,画面面板写「千星商会 1」。"""
    assert _recount_board([Unit('托帕&账账', star=1)]) == {_GUILD: 1, '追击': 1}


@pytest.mark.parametrize('char_id', ['', '?', '注册表外角色'])
def test_unknown_identity_unit_not_counted(char_id: str) -> None:
    """未知身份的单位对任何羁绊零贡献,同表其余单位照计。

    未知载体带 faction 属性:身份未知时不回退到它,只按已知身份计算。"""
    unknown = SimpleNamespace(char_id=char_id, star=3, equips=[],
                              faction='仙舟舰队')
    assert _recount_board([unknown, Unit('托帕&账账', star=3)]) == {
        _GUILD: 1, '追击': 1}


#: 测试用卡带名。卡带授予表由装备注册表在导入时派生,注册表里有没有卡带
#: 随版本变;测试不押版本数据,自己登记一张授予「欢愉」的卡带。
_TAPE = '测试欢愉卡带'


@pytest.mark.parametrize(('equips', 'expected'), [
    # 星徽「已有不重复」:爻光出身已有「欢愉」,戴欢愉星徽仍是 1;
    # 出身没有的「守护」戴上星徽计 1
    (['欢愉星徽', '守护星徽'], {_GUILD: 1, '欢愉': 1, '守护': 1}),
    # 卡带「无条件加一」:出身已有「欢愉」的成员佩戴,贡献 2 = 自身 1 + 卡 1
    ([_TAPE], {_GUILD: 1, '欢愉': 2}),
])
def test_equip_granted_traits_counted(equips: list[str],
                                      expected: dict[str, int],
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """装备授予的羁绊计入羁绊计数:星徽已有不重复,卡带无条件加一。"""
    monkeypatch.setitem(cw_bond_equips._TAPE_BOND_GRANTS, _TAPE, ('欢愉',))
    assert _recount_board([Unit('爻光', star=3, equips=equips)]) == expected


# ===== 卡带效果文字解析(真实注册表数据)=====

@pytest.mark.parametrize(('tape', 'bond'), [
    ('欢愉卡带', '欢愉'),
    ('星核猎手卡带', '星核猎手'),
    ('幻月游戏卡带', '幻月游戏'),
])
def test_tape_grants_parsed_from_registry(tape: str, bond: str) -> None:
    """真实注册表的卡带解析出羁绊授予,羁绊名以羁绊注册表为准
    (出处:assets/game_data/cw_equipment/equipments.json,句式「X羁绊+1」)。
    「幻月游戏卡带+：幻月游戏羁绊+1」里卡带名自带「幻月游戏」,
    不能把「幻月游戏卡带+：幻月游戏」整串当成羁绊名。"""
    assert cw_bond_equips._TAPE_BOND_GRANTS[tape] == (bond,)
    assert equip_bond_grants(tape) == (bond,)


def test_hacker_mod_without_bond_effect_grants_nothing() -> None:
    """不给羁绊加数的骇客改件零授予(效果文字没有羁绊+1 句式)。"""
    assert equip_bond_grants('扑满病毒') == ()
    assert equip_bond_grants('数据拷贝仪') == ()


def test_registry_tape_counts_extra_bond() -> None:
    """真实注册表的卡带上身,羁绊计数多 1:出身已有「欢愉」的爻光
    戴欢愉卡带,欢愉计 2 = 自身 1 + 卡带 1(无条件加一,可双计)。"""
    assert _recount_board([Unit('爻光', star=3, equips=['欢愉卡带'])]) == {
        _GUILD: 1, '欢愉': 2}


def test_registry_tape_on_corner_equip_counts_extra_bond() -> None:
    """真实注册表的卡带挂在卡片左上角(``corner_equip``,骇客改件不占下面的装备位),
    羁绊计数同样多 1:左上角带欢愉卡带的银狼LV.999(出身已有「欢愉」),欢愉计 2。"""
    assert _recount_board([Unit('银狼LV.999', star=3,
                                corner_equip='欢愉卡带')])['欢愉'] == 2


# ===== 激活计数 =====

#: 千星商会的两个 1 星本命成员:只凑够上场人数、没有 3 星(这种场面不算激活)
_GUILD_UNITS = (Unit('托帕&账账', star=1), Unit('爻光', star=1))
_EXACT = '少女乐队'


@pytest.mark.parametrize('units', [
    [Unit('云璃', star=1)],
    [Unit('云璃', star=1), Unit('三月七', star=3)],
    [Unit('云璃', star=2, equips=['守护星徽'])],
])
def test_activation_count_equals_panel_count_for_normal_bonds(units: list) -> None:
    """人数型羁绊:激活计数 = 面板人数(带标签的单位都计,不分星级,含装备授予的)。"""
    assert recount_activation(units) == _recount_board(units)


def test_star3_bond_excludes_sub3star_badge_member() -> None:
    """只数三星的羁绊上,星徽带来的成员要穿着者自己到 3 星:面板人数与激活
    计数都不含不到 3 星的星徽穿戴者(实机口径);3 星的星徽穿戴者照常计入。"""
    units = [Unit('真珠', star=3), Unit('银狼LV.999', star=2,
                                         equips=['千星商会星徽'])]
    assert _recount_board(units)[_GUILD] == 1
    assert recount_activation(units).get(_GUILD, 0) == 0
    assert _recount_board([Unit('真珠', star=1),
                           Unit('银狼LV.999', star=3,
                                equips=['千星商会星徽'])])[_GUILD] == 2


@pytest.mark.parametrize(('units', 'expected'), [
    ([Unit('托帕&账账', star=1)], 0),                        # 只有 1 个单位
    ([Unit('托帕&账账', star=3)], 0),                        # 只有 1 个单位,是 3 星也不激活
    ([Unit('托帕&账账', star=1), Unit('爻光', star=1)], 0),   # 2 个单位,没有 3 星
    ([Unit('托帕&账账', star=3), Unit('爻光', star=1)], 1),
    ([Unit('托帕&账账', star=3), Unit('爻光', star=3)], 2),
    # 3 星的戴星徽者计入;不到 3 星的戴星徽者不算成员(面板与激活都不含)
    ([Unit('真珠', star=1), Unit('银狼LV.999', star=3, equips=['千星商会星徽'])], 1),
    ([Unit('真珠', star=2), Unit('银狼LV.999', star=2, equips=['千星商会星徽'])], 0),
    # 1 个 3 星本命成员 + 1 个不到 3 星的戴星徽者:后者不算成员,人数门不过
    ([Unit('真珠', star=3), Unit('银狼LV.999', star=2, equips=['千星商会星徽'])], 0),
])
def test_star3_bond_needs_two_units_then_counts_three_stars(
        units: list, expected: int) -> None:
    """千星商会(只数三星):上场至少 2 个带标签的单位、其中有 3 星的才激活,激活后 3 星的单位各开一档。"""
    assert recount_activation(units).get(_GUILD, 0) == expected


@pytest.mark.parametrize('bad_star', [None, '3', 3.0, True])
def test_unusable_star_counts_only_as_present_for_star3_bond(bad_star) -> None:
    """星级缺失或不是整数的单位,对只数三星的羁绊只算人数、不算 3 星。"""
    odd = SimpleNamespace(char_id='托帕&账账', star=bad_star, equips=[])
    assert recount_activation([odd, Unit('爻光', star=3)]).get(_GUILD, 0) == 1


def test_tagged_entry_matches_units_entry_and_skips_empty_slots() -> None:
    """带标签的入口和带单位的入口结果相同;空槽跳过;没有带标签单位的羁绊不出现在结果里。"""
    units = [None, Unit('托帕&账账', star=3), Unit('爻光', star=1)]
    tagged = [(unit_bond_tags(u), u.star) for u in units if u is not None]
    assert recount_activation(units) == recount_activation_tagged(tagged)
    assert recount_activation([]) == {} and recount_activation([None]) == {}


def test_achieved_tiers_against_registry_tiers() -> None:
    """激活到第几档对照注册表档位;不在注册表的羁绊一律 0;只数三星的羁绊到顶封顶。"""
    assert [achieved_tiers('击破', n) for n in (1, 2, 3, 8)] == [0, 1, 1, 4]
    assert achieved_tiers(_GUILD, 7) == len(_CW.trait_by_name[_GUILD].tiers)
    assert achieved_tiers('注册表外羁绊', 9) == 0
    assert cw_bond_equips.counts_star3_only('注册表外羁绊') is False


def test_exact_bond_lights_only_on_exact_head_count() -> None:
    """少女乐队(恰好型):人数恰好等于 1 或 4 才亮,亮的是第 1 档 / 第 2 档;激活计数仍是人数。"""
    assert [achieved_tiers(_EXACT, n) for n in range(6)] == [0, 1, 0, 0, 2, 0]
    two = [Unit('希露瓦', star=1), Unit('知更鸟', star=1)]
    assert recount_activation(two)[_EXACT] == 2


#: 三个角色凑出两个到首档的羁绊(连击 2 人、云上五骁 2 人),其余羁绊都只有 1 个人
_TWO_ACTIVATED = [Unit('那刻夏', star=1), Unit('景元', star=1), Unit('白露', star=1)]


def test_count_activated_bonds() -> None:
    """已激活的羁绊个数:到第 1 档的算;千星商会上场 2 个单位、没有 3 星的不算
    (画面上那一行档位是暗的),其中有一个 3 星才算,只有 1 个单位不算;恰好型的
    少女乐队 2 个人不算。"""
    assert count_activated_bonds(_TWO_ACTIVATED) == 2
    assert count_activated_bonds([*_TWO_ACTIVATED, *_GUILD_UNITS]) == 2
    assert count_activated_bonds(
        [*_TWO_ACTIVATED, Unit('托帕&账账', star=3), Unit('爻光', star=1)]) == 3
    assert count_activated_bonds(
        [*_TWO_ACTIVATED, Unit('托帕&账账', star=3)]) == 2
    assert count_activated_bonds(
        [Unit('希露瓦', star=1), Unit('知更鸟', star=1)]) == 0


def test_count_activated_bonds_ignores_unregistered_bond(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """不在注册表的羁绊不算已激活。"""
    monkeypatch.setitem(cw_bond_equips._TAPE_BOND_GRANTS, _TAPE, ('测试羁绊',))
    assert count_activated_bonds([Unit('云璃', star=1, equips=[_TAPE])]) == 0
