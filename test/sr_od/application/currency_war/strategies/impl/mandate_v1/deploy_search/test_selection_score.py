"""上阵搜索选人分(``deploy_search.selection_score``)读羁绊档位的口径锁。

设计约定(开发 skill strategy/24_deploy_segment.md 的评分函数):角色完成度按上场人数算;
已到档数按激活计数算(单一源 = ``cw_bond_equips.recount_activation_tagged``)——只数三星的
羁绊(千星商会)只数 3 星的单位,带标签的单位不到 2 个不算激活;恰好型的羁绊(少女乐队)
人数恰好等于档位才亮;星级读换算前的 ``raw_star``,不吃落场后的形态换算。
"""
from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_bond_equips import unit_bond_tags
from sr_od.application.currency_war.kernel.cw_comps import Comp
from sr_od.application.currency_war.strategies.impl.mandate_v1 import (
    deploy_search as ds,
)

_GUILD = '千星商会'
_EXACT = '少女乐队'
#: 千星商会、少女乐队都不在增益/减益羁绊名单里,每亮一档按普通羁绊计 1
_COEF = ds._L3_OTHER


def _panel(**overrides) -> ds.DeploySearchPanel:
    """搜索输入面板;默认不指定阵容线(前两层不计,只剩普通层)。"""
    fields: dict = {'units': (), 'k_budget': 8, 'front_capacity': 4, 'back_capacity': 5,
                    'locked': False, 'locked_comp': None, 'candidate_comps': (),
                    'transition_comps': (), 'current_board': {}}
    return ds.DeploySearchPanel(**(fields | overrides))


def _unit(char_id: str, star: int, raw_star: int | None = None,
          equips: tuple[str, ...] = ()) -> ds.SearchUnit:
    """板上的一个单位;换算前的星级不另给时与星级相同。"""
    return ds.SearchUnit(key=char_id, char_id=char_id, star=star, origin='board',
                         row='front', uid=None,
                         raw_star=star if raw_star is None else raw_star,
                         equips=equips)


def _l3(*units: ds.SearchUnit) -> int:
    """普通层的分。"""
    return ds.selection_score(_panel(), list(units), None, ())[2]


def test_star3_bond_scores_by_three_star_units_only() -> None:
    """千星商会在普通层的分按 3 星单位数算:只有 1 个单位时不激活;上场 2 个单位以后,
    每个 3 星一档。几块板的单位相同、只有星级不同,分的差只来自千星商会。"""
    assert _l3(_unit('托帕&账账', 3)) == _l3(_unit('托帕&账账', 1))
    base = _l3(_unit('托帕&账账', 1), _unit('爻光', 1))
    assert _l3(_unit('托帕&账账', 3), _unit('爻光', 1)) - base == _COEF
    assert _l3(_unit('托帕&账账', 3), _unit('爻光', 3)) - base == 2 * _COEF


def test_three_star_count_reads_star_before_form_conversion() -> None:
    """星级读换算前的:银狼LV.999 落场后的形态星级是 1 星,戴着千星商会星徽、自己
    是 3 星时照样给千星商会开一档。"""

    def board(raw_star: int) -> int:
        return _l3(_unit('真珠', 1),
                   _unit('银狼LV.999', 1, raw_star=raw_star, equips=('千星商会星徽',)))

    assert board(3) - board(1) == _COEF


def test_exact_bond_scores_only_at_exact_head_count() -> None:
    """少女乐队:每个人单独在场时各亮第 1 档,两个人一起在场反而不亮。
    前提:这两个人只共用少女乐队一个羁绊,其余羁绊各只有 1 个人、不亮。"""
    shared = (set(unit_bond_tags(_unit('希露瓦', 1)))
              & set(unit_bond_tags(_unit('知更鸟', 1))))
    assert shared == {_EXACT}
    alone = _l3(_unit('希露瓦', 1)) + _l3(_unit('知更鸟', 1))
    assert _l3(_unit('希露瓦', 1), _unit('知更鸟', 1)) == alone - 2 * _COEF


def test_tier_completion_reads_activation_count_and_char_completion_reads_head_count() -> None:
    """锁定线的第一层:角色完成度按上场人数算,档位完成度按激活计数算。"""
    comp = Comp(name='测试千星商会', core_chars=['托帕&账账'],
                faction_reqs={0: {_GUILD: 2}})
    panel = _panel(locked=True, locked_comp=comp)

    def l1(*units: ds.SearchUnit) -> float:
        return ds.selection_score(panel, list(units), None, ())[0]

    assert l1(_unit('托帕&账账', 3)) == ds._L1_NAMED_SCALE
    assert l1(_unit('托帕&账账', 1), _unit('爻光', 1)) == ds._L1_NAMED_SCALE
    assert l1(_unit('托帕&账账', 3), _unit('爻光', 1)) == (
        ds._L1_NAMED_SCALE + 0.5 * ds._L1_TIER_SCALE)
