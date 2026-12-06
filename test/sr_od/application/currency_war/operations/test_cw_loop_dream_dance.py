"""主循环接入(梦境交织共舞)测试:身份分发分支接线 + 备战访问中途弹窗在场的 bail 链。

锁的设计约定:
- 屏名在分发清单里,身份命中 → 派 ``CwScreenDreamInterweaveSelect``,journal 名「梦境交织共舞」,
  frame_tag ``overlay_dream_dance``;确认是推进型,不进清理型 journal 集;
- 备战访问中途弹窗弹出:``Obs(in_place)`` 的轻段重观察扫 overlay 注册表 decision 条目,
  弹窗帧上读到 bail 标签 ``dream_dance``(普通备战帧为 None)→ ``CwActionObsOp`` 抛
  ``CwObsOverlayBail`` 交回主循环(访问零点击交回;下一轮阶段一按身份派发本画面 op)。
"""
from __future__ import annotations

import functools
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_dispatch_tables import (
    CW_DISPATCH_SCREENS,
    FAIL_STREAK_NON_CLEARING_JOURNALS,
)
from sr_od.application.currency_war.kernel.cw_vocab import CwActionObsParam
from sr_od.application.currency_war.operations import cw_loop as cw_loop_module
from sr_od.application.currency_war.operations.cw_loop import CwLoop
from sr_od.application.currency_war.operations.cw_op.cw_obs_action import (
    CwActionObsOp,
    CwObsOverlayBail,
)

_SCREEN: str = '货币战争-备战-梦境交织共舞'
_POPUP_FRAMES: tuple[str, ...] = ('initial', 'selected2', '三卡形态')
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'shop_closed')


def test_identity_dispatch_contract(test_context: SrTestContext,
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """身份命中本画面 → 派 CwScreenDreamInterweaveSelect,journal 名「梦境交织共舞」;
    清单登记;overlay 注册表条目 decision ⇒ closable=False、priority 唯一;不进清理型集。"""
    from sr_od.application.currency_war.kernel.cw_overlay_registry import (
        OVERLAY_REGISTRY,
        SEMANTIC_DECISION,
    )
    from sr_od.application.currency_war.operations.cw_screen.cw_screen_dream_dance_select import (
        CwScreenDreamInterweaveSelect,
    )

    spec = next(s for s in OVERLAY_REGISTRY if s.screen_name == _SCREEN)
    assert spec.semantic == SEMANTIC_DECISION and spec.closable is False
    assert spec.handler_id == 'CwScreenDreamInterweaveSelect'
    assert spec.bail_tag == 'dream_dance'
    assert spec.dispatch_priority == 22
    assert sum(1 for s in OVERLAY_REGISTRY if s.dispatch_priority == 22) == 1, 'priority 全表唯一'

    ctrl = FixtureController(ctx=test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _PREP_FRAME}])
    dispatched: list[str] = []
    journals: list[tuple[str, str]] = []
    tags: list[str] = []
    monkeypatch.setattr(CwScreenDreamInterweaveSelect, 'execute',
                        lambda self: dispatched.append(type(self).__name__)
                        or SimpleNamespace(success=True, status='stub'))
    monkeypatch.setattr(cw_loop_module, '_log_cw_op',
                        lambda op_name, pos, dur, outcome, reason='': journals.append((op_name, outcome)))
    monkeypatch.setattr('sr_od.application.currency_war.operations.cw_loop.save_decision_frame',
                        lambda loop, tag, shot: tags.append(tag))
    shell = CwLoop.__new__(CwLoop)
    shell.ctx = test_context
    shell.last_screenshot = None

    assert _SCREEN in CW_DISPATCH_SCREENS
    with fast_sleep(shell):
        shell._dispatch_identity_screen(_SCREEN, ctrl.current_frame)

    assert dispatched == ['CwScreenDreamInterweaveSelect'], dispatched
    assert journals == [('梦境交织共舞', 'ok')], journals
    assert tags == ['overlay_dream_dance'], tags
    assert '梦境交织共舞' not in FAIL_STREAK_NON_CLEARING_JOURNALS, '确认 = 推进型,不该进清理型集'


def test_light_reobserve_sees_popup_and_bails(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """弹窗帧上轻段重观察读到 bail 标签(普通备战帧 None)→ Obs(in_place) 抛 CwObsOverlayBail 零点击。"""
    from sr_od.application.currency_war.obs.cw_observe_full import read_prep_frame_light
    from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
        is_screen,
    )

    judge = functools.partial(is_screen, test_context)
    light = None
    for state in _POPUP_FRAMES:
        if not test_context.has_screen(_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{state}.webp')
        light = read_prep_frame_light(test_context,
                                      test_context.load_screen(_SCREEN, state),
                                      marks=False, is_screen=judge)
        assert light.event_overlay == 'dream_dance', (state, light)
    plain = read_prep_frame_light(test_context, test_context.load_screen(*_PREP_FRAME),
                                  marks=False, is_screen=judge)
    assert plain.event_overlay is None, plain

    # 链尾:宿主重观察交回带 bail 标签的轻段读数 → CwActionObsOp 抛 bail,不写回执。
    ctrl = FixtureController(ctx=test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    host = SimpleNamespace(reobserve_in_visit=lambda: light)
    op = CwActionObsOp(test_context, CwActionObsParam(scope='in_place'),
                       SimpleNamespace(op=host))
    with pytest.raises(CwObsOverlayBail):
        op.run()
    assert ctrl.recorded_clicks == []
