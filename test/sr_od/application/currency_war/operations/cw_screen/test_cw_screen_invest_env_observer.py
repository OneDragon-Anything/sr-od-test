"""投资环境画面的观察函数与画面观察器测试(镜像 cw_screen_invest_env_observer.py)。

锁的设计约定:

- ``observe_invest_env_screen``:认一遍只做一次;写进状态容器的卡名(逐格,认不出的格写标记)
  和刷新次数都取自这一次的读数——名单每帧都写,一格读不清不再整帧不写;
- 名单里有认不出的格:状态照写,观察载体 ``names_unlisted`` 为真(一条龙画面 op 的闸据此交回重读);
- 一张卡名都没读到:写「全部认不出」(三个标记),坐标伴随域写空(这一画面没有逐卡区,点不了);
- 上一帧已知的名字被这一帧认不出盖掉:照盖(一帧覆盖),并落一行证据(留证助手);
- 观察器调它一次,给 agent 的结果取自同一份读数;回执 ``written`` 恒真(有对局上下文实时帧),
  认不出的格号在 ``unknown_slots.options``;没有对局上下文、传历史图:都不写,回执原因写明,
  读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_invest_env_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SLOT_EXACT,
    SLOT_UNKNOWN,
    SlotResolve,
    area_center,
)
from sr_od.application.currency_war.obs.cw_invest_env_obs import (
    INVEST_ENV_SCREEN,
    InvestEnvFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_env_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_env_observer import (
    InvestEnvObserver,
    invest_env_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 三张卡(名单里的名字,按画面从左到右)。
_OPTIONS = [('小小巨人邀请', 438), ('二手市场', 960), ('过剩经费', 1480)]


def _resolved(canon_tiers: list[tuple[str, str]],
              raws: list[str] | None = None) -> list[SlotResolve]:
    """按 (规范名, 档位) 造逐格归一结果;``raws`` 缺省取规范名当原文。"""
    out = []
    for i, (canon, tier) in enumerate(canon_tiers):
        raw = raws[i] if raws else canon
        out.append(SlotResolve(canon=canon, tier=tier, raw='' if tier == SLOT_UNKNOWN and raw == canon else raw))
    return out


def _reading(**overrides) -> InvestEnvFrameReading:
    """一份投资环境读数(三张卡都在名单里,刷新剩 1 次);``overrides`` 换掉其中几项。"""
    values = {'options': list(_OPTIONS),
              'resolved': _resolved([(n, SLOT_EXACT) for n, _x in _OPTIONS]),
              'refresh': (1, 769, 982)}
    values.update(overrides)
    return InvestEnvFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _state(gs) -> tuple:
    """状态容器里这一屏会写的两样。"""
    return gs.invest_env_opts.value, gs.env_refresh_left.value


def _points(test_context: SrTestContext) -> list[tuple[int, int]]:
    """三张卡的点击点:x 取读数里的卡名横坐标,y 取画面档「区域-卡牌描述行」中心。"""
    row = area_center(test_context, '区域-卡牌描述行', INVEST_ENV_SCREEN)
    assert row is not None
    return [(x, row.y) for _name, x in _OPTIONS]


def test_observe_reads_frame_once_and_reports(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;状态容器里的卡名和刷新次数都是这一次读到的;每张卡的
    点击点随名单一并写进对局状态(动作 op 按槽位从这里取点),与名单同长同序;
    观察载体 reported 为真、名单里没有认不出的格。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_invest_env_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())

    obs = omod.observe_invest_env_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.names_unlisted is False and obs.names_unread is False
    assert obs.reported is True
    assert obs.invest_env.options == _OPTIONS
    assert obs.names_written == ('小小巨人邀请', '二手市场', '过剩经费')
    assert obs.unknown_slots == ()
    assert _state(match.gs) == (['小小巨人邀请', '二手市场', '过剩经费'], 1)
    assert match.gs.invest_env_opts_xy.value == _points(test_context)


def test_unlisted_slot_writes_marker_and_reports_options(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """第 2 格对不上名单:名单照写(那一格是标记、其余两格是规范名),刷新次数照写;
    观察载体 names_unlisted 为真;回执 written 为真,认不出的格号在 unknown_slots.options;
    给 agent 的读数三格都在,认不出的格给原样名。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_env_frame', lambda ctx, screen: _reading(
        resolved=_resolved([('小小巨人邀请', SLOT_EXACT),
                            (CANDIDATE_UNKNOWN, SLOT_UNKNOWN),
                            ('过剩经费', SLOT_EXACT)],
                           raws=['小小巨人邀请', '二手市埸', '过剩经费'])))

    obs = omod.observe_invest_env_screen(test_context, object(), session=match.session)
    receipt = InvestEnvObserver().observe(test_context, object(), None)

    assert obs.names_unlisted is True and obs.unknown_slots == (2,)
    assert _state(match.gs) == (
        ['小小巨人邀请', CANDIDATE_UNKNOWN, '过剩经费'], 1)
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['unknown_slots'] == {'options': [2]}
    pts = _points(test_context)
    assert receipt['extras']['envs'] == [
        {'slot': 1, 'name': '小小巨人邀请', 'cx': pts[0][0], 'cy': pts[0][1]},
        {'slot': 2, 'name': '二手市埸', 'cx': pts[1][0], 'cy': pts[1][1]},
        {'slot': 3, 'name': '过剩经费', 'cx': pts[2][0], 'cy': pts[2][1]},
    ]


def test_unread_names_write_all_unknown_with_empty_points(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡名都没读到:写「全部认不出」(三个标记),坐标伴随域写空(没有逐卡区,点不了);
    观察器回执 written 为真、unknown_slots.options = [1, 2, 3];给 agent 的读数三项都在,
    名字都是 null、没有坐标;读到的刷新次数照样写。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_env_frame',
                        lambda ctx, screen: _reading(options=[], resolved=[]))

    obs = omod.observe_invest_env_screen(test_context, object(), session=match.session)
    receipt = InvestEnvObserver().observe(test_context, object(), None)

    assert obs.invest_env is not None
    assert obs.invest_env.options == [(CANDIDATE_UNKNOWN, 0)] * 3
    assert obs.invest_env.points is None
    assert obs.names_unread is True and obs.names_unlisted is True
    assert _state(match.gs) == ([CANDIDATE_UNKNOWN] * 3, 1)
    assert match.gs.invest_env_opts_xy.value is None
    assert receipt['written'] is True
    assert receipt['unknown_slots'] == {'options': [1, 2, 3]}
    assert receipt['extras'] == {
        'envs': [{'slot': 1, 'name': None}, {'slot': 2, 'name': None},
                 {'slot': 3, 'name': None}],
        'refresh_left': 1,
    }


def test_unknown_overwrites_previous_known_and_notes_evidence(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """上一帧已知、这一帧认不出:当帧盖掉(不沿用旧名单),留证助手打一行告警并落一行证据;
    下一帧持续认不出(上一帧也是认不出)只打普通日志,不再告警、不再落证据。
    (框架 logger propagate=False,日志经模块 ``_log`` 的打桩记录;``obs_conflict`` 打桩记录调用。)"""
    match = _match(test_context, monkeypatch)
    readings = iter([
        _reading(),
        _reading(resolved=_resolved([(CANDIDATE_UNKNOWN, SLOT_UNKNOWN)] * 3,
                                    raws=['小小巨人口邀请', '', '过剩经贽'])),
        _reading(resolved=_resolved([(CANDIDATE_UNKNOWN, SLOT_UNKNOWN)] * 3,
                                    raws=['小小巨人口邀请', '', '过剩经贽'])),
    ])
    monkeypatch.setattr(omod, 'read_invest_env_frame',
                        lambda ctx, screen: next(readings))


    class _LogSpy:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str]] = []

        def warning(self, fmt: str, *args) -> None:
            self.calls.append(('WARNING', fmt % args if args else fmt))

        def info(self, fmt: str, *args) -> None:
            self.calls.append(('INFO', fmt % args if args else fmt))

        def error(self, fmt: str, *args) -> None:
            self.calls.append(('ERROR', fmt % args if args else fmt))

    log_spy = _LogSpy()
    monkeypatch.setattr('sr_od.application.currency_war.kernel.cw_observe._log',
                        log_spy)
    conflicts: list[dict] = []

    def _spy_conflict(field, old, new, screen=None, **kw) -> None:
        conflicts.append({'field': field, 'old': old, 'new': new, **kw})

    monkeypatch.setattr('sr_od.application.currency_war.kernel.cw_observe.obs_conflict',
                        _spy_conflict)

    assert omod.observe_invest_env_screen(
        test_context, object(), session=match.session).reported is True
    assert _state(match.gs)[0] == ['小小巨人邀请', '二手市场', '过剩经费']
    assert conflicts == [] and log_spy.calls == []

    obs2 = omod.observe_invest_env_screen(test_context, object(), session=match.session)
    assert _state(match.gs)[0] == [CANDIDATE_UNKNOWN] * 3
    obs3 = omod.observe_invest_env_screen(test_context, object(), session=match.session)

    assert obs2.names_unlisted and obs3.names_unlisted
    warns = [c for c in log_spy.calls if c[0] == 'WARNING' and '候选认不出' in c[1]]
    assert len(warns) == 1, log_spy.calls
    assert '盖掉了上一帧已知的名字' in warns[0][1]
    infos = [c for c in log_spy.calls if c[0] == 'INFO' and '候选认不出' in c[1]]
    assert len(infos) == 1, log_spy.calls
    assert len(conflicts) == 1
    assert conflicts[0]['field'] == 'invest_env_opts'
    assert conflicts[0]['old'] == ['小小巨人邀请', '二手市场', '过剩经费']
    assert conflicts[0]['source'] == 'candidate_unknown'


def test_observer_on_historical_image_writes_nothing(test_context: SrTestContext,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent;回执的 unknown_slots 为 None(这一帧没写)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_env_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_invest_env_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))
    before = _state(match.gs)

    with offline_frame():
        receipt = InvestEnvObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['unknown_slots'] is None
    assert receipt['extras'] == invest_env_extras_of(_reading(), _points(test_context))
    assert _state(match.gs) == before


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数,
    每张卡带点击坐标。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_invest_env_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_invest_env_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    receipt = InvestEnvObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['unknown_slots'] is None
    assert receipt['extras'] == invest_env_extras_of(_reading(), _points(test_context))
    assert set(receipt['extras']) == set(InvestEnvObserver.extras_doc)
