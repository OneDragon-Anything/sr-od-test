"""备战-奇遇介绍浮层的观察函数与画面观察器测试(镜像 cw_screen_adventure_intro_observer.py)。

锁的设计约定:

- ``observe_adventure_intro_screen``:认一遍只做一次;给 agent 的结果 = 伙伴名 + 气泡说明 + 具体效果原文,
  能直接转成 JSON,键集和字段说明一致;
- 这个画面不写对局状态:有对局上下文时回执也说「没写」并带这个画面的原因;
- 没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,读数照样给。

读法打桩(读法自己的真帧用例在 ``obs/test_cw_adventure_intro_obs.py``),这里只锁编排、回执和拼结果。
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_adventure_intro_obs import (
    AdventureIntroFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_adventure_intro_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_adventure_intro_observer import (
    NOT_IN_STATE_REASON,
    AdventureIntroObserver,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

_EXTRAS = {
    'partner_name': '杨叔',
    'bubble': '杨叔准备好了机械支援计划。',
    'description': '召唤贝洛伯格机器人。',
}


def _reading() -> AdventureIntroFrameReading:
    return AdventureIntroFrameReading(
        partner_name='杨叔',
        bubble='杨叔准备好了机械支援计划。',
        description='召唤贝洛伯格机器人。',
    )


def _install_reading(monkeypatch: pytest.MonkeyPatch, reading: AdventureIntroFrameReading,
                     ledger: list[str]) -> None:
    """把认一遍换成记录桩:记一笔,交回给定的读数。"""
    monkeypatch.setattr(omod, 'read_adventure_intro_frame',
                        lambda ctx, screen: ledger.append('读') or reading)


def test_observe_reads_once_gives_extras_and_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """有对局上下文:认一遍只做一次;回执说「没写」并带本画面原因,状态容器不动;
    给 agent 的结果就是读数,键集和字段说明一致。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    ledger: list[str] = []
    _install_reading(monkeypatch, _reading(), ledger)
    writes_before = match.gs.write_seq

    receipt = AdventureIntroObserver().observe(test_context, object(), None)

    assert ledger == ['读']
    assert receipt['written'] is False and receipt['reason'] == NOT_IN_STATE_REASON
    assert match.gs.write_seq == writes_before
    assert receipt['extras'] == _EXTRAS
    json.dumps(receipt['extras'])
    assert set(receipt['extras']) == set(AdventureIntroObserver.extras_doc)


def test_nothing_read_gives_nulls(test_context: SrTestContext,
                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """什么都没读到:三项全 null(不伪造)。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _install_reading(monkeypatch, AdventureIntroFrameReading(), [])

    receipt = AdventureIntroObserver().observe(test_context, object(), None)

    assert receipt['extras'] == {'partner_name': None, 'bubble': None, 'description': None}


def test_observer_without_match_or_on_historical_image_gives_extras(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,读数照样给。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _install_reading(monkeypatch, _reading(), [])

    receipt = AdventureIntroObserver().observe(test_context, object(), None)
    with offline_frame():
        historical = AdventureIntroObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == historical['extras'] == _EXTRAS
