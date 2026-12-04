"""专家邀请函选卡动作 op 测试(``CwActionPickExpertInviteOp``)。

契约出处 = skills/sr-od-dev-currency-war/references/flow/action-op.md §1、
details/action-ops.md §3.2(已有坐标字段的屏:``slot`` 1–4 读 ``expert_invite.card_points[slot - 1]``,
``slot == 0``〔现金为王〕读 ``cash_point``,两个分支都读对局状态)与 §3.5(读状态的屏:实机路径
坐标没读到 = 对局状态没就绪 → 带原因失败、零点击)。点选即定,没有确认步。通用契约在
``test_action_registry`` 的选择族参数化用例里,本文件只锁:字典参数经 ``coerce_params`` 构造后
执行、卡片区与现金为王两个分支的落点、回执名字、坐标没读到。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    ExpertInvitePayload,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickExpertInviteParam,
)
from sr_od.application.currency_war.operations.cw_op import (
    cw_pick_expert_invite_action as mod,
)
from sr_od.backend.operation_registry import coerce_params

_OBS = ChannelSig(family='obs', actor='test')
_CARD_POINTS = [(100, 200), (300, 400), (500, 600), (700, 800)]
_CASH_POINT = (50, 60)


def _attach(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, *,
            card_points=tuple(_CARD_POINTS),
            cash_point=_CASH_POINT) -> tuple[CwFixtureController, object]:
    """挂记录控制器与带状态容器的对局对象,预置四张候选卡的羁绊与坐标、现金为王的坐标。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    gs = game_state_of(session)
    gs.observe(gs.expert_invite, ExpertInvitePayload(
        card_bonds=['仙舟', '记忆', None, '丰饶'], board={'仙舟': 2},
        card_points=card_points, cash_point=cash_point), sig=_OBS)
    return ctrl, gs


def _click_xy(ctrl: CwFixtureController) -> list[tuple[int, int]]:
    return [(p.x, p.y) for p in ctrl.recorded_clicks]


def test_dict_param_clicks_card_point_and_notes_bond_name(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """字典参数经 ``coerce_params`` 构造成参数类 → 点第 2 张卡(落点 = 状态里的第 2 个卡位
    坐标);回执 ``detail`` 带这张卡的羁绊原文。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    param = coerce_params(mod.CwActionPickExpertInviteOp,
                          {'param': {'slot': 2}})['param']
    assert type(param) is CwActionPickExpertInviteParam
    op = mod.CwActionPickExpertInviteOp(test_context, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert _click_xy(ctrl) == [_CARD_POINTS[1]], ctrl.recorded_clicks
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['detail'] == 'slot=2 name=记忆', receipts


def test_cash_slot_clicks_cash_point(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """``slot == 0`` = 现金为王:点的是现金为王区(落点 = ``cash_point``),不碰四张候选卡;
    回执名字写「现金为王」。"""
    ctrl, gs = _attach(test_context, monkeypatch)
    op = mod.CwActionPickExpertInviteOp(
        test_context, CwActionPickExpertInviteParam(slot=0))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert _click_xy(ctrl) == [_CASH_POINT], ctrl.recorded_clicks
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['detail'] == 'slot=0 name=现金为王', receipts


@pytest.mark.parametrize(('label', 'slot', 'kwargs'), [
    ('card_points_unread', 2, {'card_points': None}),
    ('cash_point_unread', 0, {'cash_point': None}),
], ids=['card_points_unread', 'cash_point_unread'])
def test_point_unread_live_fails_before_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        label: str, slot: int, kwargs: dict) -> None:
    """实机路径该分支的坐标没读到(卡位坐标域缺席 / 现金为王坐标缺席):带原因失败、
    零点击、零回执——不按别的坐标盲点。"""
    ctrl, gs = _attach(test_context, monkeypatch, **kwargs)
    op = mod.CwActionPickExpertInviteOp(
        test_context, CwActionPickExpertInviteParam(slot=slot))

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success, f'{label} {result.status!r}'
    assert '坐标未就绪' in (result.status or ''), result.status
    assert ctrl.recorded_clicks == [] and ctrl.recorded_mouse_moves == []
    assert list(gs.receipts.value or []) == []
