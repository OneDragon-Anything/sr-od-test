"""梦境交织共舞弹窗的底层观察函数与画面观察器测试(文件镜像 src cw_screen_dream_dance_observer.py)。

锁的设计约定:
- 底层函数认一遍后上报:写后 ``gs.dream_dance_opts[i].xy`` 与给 agent 的 ``candidates[i]``
  的 cx/cy 同值(两面同集);``selected_slots`` 与 opts 内 selected 项一致;
- 历史图(离线帧)只读不写;候选空不写 opts/selected_slots 但 ready 照写;
- 离屏后三字段皆 None(路由点陈旧清点按 _PAYLOAD_DOMAINS 走一遍);
- 给 agent 的结果键集 = candidates / ready / selected_slots / detail_count / orphan_marks。

真帧上的文字识别每张图只跑一次(模块级缓存)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
)
from sr_od.application.currency_war.obs.cw_dream_dance_obs import (
    DREAM_DANCE_SCREEN,
    DreamDanceFrameReading,
)
from sr_od.application.currency_war.operations.cw_loop import CwLoop
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_dream_dance_observer as mod,
)
from sr_od.context.frame_source import offline_frame

_OBS: dict[str, mod.DreamDanceObservation] = {}

#: 测试侧写入签名(通道合法即可)。
_SIG = ChannelSig(family='logic_action', actor='test', mode='compute')


def _ctx_with_gs(test_context: SrTestContext, gs: GameState,
                 monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_context, 'cw_match', SimpleNamespace(gs=gs, session=object()))


def _observe(test_context: SrTestContext, gs: GameState, state: str) -> mod.DreamDanceObservation:
    key = f'{id(gs)}-{state}'
    if key in _OBS:
        return _OBS[key]
    if not test_context.has_screen(DREAM_DANCE_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{DREAM_DANCE_SCREEN}/{state}.webp')
    _OBS[key] = mod.observe_dream_dance_screen(
        test_context, test_context.load_screen(DREAM_DANCE_SCREEN, state),
        session=test_context.cw_match.session)
    return _OBS[key]


def test_report_writes_and_two_sides_agree(test_context: SrTestContext,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """已选 1 帧上报后:三字段写入;状态容器候选坐标与给 agent 的 candidates 同值;
    selected_slots 与 opts 内 selected 项一致。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    _ctx_with_gs(test_context, gs, monkeypatch)
    obs = _observe(test_context, gs, 'selected1')
    opts = gs.dream_dance_opts.value
    assert [o.name for o in opts] == ['花火', '长夜月']
    assert gs.dream_dance_selected_slots.value == (1,)
    assert gs.dream_dance_ready.value is False
    extras = mod.DreamDanceObserver().extras_of(obs)
    assert set(extras) == {'candidates', 'ready', 'selected_slots', 'detail_count',
                           'orphan_marks'}
    assert set(mod.DREAM_DANCE_EXTRAS_DOC) == set(extras), '字段说明键集应与结果键集一致'
    for i, cand in enumerate(extras['candidates']):
        assert cand['slot'] == i + 1
        assert cand['selected'] == opts[i].selected
        assert (cand['cx'], cand['cy']) == opts[i].xy, '状态容器与给 agent 的坐标应同值'
    assert extras['selected_slots'] == [i + 1 for i, o in enumerate(opts) if o.selected]
    assert extras['detail_count'] == 2 and extras['orphan_marks'] == 0


def test_history_frame_reads_but_never_writes(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """历史图(离线帧):读数照出,三字段一步不写。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    _ctx_with_gs(test_context, gs, monkeypatch)
    with offline_frame():
        obs = mod.observe_dream_dance_screen(
            test_context, test_context.load_screen(DREAM_DANCE_SCREEN, 'selected2'),
            session=test_context.cw_match.session)
    assert [c.selected for c in obs.reading.candidates] == [True, True]
    assert obs.reading.ready is True
    assert gs.dream_dance_opts.value is None
    assert gs.dream_dance_selected_slots.value is None
    assert gs.dream_dance_ready.value is None


def test_empty_candidates_skip_opts_but_write_ready(test_context: SrTestContext,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """候选空不写 opts/selected_slots(ready 照写);离屏后三字段皆 None。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    _ctx_with_gs(test_context, gs, monkeypatch)
    empty = DreamDanceFrameReading(candidates=[], ready=True, detail_count=2)
    monkeypatch.setattr(mod, 'read_dream_dance_frame', lambda ctx, screen: empty)
    obs = mod.observe_dream_dance_screen(
        test_context, test_context.load_screen(DREAM_DANCE_SCREEN, 'initial'),
        session=test_context.cw_match.session)
    assert gs.dream_dance_opts.value is None, '候选空不应写 opts'
    assert gs.dream_dance_selected_slots.value is None, '候选空不应写 selected_slots'
    assert gs.dream_dance_ready.value is True, 'ready 与候选是否读到无关,照写'
    assert mod.DreamDanceObserver().unwritten_reason(obs) == mod.CANDIDATES_UNREAD_REASON

    loop = CwLoop.__new__(CwLoop)
    loop.ctx = test_context
    loop._route_clear_stale_payloads('货币战争-备战')
    for name in ('dream_dance_opts', 'dream_dance_selected_slots', 'dream_dance_ready'):
        assert getattr(gs, name).value is None, f'{name} 离屏后应为 None'

def test_extras_null_when_unread_and_kept_values() -> None:
    """空值两态(同一份读数载体,读数对象不动,agent 读的按新口径):
    候选一张都没读到是 null;ready 照给;selected_slots 的空列表照给(还没选舞伴是真值)。"""
    reading = mod.DreamDanceFrameReading(ready=True)
    data = mod.dream_dance_extras_of(reading)
    assert data['candidates'] is None
    assert data['ready'] is True and data['selected_slots'] == []
    assert reading.candidates == [], '读数载体不动'
