"""BOSS 简报画面的观察函数与画面观察器测试(镜像 cw_screen_boss_briefing_observer.py)。

锁的设计约定:

- ``observe_boss_briefing_screen``:有对局上下文时上报一次(把这个节点直定成首领节点),再跑一次首领节点的
  环境条件发放检查,两处拿到的是同一个状态容器、发放检查拿到的节点位置 = 状态容器里的当前位置;
- 环境条件发放检查出错不往外抛(观测面不阻塞对局),上报照做;
- 没有对局上下文、传图片路径读的历史图:都不上报、不跑发放检查;推进点照样给。

上报和发放检查打桩(它们自己的逻辑归各自的测试),这里只锁编排;推进点用真画面档。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    NodeKey,
    advance_node_effective,
    effective_node_pos,
    game_state_of,
    report_node_advance,
)
from sr_od.application.currency_war.kernel.cw_screen_report.boss_briefing import (
    CwScreenBossBriefingObs,
    report_screen_boss_briefing_obs,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_boss_briefing_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_boss_briefing_observer import (
    BOSS_BRIEFING_EXTRAS_DOC,
    BossBriefingObserver,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

_EXTRAS = {'continue_point': (1525, 950)}

_OBS = ChannelSig(family='obs', actor='test')
#: 茶歇节点 = 被替换的奖励节点(节点表类型仍是 reward),取位面 1 轮 5。
_TEA_POS: tuple[int, int] = (1, 5)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例),当前位置设在位面 1 第 5 轮。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _stub(monkeypatch: pytest.MonkeyPatch, grants_raise: bool = False) -> tuple[list, list]:
    """上报和发放检查换成记录桩,返回两个记录表;``grants_raise`` = 发放检查抛异常。"""
    reports: list = []
    grants: list = []

    def _grant(gs, **kw):
        grants.append((gs, kw))
        if grants_raise:
            raise RuntimeError('boom')
        return None

    monkeypatch.setattr(omod, 'report_screen_boss_briefing_obs',
                        lambda gs, obs: reports.append((gs, obs)))
    monkeypatch.setattr(omod, 'check_env_boss_grants', _grant)
    return reports, grants


def test_observe_reports_then_checks_grants_on_same_state(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:上报一次(载荷 on_screen),发放检查一次——同一个状态容器、节点位置 = 状态容器当前位置、
    签名是 logic_hook 渠道;回执可用,推进点 = 「区域-空白点击」的中心。"""
    match = _match(test_context, monkeypatch)
    reports, grants = _stub(monkeypatch)

    obs = omod.observe_boss_briefing_screen(test_context, object(), session=match.session)
    receipt = BossBriefingObserver().observe(test_context, object(), None)

    assert len(reports) == 2 and len(grants) == 2, '每次调用各一次'
    assert all(gs is match.gs and o.on_screen for gs, o in reports)
    assert all(gs is match.gs and kw['node_pos'] is match.gs.node_hist_pos and kw['rng'] is None
               for gs, kw in grants)
    assert grants[0][1]['sig'].family == 'logic_hook' and grants[0][1]['sig'].actor == 'CwScreenBossBriefing'
    assert obs.briefing.on_screen is True and obs.continue_point == (1525, 950)
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['extras'] == _EXTRAS and set(receipt['extras']) == set(BOSS_BRIEFING_EXTRAS_DOC)


def test_grants_check_error_does_not_break_observation(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """环境条件发放检查抛异常:不往外抛(只记告警),上报照做,这一帧算写了。"""
    _match(test_context, monkeypatch)
    reports, grants = _stub(monkeypatch, grants_raise=True)

    receipt = BossBriefingObserver().observe(test_context, object(), None)

    assert len(reports) == 1 and len(grants) == 1
    assert receipt['written'] is True


def test_without_match_context_or_on_historical_image_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不上报、不跑发放检查;推进点照样有。"""
    reports, grants = _stub(monkeypatch)

    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    no_match = BossBriefingObserver().observe(test_context, object(), None)
    _match(test_context, monkeypatch)   # 挂上对局上下文以后再按历史图读
    with offline_frame():
        historical = BossBriefingObserver().observe(test_context, object(), None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert historical['extras'] == no_match['extras'] == _EXTRAS
    assert reports == [] and grants == []


def test_direct_write_lands_on_node_advanced_by_tea_break(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """首领简报直定落新节点:茶歇「开启」上报(tea_break_finish)把台账位置
    推进到首领节点后,直定目标 = 现 hist——不把 boss 类型写到滞后的旧节点。"""
    match = _match(test_context, monkeypatch)
    gs = match.gs
    advance_node_effective(gs, _TEA_POS, actor='test', sig=_OBS,
                           source='observation')
    gs.observe(gs.node,
               NodeKey(plane=_TEA_POS[0], round_num=_TEA_POS[1], kind='reward'),
               sig=_OBS)

    out = report_node_advance(gs, trigger='tea_break_finish')
    assert out.applied and effective_node_pos(gs) == (1, 6), \
        '茶歇「开启」上报推进一格(日志直定目标的前提)'

    report_screen_boss_briefing_obs(
        gs, CwScreenBossBriefingObs(on_screen=True, screen=object()))

    assert gs.node.value == NodeKey(plane=1, round_num=6, kind='boss'), \
        f'直定应落新节点,实际 {gs.node.value!r}'
