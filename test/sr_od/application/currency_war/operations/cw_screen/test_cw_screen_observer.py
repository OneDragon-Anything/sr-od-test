"""货币战争画面观察器的公共部分(镜像 cw_screen_observer.py)。

锁的设计约定(画面附加载荷清场):实时帧、有对局上下文时,观察器写完这一帧的读数以后,
把不属于这个画面的画面附加载荷清成空——手动局不跑 bot 主循环,靠这一步让上一屏留下的
候选名单、点击点不会一直留着。历史图、没有对局上下文时不清。

用的具体观察器是开拓商店的(``TrainShopObserver``,读法打桩):它写的商品池是画面附加域。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from one_dragon.base.screen.screen_info import ScreenInfo
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import PIONEER_SHOP_SCREEN_NAME
from sr_od.application.currency_war.obs.cw_trainshop_obs import TrainShopFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_train_shop_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    CwScreenObserverBase,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_train_shop_observer import (
    TrainShopObserver,
)
from sr_od.context.frame_source import offline_frame

_SIG: ChannelSig = ChannelSig(family='obs', actor='test', mode='read')


class _PrepProbe(CwScreenObserverBase[SimpleNamespace]):
    """除了「认出的是备战画面」以外什么都不做的观察器。"""

    screen_name: str = '货币战争-备战'
    extras_doc: dict[str, str] = {}

    def read_and_report(self, ctx, image, session) -> SimpleNamespace:  # noqa: ANN001
        return SimpleNamespace()

    def extras_of(self, obs: SimpleNamespace) -> dict:
        return {}


def _install(monkeypatch: pytest.MonkeyPatch, test_context: SrTestContext,
             ) -> SimpleNamespace:
    """挂上对局容器,把开拓商店的读法换成「四张商品卡」的读数;返回对局容器。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    panel = {'mode': 'slots', 'refresh_slot': None, 'showcase_card': None,
             'shop_cards': [{'kind': 'content', 'card': {'slot': 1, 'x': 600,
                                                          'name': '三月七',
                                                          'cost': 15}}]}
    monkeypatch.setattr(omod, 'read_trainshop_frame',
                        lambda _ctx, _screen: TrainShopFrameReading(
                            panel=panel, balance=20, pam_progress=None))
    return match


def test_observer_clears_other_screens_payloads_after_reporting(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """先读开拓商店(商品池写进去,是本屏的载荷,留着);顺手放一个别的屏的旧载荷;
    再读备战画面 → 两样都清空。历史图、没有对局上下文的那一次不清。"""
    match = _install(monkeypatch, test_context)
    shop_info = ScreenInfo({'screen_name': PIONEER_SHOP_SCREEN_NAME})
    prep_info = ScreenInfo({'screen_name': '货币战争-备战'})

    TrainShopObserver().observe(test_context, object(), shop_info)
    assert match.gs.train_shop_cards.value is not None, '本屏的载荷留着'
    match.gs.observe(match.gs.invest_env_opts, ['火药味'], sig=_SIG)

    with offline_frame():
        TrainShopObserver().observe(test_context, object(), prep_info)
    assert match.gs.train_shop_cards.value is not None, '历史图不清场'
    assert match.gs.invest_env_opts.value == ['火药味']

    _PrepProbe().observe(test_context, object(), prep_info)
    assert match.gs.train_shop_cards.value is None, '读到别的画面:上一屏的商品池清掉'
    assert match.gs.invest_env_opts.value is None

    TrainShopObserver().observe(test_context, object(), shop_info)
    assert match.gs.train_shop_cards.value is not None
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _PrepProbe().observe(test_context, object(), prep_info)
    assert match.gs.train_shop_cards.value is not None, '没有对局上下文不清场'
