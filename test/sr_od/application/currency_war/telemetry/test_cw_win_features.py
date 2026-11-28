"""胜率特征(``cw_win_features.features_from_deployed``)里羁绊档位的口径锁。

设计约定:档位的判法单一源 = ``cw_bond_equips.achieved_tiers``。人数型羁绊拿身份人数
(``faction_counts``)对照档位;只数三星的羁绊(千星商会)拿激活计数
(``cw_bond_equips.recount_activation``:只数 3 星的、含戴星徽的)对照档位——所以它
可能进了档位直方图,却不在 ``faction_counts`` 里。``faction_counts`` 仍是身份人数
(面板口径:不分星级,不含装备授予的羁绊)。
"""
from __future__ import annotations

import pytest

from sr_od.application.currency_war.telemetry.cw_win_features import (
    features_from_deployed,
)

_GUILD = '千星商会'


def _deployed(*specs: tuple) -> list[dict]:
    """战前上场名单:每项 (角色名, 星级) 或 (角色名, 星级, 装备)。"""
    return [{'char_id': s[0], 'star': s[1], 'equips': list(s[2]) if len(s) > 2 else [],
             'slot': i} for i, s in enumerate(specs)]


def test_star3_bond_tiers_count_three_star_units_and_badge_wearers() -> None:
    """千星商会的档位按 3 星单位数算,戴星徽的到 3 星也算;身份人数照上场人数算。"""
    assert features_from_deployed(_deployed(('托帕&账账', 1)))['max_tier'] == 0
    assert features_from_deployed(_deployed(('托帕&账账', 3)))['max_tier'] == 0
    two = features_from_deployed(_deployed(('托帕&账账', 3), ('真珠', 1)))
    assert two['max_tier'] == 1 and two['tier_hist'] == {'1': 1}
    badge = features_from_deployed(
        _deployed(('真珠', 1), ('银狼LV.999', 3, ('千星商会星徽',))))
    assert badge['max_tier'] == 1
    assert badge['faction_counts'][_GUILD] == 1


@pytest.mark.parametrize(('units', 'expected'), [
    ((('托帕&账账', 1),), 1),
    ((('托帕&账账', 1), ('真珠', 1)), 2),
])
def test_faction_counts_stay_identity_head_count(units: tuple, expected: int) -> None:
    """身份人数不看星级:只数三星的羁绊在这里也按上场人数记。"""
    assert features_from_deployed(_deployed(*units))['faction_counts'][_GUILD] == expected
