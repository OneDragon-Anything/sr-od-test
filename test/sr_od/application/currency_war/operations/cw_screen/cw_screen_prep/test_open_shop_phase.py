"""备战画面 op 开店流程段(``_open_shop_phase``)的行为测试。

锁的设计约定:
- 开店 = 调开店动作 op(点画面档「按钮-商店开关」中心,回执 op = 参数类名),开店已
  发出才进商店访问;商店访问的成败摘要原样带回,访问成败不是动作 op 的 round 结果
  (访问失败时店开着交回外循环重新识别,由外循环的开商店画面分支接手);
- 开店动作 op 交回失败 → 不进商店访问;执行体把它的 round 结果带回,终结出口把它转成
  失败结束本次访问(店没开就没有后面的访问;不读的话失败会被当成功交回外循环)。
"""

from __future__ import annotations

import types
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SCREEN_NAME,
    area_center,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionOpenShopParam,
    action_key,
)
from sr_od.application.currency_war.operations.cw_op import cw_open_shop_action
from sr_od.application.currency_war.operations.cw_screen.cw_screen_prep import (
    CwScreenPrep,
)


class _NoSleepTime:
    """模块级 ``time`` 替身:sleep 记 no-op,其余透传真模块。"""

    def __init__(self, real_module: types.ModuleType) -> None:
        self._real = real_module

    def sleep(self, seconds: float) -> None:
        pass

    def __getattr__(self, name: str):
        return getattr(self._real, name)


def _make(test_context: SrTestContext,
          monkeypatch: pytest.MonkeyPatch) -> tuple[CwScreenPrep, CwFixtureController]:
    """挂记录控制器与带状态容器的对局对象;关掉开店动作 op 的固定等待与光标停靠
    (两者都不在宿主 op 的等待替身覆盖面内)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = SimpleNamespace(session=SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    game_state_of(match.session)
    monkeypatch.setattr(cw_open_shop_action, 'time',
                        _NoSleepTime(cw_open_shop_action.time))
    monkeypatch.setattr(cw_open_shop_action.CwActionOpenShopOp, 'park_cursor',
                        lambda self: None)
    return CwScreenPrep(test_context), ctrl


def test_phase_opens_shop_then_visits(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """开店已发出 → 接着进商店访问;访问的成败摘要原样带回,第一项 = None。"""
    prep, ctrl = _make(test_context, monkeypatch)
    visits: list[int] = []
    monkeypatch.setattr(CwScreenPrep, 'visit_open_shop',
                        lambda self: (visits.append(1), (False, '未识别卡停机'))[1])

    rr, detail = prep._open_shop_phase()

    assert rr is None and detail == '未识别卡停机'
    assert visits == [1]
    pt = area_center(test_context, '按钮-商店开关', SCREEN_NAME)
    assert pt is not None
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(int(pt.x), int(pt.y))]
    gs = game_state_of(test_context.cw_match.session)
    assert [r['op'] for r in gs.receipts.value or []] == ['CwActionOpenShopParam']


def test_open_failure_ends_visit_with_round_fail(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """开店动作 op 交回失败 → 不进商店访问;执行体带回它的 round 结果,终结出口把它
    转成失败结束本次访问。"""
    prep, ctrl = _make(test_context, monkeypatch)
    visits: list[int] = []

    def _visit(self: CwScreenPrep) -> tuple[bool, str]:
        visits.append(1)
        return True, ''

    monkeypatch.setattr(CwScreenPrep, 'visit_open_shop', _visit)

    def _fail(self: cw_open_shop_action.CwActionOpenShopOp):
        return self.round_fail('没有对局上下文:先调 CwMatchContextBegin', wait=0)

    monkeypatch.setattr(cw_open_shop_action.CwActionOpenShopOp, 'run', _fail)

    action = CwActionOpenShopParam()
    rr = prep._act_execute_default(action)

    assert rr is not None and not rr.is_success
    assert '没有对局上下文' in (rr.status or '')
    assert visits == [] and ctrl.recorded_clicks == []
    final = prep._terminal_exit(
        action, action_key(action), cw_open_shop_action.CwActionOpenShopOp, rr)
    assert not final.is_success
    assert '没有对局上下文' in (final.status or '')
