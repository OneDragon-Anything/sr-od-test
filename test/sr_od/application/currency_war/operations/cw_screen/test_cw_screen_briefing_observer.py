"""简报画面的观察函数与画面观察器测试(镜像 cw_screen_briefing_observer.py)。

锁的设计约定:

- ``observe_briefing_screen``:认一遍只做一次;写进状态容器的三样读数、登记进效果账本的词缀,
  都取自这一次的读数;词缀和给 agent 的结果都写纠名后的规范名;
- 读到首领名、但对不上名单,或词缀读到了名字、但有纠不回名单的:状态一步不写
  (状态容器、效果账本都不碰),交回失败;
- 观察器调它一次,给 agent 的结果取自同一份读数;对不上名单的那一帧回执「没写」并带原因,
  读数照样给(纠不回的词缀给原样名字);没有对局上下文时不写,回执原因写明,读数照样有;
- 传图片路径读的历史图:挂着对局上下文也不写(状态容器、效果账本都不碰),回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_briefing_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from one_dragon.base.geometry.point import Point
from sr_od.application.currency_war.kernel import cw_affix_effects
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_briefing_obs import BriefingFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_briefing_observer as bmod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_briefing_observer import (
    AFFIX_NAME_UNLISTED_REASON,
    BOSS_NAME_UNLISTED_REASON,
    BriefingObserver,
    briefing_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

_AFFIXES = [('忽快忽慢', Point(521, 982)), ('灼热轟炸', Point(755, 982))]
#: 原样名里「灼热轟炸」是文字识别读错的形态,规范名是纠回来的那一份——
#: 状态容器、效果账本、给 agent 的结果都吃纠后名。
_AFFIXES_CANONICAL = ['忽快忽慢', '灼热轰炸']
#: 名单里没有的首领名(归档帧「词缀红底徽章-侵蚀」上读到过)。
_UNLISTED_BOSS = '赤月狩猎集团'


def _reading(**overrides) -> BriefingFrameReading:
    """一份简报读数(三个首领里只留一个,够用);``overrides`` 换掉其中几项。"""
    values = {'affixes_pos': list(_AFFIXES), 'affixes_canonical': list(_AFFIXES_CANONICAL),
              'bosses': ['火花网络传媒'],
              'bosses_canonical': ['火花网络传媒'], 'enemy_difficulty': 51,
              'oddity_partner_name': '姬奇貓'}
    values.update(overrides)
    return BriefingFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支);登记词缀的入口换成记录桩。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    registered: list[list[str]] = []
    monkeypatch.setattr(cw_affix_effects, 'register_affixes_from_names',
                        lambda session, names: registered.append(list(names)) or [])
    match.registered = registered
    return match


def test_observe_reads_frame_once_and_reports(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;状态容器里的三样读数、登记进效果账本的词缀,都是这一次读到的。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(bmod, 'read_briefing_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())
    gs = match.gs

    obs = bmod.observe_briefing_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.boss_name_unlisted is False
    assert gs.enemy_affixes.value == ['忽快忽慢', '灼热轰炸']
    assert gs.plane_bosses.value == ['火花网络传媒']
    assert gs.enemy_difficulty.value == 51
    assert match.registered == [['忽快忽慢', '灼热轰炸']]


def test_unlisted_boss_name_writes_nothing(test_context: SrTestContext,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """首领读到了名字、但对不上名单:状态容器和效果账本一步不写;观察器的回执「没写」并带原因,
    读到的东西照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(bmod, 'read_briefing_frame',
                        lambda ctx, screen: _reading(bosses=[_UNLISTED_BOSS], bosses_canonical=None))
    before = (match.gs.enemy_affixes.value, match.gs.plane_bosses.value,
              match.gs.enemy_difficulty.value)

    obs = bmod.observe_briefing_screen(test_context, object(), session=match.session)
    receipt = BriefingObserver().observe(test_context, object(), None)

    assert obs.boss_name_unlisted is True and obs.briefing is None
    assert (match.gs.enemy_affixes.value, match.gs.plane_bosses.value,
            match.gs.enemy_difficulty.value) == before
    assert match.registered == []
    assert receipt['written'] is False and receipt['reason'] == BOSS_NAME_UNLISTED_REASON
    assert receipt['extras']['bosses'] == [_UNLISTED_BOSS]
    assert receipt['extras']['affixes'] == _AFFIXES_CANONICAL


def test_unlisted_affix_name_writes_nothing(test_context: SrTestContext,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """词缀读到了名字、但有纠不回名单的:状态容器和效果账本一步不写;观察器的回执
    「没写」并带原因;读到的东西照样给 agent,词缀给的是原样名字。"""
    match = _match(test_context, monkeypatch)
    raw = [('忽快忽慢', Point(521, 982)), ('根本没这个词缀', Point(755, 982))]
    monkeypatch.setattr(bmod, 'read_briefing_frame',
                        lambda ctx, screen: _reading(affixes_pos=raw, affixes_canonical=None))
    before = (match.gs.enemy_affixes.value, match.gs.plane_bosses.value,
              match.gs.enemy_difficulty.value)

    obs = bmod.observe_briefing_screen(test_context, object(), session=match.session)
    receipt = BriefingObserver().observe(test_context, object(), None)

    assert obs.affix_name_unlisted is True and obs.briefing is None
    assert (match.gs.enemy_affixes.value, match.gs.plane_bosses.value,
            match.gs.enemy_difficulty.value) == before
    assert match.registered == []
    assert receipt['written'] is False and receipt['reason'] == AFFIX_NAME_UNLISTED_REASON
    assert receipt['extras']['affixes'] == ['忽快忽慢', '根本没这个词缀']


def test_observer_on_historical_image_writes_nothing(test_context: SrTestContext,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(bmod, 'read_briefing_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(bmod, 'report_screen_briefing_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))
    before = (match.gs.enemy_affixes.value, match.gs.plane_bosses.value,
              match.gs.enemy_difficulty.value)

    with offline_frame():
        receipt = BriefingObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == briefing_extras_of(_reading())
    assert match.registered == []
    assert (match.gs.enemy_affixes.value, match.gs.plane_bosses.value,
            match.gs.enemy_difficulty.value) == before


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(bmod, 'read_briefing_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(bmod, 'report_screen_briefing_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    receipt = BriefingObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['extras'] == briefing_extras_of(_reading())
    assert set(receipt['extras']) == set(BriefingObserver.extras_doc)
def test_extras_null_when_unread_and_affixes_kept() -> None:
    """空值两态(同一份读数载体,读数对象不动,agent 读的按新口径):
    首领名、奇遇伙伴名没读到是 null——简报上这两样恒在,空值 = 这一帧没读到;
    词缀的空列表照给:可能是真的没有,或词缀名没读出来,分不开(契约见 BRIEFING_EXTRAS_DOC)。"""
    reading = BriefingFrameReading()
    data = briefing_extras_of(reading)
    assert data['bosses'] is None and data['oddity_partner_name'] is None
    assert data['affixes'] == []
    assert reading.bosses == [] and reading.oddity_partner_name == '', '读数载体不动'
