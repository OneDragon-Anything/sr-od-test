"""星徽秘典弹窗画面的观察函数与画面观察器测试(镜像 cw_screen_bookcard_observer.py)。

锁的设计约定:

- ``observe_bookcard_screen``:认一遍只做一次;写进状态容器的 = 四张卡的阵营名(规范名)+ 各卡点击点,
  同门同写、同序等长;
- 阵营名纠不回名单 / 星徽卡区域没建档:状态容器一步不写,交回失败;
- 一张卡都没读到:不写(候选空),但不算观察失败——交给画面 op 的决策出口守卫具名 fail;
- 观察器调它一次,给 agent 的结果取自同一份读数;没写状态的那一帧回执带原因,读数照样给;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_bookcard_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_bookcard_obs import (
    BookcardFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_bookcard_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_bookcard_observer import (
    CARDS_UNARCHIVED_REASON,
    CARDS_UNREAD_REASON,
    FACTIONS_UNLISTED_REASON,
    BookcardObserver,
    bookcard_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 一份四卡读数(全部在名单里;点击点与卡同序等长)。
_CARDS = [('仙舟舰队', 593), ('持续伤害', 882), ('梦境交织', 1173), ('能量', 1463)]
_POINTS = [(593, 248), (882, 248), (1173, 248), (1463, 248)]


def _reading(**overrides) -> BookcardFrameReading:
    """一份秘典读数(四卡全纠回);``overrides`` 换掉其中几项。"""
    values = {'raw_cards': list(_CARDS), 'cards': list(_CARDS), 'points': list(_POINTS)}
    values.update(overrides)
    return BookcardFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _state(gs) -> tuple:
    """状态容器里这一屏会写的两样(阵营名 + 点击点)。"""
    return (gs.star_tome_opts.value, gs.star_tome_opts_xy.value)


def test_observe_reads_frame_once_and_reports(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;状态容器里的阵营名与点击点都是这一次读到的,同序等长。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_bookcard_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())

    obs = omod.observe_bookcard_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.cards_unread is False and obs.factions_unlisted is False
    assert obs.cards_missing is False
    assert obs.bookcard is not None
    assert _state(match.gs) == ([c[0] for c in _CARDS], list(_POINTS))


def test_unlisted_faction_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """读到了卡、但有一张纠不回名单:状态容器一步不动;观察器的回执「没写」并带原因,
    读数照样给 agent(阵营名空表、点击点空表——标准化失败不与缺档混淆)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_bookcard_frame',
                        lambda ctx, screen: _reading(cards=[], points=[]))
    before = _state(match.gs)

    obs = omod.observe_bookcard_screen(test_context, object(), session=match.session)
    receipt = BookcardObserver().observe(test_context, object(), None)

    assert obs.factions_unlisted is True and obs.bookcard is None
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == FACTIONS_UNLISTED_REASON
    assert receipt['extras'] == {'options': []}


def test_missing_card_areas_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """星徽卡区域没建档(点击点产不出):名字照样读,但状态容器一步不动(名字与坐标同进退)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_bookcard_frame',
                        lambda ctx, screen: _reading(points=None))
    before = _state(match.gs)

    obs = omod.observe_bookcard_screen(test_context, object(), session=match.session)
    receipt = BookcardObserver().observe(test_context, object(), None)

    assert obs.cards_missing is True and obs.bookcard is None
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == CARDS_UNARCHIVED_REASON
    assert receipt['extras'] == {
        'options': [{'slot': i, 'text': c[0], 'cx': None, 'cy': None}
                    for i, c in enumerate(_CARDS, 1)],
    }


def test_no_cards_read_is_not_a_failure_for_the_op(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡都没读到:不写;但不算观察失败(画面 op 让它进决策节点,由那边「候选空」守卫拦)。
    观察器回执带「没读到」原因,agent 据此知道这帧没有可选项。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_bookcard_frame',
                        lambda ctx, screen: _reading(raw_cards=[], cards=[], points=[]))
    before = _state(match.gs)

    obs = omod.observe_bookcard_screen(test_context, object(), session=match.session)
    receipt = BookcardObserver().observe(test_context, object(), None)

    assert obs.cards_unread is True and obs.factions_unlisted is False
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == CARDS_UNREAD_REASON
    assert receipt['extras'] == {'options': []}


def test_unarchived_cards_outrank_unread_in_receipt_reason(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """空读 + 星徽卡缺档:回执报「缺档」不报「没读到」——缺档是持久配置态(每帧都缺),
    比这一帧恰好没读到卡更该先暴露;画面 op 侧同样走缺档失败(与迁移前分类一致)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_bookcard_frame',
                        lambda ctx, screen: _reading(raw_cards=[], cards=[], points=None))

    obs = omod.observe_bookcard_screen(test_context, object(), session=match.session)
    receipt = BookcardObserver().observe(test_context, object(), None)

    assert obs.cards_unread is True and obs.cards_missing is True
    assert receipt['reason'] == CARDS_UNARCHIVED_REASON


def test_observer_on_historical_image_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_bookcard_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_bookcard_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))
    before = _state(match.gs)

    with offline_frame():
        receipt = BookcardObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == bookcard_extras_of(_reading())
    assert _state(match.gs) == before


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数,
    键集和字段说明一致。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_bookcard_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_bookcard_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    receipt = BookcardObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['extras'] == bookcard_extras_of(_reading())
    assert set(receipt['extras']) == set(BookcardObserver.extras_doc)
