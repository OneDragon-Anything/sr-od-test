"""幕后茶歇画面的观察函数与画面观察器测试(镜像 cw_screen_tea_break_observer.py)。

锁的设计约定:

- ``observe_tea_break_screen``:认一遍只做一次;选项文字和点击点同门一并写进状态容器;
- 标题读缺 / 选项读缺:状态容器一步不写,交回失败;读数照样给 agent,回执带原因;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_tea_break_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_tea_break_obs import (
    KIND_BRANCH,
    KIND_HOME,
    KIND_UNKNOWN,
    TeaBreakFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_tea_break_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_tea_break_observer import (
    OPTIONS_UNREAD_REASON,
    TEA_BREAK_EXTRAS_DOC,
    TITLE_UNREAD_REASON,
    TeaBreakObserver,
    tea_break_extras_of,
)
from sr_od.context.frame_source import offline_frame

#: 一份分支态读数(两选项:回血 + 返回)。
_BRANCH = TeaBreakFrameReading(
    kind=KIND_BRANCH,
    units=[('回复20小队生命值', (1146, 393, 1787, 493)), ('返回', (1145, 589, 1200, 619))],
)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def test_observe_reads_frame_once_and_writes_options(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;选项文字与点击点(点击框中心)同门一并写进状态容器,
    给 agent 的结果取自同一份读数。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_tea_break_frame',
                        lambda ctx, screen: reads.append(screen) or _BRANCH)

    obs = omod.observe_tea_break_screen(test_context, object(), session=match.session)
    assert len(reads) == 1
    receipt = TeaBreakObserver().observe(test_context, object(), None)

    assert len(reads) == 2, '观察器调的是同一个底层函数,一次调用只认一遍'
    assert obs.title_unread is False and obs.options_unread is False
    assert list(match.gs.tea_break_opts.value) == ['回复20小队生命值', '返回']
    assert list(match.gs.tea_break_opts_xy.value) == [(1466, 443), (1172, 604)]
    assert receipt['written'] is True
    assert receipt['extras'] == {'kind': 'branch', 'options': [
        {'slot': 1, 'text': '回复20小队生命值', 'cx': 1466, 'cy': 443},
        {'slot': 2, 'text': '返回', 'cx': 1172, 'cy': 604}]}


@pytest.mark.parametrize('reading, reason', [
    (TeaBreakFrameReading(kind=KIND_UNKNOWN), TITLE_UNREAD_REASON),
    (TeaBreakFrameReading(kind=KIND_HOME, units=[]), OPTIONS_UNREAD_REASON),
], ids=['标题读缺', '选项读缺'])
def test_unread_frame_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    reading: TeaBreakFrameReading, reason: str) -> None:
    """标题读缺 / 选项读缺:状态容器一步不动;回执「没写」带原因,读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_tea_break_frame', lambda ctx, screen: reading)
    monkeypatch.setattr(omod, 'report_screen_tea_break_obs',
                        lambda gs, obs: pytest.fail('读缺的帧不该写状态'))

    obs = omod.observe_tea_break_screen(test_context, object(), session=match.session)
    receipt = TeaBreakObserver().observe(test_context, object(), None)

    assert obs.tea_break is None
    assert match.gs.tea_break_opts.value is None
    assert receipt['written'] is False and receipt['reason'] == reason
    assert receipt['extras'] == tea_break_extras_of(reading)


def test_without_match_context_or_on_historical_image_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不写;读数照样有,键集和字段说明一致。"""
    monkeypatch.setattr(omod, 'read_tea_break_frame', lambda ctx, screen: _BRANCH)
    monkeypatch.setattr(omod, 'report_screen_tea_break_obs',
                        lambda gs, obs: pytest.fail('不该写状态'))

    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    no_match = TeaBreakObserver().observe(test_context, object(), None)
    match = _match(test_context, monkeypatch)
    with offline_frame():
        historical = TeaBreakObserver().observe(test_context, object(), None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert historical['extras'] == no_match['extras'] == tea_break_extras_of(_BRANCH)
    assert set(historical['extras']) == set(TEA_BREAK_EXTRAS_DOC)
    assert match.gs.tea_break_opts.value is None

def test_extras_null_when_unread() -> None:
    """空值两态(同一份读数载体,读数对象不动,agent 读的按新口径):
    标题读缺 kind 是 null(分不清是首页还是分支);选项没读到是 null——
    标题读缺、态没判出来时选项不读,也是没读到。"""
    reading = omod.TeaBreakFrameReading()
    data = omod.tea_break_extras_of(reading)
    assert data['kind'] is None and data['options'] is None
    assert reading.kind == KIND_UNKNOWN and reading.units == [], '读数载体不动'
