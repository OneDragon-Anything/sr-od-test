"""开拓商店画面观察上报(镜像 kernel/cw_screen_report/train_shop.py)。

锁的设计约定(开拓商店建账):
- 三个字段只有观察写端:上报后余额、商品池、累计消费进度都是这一帧的读数;
- 商品池槽元素与给 agent 的读数同形(外层 slot / kind / card,card 六个键),不带坐标;
- 展示卡形态的面板:商品池置 None(画面上没有),余额照写,进度读不到就不动;
- 商品池是画面附加域,路由点清点离屏即清;余额与进度跨帧存续,不清。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import (
    _PAYLOAD_DOMAINS,
    DEFAULT_GS_SCHEMA,
    ChannelSig,
    GameState,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import PIONEER_SHOP_SCREEN_NAME
from sr_od.application.currency_war.kernel.cw_screen_report.train_shop import (
    report_screen_train_shop_obs,
)
from sr_od.application.currency_war.obs.cw_trainshop_obs import TrainShopFrameReading
from sr_od.application.currency_war.operations.cw_loop import CwLoop

_SIG: ChannelSig = ChannelSig(family='obs', actor='TrainShopObserver',
                              screen=PIONEER_SHOP_SCREEN_NAME, mode='read')


def _card(name: str, **overrides: object) -> dict:
    """读数层产出的商品卡(带 slot 与 x——上报时不带进状态容器的两个键)。"""
    card: dict = {'slot': 1, 'x': 604, 'name': name, 'faction': '?', 'cost': 15,
                  'star': None, 'trial': False, 'item_type': 'char'}
    card.update(overrides)
    return card


def _slots_panel() -> dict:
    """四张商品卡形态的面板读数:商品 / 认不出 / 商品 / 「全部刷新」。"""
    return {'mode': 'slots', 'refresh_slot': 4, 'showcase_card': None,
            'shop_cards': [
                {'kind': 'content', 'card': _card('开拓者')},
                {'kind': 'unknown', 'card': None},
                {'kind': 'content', 'card': _card('后台强度Ⅰ', slot=3, x=1043,
                                                  item_type='other')},
                {'kind': 'refresh', 'card': _card('全部刷新', slot=4, x=1266,
                                                  cost=1, item_type='other')},
            ]}


def _report_slots_frame(gs: GameState) -> None:
    """按一张「四张商品卡」形态的帧上报一次:余额 37、进度 136/500。"""
    report_screen_train_shop_obs(
        gs, TrainShopFrameReading(panel=_slots_panel(), balance=37,
                                  pam_progress=(136, 500)), sig=_SIG)


def test_report_writes_three_fields_and_strips_coordinates_and_slots() -> None:
    gs = game_state_of(SimpleNamespace())
    _report_slots_frame(gs)
    assert gs.train_shop_balance.value == 37
    assert gs.train_shop_spent.value == 136
    cards = gs.train_shop_cards.value
    assert [(c['slot'], c['kind']) for c in cards] == [
        (1, 'content'), (2, 'unknown'), (3, 'content'), (4, 'refresh')]
    assert cards[0]['card'] == {
        'name': '开拓者', 'faction': '?', 'cost': 15, 'star': None,
        'trial': False, 'item_type': 'char'}
    assert cards[1]['card'] is None
    for c in cards:
        assert (c['card'] is None
                or ('x' not in c['card'] and 'slot' not in c['card']))
    assert {gs.train_shop_balance.source, gs.train_shop_cards.source,
            gs.train_shop_spent.source} == {'observation'}


def test_showcase_frame_clears_cards_keeps_balance_and_old_progress() -> None:
    gs = game_state_of(SimpleNamespace())
    _report_slots_frame(gs)
    showcase = {'mode': 'showcase', 'shop_cards': None, 'refresh_slot': None,
                'showcase_card': {'name': '开拓者', 'cost': 0, 'cx': 960, 'cy': 540}}
    report_screen_train_shop_obs(
        gs, TrainShopFrameReading(panel=showcase, balance=30, pam_progress=None),
        sig=_SIG)
    assert gs.train_shop_cards.value is None
    assert gs.train_shop_cards.evidence == 'left_screen'
    assert gs.train_shop_balance.value == 30
    assert gs.train_shop_spent.value == 136


def test_route_clear_clears_cards_off_screen_keeps_balance_and_progress(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    assert DEFAULT_GS_SCHEMA['train_shop'] == 1
    assert _PAYLOAD_DOMAINS['train_shop_cards'] == (PIONEER_SHOP_SCREEN_NAME, True)
    assert 'train_shop_balance' not in _PAYLOAD_DOMAINS
    assert 'train_shop_spent' not in _PAYLOAD_DOMAINS

    gs = game_state_of(SimpleNamespace())
    _report_slots_frame(gs)
    loop = CwLoop.__new__(CwLoop)
    loop.ctx = test_context
    monkeypatch.setattr(test_context, 'cw_match', SimpleNamespace(gs=gs))

    loop._route_clear_stale_payloads(PIONEER_SHOP_SCREEN_NAME)
    assert gs.train_shop_cards.value is not None, '属屏在屏:商品池保活'

    loop._route_clear_stale_payloads('货币战争-备战')
    assert gs.train_shop_cards.value is None, '离屏:商品池清掉'
    assert gs.train_shop_balance.value == 37, '余额跨帧存续,不清'
    assert gs.train_shop_spent.value == 136, '累计消费进度跨帧存续,不清'
