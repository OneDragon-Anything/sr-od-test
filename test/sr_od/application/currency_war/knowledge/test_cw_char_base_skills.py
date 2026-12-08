"""cw_char_base_skills 单测:货币战争角色 → 常规玩法技能的对接。

锁的内容:
- 取的是对的形态、对的内容:角色赋能原文里没有「站前台时照常用的本体技能」,这里要给
  得出来;常规玩法里不止一个形态的角色(三月七、开拓者),取货币战争对应的那个形态;
- 跨表互恰:货币战争每个角色要么取得到常规技能,要么登记为「给不出」——赛季适配加了
  新角色、常规技能这边没跟上时,在这里报出(出处 = cw_char_base_skills 模块 docstring)。
"""

from sr_od.application.currency_war.knowledge.cw_char_base_skills import (
    chars_declared_without_base_skills,
    get_char_base_skills,
)
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_CW = CurrencyWarService()


def test_base_skills_come_from_the_matching_form() -> None:
    """星期日给出常规战技(让队友立即行动——他的角色赋能原文里没有这句);
    三月七取巡猎形态(战技里【师父】),开拓者取欢愉形态(带欢愉技)。"""
    sunday = {s.tag: s.desc for s in get_char_base_skills('星期日')}
    assert '立即行动' in sunday['战技']

    march = {s.tag: s.desc for s in get_char_base_skills('三月七')}
    assert '【师父】' in march['战技']

    assert '欢愉技' in {s.tag for s in get_char_base_skills('开拓者')}


def test_extra_abilities_are_included() -> None:
    """额外能力和四个基础技能一起给:卡芙卡的「折磨」改动她终结技的结算范围,
    只看四个基础技能会把它漏掉。"""
    kafka = get_char_base_skills('卡芙卡')
    assert any(s.tag == '额外能力' and s.name == '折磨' for s in kafka)


def test_every_cw_char_either_maps_or_is_declared() -> None:
    """取不到常规技能的货币战争角色,必须在模块里登记过(常规玩法里没有的、官方数据缺的)。"""
    declared = chars_declared_without_base_skills()
    undeclared = sorted(
        name for name in {c.name for c in _CW.characters}
        if name not in declared and not get_char_base_skills(name)
    )
    assert undeclared == []
