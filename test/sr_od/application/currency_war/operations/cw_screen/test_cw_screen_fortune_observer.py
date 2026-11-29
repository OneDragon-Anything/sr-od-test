"""命运卜者强化画面的观察函数与画面观察器测试(镜像 cw_screen_fortune_observer.py)。

锁的设计约定:

- ``observe_fortune_screen``:认一遍只做一次;卡上文字和点击点同门一并写进状态容器;
- 这个画面没有观察失败态:哪张卡的字没读到就是空字符串,照样写;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法打桩(读法自己的用例在 ``obs/test_cw_fortune_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_fortune_obs import FortuneFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_fortune_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_fortune_observer import (
    FORTUNE_EXTRAS_DOC,
    FortuneObserver,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 一帧读数:三张卡,中间那张没读到字。
_READING = FortuneFrameReading(
    options=['战力提升 强化效果一', '', '终结技伤害提高 额外效果'],
    option_points=[(510, 480), (900, 480), (1290, 480)],
)
_EXTRAS = {'options': ['战力提升 强化效果一', '', '终结技伤害提高 额外效果'],
           'option_points': [(510, 480), (900, 480), (1290, 480)]}


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def test_observe_reads_frame_once_and_writes_both_domains(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;卡上文字写 ``fortune_opts``、点击点写 ``fortune_opts_xy``
    (没读到字的卡照样写空串);给 agent 的结果取自同一份读数。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_fortune_frame',
                        lambda ctx, screen: reads.append(screen) or _READING)

    obs = omod.observe_fortune_screen(test_context, object(), session=match.session)
    assert len(reads) == 1
    receipt = FortuneObserver().observe(test_context, object(), None)

    assert len(reads) == 2, '观察器调的是同一个底层函数,一次调用只认一遍'
    assert obs.fortune.options == _READING.options
    assert match.gs.fortune_opts.value == _EXTRAS['options']
    assert match.gs.fortune_opts_xy.value == _EXTRAS['option_points']
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['extras'] == _EXTRAS
    assert set(receipt['extras']) == set(FORTUNE_EXTRAS_DOC)


def test_without_match_context_or_on_historical_image_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不写;读数照样有。"""
    monkeypatch.setattr(omod, 'read_fortune_frame', lambda ctx, screen: _READING)
    monkeypatch.setattr(omod, 'report_screen_fortune_obs',
                        lambda gs, obs: pytest.fail('不该写状态'))

    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    no_match = FortuneObserver().observe(test_context, object(), None)
    match = _match(test_context, monkeypatch)
    with offline_frame():
        historical = FortuneObserver().observe(test_context, object(), None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert historical['extras'] == no_match['extras'] == _EXTRAS
    assert match.gs.fortune_opts.value is None
