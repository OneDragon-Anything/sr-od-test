"""CwOpenTeaBreakReward(茶歇开启:点一下「开启」并上报节点推进)的契约测试。

锁的设计约定(形态同 CwOpSettleConfirm 的零读屏动作 op):
- 点击点 = 画面档「货币战争-茶歇奖励/按钮-开启」中心;一次运行恰点一下;
- 推进上报 trigger = tea_break_finish,不传 sig(来源名 = 内核缺省登记
  CwOpenTeaBreakReward;上报桩的签名不收 sig,传了即 TypeError);
- 运行结果 data = 上报后的世界声明;没有对局上下文时是空的;
- 模拟局点击段跳过、上报照旧;
- 画面档缺这块区域 = 档案损坏,抛断言、零点击零上报。

节点方法直接调(不经 ``execute()``):引擎每轮运行前自己截一张图,经 ``execute()`` 跑会
先撞上截图桩;那张图是引擎行为,不是 op 读屏。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.operations.cw_op import (
    cw_open_tea_break_reward as mod,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.operations.sr_operation import SrOperation


class _ClickParkController(FixtureController):
    """记录点击位置与按住时长;停光标只记不睡。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.clicks: list[tuple[tuple[int, int], float]] = []
        self.parked: int = 0

    def click(self, pos=None, press_time: float = 0, pc_alt: bool = False,
              gamepad_key: str | None = None) -> bool:
        if pos is not None:
            self.clicks.append(((int(pos.x), int(pos.y)), press_time))
        return True

    def park_cursor(self, game_pos, before_wait: float = 0.0,
                    after_wait: float = 0.2) -> None:
        self.parked += 1


def _no_screen(*args, **kwargs):
    raise AssertionError('动作 op 不读屏')


_DECL = SimpleNamespace(next_screen='货币战争-备战')


@pytest.fixture
def env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """挂好局的 ctx + 记录型控制器;截图与查找打成抛异常桩;推进上报换成记录口。"""
    controller = _ClickParkController(test_context)
    monkeypatch.setattr(test_context, 'controller', controller)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session), raising=False)
    reports: list[str] = []
    monkeypatch.setattr(cw_game_state, 'gs_of_ctx', lambda ctx, session: object())
    monkeypatch.setattr(
        cw_game_state, 'report_node_advance',
        lambda gs, *, trigger: reports.append(trigger)
        or SimpleNamespace(applied=True, world_decl=_DECL))
    monkeypatch.setattr(SrOperation, 'screenshot', _no_screen)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _no_screen)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _no_screen)
    monkeypatch.setattr(CwOperation, 'round_by_ocr', _no_screen)
    return SimpleNamespace(ctx=test_context, controller=controller, reports=reports)


def _center(ctx) -> tuple[int, int]:
    point = area_center(ctx, '按钮-开启', '货币战争-茶歇奖励')
    assert point is not None
    return (point.x, point.y)


def test_clicks_archive_center_once_and_reports(env: SimpleNamespace) -> None:
    """有对局:恰点一下,落在画面档「按钮-开启」中心;点后停光标;推进上报一次,
    运行结果 data = 上报后的世界声明。"""
    result = mod.CwOpenTeaBreakReward(env.ctx).run()

    assert result.is_success
    assert env.controller.clicks == [(_center(env.ctx), 0)]
    assert env.controller.parked == 1
    assert env.reports == ['tea_break_finish']
    assert result.data is _DECL


def test_without_match_context_data_is_empty(
        env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文:点击照发,上报跳过,运行结果 data 是空的。"""
    monkeypatch.setattr(env.ctx, 'cw_match', None, raising=False)

    result = mod.CwOpenTeaBreakReward(env.ctx).run()

    assert result.is_success
    assert env.controller.clicks == [(_center(env.ctx), 0)]
    assert env.reports == []
    assert result.data is None


def test_sim_skips_click_but_still_reports(env: SimpleNamespace,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局(机械分支不可达):零点击、不停光标,推进上报照旧。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)

    mod.CwOpenTeaBreakReward(env.ctx).run()

    assert env.controller.clicks == []
    assert env.controller.parked == 0
    assert env.reports == ['tea_break_finish']


def test_missing_archive_area_asserts_before_clicking(
        env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """画面档缺这一块 = 档案损坏:抛断言,零点击零上报。"""
    monkeypatch.setattr(mod, 'area_center', lambda ctx, name, screen: None)

    with pytest.raises(AssertionError):
        mod.CwOpenTeaBreakReward(env.ctx).run()

    assert env.controller.clicks == []
    assert env.reports == []
