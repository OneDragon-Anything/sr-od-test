"""字段投影审计表的登记(镜像 kernel/cw_projection_audit.py)。

锁的设计约定(选择坐标观察上报 + 开拓商店建账):每个「选项坐标伴随域」(``*_opts_xy`` 族——补给、
投资环境、投资策略、秘典选卡、武装箱选卡、幕后茶歇、茶歇对话)都登记成「只有观察写端」;开拓商店
三个字段(余额 / 商品池 / 累计消费进度)同样只有观察写端;审计表里不留已经不存在的字段名。
登记义务 = GameState 全部 Field 域字段都要登记一行(非 Field 封装的聚合账本不进表),缺行即红;
维护规则见主仓 skills/sr-od-dev-currency-war/references/game-state.md §5。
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

#: 开拓商店三字段、主角光环选中卡位、投资策略候选的分组(观察上报唯一写端;
#: 买商品、刷新两个动作 op 上报零写;选卡动作 op 只读分组、不改它)。
_OBSERVATION_ONLY_FIELDS: tuple[str, ...] = (
    'train_shop_balance', 'train_shop_cards', 'train_shop_spent',
    'aura_selected_slot', 'invest_strategy_groups',
)


def test_option_point_domains_are_audited_as_observation_only() -> None:
    assert audit_missing_fields(list(_OPTION_POINT_DOMAINS)) == []
    for name in _OPTION_POINT_DOMAINS:
        assert PROJECTION_AUDIT[name].status == AUDIT_OBSERVATION_ONLY

    gs = game_state_of(SimpleNamespace())
    names = [f.name for f in dataclasses.fields(GameState)
             if isinstance(getattr(gs, f.name), Field)]
    assert audit_stale_keys(names) == []


def test_observation_only_new_fields_are_audited() -> None:
    assert audit_missing_fields(list(_OBSERVATION_ONLY_FIELDS)) == []
    for name in _OBSERVATION_ONLY_FIELDS:
        assert PROJECTION_AUDIT[name].status == AUDIT_OBSERVATION_ONLY


def test_all_state_container_fields_are_audited() -> None:
    gs = game_state_of(SimpleNamespace())
    names = [f.name for f in dataclasses.fields(GameState)
             if isinstance(getattr(gs, f.name), Field)]
    assert audit_missing_fields(names) == []
    assert audit_stale_keys(names) == []
