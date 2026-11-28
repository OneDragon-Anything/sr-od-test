"""整条上阵搜索(``deploy_search.search_deploy_target``)在千星商会成员有取舍时的口径锁。

设计约定(开发 skill strategy/24_deploy_segment.md):只数三星的羁绊只有 3 星才开档,
所以这种羁绊组里选件先比换算前的星级——人口不够全上时要把 3 星的留下;星级相同时
现板在场的仍优先,不无故换人。

锁的故障形态:场上两个 1 星的千星商会成员、备战席一个 3 星的,人口只够上两个。搜索的
候选板原来在这种组里不看星级,原样保留两个 1 星的,千星商会一档不亮。
"""
from __future__ import annotations

import pytest

from sr_od.application.currency_war.strategies.impl.mandate_v1 import (
    deploy_search as ds,
)

#: 千星商会的四个成员,两两不共享别的羁绊,单独在场时别的羁绊不亮——板上只有他们时,分数只来自千星商会
_MEMBERS = ('托帕&账账', '爻光', '真珠', '知更鸟·晴歌')


def _panel(spec: dict[str, tuple[int, str]], k_budget: int) -> ds.DeploySearchPanel:
    """成员:名字 → (换算前的星级, 'board' 在场上 / 'bench' 在备战席)。"""
    units = tuple(
        ds.SearchUnit(key=name, char_id=name, star=star, origin=origin, row='front',
                      uid=None, raw_star=star, equips=())
        for name, (star, origin) in spec.items())
    assert set(spec) <= set(_MEMBERS)
    return ds.DeploySearchPanel(
        units=units, k_budget=k_budget, front_capacity=4, back_capacity=5, locked=False,
        locked_comp=None, candidate_comps=(), transition_comps=(),
        current_board={name: 'front' for name, (_s, origin) in spec.items()
                       if origin == 'board'})


@pytest.mark.parametrize(('spec', 'k_budget', 'expected'), [
    # 场上两个 1 星、备战席一个 3 星,人口两个:换上一个,留一个场上的
    ({'托帕&账账': (1, 'board'), '爻光': (1, 'board'), '真珠': (3, 'bench')},
     2, {'真珠'}),
    # 场上一个 1 星、备战席两个 3 星,人口两个:两个 3 星都上
    ({'托帕&账账': (1, 'board'), '爻光': (3, 'bench'), '真珠': (3, 'bench')},
     2, {'爻光', '真珠'}),
])
def test_three_star_members_fielded_when_choices_must_be_made(
        spec: dict, k_budget: int, expected: set[str]) -> None:
    """千星商会成员上不全时,给出的板要含 3 星的(只有 3 星才开档),板要上满。"""
    target = ds.search_deploy_target(_panel(spec, k_budget))
    assert expected <= set(target) and len(target) == k_budget


def test_equal_star_members_keep_the_one_on_board() -> None:
    """星级相同不无故换人:场上一个、备战席两个,星级都一样,人口两个,场上的那个留着。"""
    panel = _panel({'托帕&账账': (2, 'board'), '爻光': (2, 'bench'),
                    '真珠': (2, 'bench')}, 2)
    target = ds.search_deploy_target(panel)
    assert '托帕&账账' in target and len(target) == 2
