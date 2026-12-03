"""开拓商店画面的观察函数与画面观察器测试(镜像 cw_screen_train_shop_observer.py)。

锁的设计约定:

- ``observe_train_shop_screen``:认一遍只做一次;给 agent 的结果 = 面板那几个键 + 余额 + 帕姆王进度
  (帕姆王进度从二元组变成列表,能直接转成 JSON);键集和字段说明一致;
- 这个画面不写对局状态:有对局上下文时回执也说「没写」并带这个画面的原因;
- 什么都没读到的帧:面板形态是 unknown、各键是 null,余额和帕姆王进度也是 null(不伪造);
- 没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,读数照样给。

读法打桩(读法自己的真帧用例在 ``obs/test_cw_trainshop_obs.py``),这里只锁编排、回执和拼结果。
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_trainshop_obs import TrainShopFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_train_shop_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_train_shop_observer import (
    NOT_IN_STATE_REASON,
    TrainShopObserver,
)
from sr_od.context.frame_source import offline_frame

#: 手造的面板读数形状样本(不是真帧读数;真帧上的读数由 ``obs/test_cw_trainshop_obs.py`` 锁):
#: 「全部刷新」在第 1 槽、第 2 槽一张角色卡、后两槽认不出,已经是能直接转成 JSON 的形状。
_PANEL = {
    'mode': 'slots',
    'shop_cards': [
        {'kind': 'refresh', 'card': None},
        {'kind': 'content', 'card': {'slot': 2, 'x': 800, 'name': '三月七', 'faction': '?',
                                     'cost': 15, 'star': None, 'trial': False, 'item_type': 'char'}},
        {'kind': 'unknown', 'card': None},
        {'kind': 'unknown', 'card': None},
    ],
    'refresh_slot': 1,
    'showcase_card': None,
}
#: 出口形状(观察器拼给 agent 的结果):shop_cards 外层补 1 基 slot,内层卡的 x → cx。
_EXTRAS = {
    'mode': 'slots',
    'shop_cards': [
        {'slot': 1, 'kind': 'refresh', 'card': None},
        {'slot': 2, 'kind': 'content', 'card': {'slot': 2, 'cx': 800, 'name': '三月七', 'faction': '?',
                                                'cost': 15, 'star': None, 'trial': False,
                                                'item_type': 'char'}},
        {'slot': 3, 'kind': 'unknown', 'card': None},
        {'slot': 4, 'kind': 'unknown', 'card': None},
    ],
    'refresh_slot': 1,
    'showcase_card': None,
}


def _install_reading(monkeypatch: pytest.MonkeyPatch, reading: TrainShopFrameReading,
                     ledger: list[str]) -> None:
    """把认一遍换成记录桩:记一笔,交回给定的读数。"""
    monkeypatch.setattr(omod, 'read_trainshop_frame',
                        lambda ctx, screen: ledger.append('读') or reading)


def test_observe_reads_once_gives_extras_and_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;这个画面没有东西要写,回执说「没写」并带这个画面的原因,
    状态容器一步不动;给 agent 的结果就是读数(帕姆王进度是列表),键集和字段说明一致。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    ledger: list[str] = []
    _install_reading(monkeypatch, TrainShopFrameReading(panel=_PANEL, balance=20,
                                                        pam_progress=(15, 500)), ledger)
    writes_before = match.gs.write_seq

    receipt = TrainShopObserver().observe(test_context, object(), None)

    assert ledger == ['读']
    assert receipt['written'] is False and receipt['reason'] == NOT_IN_STATE_REASON
    assert match.gs.write_seq == writes_before
    assert receipt['extras'] == {**_EXTRAS, 'balance': 20, 'pam_progress': [15, 500]}
    json.dumps(receipt['extras'])
    assert set(receipt['extras']) == set(TrainShopObserver.extras_doc)


def test_nothing_read_gives_nulls(test_context: SrTestContext,
                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """什么都没读到:面板形态 unknown、槽带和展示卡是 null,余额和帕姆王进度也是 null(不伪造)。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _install_reading(monkeypatch, TrainShopFrameReading(
        panel={'mode': 'unknown', 'shop_cards': None, 'refresh_slot': None, 'showcase_card': None}),
        [])

    receipt = TrainShopObserver().observe(test_context, object(), None)

    assert receipt['extras'] == {'mode': 'unknown', 'shop_cards': None, 'refresh_slot': None,
                                 'showcase_card': None, 'balance': None, 'pam_progress': None}


def test_observer_without_match_or_on_historical_image_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:回执原因是通用那两句(排在这个画面的原因前面),读数照样给。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    reading = TrainShopFrameReading(panel=_PANEL, balance=20, pam_progress=(15, 500))
    _install_reading(monkeypatch, reading, [])

    receipt = TrainShopObserver().observe(test_context, object(), None)
    with offline_frame():
        historical = TrainShopObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == historical['extras'] == {**_EXTRAS, 'balance': 20, 'pam_progress': [15, 500]}
