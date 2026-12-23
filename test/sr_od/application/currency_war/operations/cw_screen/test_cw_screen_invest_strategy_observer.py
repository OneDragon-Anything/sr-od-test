"""投资策略画面的观察函数与画面观察器测试(镜像 cw_screen_invest_strategy_observer.py)。

锁的设计约定:

- ``observe_invest_strategy_screen``:认一遍只做一次;写进状态容器的卡名(逐格,认不出的格写标记)
  和逐卡刷新次数都取自这一次的读数——名单每帧都写,一格读不清不再整帧不写;
- 名单里有认不出的格:状态照写,观察载体 ``names_unlisted`` 为真(一条龙画面 op 的闸据此交回重读);
  认不出的格挂不上名字,逐卡刷新次数对它跳写;
- 整格没读到字:按建档卡区对位写认不出,点击点横向取卡区中心(这个画面有逐卡区,坐标照给);
- 分组形态:分组随名单同一次写进状态容器(有组没读全也照写,不再整帧不写);点击点的纵坐标
  用分组形态的卡名带;
- 上一帧已知的名字被这一帧认不出盖掉:照盖(一帧覆盖),并落一行证据(留证助手);
- 画面档缺卡名带或卡区(配置问题):名单没有格可写,状态一步不动,回执带缺档原因;
- 观察器调它一次,给 agent 的结果取自同一份读数(卡名是画面上的写法);没有对局上下文、
  传历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_invest_strategy_obs.py``),这里只锁编排和写入。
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
from sr_od.application.currency_war.obs.cw_invest_strategy_obs import (
    INVEST_STRATEGY_SCREEN,
    InvestStrategyFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_strategy_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_strategy_observer import (
    STRATEGY_AREAS_MISSING_REASON,
    InvestStrategyObserver,
    invest_strategy_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 三张卡(画面从左到右):画面上的写法、归一后的名单写法、点击点横向(文字中心)。
_RAW_NAMES = ['固定理财', '退化', '爆晶矿•金']
_CANON_NAMES = ['固定理财', '退化', '爆晶矿·金']
_CLICK_X = [460, 960, 1459]
#: 各卡位的刷新次数(次数, 文字中心 x, 文字中心 y),第三张刷新用完。
_SLOTS = [(1, 477, 855), (1, 976, 855), (0, 1474, 855)]
#: 分组形态的一帧:三张卡、两个组;刷新次数一条对应一个组,右组两张卡是同一条。
_GROUPED_RAW = ['远见', '伙伴总动员', '和平手枪祝福']
_GROUPED_GROUPS = (('选择一个', (1,)), ('两个都带走', (2, 3)))
_GROUPED_SLOTS = [(1, 525, 840), (1, 1217, 840), (1, 1217, 840)]


def _resolved(canon_tiers: list[tuple[str, str]],
              raws: list[str] | None = None) -> list[SlotResolve]:
    """按 (规范名, 档位) 造逐格归一结果;``raws`` 缺省取规范名当原文。"""
    out = []
    for i, (canon, tier) in enumerate(canon_tiers):
        raw = raws[i] if raws else canon
        out.append(SlotResolve(canon=canon, tier=tier,
                               raw='' if tier == SLOT_UNKNOWN and raw == canon else raw))
    return out


def _reading(**overrides) -> InvestStrategyFrameReading:
    """一份投资策略读数(三张卡都在名单里,第三张刷新用完);``overrides`` 换掉其中几项。"""
    values = {'resolved': _resolved([(n, SLOT_EXACT) for n in _CANON_NAMES],
                                    raws=list(_RAW_NAMES)),
              'click_x': list(_CLICK_X),
              'refresh_counts': list(_SLOTS), 'refresh_slots': list(_SLOTS)}
    values.update(overrides)
    return InvestStrategyFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _state(gs) -> tuple:
    """状态容器里这一屏会写的三样。"""
    return (gs.invest_strategy_opts.value, gs.strategy_refresh_left.value,
            gs.invest_strategy_opts_xy.value)


def _points(test_context: SrTestContext, click_x: list[int],
            grouped: bool = False) -> list[tuple[int, int]]:
    """三张卡的点击点:x 取读数给的横向,y 取画面档当前形态卡名带中心。"""
    band = '区域-卡名行-带走形态' if grouped else '区域-卡名行'
    row = area_center(test_context, band, INVEST_STRATEGY_SCREEN)
    assert row is not None
    return [(x, row.y) for x in click_x]


def test_observe_reads_frame_once_and_reports(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;状态容器里的卡名(逐格名单)和逐卡刷新次数都是这一次读到的,
    刷新用完的那张写 0;点击点随名单一并写进对局状态(x = 文字中心,y = 常规卡名行中心);
    常规形态不分组,分组域写 ()。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.reported is True and obs.names_unlisted is False
    assert obs.unknown_slots == ()
    assert obs.invest_strategy.options == [
        (canon, x, _points(test_context, _CLICK_X)[0][1])
        for canon, x in zip(_CANON_NAMES, _CLICK_X, strict=True)]
    assert _state(match.gs) == (_CANON_NAMES,
                                {'固定理财': 1, '退化': 1, '爆晶矿·金': 0},
                                _points(test_context, _CLICK_X))
    assert match.gs.invest_strategy_groups.value == (), '常规形态:观察到了、不分组'

    receipt = InvestStrategyObserver().observe(test_context, object(), None)
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['unknown_slots'] == {'options': []}


def test_unknown_slot_writes_marker_and_skips_its_refresh(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """读到了字、但有一格对不上名单:那一格写标记、其它格照写(不再整帧不写);
    认不出的格挂不上名字,逐卡刷新次数对它跳写;回执 written 为真、认不出的格号在
    ``unknown_slots.options``;给 agent 的读数名字给画面上的原样名。"""
    match = _match(test_context, monkeypatch)
    resolved = _resolved([('固定理财', SLOT_EXACT), (CANDIDATE_UNKNOWN, SLOT_UNKNOWN),
                          ('爆晶矿·金', SLOT_EXACT)],
                         raws=['固定理财', '不存在的名字', '爆晶矿•金'])
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: _reading(resolved=resolved))

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)
    receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert obs.names_unlisted is True and obs.unknown_slots == (2,)
    assert obs.invest_strategy is not None and obs.reported is True
    assert _state(match.gs)[0] == ['固定理财', CANDIDATE_UNKNOWN, '爆晶矿·金']
    left_map = _state(match.gs)[1]
    assert left_map == {'固定理财': 1, '爆晶矿·金': 0}, '认不出的格挂不上名字,刷新次数跳写'
    assert receipt['written'] is True
    assert receipt['unknown_slots'] == {'options': [2]}
    assert receipt['extras']['strategies'][1] == {
        'slot': 2, 'name': '不存在的名字', 'refresh_count': 1,
        'cx': 960, 'cy': _points(test_context, _CLICK_X)[0][1]}


def test_unknown_overwrites_previous_known_and_notes_evidence(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """上一帧已知、这一帧认不出:当帧盖掉(不沿用旧名单),留证助手打一行告警并落一行证据;
    下一帧持续认不出(上一帧也是认不出)只打普通日志,不再告警、不再落证据。
    (框架 logger propagate=False,日志经模块 ``_log`` 的打桩记录;``obs_conflict`` 打桩记录调用。)"""
    match = _match(test_context, monkeypatch)
    unknown_resolved = _resolved(
        [('固定理财', SLOT_EXACT), (CANDIDATE_UNKNOWN, SLOT_UNKNOWN),
         (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)],
        raws=['固定理财', '不存在的名字', ''])
    readings = iter([
        _reading(),
        _reading(resolved=unknown_resolved, click_x=[460, 960, 1457]),
        _reading(resolved=unknown_resolved, click_x=[460, 960, 1457]),
    ])
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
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

    assert omod.observe_invest_strategy_screen(
        test_context, object(), session=match.session).reported is True
    assert _state(match.gs)[0] == _CANON_NAMES
    assert conflicts == [] and log_spy.calls == []

    obs2 = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)
    assert _state(match.gs)[0] == ['固定理财', CANDIDATE_UNKNOWN, CANDIDATE_UNKNOWN]
    obs3 = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)

    assert obs2.names_unlisted and obs3.names_unlisted
    warns = [c for c in log_spy.calls if c[0] == 'WARNING' and '候选认不出' in c[1]]
    assert len(warns) == 1, log_spy.calls
    assert '盖掉了上一帧已知的名字' in warns[0][1]
    infos = [c for c in log_spy.calls if c[0] == 'INFO' and '候选认不出' in c[1]]
    assert len(infos) == 1, log_spy.calls
    assert len(conflicts) == 1
    assert conflicts[0]['field'] == 'invest_strategy_opts'
    assert conflicts[0]['old'] == _CANON_NAMES
    assert conflicts[0]['source'] == 'candidate_unknown'


def test_all_slots_unread_write_all_unknown_with_area_center_points(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """三个卡位一个字都没读到(整格没读到字):写「全部认不出」,点击点横向取卡区中心
    (这个画面有逐卡区,坐标照给,带强制参数也点得了);观察器回执 written 为真、
    ``unknown_slots.options`` = [1, 2, 3];给 agent 的读数三项都在,名字都是 null、坐标照带。"""
    match = _match(test_context, monkeypatch)
    centers = [463, 960, 1457]
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: _reading(
                            resolved=_resolved([(CANDIDATE_UNKNOWN, SLOT_UNKNOWN)] * 3,
                                               raws=['', '', '']),
                            click_x=centers))

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)
    receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert obs.names_unlisted is True and obs.unknown_slots == (1, 2, 3)
    assert _state(match.gs)[0] == [CANDIDATE_UNKNOWN] * 3
    assert _state(match.gs)[2] == _points(test_context, centers)
    assert receipt['written'] is True
    assert receipt['unknown_slots'] == {'options': [1, 2, 3]}
    row_y = _points(test_context, centers)[0][1]
    assert receipt['extras'] == {
        'strategies': [{'slot': 1, 'name': None, 'refresh_count': 1,
                        'cx': 463, 'cy': row_y},
                       {'slot': 2, 'name': None, 'refresh_count': 1,
                        'cx': 960, 'cy': row_y},
                       {'slot': 3, 'name': None, 'refresh_count': 0,
                        'cx': 1457, 'cy': row_y}],
        'strategy_groups': [],
    }


def test_grouped_form_writes_groups_and_clicks_on_grouped_name_row(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """分组形态:分组随名单同一次写进状态容器;右组两张卡的刷新次数是组的那一条;
    点击点的横坐标照各卡位,纵坐标用分组形态的卡名带(卡名比常规形态靠下约 80 像素)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: _reading(
                            resolved=_resolved([(n, SLOT_EXACT) for n in _GROUPED_RAW]),
                            click_x=[511, 1004, 1407],
                            refresh_counts=list(_GROUPED_SLOTS),
                            refresh_slots=list(_GROUPED_SLOTS),
                            groups=list(_GROUPED_GROUPS)))

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)

    assert obs.invest_strategy is not None and obs.invest_strategy.groups == _GROUPED_GROUPS
    assert match.gs.invest_strategy_opts.value == _GROUPED_RAW
    assert match.gs.invest_strategy_groups.value == _GROUPED_GROUPS
    assert match.gs.strategy_refresh_left.value == {
        '远见': 1, '伙伴总动员': 1, '和平手枪祝福': 1}
    assert _state(match.gs)[2] == _points(test_context, [511, 1004, 1407], grouped=True)


def test_group_not_fully_read_still_writes(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """分组形态,但右组只读到一张卡(另一格整格没读到字):分组照写、名单照写(缺的格写认不出),
    不再因为「没读全」整帧不写;组里的卡位按对位后的物理卡位,恒定不漂。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: _reading(
                            resolved=_resolved([('远见', SLOT_EXACT),
                                                ('伙伴总动员', SLOT_EXACT),
                                                (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)],
                                               raws=['远见', '伙伴总动员', '']),
                            click_x=[511, 1004, 1412],
                            groups=[('选择一个', (1,)), ('两个都带走', (2, 3))]))

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)
    receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert obs.names_unlisted is True and obs.reported is True
    assert match.gs.invest_strategy_opts.value == ['远见', '伙伴总动员', CANDIDATE_UNKNOWN]
    assert match.gs.invest_strategy_groups.value == (('选择一个', (1,)), ('两个都带走', (2, 3)))
    assert receipt['written'] is True
    assert receipt['unknown_slots'] == {'options': [3]}


def test_missing_areas_write_nothing_with_reason(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """画面档缺卡名带或卡区(配置问题):名单没有格可写,状态容器一步不动;交回的载荷是空;
    观察器的回执「没写」并带缺档原因,读数(空)照样给。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: InvestStrategyFrameReading())
    before = _state(match.gs)

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)
    receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert obs.invest_strategy is None and obs.reported is False
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == STRATEGY_AREAS_MISSING_REASON
    assert receipt['extras'] == {'strategies': [], 'strategy_groups': []}


def test_observer_on_historical_image_writes_nothing(test_context: SrTestContext,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent;回执的 unknown_slots 为 None(这一帧没写)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_invest_strategy_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))
    before = _state(match.gs)

    with offline_frame():
        receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['unknown_slots'] is None
    assert receipt['extras'] == invest_strategy_extras_of(
        _reading(), _points(test_context, _CLICK_X))
    assert _state(match.gs) == before


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数,
    每张卡带点击坐标,键集和字段说明一致。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_invest_strategy_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['unknown_slots'] is None
    assert receipt['extras'] == invest_strategy_extras_of(
        _reading(), _points(test_context, _CLICK_X))
    assert set(receipt['extras']) == set(InvestStrategyObserver.extras_doc)
