"""选择伙伴画面的观察函数与画面观察器测试(镜像 cw_screen_partner_observer.py)。

锁的设计约定:

- ``observe_partner_screen``:认一遍只做一次;候选写 ``partner_opts``;点击点和「未选中提示」随读数一并交回;
- 候选读缺 → 不写,载荷照样交回(选项为空——画面 op 靠它显式失败、不盲点);
- 给 agent 的结果:每张候选 {idx, char_id, label},点击点与候选同序等长,提示在不在场;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法打桩(读法自己的用例在 ``obs/test_cw_partner_obs.py``);提示判定和点击点用真画面档 + 真归档帧。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_partner_obs import (
    PARTNER_SCREEN,
    PartnerFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_partner_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_partner_observer import (
    OPTIONS_UNREAD_REASON,
    PARTNER_EXTRAS_DOC,
    PartnerObserver,
)
from sr_od.context.frame_source import offline_frame

_FRAME: tuple[str, str] = (PARTNER_SCREEN, '伙伴遮罩-备战透出')
#: 归档帧上的读数:一张候选「护盾」,角色没认出来回落标签。
_READING = PartnerFrameReading(candidates=[('护盾', 1008, 376)], char_ids=['护盾'])
_EXTRAS = {
    'options': [{'idx': 0, 'char_id': '护盾', 'label': '护盾'}],
    'option_points': [(1008, 302)],
    'unselected_hint': True,
}


def _frame(test_context: SrTestContext):
    if not test_context.has_screen(*_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_FRAME[0]}/{_FRAME[1]}.webp')
    return test_context.load_screen(*_FRAME)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def test_observe_reads_frame_once_and_writes_candidates(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;候选写 ``partner_opts``;给 agent 的结果取自同一份读数,
    点击点 = (标签中心 x, 卡区带中心 y),提示在场 = true(归档帧上确认钮是灰的)。"""
    match = _match(test_context, monkeypatch)
    frame = _frame(test_context)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_partner_frame',
                        lambda ctx, screen: reads.append(screen) or _READING)

    obs = omod.observe_partner_screen(test_context, frame, session=match.session)
    assert len(reads) == 1
    receipt = PartnerObserver().observe(test_context, frame, None)

    assert len(reads) == 2, '观察器调的是同一个底层函数,一次调用只认一遍'
    assert [(o.idx, o.char_id) for o in match.gs.partner_opts.value] == [(0, '护盾')]
    assert obs.options_unread is False and obs.unselected_hint is True
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['extras'] == _EXTRAS
    assert set(receipt['extras']) == set(PARTNER_EXTRAS_DOC)


def test_options_unread_writes_nothing_but_payload_kept(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """候选读缺:状态容器一步不动,回执「没写」带原因;载荷照样交回(选项为空),读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    frame = _frame(test_context)
    monkeypatch.setattr(omod, 'read_partner_frame', lambda ctx, screen: PartnerFrameReading())
    monkeypatch.setattr(omod, 'report_screen_partner_obs',
                        lambda gs, obs: pytest.fail('候选读缺的帧不该写状态'))

    obs = omod.observe_partner_screen(test_context, frame, session=match.session)
    receipt = PartnerObserver().observe(test_context, frame, None)

    assert obs.options_unread is True and obs.partner is not None and obs.partner.options == []
    assert match.gs.partner_opts.value is None
    assert receipt['written'] is False and receipt['reason'] == OPTIONS_UNREAD_REASON
    assert receipt['extras'] == {'options': [], 'option_points': [], 'unselected_hint': True}


def test_without_match_context_or_on_historical_image_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不写;读数照样有。"""
    frame = _frame(test_context)
    monkeypatch.setattr(omod, 'read_partner_frame', lambda ctx, screen: _READING)
    monkeypatch.setattr(omod, 'report_screen_partner_obs',
                        lambda gs, obs: pytest.fail('不该写状态'))

    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    no_match = PartnerObserver().observe(test_context, frame, None)
    match = _match(test_context, monkeypatch)
    with offline_frame():
        historical = PartnerObserver().observe(test_context, frame, None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert historical['extras'] == no_match['extras'] == _EXTRAS
    assert match.gs.partner_opts.value is None
