"""黑市商店画面的观察函数与画面观察器测试(镜像 cw_screen_black_market_observer.py)。

锁的设计约定:

- ``observe_black_market_screen``:认一遍只做一次;给 agent 的结果 = 金币余额 + 轮换商品卡 + 招牌商品卡,
  已经是能直接转成 JSON 的形状;键集和字段说明一致;
- 这个画面不写对局状态:有对局上下文时回执也说「没写」并带这个画面的原因;
- 没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,读数照样给。

读法打桩(读法自己的真帧用例在 ``obs/test_cw_black_market_obs.py``),这里只锁编排、回执和拼结果。
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_black_market_obs import (
    BlackMarketCard,
    BlackMarketFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_black_market_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_black_market_observer import (
    NOT_IN_STATE_REASON,
    BlackMarketObserver,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 手造的读数样本(不是真帧读数;真帧上的读数由 ``obs/test_cw_black_market_obs.py`` 锁)。
_CARDS_JSON = [
    {'zone': 'rotation', 'slot': 1, 'name': '好运令牌', 'cost': 15,
     'cx': 901, 'cy': 322, 'detail_cx': 903, 'detail_cy': 481},
]
_SIGNATURE_JSON = [
    {'zone': 'signature', 'slot': 1, 'name': '星徽秘典', 'cost': 15,
     'cx': 1177, 'cy': 322, 'detail_cx': 1177, 'detail_cy': 482},
]
_EXTRAS = {'gold': 3, 'rotation': _CARDS_JSON, 'signature': _SIGNATURE_JSON}


def _reading() -> BlackMarketFrameReading:
    return BlackMarketFrameReading(
        gold=3,
        rotation=[BlackMarketCard(zone='rotation', slot=1, name='好运令牌', cost=15,
                                  x=901, y=322, detail_x=903, detail_y=481)],
        signature=[BlackMarketCard(zone='signature', slot=1, name='星徽秘典', cost=15,
                                   x=1177, y=322, detail_x=1177, detail_y=482)])


def _install_reading(monkeypatch: pytest.MonkeyPatch, reading: BlackMarketFrameReading,
                     ledger: list[str]) -> None:
    """把认一遍换成记录桩:记一笔,交回给定的读数。"""
    monkeypatch.setattr(omod, 'read_black_market_frame',
                        lambda ctx, screen: ledger.append('读') or reading)


def test_observe_reads_once_gives_extras_and_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;这个画面没有东西要写,回执说「没写」并带这个画面的原因,
    状态容器一步不动;给 agent 的结果就是读数,键集和字段说明一致。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    ledger: list[str] = []
    _install_reading(monkeypatch, _reading(), ledger)
    writes_before = match.gs.write_seq

    receipt = BlackMarketObserver().observe(test_context, object(), None)

    assert ledger == ['读']
    assert receipt['written'] is False and receipt['reason'] == NOT_IN_STATE_REASON
    assert match.gs.write_seq == writes_before
    assert receipt['extras'] == _EXTRAS
    json.dumps(receipt['extras'])
    assert set(receipt['extras']) == set(BlackMarketObserver.extras_doc)


def test_nothing_read_gives_nulls(test_context: SrTestContext,
                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """什么都没读到:金币是 null,两区也是 null(不伪造)。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _install_reading(monkeypatch, BlackMarketFrameReading(), [])

    receipt = BlackMarketObserver().observe(test_context, object(), None)

    assert receipt['extras'] == {'gold': None, 'rotation': None, 'signature': None}, \
        '轮换和招牌一张都没读到是 null,不是空列表'


def test_observer_without_match_or_on_historical_image_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:回执原因是通用那两句(排在这个画面的原因前面),读数照样给。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _install_reading(monkeypatch, _reading(), [])

    receipt = BlackMarketObserver().observe(test_context, object(), None)
    with offline_frame():
        historical = BlackMarketObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == historical['extras'] == _EXTRAS
