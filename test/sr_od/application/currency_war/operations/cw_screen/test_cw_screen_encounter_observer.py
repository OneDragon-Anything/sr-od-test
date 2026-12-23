"""遭遇节点画面的观察函数与画面观察器测试(镜像 cw_screen_encounter_observer.py)。

锁的设计约定:

- ``observe_encounter_screen``:认一遍只做一次;候选与「剩余次数」同门一并写进状态容器;
  候选读缺 → 状态容器一步不写,载荷照样交回(选项为空——画面 op 靠它走零点击结束);
- 「剩余次数」读缺:候选照写,``encounter_refresh_left`` 不动;
- 给 agent 的结果:卡片点击点 = 建档区域中心(与候选同序等长),刷新点 = 文字中心左移固定偏移;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_node_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_events import EncounterOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.obs.cw_node_obs import EncounterFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_encounter_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_encounter_observer import (
    ENCOUNTER_EXTRAS_DOC,
    OPTIONS_UNREAD_REASON,
    EncounterObserver,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 归档帧上的读数:两张卡 + 剩余 1 次。
_READING = EncounterFrameReading(
    options=[EncounterOption(slot=1, difficulty=1, rewards=['金币']),
             EncounterOption(slot=2, difficulty=2, rewards=['员工投影仪'])],
    refresh_left=1,
    refresh_point=(771, 897),
)
_EXTRAS = {
    'options': [{'slot': 1, 'difficulty': 1, 'rewards': ['金币'], 'cx': 622, 'cy': 530},
                {'slot': 2, 'difficulty': 2, 'rewards': ['员工投影仪'], 'cx': 1257, 'cy': 530}],
    'refresh_left': 1,
    'refresh_point': (671, 897),
}


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def test_observe_reads_frame_once_and_writes_both_domains(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;候选写 ``encounter``、剩余次数写 ``encounter_refresh_left``;
    给 agent 的结果取自同一份读数,点击点 = 建档区域中心、刷新点 = 文字中心左移 100。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_encounter_frame',
                        lambda ctx, screen: reads.append(screen) or _READING)

    obs = omod.observe_encounter_screen(test_context, object(), session=match.session)
    assert len(reads) == 1 and obs.options_unread is False
    receipt = EncounterObserver().observe(test_context, object(), None)

    assert len(reads) == 2, '观察器调的是同一个底层函数,一次调用只认一遍'
    assert [(o.slot, o.difficulty, list(o.rewards)) for o in match.gs.encounter.value.options] == [
        (1, 1, ['金币']), (2, 2, ['员工投影仪'])]
    assert match.gs.encounter_refresh_left.value == 1
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['extras'] == _EXTRAS
    assert set(receipt['extras']) == set(ENCOUNTER_EXTRAS_DOC)


def test_difficulty_unread_gives_agent_none_but_state_keeps_one(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """标题数字没读出的卡(集合里的序号):给 agent 的那一格 difficulty 是 None;
    写进对局状态的候选里难度还是 1(bot 用的保守值)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_encounter_frame', lambda ctx, screen: EncounterFrameReading(
        options=_READING.options, difficulty_unread=frozenset({1}),
        refresh_left=1, refresh_point=_READING.refresh_point))

    omod.observe_encounter_screen(test_context, object(), session=match.session)
    receipt = EncounterObserver().observe(test_context, object(), None)

    assert receipt['extras']['options'][0]['difficulty'] is None
    assert receipt['extras']['options'][1]['difficulty'] == 2, '读到了数字的照给'
    assert [(o.slot, o.difficulty) for o in match.gs.encounter.value.options] == [(1, 1), (2, 2)]


def test_refresh_count_unread_keeps_old_value(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """「剩余次数」没读到:候选照写,``encounter_refresh_left`` 保持原值不动;这一帧算写了。"""
    match = _match(test_context, monkeypatch)
    match.gs.write_logic(match.gs.encounter_refresh_left, 3,
                         produced_by='test', sig=ChannelSig(family='logic_action', actor='test',
                                                            mode='compute'))
    monkeypatch.setattr(omod, 'read_encounter_frame', lambda ctx, screen: EncounterFrameReading(
        options=_READING.options, refresh_left=None, refresh_point=None))

    obs = omod.observe_encounter_screen(test_context, object(), session=match.session)
    receipt = EncounterObserver().observe(test_context, object(), None)

    assert len(match.gs.encounter.value.options) == 2
    assert match.gs.encounter_refresh_left.value == 3
    assert receipt['written'] is True
    assert receipt['extras']['refresh_left'] is None and receipt['extras']['refresh_point'] is None
    assert obs.options_unread is False


def test_options_unread_writes_nothing_but_payload_kept(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """候选读缺:状态容器一步不动,回执「没写」带原因;载荷照样交回(选项为空),读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_encounter_frame', lambda ctx, screen: EncounterFrameReading())
    monkeypatch.setattr(omod, 'report_screen_encounter_obs',
                        lambda gs, obs: pytest.fail('候选读缺的帧不该写状态'))

    obs = omod.observe_encounter_screen(test_context, object(), session=match.session)
    receipt = EncounterObserver().observe(test_context, object(), None)

    assert obs.options_unread is True and obs.encounter is not None and obs.encounter.options == []
    assert match.gs.encounter.value is None
    assert receipt['written'] is False and receipt['reason'] == OPTIONS_UNREAD_REASON
    assert receipt['extras']['options'] is None, '一张候选卡都没读到是 null,不是空列表'


def test_without_match_context_or_on_historical_image_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不写;读数照样有。"""
    monkeypatch.setattr(omod, 'read_encounter_frame', lambda ctx, screen: _READING)
    monkeypatch.setattr(omod, 'report_screen_encounter_obs',
                        lambda gs, obs: pytest.fail('不该写状态'))

    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    no_match = EncounterObserver().observe(test_context, object(), None)
    match = _match(test_context, monkeypatch)
    with offline_frame():
        historical = EncounterObserver().observe(test_context, object(), None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert historical['extras'] == no_match['extras'] == _EXTRAS
    assert match.gs.encounter.value is None
