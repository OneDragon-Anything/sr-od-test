"""策划事件画面的观察函数与画面观察器测试(镜像 cw_screen_yinlang_observer.py)。

锁的设计约定:

- ``observe_planner_screen``:认一遍只做一次;两卡文字写 ``planner_opts``(没读到字的卡照样写空串);
  点卡身的点随读数一并交回;
- 卡区域没建档 → 不写,载荷为 None,回执「没写」带原因;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法打桩(读法自己的用例在 ``obs/test_cw_planner_obs.py``),点击点用真画面档。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_events import PlannerOption
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_planner_obs import PlannerFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_yinlang_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_yinlang_observer import (
    CARDS_UNARCHIVED_REASON,
    PLANNER_EXTRAS_DOC,
    PlannerObserver,
)
from sr_od.context.frame_source import offline_frame

_UPGRADE = '提升费用至4费，变为1星银狼LV.999。 银狼LV.999'
_READING = PlannerFrameReading(
    options=[PlannerOption(slot=1, text='敌人有概率变成扑满。 扑满病毒'),
             PlannerOption(slot=2, text=_UPGRADE)])
_MISSING = PlannerFrameReading(missing_area='骇入选项-右卡')


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _stub_reading(monkeypatch: pytest.MonkeyPatch, reading: PlannerFrameReading) -> list:
    reads: list = []
    monkeypatch.setattr(omod, 'read_planner_frame',
                        lambda ctx, screen: reads.append(screen) or reading)
    return reads


def test_observe_reads_frame_once_and_writes_both_cards(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;两卡文字写 ``planner_opts``;给 agent 的结果取自同一份读数,
    点击点 = (795,375) / (1305,375)。"""
    match = _match(test_context, monkeypatch)
    reads = _stub_reading(monkeypatch, _READING)

    obs = omod.observe_planner_screen(test_context, object(), session=match.session)
    assert len(reads) == 1 and obs.cards_missing is False
    receipt = PlannerObserver().observe(test_context, object(), None)

    assert len(reads) == 2, '观察器调的是同一个底层函数,一次调用只认一遍'
    assert [o.text for o in match.gs.planner_opts.value] == [_READING.options[0].text, _UPGRADE]
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['extras'] == {
        'options': [{'slot': 1, 'text': '敌人有概率变成扑满。 扑满病毒', 'cx': 795, 'cy': 375},
                    {'slot': 2, 'text': _UPGRADE, 'cx': 1305, 'cy': 375}],
    }
    assert set(receipt['extras']) == set(PLANNER_EXTRAS_DOC)


def test_cards_unarchived_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有卡区域没建档:状态容器一步不动,回执「没写」带原因;点击点里缺的那张是 None。"""
    match = _match(test_context, monkeypatch)
    _stub_reading(monkeypatch, _MISSING)
    monkeypatch.setattr(omod, 'report_screen_planner_obs',
                        lambda gs, obs: pytest.fail('卡区域没建档的帧不该写状态'))
    import sr_od.application.currency_war.obs.cw_planner_obs as pmod

    real = pmod._area_rect
    monkeypatch.setattr(pmod, '_area_rect',
                        lambda ctx, name, screen_name=None: None if name == '骇入选项-右卡'
                        else real(ctx, name, screen_name))

    obs = omod.observe_planner_screen(test_context, object(), session=match.session)
    receipt = PlannerObserver().observe(test_context, object(), None)

    assert obs.cards_missing is True and obs.planner is None
    assert match.gs.planner_opts.value is None
    assert receipt['written'] is False and receipt['reason'] == CARDS_UNARCHIVED_REASON
    assert receipt['extras'] == {'options': None}, '一张卡都没读到是 null,不是空列表'


def test_without_match_context_or_on_historical_image_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不写;读数照样有。"""
    _stub_reading(monkeypatch, _READING)
    monkeypatch.setattr(omod, 'report_screen_planner_obs',
                        lambda gs, obs: pytest.fail('不该写状态'))

    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    no_match = PlannerObserver().observe(test_context, object(), None)
    match = _match(test_context, monkeypatch)
    with offline_frame():
        historical = PlannerObserver().observe(test_context, object(), None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert historical['extras'] == no_match['extras']
    assert [(o['cx'], o['cy']) for o in historical['extras']['options']] == [(795, 375), (1305, 375)]
    assert match.gs.planner_opts.value is None
