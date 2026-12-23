"""画面附加域离屏清点(镜像 kernel/cw_game_state.py::clear_stale_payloads)。

锁的设计约定:bot 主循环的路由点与 MCP 的画面观察器调的是同一个清点函数——
- 属屏在屏:本屏的槽留着,只清别的屏的槽;
- 映射外的画面 / 没识别出画面:可清的槽全清;
- ``route_clearable`` 为假的槽(商店载荷)不清,由它自己的显式口管;
- 已经是空的槽不写(不占版本号、不落流水行)。
"""
from __future__ import annotations

from types import SimpleNamespace

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    clear_stale_payloads,
    game_state_of,
)

_SIG: ChannelSig = ChannelSig(family='obs', actor='test', mode='read')


def _seeded() -> SimpleNamespace:
    """三个有值的槽(补给坐标、投资环境候选、商店载荷)挂在状态容器上,连同容器一起返回。"""
    gs = game_state_of(SimpleNamespace())
    gs.observe(gs.supply_opts_xy, [(100, 200)], sig=_SIG)
    gs.observe(gs.invest_env_opts, ['火药味'], sig=_SIG)
    gs.observe(gs.shop, {'cards': []}, sig=_SIG)
    return gs


def test_mapped_screen_keeps_own_slots_and_clears_others() -> None:
    gs = _seeded()
    writes_before = gs.write_seq

    clear_stale_payloads(gs, '货币战争-补给', actor='mcp_route_clear')

    assert gs.supply_opts_xy.value == [(100, 200)], '属屏在屏:本屏的槽留着'
    assert gs.invest_env_opts.value is None, '别的屏的槽清掉'
    assert gs.invest_env_opts.evidence == 'left_screen'
    assert gs.shop.value == {'cards': []}, 'route_clearable 为假的槽不清'
    assert gs.write_seq == writes_before + 1, '只清一个槽 = 只占一个版本号'


def test_unmapped_or_unknown_screen_clears_all_clearable_slots() -> None:
    gs = _seeded()

    clear_stale_payloads(gs, '货币战争-备战', actor='cw_loop_route_clear')

    assert gs.supply_opts_xy.value is None and gs.invest_env_opts.value is None
    assert gs.shop.value == {'cards': []}

    writes_before = gs.write_seq
    clear_stale_payloads(gs, None, actor='cw_loop_route_clear')
    assert gs.write_seq == writes_before, '已经全空的槽不再写'


def test_already_empty_slots_are_not_written() -> None:
    gs = game_state_of(SimpleNamespace())
    writes_before = gs.write_seq

    clear_stale_payloads(gs, '货币战争-备战', actor='cw_loop_route_clear')

    assert gs.write_seq == writes_before, '全是空槽:一次都不写'


def test_invest_strategy_groups_clear_off_screen_keep_on_own_screen() -> None:
    """投资策略的分组和名单同属一屏:在屏时留着;离开这一屏清成 None——不清的话动作 op 会按旧分组整组入账。"""
    groups = (('选择一个', (1,)), ('两个都带走', (2, 3)))
    gs = game_state_of(SimpleNamespace())
    gs.observe(gs.invest_strategy_groups, groups, sig=_SIG)

    clear_stale_payloads(gs, '货币战争-投资策略', actor='mcp_route_clear')
    assert gs.invest_strategy_groups.value == groups, '属屏在屏:分组留着'

    clear_stale_payloads(gs, '货币战争-备战', actor='cw_loop_route_clear')
    assert gs.invest_strategy_groups.value is None
    assert gs.invest_strategy_groups.evidence == 'left_screen'
