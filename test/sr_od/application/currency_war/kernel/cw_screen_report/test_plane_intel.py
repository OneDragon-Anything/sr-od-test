"""位面情报上报写门测试(镜像 kernel/cw_screen_report/plane_intel.py)。

锁的设计约定:首领名单只填空格、已有的名字不覆写;三格都有名字才算读全(bot 靠这个判断要不要再去
位面详情补采)。名单不满三格的来路有两条:简报上有的首领名没读出来(名单短于三格),和 MCP 的画面
观察器一次只填了一格(名单里有空的格子)——两种都要能被画面 op 的上报填齐。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_screen_report import plane_intel as mod

_SIG_OBS = ChannelSig(family='obs', actor='test', screen='货币战争-位面详情', mode='read')


def _fresh_gs():
    return game_state_of(SimpleNamespace())


@pytest.mark.parametrize('before', [
    # 简报只读出两个名字
    ['首领一', '首领二'],
    # MCP 的画面观察器只填了位面 2 那一格
    [None, '首领二', None],
])
def test_collect_report_fills_only_empty_slots(before: list) -> None:
    """画面 op 连看三个位面以后上报:名单里空着的格子填上,已有的名字不动;三格都有了以后再上报一步不写。"""
    gs = _fresh_gs()
    gs.observe(gs.plane_bosses, before, evidence='test_seed', sig=_SIG_OBS)
    gs.observe(gs.enemy_affixes, ['词缀甲'], evidence='test_seed', sig=_SIG_OBS)

    mod.report_screen_plane_intel_obs(gs, mod.CwScreenPlaneIntelObs(
        on_screen=True, plane_bosses=['首领一', '首领二', '首领三']))

    assert gs.plane_bosses.value == ['首领一', '首领二', '首领三']
    seq_after_fill = gs.write_seq

    mod.report_screen_plane_intel_obs(gs, mod.CwScreenPlaneIntelObs(
        on_screen=True, plane_bosses=['别的首领', '首领二', '首领三']))

    assert gs.plane_bosses.value == ['首领一', '首领二', '首领三']
    assert gs.write_seq == seq_after_fill


@pytest.mark.parametrize(('value', 'expected'), [
    (['首领一'], False),
    (['首领一', '首领二'], False),
    (['首领一', None, '首领三'], False),
    (['首领一', '首领二', '首领三'], True),
])
def test_plane_bosses_complete(value: list, expected: bool) -> None:
    """三格都有名字才算读全:短于三格、有空格都算没读全;空名单也算没读全。"""
    gs = _fresh_gs()
    assert mod.plane_bosses_complete(gs) is False
    gs.observe(gs.plane_bosses, value, evidence='test_seed', sig=_SIG_OBS)

    assert mod.plane_bosses_complete(gs) is expected
