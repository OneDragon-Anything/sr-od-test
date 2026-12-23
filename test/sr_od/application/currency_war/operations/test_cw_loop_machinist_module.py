"""主循环接入(机心巧匠改装)测试:身份分发分支接线 + 模态优先三段判定 + bail 链。

锁的设计约定(身份判定次序 = 模态 → pending → 全清单〔模态趟排在 pending 预测之前:pending 预测的底屏与弹窗可能同帧,模态是全屏顶层该胜;三段全走 sim 包装:sim 身份只归状态机〕):
- 屏名在分发清单里,身份命中 → 派 ``CwScreenMachinistModuleSelect``,journal 名
  「机心巧匠改装」,frame_tag ``overlay_machinist_module``;确认是推进型,不进清理型集;
- **商店展开弹窗帧**:模态趟先判 → 身份 = 本画面(不是开商店)——两趟扫描的离线核验点;
- **pending 同帧**:pending 预测开商店、弹窗帧在场 → 模态该胜,身份 = 本画面,
  arbitrate 对账行落账(预测落空留证);
- 开商店无弹窗帧:身份 = 开商店(模态集零命中,其余按 loader 序,零行为变化);
- **sim 分支不变**:装后端时身份 = ``screen_identity()`` 按清单过滤,三段全走
  ``sim_or_live_identity`` 包装,sim 帧像素不参与判定〔sim 身份只归状态机,sim 局跑同一套循环〕;
- 备战访问中途弹窗弹出:``Obs(in_place)`` 轻段重观察扫 overlay 注册表 decision 条目,
  弹窗帧上读到 bail 标签 ``machinist_module`` → ``CwObsOverlayBail`` 零点击交回。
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
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_vocab import CwActionObsParam
from sr_od.application.currency_war.operations import cw_loop as cw_loop_module
from sr_od.application.currency_war.operations.cw_loop import CwLoop
from sr_od.application.currency_war.operations.cw_op.cw_obs_action import (
    CwActionObsOp,
    CwObsOverlayBail,
)
from sr_od.application.currency_war.sim import cw_sim_ports

_SCREEN: str = '货币战争-备战-机心巧匠改装'
_SHOP_SCREEN: str = '货币战争-备战-开商店'
_POPUP_FRAMES: tuple[str, ...] = ('三卡-商店展开', '四卡-未选', '四卡-卡1已选')
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'shop_closed')


def test_identity_dispatch_contract(test_context: SrTestContext,
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """身份命中本画面 → 派 CwScreenMachinistModuleSelect,journal 名「机心巧匠改装」;
    清单登记;overlay 注册表条目 decision ⇒ closable=False、priority 25 全表唯一;
    不进清理型集。"""
    from sr_od.application.currency_war.kernel.cw_overlay_registry import (
        OVERLAY_REGISTRY,
        SEMANTIC_DECISION,
    )
    from sr_od.application.currency_war.operations.cw_screen.cw_screen_machinist_module_select import (
        CwScreenMachinistModuleSelect,
    )

    spec = next(s for s in OVERLAY_REGISTRY if s.screen_name == _SCREEN)
    assert spec.semantic == SEMANTIC_DECISION and spec.closable is False
    assert spec.handler_id == 'CwScreenMachinistModuleSelect'
    assert spec.bail_tag == 'machinist_module'
    assert spec.dispatch_priority == 25
    assert sum(1 for s in OVERLAY_REGISTRY if s.dispatch_priority == 25) == 1, \
        'priority 全表唯一'

    ctrl = FixtureController(ctx=test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _PREP_FRAME}])
    dispatched: list[str] = []
    journals: list[tuple[str, str]] = []
    tags: list[str] = []
    monkeypatch.setattr(CwScreenMachinistModuleSelect, 'execute',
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

    assert dispatched == ['CwScreenMachinistModuleSelect'], dispatched
    assert journals == [('机心巧匠改装', 'ok')], journals
    assert tags == ['overlay_machinist_module'], tags
    assert '机心巧匠改装' not in FAIL_STREAK_NON_CLEARING_JOURNALS, \
        '确认 = 推进型,不该进清理型集'


def _shell(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
           frame, *, pending: list | None = None,
           arbitrate_sink: list | None = None) -> CwLoop:
    """构造分发 shell:挂帧 + 假局(pending 登记 + arbitrate 对账行捕获)。"""
    session = SimpleNamespace()
    gs = game_state_of(session)
    if pending:
        gs.screen_changes.pending = list(pending)
    if arbitrate_sink is not None:
        monkeypatch.setattr(gs, 'note_obs_event',
                            lambda *a, **k: arbitrate_sink.append((a, k)))
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session, gs=gs), raising=False)
    shell = CwLoop.__new__(CwLoop)
    shell.ctx = test_context
    shell.last_screenshot = frame
    return shell


def _load_frame(test_context: SrTestContext, screen: str, state: str):
    if not test_context.has_screen(screen, state):
        pytest.skip(f'存档截图缺失:screens/{screen}/{state}.webp')
    return test_context.load_screen(screen, state)


def test_modal_first_wins_over_shop_expanded(test_context: SrTestContext,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    """商店展开弹窗帧:模态趟先判 → 身份 = 本画面(不是开商店)——两趟扫描的
    离线核验点;开商店无弹窗帧身份 = 开商店(模态集零命中,零行为变化)。"""
    shell = _shell(test_context, monkeypatch,
                   _load_frame(test_context, _SCREEN, '三卡-商店展开'))
    name, _pending = shell._resolve_frame_identity(shell.last_screenshot)
    assert name == _SCREEN, name

    shell = _shell(test_context, monkeypatch,
                   _load_frame(test_context, _SHOP_SCREEN, '机心巧匠确认后'))
    name, _pending = shell._resolve_frame_identity(shell.last_screenshot)
    assert name == _SHOP_SCREEN, name


def test_modal_first_wins_over_pending(test_context: SrTestContext,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """pending 预测开商店 + 弹窗帧在场:模态该胜〔模态趟排在 pending 预测之前〕,
    arbitrate 对账行落账(预测落空留证)。"""
    frame = _load_frame(test_context, _SCREEN, '三卡-商店展开')
    sink: list = []
    shell = _shell(test_context, monkeypatch, frame,
                   pending=[SimpleNamespace(kind='open_shop',
                                            screen_name=_SHOP_SCREEN,
                                            source='test')],
                   arbitrate_sink=sink)
    name, pending_pred = shell._resolve_frame_identity(frame)
    assert name == _SCREEN, name
    assert [p.screen_name for p in pending_pred] == [_SHOP_SCREEN]
    assert sink, '模态命中应触发对账行(预测落空留证)'
    (args, kwargs) = sink[0]
    assert args[0] == 'arbitrate' and args[1] == 'screen_changes'
    assert kwargs.get('verdict') == 'pending 预测未中(判据假阳或延迟呈现;兜底清收尾)'


def test_pending_paths_unchanged(test_context: SrTestContext,
                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """pending 预测路径零回归:无弹窗帧上 pending 命中即返(模态集零命中 →
    走 pending),pending 未中 → 全扫描兜底照旧。"""
    frame = _load_frame(test_context, _SHOP_SCREEN, '机心巧匠确认后')
    sink: list = []
    shell = _shell(test_context, monkeypatch, frame,
                   pending=[SimpleNamespace(kind='open_shop',
                                            screen_name=_SHOP_SCREEN,
                                            source='test')],
                   arbitrate_sink=sink)
    name, _pending = shell._resolve_frame_identity(frame)
    assert name == _SHOP_SCREEN, name
    assert sink == [], 'pending 命中 = 预测兑现,不落对账行'


def test_sim_branch_unchanged(test_context: SrTestContext,
                              monkeypatch: pytest.MonkeyPatch) -> None:
    """sim 分支零行为变化〔三段全走 sim_or_live_identity 包装〕:装后端时三段全走包装,身份 =
    ``screen_identity()`` 按清单过滤,帧像素不参与判定——弹窗帧上后端答什么
    就是什么(含清单外 = None)。"""
    class _FakeBackend:
        def __init__(self, name: str | None) -> None:
            self._name = name

        def screen_identity(self) -> str | None:
            return self._name

    frame = _load_frame(test_context, _SCREEN, '三卡-商店展开')
    for fake_name, expect in [
        (_SCREEN, _SCREEN),
        (_SHOP_SCREEN, _SHOP_SCREEN),
        ('货币战争-遭遇节点', '货币战争-遭遇节点'),
        (None, None),
    ]:
        monkeypatch.setattr(cw_sim_ports, '_BACKEND', _FakeBackend(fake_name))
        shell = _shell(test_context, monkeypatch, frame)
        name, _pending = shell._resolve_frame_identity(frame)
        assert name == expect, (fake_name, name)
    monkeypatch.setattr(cw_sim_ports, '_BACKEND', None)


def test_light_reobserve_sees_popup_and_bails(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """弹窗帧上轻段重观察读到 bail 标签(普通备战帧 None)→ Obs(in_place) 抛
    CwObsOverlayBail 零点击(备战访问中途弹窗入口)。"""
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
        assert light.event_overlay == 'machinist_module', (state, light)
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

