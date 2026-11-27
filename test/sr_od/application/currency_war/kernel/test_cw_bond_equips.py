"""羁绊计数单一算法(kernel/cw_bond_equips.py ``_recount_board``)的口径锁。

用户裁定 = 羁绊计数按上阵单位身份计算,全项目只留一份算法。

1. 按上场人数数,不看星级:实测 1 星的千星商会成员在场,画面面板写
   「千星商会 1」,计数与它同口径;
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
