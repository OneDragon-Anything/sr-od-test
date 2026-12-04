"""字段投影审计表的登记(镜像 kernel/cw_projection_audit.py)。

锁的设计约定(选择坐标观察上报):每个「选项坐标伴随域」(``*_opts_xy`` 族——补给、投资环境、
投资策略、秘典选卡、武装箱选卡、幕后茶歇、茶歇对话)都登记成「只有观察写端」;审计表里不留
已经不存在的字段名。
"""
from __future__ import annotations

import dataclasses
from types import SimpleNamespace

from sr_od.application.currency_war.kernel.cw_game_state import (
    Field,
    GameState,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_projection_audit import (
    AUDIT_OBSERVATION_ONLY,
    PROJECTION_AUDIT,
    audit_missing_fields,
    audit_stale_keys,
)

#: 对局状态里全部选项坐标伴随域(随各自的名单一起由观察上报写入)。
_OPTION_POINT_DOMAINS: tuple[str, ...] = (
    'star_tome_opts_xy', 'box_card_names_xy', 'tea_break_opts_xy',
    'adventure_card_opts_xy', 'supply_opts_xy', 'invest_env_opts_xy',
    'invest_strategy_opts_xy',
)


def test_option_point_domains_are_audited_as_observation_only() -> None:
    assert audit_missing_fields(list(_OPTION_POINT_DOMAINS)) == []
    for name in _OPTION_POINT_DOMAINS:
        assert PROJECTION_AUDIT[name].status == AUDIT_OBSERVATION_ONLY

    gs = game_state_of(SimpleNamespace())
    names = [f.name for f in dataclasses.fields(GameState)
             if isinstance(getattr(gs, f.name), Field)]
    assert audit_stale_keys(names) == []
