"""专家邀请函弹窗画面的观察函数与画面观察器测试(镜像 cw_screen_expert_invite_observer.py)。

锁的设计约定:

- ``observe_expert_invite_screen``:认一遍只做一次;写进状态容器的 = 四字段载荷(四卡羁绊 /
  阵容羁绊计数 / 四卡点击点 / 现金点)同门一并写;
- 阵容羁绊计数(board)取自状态容器按上阵行现算,不读画面;没有对局上下文 = 空表;
- 卡区或现金区没建档:状态容器一步不写,交回失败;
- 观察器调它一次,给 agent 的结果取自同一份读数;没写状态的那一帧回执带原因,读数照样给;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_expert_invite_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    DeployedView,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.obs.cw_expert_invite_obs import (
    ExpertInviteFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_expert_invite_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_expert_invite_observer import (
    AREAS_UNARCHIVED_REASON,
    ExpertInviteObserver,
    expert_invite_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

_OBS_SIG = ChannelSig(family='obs', actor='test', mode='read')


def _reading(**overrides) -> ExpertInviteFrameReading:
    """一份邀请函读数(四卡羁绊 + 坐标齐全);``overrides`` 换掉其中几项。"""
    values = {'card_bonds': [None, '星核猎手', '星核猎手', '能量'],
              'card_points': [(492, 272), (761, 272), (1030, 272), (1299, 272)],
              'cash_point': (1563, 272)}
    values.update(overrides)
    return ExpertInviteFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
           deployed: DeployedView | None = None) -> SimpleNamespace:
    """上下文挂一个对局容器;给了上阵行就写进状态容器(board 由它现算)。"""
    session = SimpleNamespace()
    gs = game_state_of(session)
    if deployed is not None:
        gs.observe(gs.deployed, deployed, sig=_OBS_SIG)
    match = SimpleNamespace(session=session, gs=gs)
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def test_observe_reads_frame_once_and_board_comes_from_state(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;阵容羁绊计数取自状态容器(按上阵行现算,不读画面),
    与四卡读数同门一并写进状态容器。"""
    match = _match(test_context, monkeypatch,
                   DeployedView(front_slots=[Unit(char_id='云璃', star=1), None, None, None],
                                back_slots=[]))
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_expert_invite_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())

    obs = omod.observe_expert_invite_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.areas_missing is False and obs.expert_invite is not None
    assert obs.board == dict(match.gs.board.value) and obs.board['仙舟舰队'] == 1
    payload = match.gs.expert_invite.value
    assert list(payload.card_bonds) == [None, '星核猎手', '星核猎手', '能量']
    assert dict(payload.board) == obs.board
    assert list(payload.card_points) == [(492, 272), (761, 272), (1030, 272), (1299, 272)]
    assert tuple(payload.cash_point) == (1563, 272)


def test_missing_areas_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """卡区或现金区没建档:状态容器一步不动;回执「没写」带原因,读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_expert_invite_frame',
                        lambda ctx, screen: _reading(card_points=None))
    before = match.gs.expert_invite.value

    obs = omod.observe_expert_invite_screen(test_context, object(), session=match.session)
    receipt = ExpertInviteObserver().observe(test_context, object(), None)

    assert obs.areas_missing is True and obs.expert_invite is None
    assert match.gs.expert_invite.value is before
    assert receipt['written'] is False and receipt['reason'] == AREAS_UNARCHIVED_REASON


def test_board_is_empty_without_match_context(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文:不写状态;阵容羁绊计数不返回给 agent(bot 那一份照旧给空表);
    给 agent 的读数照样有,键集和字段说明一致。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_expert_invite_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_expert_invite_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    obs = omod.observe_expert_invite_screen(test_context, object(), session=None)
    receipt = ExpertInviteObserver().observe(test_context, object(), None)

    assert obs.board == {}
    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['extras'] == expert_invite_extras_of(obs)
    assert set(receipt['extras']) == set(ExpertInviteObserver.extras_doc)


def test_observer_on_historical_image_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写,board 不返回给 agent(bot 那一份照旧,旧图不属于正在跑的那一局)。"""
    match = _match(test_context, monkeypatch,
                   DeployedView(front_slots=[Unit(char_id='云璃', star=1), None, None, None],
                                back_slots=[]))
    monkeypatch.setattr(omod, 'read_expert_invite_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_expert_invite_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))

    with offline_frame():
        receipt = ExpertInviteObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert 'board' not in receipt['extras']
    assert match.gs.expert_invite.value is None
