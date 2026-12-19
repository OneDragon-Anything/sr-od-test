"""机心巧匠改装弹窗的底层观察函数与画面观察器测试(文件镜像
src cw_screen_machinist_module_observer.py)。

锁的设计约定:
- 底层函数认一遍后上报:写后 ``gs.machinist_module_opts[i].xy`` 与给 agent 的
  ``candidates[i]`` 的 cx/cy 同值(两面同集);``selected_slot`` 一致(1 基);
- 历史图(离线帧)只读不写;候选空不写 opts/selected_slot 但 ready 照写;
- 离屏后三字段皆 None(路由点陈旧清点按 _PAYLOAD_DOMAINS 走一遍);
- 给 agent 的结果键集 = candidates / ready / selected_slot / detail_count /
  border_orphan。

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
from sr_od.application.currency_war.obs.cw_machinist_module_obs import (
    MACHINIST_MODULE_SCREEN,
    MachinistModuleFrameReading,
)
from sr_od.application.currency_war.operations.cw_loop import CwLoop
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_machinist_module_observer as mod,
)
from sr_od.context.frame_source import offline_frame

_OBS: dict[str, mod.MachinistModuleObservation] = {}

#: 测试侧写入签名(通道合法即可)。
_SIG = ChannelSig(family='logic_action', actor='test', mode='compute')


def _ctx_with_gs(test_context: SrTestContext, gs: GameState,
                 monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_context, 'cw_match', SimpleNamespace(gs=gs, session=object()))


def _observe(test_context: SrTestContext, gs: GameState,
             state: str) -> mod.MachinistModuleObservation:
    key = f'{id(gs)}-{state}'
    if key in _OBS:
        return _OBS[key]
    if not test_context.has_screen(MACHINIST_MODULE_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{MACHINIST_MODULE_SCREEN}/{state}.webp')
    _OBS[key] = mod.observe_machinist_module_screen(
        test_context, test_context.load_screen(MACHINIST_MODULE_SCREEN, state),
        session=test_context.cw_match.session)
    return _OBS[key]


def test_report_writes_and_two_sides_agree(test_context: SrTestContext,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """已选帧上报后:三字段写入;状态容器候选坐标与给 agent 的 candidates 同值
    (两面同集);selected_slot(1 基)与 extras 一致。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    _ctx_with_gs(test_context, gs, monkeypatch)
    obs = _observe(test_context, gs, '四卡-卡1已选')
    opts = gs.machinist_module_opts.value
    assert [o.name for o in opts] == ['精英杀手', '导弹模组', '响指模组', '战备升级']
    assert gs.machinist_module_selected_slot.value == 1
    assert gs.machinist_module_ready.value is True
    extras = mod.MachinistModuleObserver().extras_of(obs)
    assert set(extras) == {'candidates', 'ready', 'selected_slot', 'detail_count',
                           'border_orphan'}
    assert set(mod.MACHINIST_MODULE_EXTRAS_DOC) == set(extras), \
        '字段说明键集应与结果键集一致'
    for i, cand in enumerate(extras['candidates']):
        assert cand['slot'] == i + 1
        assert (cand['cx'], cand['cy']) == opts[i].xy, \
            '状态容器与给 agent 的坐标应同值'
        assert cand['cost'] == opts[i].cost
    assert extras['selected_slot'] == 1
    assert extras['detail_count'] == 4 and extras['border_orphan'] is False


def test_history_frame_reads_but_never_writes(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """历史图(离线帧):读数照出,三字段一步不写。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    _ctx_with_gs(test_context, gs, monkeypatch)
    with offline_frame():
        obs = mod.observe_machinist_module_screen(
            test_context,
            test_context.load_screen(MACHINIST_MODULE_SCREEN, '四卡-未选'),
            session=test_context.cw_match.session)
    assert len(obs.reading.candidates) == 4
    assert obs.reading.ready is False
    assert gs.machinist_module_opts.value is None
    assert gs.machinist_module_selected_slot.value is None
    assert gs.machinist_module_ready.value is None


def test_empty_candidates_skip_opts_but_write_ready(test_context: SrTestContext,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """候选空不写 opts/selected_slot(ready 照写);离屏后三字段皆 None。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    _ctx_with_gs(test_context, gs, monkeypatch)
    empty = MachinistModuleFrameReading(candidates=[], ready=True, detail_count=4)
    monkeypatch.setattr(mod, 'read_machinist_module_frame',
                        lambda ctx, screen: empty)
    obs = mod.observe_machinist_module_screen(
        test_context,
        test_context.load_screen(MACHINIST_MODULE_SCREEN, '三卡-商店展开'),
        session=test_context.cw_match.session)
    assert gs.machinist_module_opts.value is None, '候选空不应写 opts'
    assert gs.machinist_module_selected_slot.value is None, '候选空不应写 selected_slot'
    assert gs.machinist_module_ready.value is True, 'ready 与候选是否读到无关,照写'
    assert mod.MachinistModuleObserver().unwritten_reason(obs) == \
        mod.CANDIDATES_UNREAD_REASON

    loop = CwLoop.__new__(CwLoop)
    loop.ctx = test_context
    loop._route_clear_stale_payloads('货币战争-备战')
    for name in ('machinist_module_opts', 'machinist_module_selected_slot',
                 'machinist_module_ready'):
        assert getattr(gs, name).value is None, f'{name} 离屏后应为 None'

def test_extras_nulls_when_unread_and_desc_null() -> None:
    """空值两态(同一份读数载体,读数对象不动,agent 读的按新口径):
    候选一张都没读到 candidates 是 null,border_orphan 的检查没跑也是 null;
    候选卡的效果文字没读到是 null。"""
    from sr_od.application.currency_war.obs.cw_machinist_module_obs import MachinistModuleCandidate

    reading = mod.MachinistModuleFrameReading(border_orphan=False)
    data = mod.machinist_module_extras_of(reading)
    assert data['candidates'] is None and data['border_orphan'] is None

    with_card = mod.MachinistModuleFrameReading(
        candidates=[MachinistModuleCandidate(name='火药味', cx=100, cy=200, desc='')])
    got = mod.machinist_module_extras_of(with_card)['candidates']
    assert got[0]['desc'] is None
    assert with_card.candidates[0].desc == '', '读数载体不动'
