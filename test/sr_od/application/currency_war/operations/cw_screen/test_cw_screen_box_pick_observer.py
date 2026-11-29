"""武装箱选择画面的观察函数与画面观察器测试(镜像 cw_screen_box_pick_observer.py)。

锁的设计约定:

- ``observe_box_pick_screen``:认一遍只做一次;写进状态容器的 = 四张卡的装备名(规范名)+ 各卡点击点,
  同门同写、同序等长;
- 没读到卡 / 纠不回名单:状态容器一步不写,交回失败(选卡即终结不可逆,禁带病上报);
- 观察器调它一次,给 agent 的结果取自同一份读数;没写状态的那一帧回执带原因,读数照样给;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_box_pick_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_box_pick_obs import (
    BoxPickFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_box_pick_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_box_pick_observer import (
    CARDS_UNREAD_REASON,
    NAMES_UNLISTED_REASON,
    BoxPickObserver,
    box_pick_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 一份四卡读数(全部在名单里;点击点与卡同序等长)。
_CARDS = [('行星钻地弹', 591), ('生命之环', 883), ('电磁弹射器', 1173), ('很硬的甲', 1462)]
_POINTS = [(591, 290), (883, 290), (1173, 290), (1462, 290)]


def _reading(**overrides) -> BoxPickFrameReading:
    """一份武装箱读数(四卡全纠回);``overrides`` 换掉其中几项。"""
    values = {'raw_cards': list(_CARDS), 'cards': list(_CARDS), 'points': list(_POINTS)}
    values.update(overrides)
    return BoxPickFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _state(gs) -> tuple:
    """状态容器里这一屏会写的两样(装备名 + 点击点)。"""
    return (gs.box_card_names.value, gs.box_card_names_xy.value)


def test_observe_reads_frame_once_and_reports(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;状态容器里的装备名与点击点都是这一次读到的,同序等长。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_box_pick_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())

    obs = omod.observe_box_pick_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.cards_unread is False and obs.names_unlisted is False
    assert obs.box_pick is not None
    assert _state(match.gs) == ([c[0] for c in _CARDS], list(_POINTS))


def test_unlisted_name_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """读到了卡、但有一张纠不回名单:状态容器一步不动;观察器的回执「没写」并带原因,
    读数照样给 agent(装备名空表、点击点空表)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_box_pick_frame',
                        lambda ctx, screen: _reading(cards=[], points=[]))
    before = _state(match.gs)

    obs = omod.observe_box_pick_screen(test_context, object(), session=match.session)
    receipt = BoxPickObserver().observe(test_context, object(), None)

    assert obs.names_unlisted is True and obs.box_pick is None
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == NAMES_UNLISTED_REASON
    assert receipt['extras'] == {'card_names': [], 'points': []}


def test_unread_cards_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡都没读到(变体字型 / 动画帧):状态容器一步不动;回执带「没读到」原因。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_box_pick_frame',
                        lambda ctx, screen: _reading(raw_cards=[], cards=[], points=[]))
    before = _state(match.gs)

    obs = omod.observe_box_pick_screen(test_context, object(), session=match.session)
    receipt = BoxPickObserver().observe(test_context, object(), None)

    assert obs.cards_unread is True and obs.box_pick is None
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == CARDS_UNREAD_REASON


def test_observer_on_historical_image_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_box_pick_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_box_pick_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))
    before = _state(match.gs)

    with offline_frame():
        receipt = BoxPickObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == box_pick_extras_of(_reading())
    assert _state(match.gs) == before


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数,
    键集和字段说明一致。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_box_pick_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_box_pick_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    receipt = BoxPickObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['extras'] == box_pick_extras_of(_reading())
    assert set(receipt['extras']) == set(BoxPickObserver.extras_doc)
