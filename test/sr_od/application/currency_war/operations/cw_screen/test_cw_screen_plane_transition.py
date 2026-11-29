"""位面过渡 op 全链路测试(CwScreenPlaneTransition)。

锁的设计约定:

- 观察 node 用归档帧过提示门(「点击空白处继续」),过门后调底层函数一次——节点行读出链值就写进状态容器
  (开局形态:现行链 + 基线链);
- 读链出错不阻塞推进(链值缺位、不写),点空白照常;
- 决策 node 点一次「区域-空白点击」的中心,下一帧提示不在 = 过渡完成,success 结束本次访问;
- 提示不在的帧进门即 fail(该步不适用,交编排壳按步分流)。

演法 = 夹具控制器喂归档帧(真画面档 + 真提示识别),节点行读数打桩(归档帧上这一读读不到)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import (
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs import cw_plane_transition_obs as obs_mod
from sr_od.application.currency_war.operations.cw_screen.cw_screen_plane_transition import (
    CwScreenPlaneTransition,
)

_SCREEN: str = '货币战争-位面过渡'
_FRAME: tuple[str, str] = (_SCREEN, 'enter_plane2')
_AFTER: tuple[str, str] = ('货币战争-备战', 'deployed_2star')
_BLANK: tuple[int, int] = (1505, 950)
_SLOTS: list[SimpleNamespace] = [
    SimpleNamespace(idx=0, state='upcoming', node_type='battle', hu_dist=1.2, boss=None),
    SimpleNamespace(idx=1, state='upcoming', node_type='reward', hu_dist=0.1, boss=None),
    SimpleNamespace(idx=2, state='upcoming', node_type=None, hu_dist=9.9, boss=None),
    SimpleNamespace(idx=3, state='current', node_type=None, hu_dist=None, boss='冷锋兵器工业'),
]


def _require_frames(test_context: SrTestContext, *frames: tuple[str, str]) -> None:
    for screen_name, state in frames:
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _attach_match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _run(test_context: SrTestContext, op: CwScreenPlaneTransition):
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def test_full_chain_writes_chain_clicks_blank_then_finishes(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """归档帧 + 节点行读出:过门 → 链值写进状态容器(开局形态)→ 点一次空白 → 提示消失 → success。"""
    _require_frames(test_context, _FRAME, _AFTER)
    match = _attach_match(test_context, monkeypatch)
    monkeypatch.setattr(obs_mod, 'read_node_sequence', lambda c, s: list(_SLOTS))
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _FRAME, 'exit': ('on_click_in', _SCREEN, '区域-空白点击')},
                     {'frame': _AFTER}])
    op = CwScreenPlaneTransition(test_context)

    result = _run(test_context, op)

    assert result.success, f'全链路应 success,实际 {result.status!r}'
    cells = [(c.token, c.channel) for c in match.gs.node_path.value.seq]
    assert match.gs.node_path.value.plane == 1 and cells == [
        ('battle', 'hu'), ('reward', 'hu'), (None, 'none'), ('boss', 'sift')]
    assert match.gs.node_path_baseline.value == match.gs.node_path.value, '开局过渡屏 = 基线来源'
    assert op._obs is not None and op._obs.chain is match.gs.node_path.value
    assert [(c.x, c.y) for c in ctrl.recorded_clicks] == [_BLANK], \
        f'只点一次「区域-空白点击」中心,实际 {ctrl.recorded_clicks}'


def test_read_error_does_not_block_click(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """读链抛异常:链值缺位、状态容器不写,点空白照常,照常 success。"""
    _require_frames(test_context, _FRAME, _AFTER)
    match = _attach_match(test_context, monkeypatch)

    def _boom(c, s):
        raise RuntimeError('boom')

    monkeypatch.setattr(obs_mod, 'read_node_sequence', _boom)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _FRAME, 'exit': ('on_click_in', _SCREEN, '区域-空白点击')},
                     {'frame': _AFTER}])
    op = CwScreenPlaneTransition(test_context)

    result = _run(test_context, op)

    assert result.success, f'读链出错不阻塞推进,应 success,实际 {result.status!r}'
    assert op._obs is not None and op._obs.chain is None
    assert match.gs.node_path.value is None and match.gs.node_path_baseline.value is None
    assert [(c.x, c.y) for c in ctrl.recorded_clicks] == [_BLANK]


def test_prompt_missing_fails_at_gate(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """提示不在的帧(备战画面):进门即 fail,不读、不点。"""
    _require_frames(test_context, _AFTER)
    _attach_match(test_context, monkeypatch)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _AFTER}])
    op = CwScreenPlaneTransition(test_context)

    result = _run(test_context, op)

    assert not result.success and result.status == '位面过渡提示未出现'
    assert ctrl.recorded_clicks == []
