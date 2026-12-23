"""星徽秘典弹窗画面的观察函数与画面观察器测试(镜像 cw_screen_bookcard_observer.py)。

锁的设计约定:

- ``observe_bookcard_screen``:认一遍只做一次;写进状态容器的 = 四张卡的阵营名逐格名单
  (认不出的格写标记)+ 各卡点击点,同门同写——名单每帧都写,一格读不清不再整帧不写;
- 名单里有认不出的格(含同名冲突降级、一张都没读到的全部认不出):状态照写,观察载体
  ``factions_unlisted`` 为真(一条龙画面 op 的闸据此交回重读);认不出的格点击点待实机验证,
  那一帧点击坐标整份不给(``star_tome_opts_xy`` 写 None,动作 op 走「坐标未就绪」),
  给 agent 的读数也不带坐标;
- 「星徽卡-N」区没建档(配置问题):名单没有格可写,状态一步不动,回执带缺档原因;
- 上一帧已知的名字被这一帧认不出盖掉:照盖(一帧覆盖),并落一行证据(留证助手);
- 观察器调它一次,给 agent 的结果取自同一份读数(对得上的格给名单规范名、认不出的格给原样写法);
  没有对局上下文、传历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_bookcard_obs.py``),这里只锁编排和写入。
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
    SLOT_APPROX,
    SLOT_EXACT,
    SLOT_UNKNOWN,
    SlotResolve,
)
from sr_od.application.currency_war.obs.cw_bookcard_obs import (
    BookcardFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_bookcard_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_bookcard_observer import (
    CARDS_UNARCHIVED_REASON,
    BookcardObserver,
    bookcard_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 四张卡(画面从左到右):画面上的写法、归一后的名单写法、点击点横向(文字中心)。
_RAW_NAMES = ['仙舟舰队', '持续伤害', '梦境交织', '能量']
_CANON_NAMES = _RAW_NAMES
_CLICK_X = [593, 882, 1173, 1463]
_CARD_AREA_Y = 248


def _resolved(canon_tiers: list[tuple[str, str]],
              raws: list[str] | None = None) -> list[SlotResolve]:
    """按 (规范名, 档位) 造逐格归一结果;``raws`` 缺省取规范名当原文。"""
    out = []
    for i, (canon, tier) in enumerate(canon_tiers):
        raw = raws[i] if raws else canon
        out.append(SlotResolve(canon=canon, tier=tier,
                               raw='' if tier == SLOT_UNKNOWN and raw == canon else raw))
    return out


def _reading(**overrides) -> BookcardFrameReading:
    """一份秘典读数(四卡全纠回);``overrides`` 换掉其中几项。"""
    values = {'resolved': _resolved([(n, SLOT_EXACT) for n in _CANON_NAMES],
                                    raws=list(_RAW_NAMES)),
              'click_x': list(_CLICK_X)}
    values.update(overrides)
    return BookcardFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _state(gs) -> tuple:
    """状态容器里这一屏会写的两样(逐格阵营名 + 点击点)。"""
    return (gs.star_tome_opts.value, gs.star_tome_opts_xy.value)


def _points() -> list[tuple[int, int]]:
    """四张卡的点击点(横向 = 文字中心,纵向 = 本卡位「星徽卡-N」建档中心 y)。"""
    return [(x, _CARD_AREA_Y) for x in _CLICK_X]


def test_observe_reads_frame_once_and_reports(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;状态容器里的逐格阵营名与点击点都是这一次读到的,同序等长;
    回执 written 为真、认不出的格是空列表。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_bookcard_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())

    obs = omod.observe_bookcard_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.reported is True and obs.factions_unlisted is False
    assert obs.unknown_slots == () and obs.cards_missing is False
    assert obs.bookcard is not None
    assert _state(match.gs) == (_CANON_NAMES, _points())

    receipt = BookcardObserver().observe(test_context, object(), None)
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['unknown_slots'] == {'options': []}


def test_unknown_slot_writes_marker_and_withholds_all_points(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """读到了字、但有一格对不上名单:那一格写标记、其它格照写(不再整帧不写);
    认不出的格点击点待实机验证,这一帧点击坐标整份不给(xy 域写 None),
    给 agent 的读数照列四张卡:对得上的格给名单规范名(近似纠回的格也给规范名、不给画面原文),
    认不出的格给原样名;不带坐标;回执 written 为真、认不出的格号在 ``unknown_slots.options``。"""
    match = _match(test_context, monkeypatch)
    resolved = _resolved([('仙舟舰队', SLOT_EXACT), (CANDIDATE_UNKNOWN, SLOT_UNKNOWN),
                          ('梦境交织', SLOT_APPROX), ('能量', SLOT_EXACT)],
                         raws=['仙舟舰队', '不存在的阵营', '梦境交织·改', '能量'])
    monkeypatch.setattr(omod, 'read_bookcard_frame',
                        lambda ctx, screen: _reading(resolved=resolved))

    obs = omod.observe_bookcard_screen(test_context, object(), session=match.session)
    receipt = BookcardObserver().observe(test_context, object(), None)

    assert obs.factions_unlisted is True and obs.unknown_slots == (2,)
    assert obs.bookcard is not None and obs.reported is True
    assert _state(match.gs) == (['仙舟舰队', CANDIDATE_UNKNOWN, '梦境交织', '能量'],
                                None), '有认不出的格:坐标伴随域整份写空(写 None)'
    assert receipt['written'] is True
    assert receipt['unknown_slots'] == {'options': [2]}
    assert receipt['extras']['options'] == [
        {'slot': 1, 'text': '仙舟舰队'},
        {'slot': 2, 'text': '不存在的阵营'},
        {'slot': 3, 'text': '梦境交织'},
        {'slot': 4, 'text': '能量'},
    ], '这一帧不给坐标,读数里没有 cx/cy;第3格是近似纠回:text 给名单规范名,不是画面原文「梦境交织·改」'


def test_all_slots_unread_writes_all_unknown(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡名都没读到(全屏 OCR 没找到「X星徽」):写「全部认不出」,坐标整份不给;
    回执 written 为真、``unknown_slots.options`` = [1, 2, 3, 4];给 agent 的读数四项都在,
    名字都是 null、没有坐标。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_bookcard_frame',
                        lambda ctx, screen: _reading(
                            resolved=_resolved([(CANDIDATE_UNKNOWN, SLOT_UNKNOWN)] * 4,
                                               raws=['', '', '', '']),
                            click_x=[592, 883, 1173, 1463]))

    obs = omod.observe_bookcard_screen(test_context, object(), session=match.session)
    receipt = BookcardObserver().observe(test_context, object(), None)

    assert obs.factions_unlisted is True and obs.unknown_slots == (1, 2, 3, 4)
    assert obs.cards_unread is True
    assert _state(match.gs)[0] == [CANDIDATE_UNKNOWN] * 4
    assert _state(match.gs)[1] is None
    assert receipt['written'] is True
    assert receipt['unknown_slots'] == {'options': [1, 2, 3, 4]}
    assert receipt['extras'] == {
        'options': [{'slot': i, 'text': None} for i in range(1, 5)],
    }


def test_missing_card_areas_write_nothing_with_reason(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """「星徽卡-N」区没建档(配置问题):名单没有格可写,状态容器一步不动;交回的载荷是空;
    观察器的回执「没写」并带缺档原因,读数(空)照样给。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_bookcard_frame',
                        lambda ctx, screen: BookcardFrameReading())
    before = _state(match.gs)

    obs = omod.observe_bookcard_screen(test_context, object(), session=match.session)
    receipt = BookcardObserver().observe(test_context, object(), None)

    assert obs.bookcard is None and obs.reported is False
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == CARDS_UNARCHIVED_REASON
    assert receipt['extras'] == {'options': []}


def test_unknown_overwrites_previous_known_and_notes_evidence(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """上一帧已知、这一帧认不出:当帧盖掉(不沿用旧名单),留证助手打一行告警并落一行证据;
    下一帧持续认不出(上一帧也是认不出)只打普通日志,不再告警、不再落证据。"""
    match = _match(test_context, monkeypatch)
    unknown_resolved = _resolved(
        [(CANDIDATE_UNKNOWN, SLOT_UNKNOWN), ('持续伤害', SLOT_EXACT),
         (CANDIDATE_UNKNOWN, SLOT_UNKNOWN), ('能量', SLOT_EXACT)],
        raws=['不存在的阵营', '持续伤害', '', '能量'])
    readings = iter([
        _reading(),
        _reading(resolved=unknown_resolved),
        _reading(resolved=unknown_resolved),
    ])
    monkeypatch.setattr(omod, 'read_bookcard_frame',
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

    assert omod.observe_bookcard_screen(
        test_context, object(), session=match.session).reported is True
    assert _state(match.gs)[0] == _CANON_NAMES
    assert _state(match.gs)[1] == _points(), '上一帧全认得出:坐标随名单一起写进状态'
    assert conflicts == [] and log_spy.calls == []

    obs2 = omod.observe_bookcard_screen(test_context, object(), session=match.session)
    assert _state(match.gs)[0] == [CANDIDATE_UNKNOWN, '持续伤害',
                                   CANDIDATE_UNKNOWN, '能量']
    assert _state(match.gs)[1] is None, '认不出帧把上一帧的坐标清掉(从非 None 覆盖成 None)'
    obs3 = omod.observe_bookcard_screen(test_context, object(), session=match.session)

    assert obs2.factions_unlisted and obs3.factions_unlisted
    warns = [c for c in log_spy.calls if c[0] == 'WARNING' and '候选认不出' in c[1]]
    assert len(warns) == 1, log_spy.calls
    assert '盖掉了上一帧已知的名字' in warns[0][1]
    infos = [c for c in log_spy.calls if c[0] == 'INFO' and '候选认不出' in c[1]]
    assert len(infos) == 1, log_spy.calls
    assert len(conflicts) == 1
    assert conflicts[0]['field'] == 'star_tome_opts'
    assert conflicts[0]['old'] == _CANON_NAMES
    assert conflicts[0]['source'] == 'candidate_unknown'


def test_observer_on_historical_image_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent;回执的 unknown_slots 为 None(这一帧没写)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_bookcard_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_bookcard_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))
    before = _state(match.gs)

    with offline_frame():
        receipt = BookcardObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['unknown_slots'] is None
    assert receipt['extras'] == bookcard_extras_of(_reading(), _points())
    assert _state(match.gs) == before


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数,
    每张卡带点击坐标,键集和字段说明一致。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_bookcard_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_bookcard_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    receipt = BookcardObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['unknown_slots'] is None
    assert receipt['extras'] == bookcard_extras_of(_reading(), _points())
    assert set(receipt['extras']) == set(BookcardObserver.extras_doc)
