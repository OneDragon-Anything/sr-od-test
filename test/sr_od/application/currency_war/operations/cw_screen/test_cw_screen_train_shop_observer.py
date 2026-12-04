"""开拓商店画面的观察函数与画面观察器测试(镜像 cw_screen_train_shop_observer.py)。

锁的设计约定:

- ``observe_train_shop_screen``:认一遍只做一次;有对局上下文的实时帧上报一次——开拓力余额、商品池、
  累计消费进度写进对局状态,回执可用;给 agent 的结果 = 面板那几个键 + 余额 + 帕姆王进度
  (帕姆王进度从二元组变成列表,能直接转成 JSON);商品池与写进对局状态的同形、不带坐标;
  键集和字段说明一致;
- 展示卡形态、认不出面板形态的帧:商品池写空,余额和帕姆王进度照读数写(读不到的不动);
- 没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,状态一步不写,读数照样给。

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
#: 商品池出口形状:给 agent 的读数与写进对局状态的是同一份(外层 1 基 slot / kind / card,
#: card 只有读数的六个键,不带读数层自带的 slot 与坐标 x)。
_CARDS = [
    {'slot': 1, 'kind': 'refresh', 'card': None},
    {'slot': 2, 'kind': 'content', 'card': {'name': '三月七', 'faction': '?', 'cost': 15,
                                             'star': None, 'trial': False, 'item_type': 'char'}},
    {'slot': 3, 'kind': 'unknown', 'card': None},
    {'slot': 4, 'kind': 'unknown', 'card': None},
]
_EXTRAS = {'mode': 'slots', 'shop_cards': _CARDS, 'refresh_slot': 1, 'showcase_card': None}
_SHOWCASE_PANEL = {
    'mode': 'showcase', 'shop_cards': None, 'refresh_slot': None,
    'showcase_card': {'name': '开拓者', 'cost': 0, 'cx': 960, 'cy': 540},
}
_UNKNOWN_PANEL = {'mode': 'unknown', 'shop_cards': None, 'refresh_slot': None,
                  'showcase_card': None}


def _install_reading(monkeypatch: pytest.MonkeyPatch, reading: TrainShopFrameReading,
                     ledger: list[str]) -> None:
    """把认一遍换成记录桩:记一笔,交回给定的读数。"""
    monkeypatch.setattr(omod, 'read_trainshop_frame',
                        lambda ctx, screen: ledger.append('读') or reading)


def _install_match(test_context: SrTestContext,
                   monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """给运行上下文挂一个对局容器,返回它(``gs`` 是这一局的状态容器)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def test_observe_reads_once_reports_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文的实时帧:认一遍只做一次;余额、商品池、累计消费进度写进对局状态,回执可用;
    给 agent 的结果就是读数(帕姆王进度是列表),商品池与写进状态的是同一份,键集和字段说明一致。"""
    match = _install_match(test_context, monkeypatch)
    ledger: list[str] = []
    _install_reading(monkeypatch, TrainShopFrameReading(panel=_PANEL, balance=20,
                                                        pam_progress=(15, 500)), ledger)

    receipt = TrainShopObserver().observe(test_context, object(), None)

    assert ledger == ['读']
    assert receipt['written'] is True and receipt['reason'] is None
    assert match.gs.train_shop_balance.value == 20
    assert match.gs.train_shop_spent.value == 15
    assert match.gs.train_shop_cards.value == _CARDS
    assert receipt['extras'] == {**_EXTRAS, 'balance': 20, 'pam_progress': [15, 500]}
    assert receipt['extras']['shop_cards'] == match.gs.train_shop_cards.value
    json.dumps(receipt['extras'])
    assert set(receipt['extras']) == set(TrainShopObserver.extras_doc)


def test_showcase_and_unknown_frames_clear_cards_but_keep_readable_values(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """面板不是四张商品卡的形态:商品池写空(画面上没有),余额照写;帕姆王进度读不到就不动;
    什么都没读到的帧各键是 null(不伪造)。"""
    match = _install_match(test_context, monkeypatch)
    observer = TrainShopObserver()
    _install_reading(monkeypatch, TrainShopFrameReading(panel=_PANEL, balance=20,
                                                        pam_progress=(15, 500)), [])
    observer.observe(test_context, object(), None)

    _install_reading(monkeypatch, TrainShopFrameReading(panel=_SHOWCASE_PANEL, balance=30,
                                                        pam_progress=None), [])
    receipt = observer.observe(test_context, object(), None)

    assert receipt['written'] is True
    assert receipt['extras']['mode'] == 'showcase' and receipt['extras']['shop_cards'] is None
    assert match.gs.train_shop_cards.value is None
    assert match.gs.train_shop_balance.value == 30
    assert match.gs.train_shop_spent.value == 15

    _install_reading(monkeypatch, TrainShopFrameReading(panel=_UNKNOWN_PANEL, balance=None,
                                                        pam_progress=None), [])
    receipt = observer.observe(test_context, object(), None)

    assert receipt['extras'] == {**_UNKNOWN_PANEL, 'balance': None, 'pam_progress': None}
    assert match.gs.train_shop_cards.value is None
    assert match.gs.train_shop_balance.value == 30 and match.gs.train_shop_spent.value == 15


def test_observer_without_match_or_on_historical_image_gives_extras_without_writing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,状态一步不写,读数照样给。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _install_reading(monkeypatch, TrainShopFrameReading(panel=_PANEL, balance=20,
                                                        pam_progress=(15, 500)), [])

    receipt = TrainShopObserver().observe(test_context, object(), None)

    match = _install_match(test_context, monkeypatch)
    writes_before = match.gs.write_seq
    with offline_frame():
        historical = TrainShopObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert match.gs.write_seq == writes_before
    assert match.gs.train_shop_balance.value is None
    assert receipt['extras'] == historical['extras'] == {**_EXTRAS, 'balance': 20,
                                                         'pam_progress': [15, 500]}
