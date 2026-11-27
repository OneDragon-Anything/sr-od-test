"""羁绊计数单一算法(kernel/cw_bond_equips.py ``_recount_board``)的口径锁。

出处:羁绊注册表 ``data/cw_traits_data.py`` 各条的 ``count_mode`` 与官方原文
(「每上场1位3星【千星商会】角色，将激活1级羁绊效果」);用户裁定 = 羁绊计数
按上阵单位身份计算,全项目只留一份算法。

1. 「只数三星」的羁绊(注册表 count_mode = STAR3)只计星级不低于 3 的单位;
   星级门对该羁绊的全部标签一视同仁——出身标签与装备授予的标签(星徽)
   都设门,同单位的其余羁绊照常按人数计;
2. 未知身份的单位(char_id 空 / '?' / 不在注册表)零贡献,同表其余单位照计;
3. 装备授予的羁绊计入(``unit_bond_tags`` 的既有规则,board 依赖它):星徽
   「已有不重复」、卡带「无条件加一」。锁的是真实故障形态——缺计曾让带
   星徽的对局档位系统性低估。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel import cw_bond_equips
from sr_od.application.currency_war.kernel.cw_bond_equips import _recount_board
from sr_od.application.currency_war.kernel.cw_game_state import Unit

#: 注册表里唯一「只数三星」的羁绊。写死名字而不从注册表筛「哪条是只数三星」:
#: 筛选等于把被测的判定抄进测试。
_GUILD = '千星商会'


@pytest.mark.parametrize(('unit', 'expected'), [
    # 成员非三星不计:出身标签被星级门挡下,同单位的「追击」照计
    (Unit('托帕&账账', star=2), {'追击': 1}),
    # 成员三星计
    (Unit('托帕&账账', star=3), {_GUILD: 1, '追击': 1}),
    # 戴着「千星商会星徽」的非三星单位不计:装备授予的标签同样设门
    (Unit('克拉拉', star=2, equips=['千星商会星徽']),
     {'星间旅人': 1, '反击': 1, '机心巧匠': 1}),
    # 戴着它的三星单位计
    (Unit('克拉拉', star=3, equips=['千星商会星徽']),
     {'星间旅人': 1, '反击': 1, '机心巧匠': 1, _GUILD: 1}),
    # 用「不低于 3」不用「等于 3」:4 星是 3 星升上去的,升星不丢计数
    (Unit('托帕&账账', star=4), {_GUILD: 1, '追击': 1}),
])
def test_star3_trait_counts_only_units_at_star3_or_above(unit: Unit,
                                                         expected: dict[str, int],
                                                         ) -> None:
    """「只数三星」的羁绊只计星级不低于 3 的单位;装备授予的标签同样设门。"""
    assert _recount_board([unit]) == expected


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
