"""备战画面观察器测试(``cw_screen_prep_observer``)的夹具。"""

from __future__ import annotations

import types
import weakref
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from test.conftest import SrTestContext, narrow_cw_frame_libraries

from sr_od.application.currency_war.kernel import cw_reconcile, cw_state_journal
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs.cw_observation import reset_phase_round_cache
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)

if TYPE_CHECKING:
    from collections.abc import Iterator


#: 测试里状态流水行的运行记录号(任意非空常量:行落盘以运行记录号在场为前提)。
_RUN_ID = 'test_manual_match'


@pytest.fixture(autouse=True)
def _small_frame_libraries(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """整帧读数用的装备模板库换成缩小的子集(本目录锁编排,不锁认装备的读数)。"""
    narrow_cw_frame_libraries(test_context, monkeypatch)


@pytest.fixture
def manual_env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
               tmp_path: Path) -> Iterator[types.SimpleNamespace]:
    """有对局上下文的环境:上下文挂一个对局容器,状态流水装到 tmp_path;模块级状态(节点图标采集
    防抖表、已确认是未知格的小表、位面轮次缓存、合成特效窗的计时表)都换成本用例自己的,不留给别的用例;
    合成特效窗的门(注入槽)进来时记下原值,退出时设回去,用例里换上的门不留给别的用例。
    状态流水的缓冲阈值调到很大:落盘只可能来自本用例显式调的 flush。

    这些用例按实时帧跑(观察器在实机上跑的也是实时帧;历史图不写状态,另有用例锁)。
    实时路径上会碰到的几处收口:留证目录指 tmp_path;停机调用换成空桩(真的运行上下文是全部
    用例共用的,不能被改成停止状态);节点行里没认出的图标不采集(采集会往项目目录写图);
    未知格复核前的等待调成 0(真机上是等动画过去,测试里画面是假的)。假控制器的画面由用例设成
    本用例自己的帧(见 ``_live_frame``)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    monkeypatch.setattr(identity_mod, '_UNKNOWN_SLOT_CONFIRMED_BY_ID', {})
    monkeypatch.setattr(identity_mod, 'UNKNOWN_SLOT_RECHECK_WAIT', 0.0)
    monkeypatch.setattr(pmod, '_NODE_ICON_SHOT_TS', {})
    monkeypatch.setattr(cw_reconcile, '_MERGE_FREEZE', weakref.WeakKeyDictionary())
    monkeypatch.setattr(cw_reconcile, '_MERGE_FREEZE_BY_ID', {})
    merge_gate = cw_reconcile._IS_MERGE_EFFECT_FRAME
    reset_phase_round_cache()
    journal = tmp_path / 'state' / 'journal.jsonl'
    cw_state_journal.install_state_telemetry(
        journal, flush_every=1_000_000, run_id_provider=lambda: _RUN_ID)
    import sr_od.application.currency_war.kernel.cw_observe as observe_mod
    monkeypatch.setattr(observe_mod, '_SHOT_DIR', tmp_path / 'shots')
    monkeypatch.setattr(pmod, '_capture_unrecognized_node_icons', lambda *a, **k: None)
    monkeypatch.setattr(test_context, 'run_context', types.SimpleNamespace(
        stop_running=lambda **kwargs: None))
    yield types.SimpleNamespace(ctx=test_context, match=match, journal=journal,
                                shots=tmp_path / 'shots')
    cw_reconcile.set_merge_effect_gate(merge_gate)
    cw_state_journal.reset_state_telemetry()
