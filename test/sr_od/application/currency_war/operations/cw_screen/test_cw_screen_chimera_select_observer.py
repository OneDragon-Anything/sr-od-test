"""奇兽花园选择画面的底层观察函数与画面观察器测试(文件镜像 src cw_screen_chimera_select_observer.py)。

锁的设计约定:
- 底层函数认一遍后上报:写后 ``gs.chimera_opts[i].xy`` 与给 agent 的 ``candidates[i]`` 的 cx/cy 同值(两面同集);
- 历史图(离线帧)只读不写;候选空不写 opts(其余三字段照写);
- 离屏后四字段皆 None(路由点陈旧清点按 _PAYLOAD_DOMAINS 走一遍);
- 给 agent 的结果键集 = panel_kind / title / candidates / selected / refresh_left。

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
from sr_od.application.currency_war.operations.cw_loop import CwLoop
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_chimera_select_observer as mod,
)
from sr_od.context.frame_source import offline_frame

_OBS: dict[str, mod.ChimeraSelectObservation] = {}

#: 测试侧写入签名(通道合法即可)。
_SIG = ChannelSig(family='logic_action', actor='test', mode='compute')


def _ctx_with_gs(test_context: SrTestContext, gs: GameState,
                 monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_context, 'cw_match', SimpleNamespace(gs=gs, session=object()))


def _observe(test_context: SrTestContext, gs: GameState, state: str) -> mod.ChimeraSelectObservation:
    key = f'{id(gs)}-{state}'
    if key in _OBS:
        return _OBS[key]
    if not test_context.has_screen(mod.CHIMERA_SELECT_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{mod.CHIMERA_SELECT_SCREEN}/{state}.webp')
    _OBS[key] = mod.observe_chimera_select_screen(
        test_context, test_context.load_screen(mod.CHIMERA_SELECT_SCREEN, state),
        session=test_context.cw_match.session)
    return _OBS[key]


def test_report_writes_and_two_sides_agree(test_context: SrTestContext,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """招聘面板帧上报后:四字段写入;状态容器的候选坐标与给 agent 的 candidates 同值。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    _ctx_with_gs(test_context, gs, monkeypatch)
    obs = _observe(test_context, gs, '5档-可刷新')
    assert gs.chimera_panel_kind.value == 'recruit'
    assert gs.chimera_selected.value is False
    assert gs.chimera_refresh_left.value == 1
    opts = gs.chimera_opts.value
    assert [o.name for o in opts] == ['咕噜鱼儿', '努努斯', '胶糖巻']
    extras = mod.ChimeraSelectObserver().extras_of(obs)
    assert set(extras) == {'panel_kind', 'title', 'candidates', 'selected', 'refresh_left'}
    assert set(mod.CHIMERA_SELECT_EXTRAS_DOC) == set(extras), '字段说明键集应与结果键集一致'
    for i, cand in enumerate(extras['candidates']):
        assert cand['slot'] == i + 1
        assert (cand['cx'], cand['cy']) == opts[i].xy, '状态容器与给 agent 的坐标应同值'


def test_history_frame_reads_but_never_writes(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """历史图(离线帧):读数照出,四字段一步不写。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    _ctx_with_gs(test_context, gs, monkeypatch)
    with offline_frame():
        obs = mod.observe_chimera_select_screen(
            test_context, test_context.load_screen(mod.CHIMERA_SELECT_SCREEN, '道具面板-奇巧零食'),
            session=test_context.cw_match.session)
    assert obs.payload.panel_kind == 'item'
    assert [c.name for c in obs.reading.candidates] == ['努努斯', '咕噜鱼儿']
    assert gs.chimera_opts.value is None and gs.chimera_panel_kind.value is None
    assert gs.chimera_selected.value is None and gs.chimera_refresh_left.value is None


def test_empty_candidates_skip_opts_and_route_clear(test_context: SrTestContext,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """候选空不写 opts(面板类型照写);离屏后四字段皆 None。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    _ctx_with_gs(test_context, gs, monkeypatch)
    empty = mod.ChimeraSelectFrameReading(title='奇兽花园', is_recruit=True)
    monkeypatch.setattr(mod, 'read_chimera_select_frame', lambda ctx, screen: empty)
    obs = mod.observe_chimera_select_screen(
        test_context, test_context.load_screen(mod.CHIMERA_SELECT_SCREEN, '3档-未选择'),
        session=test_context.cw_match.session)
    assert gs.chimera_opts.value is None, '候选空不应写 opts'
    assert gs.chimera_panel_kind.value == 'recruit'
    assert mod.ChimeraSelectObserver().unwritten_reason(obs) == mod.CANDIDATES_UNREAD_REASON

    monkeypatch.setattr(mod, 'read_chimera_select_frame', lambda ctx, screen: empty)
    gs.write_logic(gs.chimera_refresh_left, 1, produced_by='test',
                   sig=_SIG)
    gs.write_logic(gs.chimera_selected, True, produced_by='test',
                   sig=_SIG)
    loop = CwLoop.__new__(CwLoop)
    loop.ctx = test_context
    loop._route_clear_stale_payloads('货币战争-备战')
    for name in ('chimera_opts', 'chimera_panel_kind', 'chimera_refresh_left', 'chimera_selected'):
        assert getattr(gs, name).value is None, f'{name} 离屏后应为 None'

def test_extras_nulls_when_unread_and_effect_by_panel() -> None:
    """空值两态(同一份读数载体,读数对象不动,agent 读的按新口径):
    两种面板都认不出(标题和候选一样都没读到)panel_kind 是 null;标题、候选没读到是 null;
    招聘卡的效果没读到是 null,道具卡的 effect 恒空串是规则值。"""
    from sr_od.application.currency_war.obs.cw_chimera_select_obs import ChimeraCandidate

    reading = mod.ChimeraSelectFrameReading()
    data = mod.chimera_select_extras_of(reading)
    assert data['panel_kind'] is None and data['title'] is None and data['candidates'] is None
    assert reading.title == '' and reading.candidates == [], '读数载体不动'

    card = ChimeraCandidate(name='努努斯', effect='', xy=(960, 620))
    recruit = mod.ChimeraSelectFrameReading(title='奇兽花园', is_recruit=True, candidates=[card])
    item = mod.ChimeraSelectFrameReading(title='奇兽饲料', is_recruit=False, candidates=[card])
    assert mod.chimera_select_extras_of(recruit)['candidates'][0]['effect'] is None
    assert mod.chimera_select_extras_of(item)['candidates'][0]['effect'] == ''
    assert mod.chimera_select_extras_of(item)['panel_kind'] == 'item'
