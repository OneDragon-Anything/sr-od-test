"""开拓商店解锁 op 测试(真帧识别两条 + 打桩接线三条)。

锁设计约定(``CwUnlockTrainShop``,迭代 design §2.2):
- 展示卡形态:在读数 ``showcase_card`` 的坐标上静态点一下(safe_click,先移光标),
  点完只复查不重点;左缘徽记出现(证据 badge)或面板变四槽(证据 slots)即成功;
- 四槽形态拒绝、零点击(面板变四槽以后,同一下点击就是买第 3 槽商品)——只锁拒绝
  分支的接线;「四槽帧读出来是 slots、展示卡读数是空」由读数层真值用例锁
  (obs/test_cw_trainshop_obs.py 的三条四槽真值用例);
- 不在开拓商店画面 / 形态认不出 / 展示卡读数缺席 → 带原因失败、零点击;
- 复查满 ``MAX_VERIFY_ROUNDS`` 次仍无证据 → 失败,点击数恒 1(复查轮次不重点)。

打桩位置照 test_cw_feed_phainon 先例:认画面、认徽记打在 ``CwOperation`` 类上
(monkeypatch 自动还原),``read_trainshop_panel`` 换掉新模块里的同名;
不往 op 实例上挂属性遮方法。
"""

from __future__ import annotations

import time

import numpy as np
import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.geometry.point import Point
from one_dragon.base.operation.operation_round_result import (
    OperationRoundResult,
    OperationRoundResultEnum,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    PIONEER_SHOP_SCREEN_NAME,
    area_center,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.operations.cw_screen import (
    cw_unlock_train_shop as unlock_mod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_unlock_train_shop import (
    CwUnlockTrainShop,
)

_BLANK = np.zeros((1080, 1920, 3), dtype=np.uint8)
#: 展示卡帧 / 四槽帧存档(读数层真值用例同源帧)。
_SHOWCASE_FRAME: tuple[str, str] = ('货币战争-备战-开拓商店', 'panel_showcase_r13')
_SLOTS_FRAME: tuple[str, str] = ('货币战争-备战-开拓商店', 'panel_slots_a_r13')
#: 打桩用面板读数(op 只消费 mode 与 showcase_card 两键)。
_SHOWCASE_PANEL: dict = {'mode': 'showcase', 'shop_cards': None, 'refresh_slot': None,
                         'showcase_card': {'name': '星穹列车，跃迁！', 'cost': 0,
                                           'cx': 1045, 'cy': 281}}
_SLOTS_PANEL: dict = {'mode': 'slots', 'shop_cards': [], 'refresh_slot': None,
                      'showcase_card': None}


class _WatchedUnlock(WatchdogOperationMixin, CwUnlockTrainShop):
    """带看门狗的 op(流程测试防无限轮)。"""


class _StubbedController(FixtureController):
    """黑图 + 记录 mouse_move/拖拽:打桩用例的截图不参与识别
    (认画面、读形态、认徽记都另有桩)。click 记账沿用基类 ``recorded_clicks``。"""

    def __init__(self, ctx: SrTestContext) -> None:
        FixtureController.__init__(self, ctx)
        self.recorded_mouse_moves: list[tuple[int, int]] = []
        self.recorded_drags: list[tuple[tuple[int, int] | None, tuple[int, int]]] = []

    def screenshot(self, independent: bool = False):
        return time.time(), _BLANK

    def get_screenshot(self, independent: bool = False):
        return _BLANK

    def mouse_move(self, pos) -> None:
        self.recorded_mouse_moves.append((int(pos.x), int(pos.y)))

    def drag_to(self, end, start=None, duration: float = 0.5,
                *, timing=None) -> None:
        start_pt = ((int(start.x), int(start.y)) if start is not None else None)
        self.recorded_drags.append((start_pt, (int(end.x), int(end.y))))


def _require_screens(test_context: SrTestContext,
                     frames: list[tuple[str, str]]) -> None:
    """存档缺失 skip(采到后自动恢复),不 error。"""
    for screen_name, state in frames:
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _stub_screen(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """入口认画面换成固定答案 ``name``(画面识别本身另有测试,这里不跑真帧)。"""
    monkeypatch.setattr(CwOperation, 'check_and_update_current_screen',
                        lambda self, screen=None, screen_name_list=None, crop_first=False: name)


def _stub_badge_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """认徽记换成恒失败(徽记识别的真值由真帧用例与建档锁,这里只锁复查接线)。"""
    fail = OperationRoundResult(result=OperationRoundResultEnum.FAIL)
    monkeypatch.setattr(CwOperation, 'round_by_find_area',
                        lambda self, screen, screen_name, area_name, **kwargs: fail)


def _stub_panel(monkeypatch: pytest.MonkeyPatch,
                panels: list[dict]) -> dict:
    """新模块里的 ``read_trainshop_panel`` 换成按序回值(超出序列重复末项)的替身,
    返回调用次数容器(键 count)。"""
    calls = {'count': 0}

    def _read(ctx, screen) -> dict:
        calls['count'] += 1
        return panels[min(calls['count'] - 1, len(panels) - 1)]

    monkeypatch.setattr(unlock_mod, 'read_trainshop_panel', _read)
    return calls


def _run(test_context: SrTestContext, op: CwUnlockTrainShop) -> OperationRoundResult:
    """装好运行态后跑完整 execute(),返回轮次结果供断言。"""
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def test_unlock_clicks_showcase_once_and_succeeds(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """真帧真识别:展示卡帧点一下卡心 → 四槽帧上徽记在场 → 成功(证据 badge)。
    点击位置 = 画面档「商品卡-展示」中心(area_center 现取,不手写坐标);零拖拽。"""
    _require_screens(test_context, [_SHOWCASE_FRAME, _SLOTS_FRAME])
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([
        {'frame': _SHOWCASE_FRAME, 'exit': ('on_action',)},
        {'frame': _SLOTS_FRAME},
    ])

    result = _run(test_context, _WatchedUnlock(test_context))

    expected: Point | None = area_center(test_context, '商品卡-展示',
                                         PIONEER_SHOP_SCREEN_NAME)
    assert expected is not None, '画面档应有「商品卡-展示」area'
    assert result.success, f'点展示卡后徽记在场应成功,实际 {result.status}'
    assert result.data['evidence'] == 'badge', f'徽记在场应报 badge,实际 {result.data}'
    assert result.data['cx'] == expected.x and result.data['cy'] == expected.y, (
        f'点击点应为展示卡中心 {(expected.x, expected.y)},实际 '
        f"{(result.data['cx'], result.data['cy'])}")
    assert [(p.x, p.y) for p in ctrl.recorded_clicks] == [(expected.x, expected.y)]
    assert ctrl.recorded_drags == [], f'展示卡用静态点击,不应有拖拽,实际 {ctrl.recorded_drags}'


def test_refuses_in_slots_form_without_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """真帧真识别:四槽帧 → 拒绝、零点击(展示卡的位置上是第 3 槽商品,点了就是买)。"""
    _require_screens(test_context, [_SLOTS_FRAME])
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _SLOTS_FRAME}])

    result = _run(test_context, _WatchedUnlock(test_context))

    assert not result.success, '四槽形态应拒绝不点'
    assert ctrl.recorded_clicks == []
    assert '四张商品卡' in (result.status or ''), f'拒绝文案应说明形态,实际 {result.status}'


def test_succeeds_on_slots_evidence_when_badge_unseen(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """打桩:徽记一直认不出、点后面板变四槽 → 成功(证据 slots),只点一下。"""
    ctrl = _StubbedController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    _stub_screen(monkeypatch, PIONEER_SHOP_SCREEN_NAME)
    _stub_badge_absent(monkeypatch)
    _stub_panel(monkeypatch, [_SHOWCASE_PANEL, _SLOTS_PANEL])

    result = _run(test_context, _WatchedUnlock(test_context))

    assert result.success, f'面板变四槽应成功,实际 {result.status}'
    assert result.data['evidence'] == 'slots', f'四槽证据应报 slots,实际 {result.data}'
    assert (result.data['cx'], result.data['cy']) == (1045, 281)
    assert len(ctrl.recorded_clicks) == 1, (
        f'应只点展示卡一次,实际 {ctrl.recorded_clicks}')


@pytest.mark.parametrize(('screen_name', 'panel'), [
    ('货币战争-大厅', None),
    (PIONEER_SHOP_SCREEN_NAME, {'mode': 'unknown', 'shop_cards': None,
                                'refresh_slot': None, 'showcase_card': None}),
    (PIONEER_SHOP_SCREEN_NAME, {'mode': 'showcase', 'shop_cards': None,
                                'refresh_slot': None, 'showcase_card': None}),
])
def test_refuses_without_clicking(test_context: SrTestContext,
                                  monkeypatch: pytest.MonkeyPatch,
                                  screen_name: str, panel: dict | None) -> None:
    """打桩三态:不在开拓商店画面 / 形态认不出 / 展示卡形态但读数缺席 → 失败、零点击。"""
    ctrl = _StubbedController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    _stub_screen(monkeypatch, screen_name)
    if panel is not None:
        _stub_panel(monkeypatch, [panel])

    result = _run(test_context, _WatchedUnlock(test_context))

    assert not result.success, f'场景 screen={screen_name!r} 应拒绝'
    assert ctrl.recorded_clicks == []


def test_fails_after_verify_cap_without_reclick(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """打桩:徽记一直认不出、面板一直是展示卡形态 → 复查满封顶失败;点击数恒 1
    (复查轮次不重点);面板读数调用次数 = 1(入口) + ``MAX_VERIFY_ROUNDS``。"""
    ctrl = _StubbedController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    _stub_screen(monkeypatch, PIONEER_SHOP_SCREEN_NAME)
    _stub_badge_absent(monkeypatch)
    calls = _stub_panel(monkeypatch, [_SHOWCASE_PANEL])

    result = _run(test_context, _WatchedUnlock(test_context))

    assert not result.success, '等不到证据应封顶失败'
    assert '没解锁' in (result.status or ''), f'失败文案应说明没解锁,实际 {result.status}'
    assert len(ctrl.recorded_clicks) == 1, (
        f'复查轮次不应重点,实际点击 {ctrl.recorded_clicks}')
    assert calls['count'] == 1 + CwUnlockTrainShop.MAX_VERIFY_ROUNDS, (
        f'面板读数应调 {1 + CwUnlockTrainShop.MAX_VERIFY_ROUNDS} 次,实际 {calls["count"]}')
