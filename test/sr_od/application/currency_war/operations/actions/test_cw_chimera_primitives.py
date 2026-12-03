"""奇兽花园面板两个原语(选卡确认 / 刷新)与拖道具到横幅原语测试(fixture harness 剧本)。

锁的设计约定:
- 入口画面锚:非本画面 → round_fail 带画面名,零点击;
- ``CwChimeraPanelPick``:定位二选一,都给/都不给 → ValueError;本画面 → 点击序列 = 候选 → 「按钮-确认选择」
  (固定等待,无 until);``idx`` 路径点「选项卡-idx+1」中心,坐标路径点传入坐标;
- ``CwChimeraPanelRefresh``:点「按钮-刷新」;刷新区不在场(3 档面板)→ round_fail 带画面名与 area 名,零点击;
- ``CwUseChimeraItemOnBanner``:拖拽 = 道具坐标 → 横幅 area 中心(+落点偏移),时序 = 工具族三常量;
  area 缺失 → round_fail 带画面名与 area 名。

演法 = 归档帧剧本(局 51 面板帧),``fast_sleep`` 跳过框架等待与原语内固定等待;记录型 controller。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.operations.actions.cw_chimera_panel_pick import (
    CwChimeraPanelPick,
)
from sr_od.application.currency_war.operations.actions.cw_chimera_panel_refresh import (
    CwChimeraPanelRefresh,
)
from sr_od.application.currency_war.operations.actions.cw_use_chimera_item_on_banner import (
    BANNER_DROP_OFFSET,
    CwUseChimeraItemOnBanner,
)
from sr_od.application.currency_war.prep_actions import (
    PREP_DRAG_SETTLE_WAIT_S,
    TOOL_DRAG_MOVE_DURATION_S,
    TOOL_DRAG_POST_WAIT_S,
    TOOL_DRAG_PRESS_WAIT_S,
)

_SCREEN: str = '货币战争-备战-奇兽花园选择'
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'shop_closed')


class _RecordingController(FixtureController):
    """记录型 controller:mouse_move/click 顺序 + drag_to 全参(含 timing)。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.events: list[tuple] = []
        self.drags: list[dict] = []

    def mouse_move(self, pos) -> None:
        self.events.append(('mouse_move', (int(pos.x), int(pos.y))))

    def click(self, pos=None, press_time: float = 0, pc_alt: bool = False,
              gamepad_key: str | None = None) -> bool:
        if pos is not None:
            self.events.append(('click', (int(pos.x), int(pos.y))))
        return FixtureController.click(self, pos, press_time=press_time,
                                       pc_alt=pc_alt, gamepad_key=gamepad_key)

    def drag_to(self, end, start=None, duration: float = 0.5, timing=None) -> None:
        self.drags.append({'start': (int(start.x), int(start.y)) if start else None,
                           'end': (int(end.x), int(end.y)),
                           'press': timing.press_wait if timing else None,
                           'move': timing.move_duration if timing else None})


def _run(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
         frame: tuple[str, str], op):
    ctrl = _RecordingController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute(), ctrl
    finally:
        reset_running_state(test_context, op)


def test_pick_requires_exactly_one_locator(test_context: SrTestContext) -> None:
    """定位二选一:都给 / 都不给 → ValueError;越界坐标 → ValueError。"""
    with pytest.raises(ValueError, match='二选一'):
        CwChimeraPanelPick(test_context)
    with pytest.raises(ValueError, match='二选一'):
        CwChimeraPanelPick(test_context, slot=1, card_cx=100, card_cy=200)
    with pytest.raises(ValueError, match='画面内'):
        CwChimeraPanelPick(test_context, card_cx=5000, card_cy=200)


def test_pick_idx_path_and_xy_path_click_candidate_then_confirm(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """本画面:slot 路径点「选项卡-2」中心 → 确认;坐标路径点传入坐标 → 确认;非本画面 → fail 零点击。"""
    # slot 路径(招聘面板帧,1 基 slot=2 → 选项卡-2)
    result, ctrl = _run(test_context, monkeypatch, (_SCREEN, '3档-未选择'),
                        CwChimeraPanelPick(test_context, slot=2))
    assert result.success, result.status
    assert ctrl.events[:2] == [('mouse_move', (1050, 305)), ('click', (1050, 305))], ctrl.events
    assert len(ctrl.recorded_clicks) == 2 and ctrl.click_hit_area(_SCREEN, '按钮-确认选择')
    # 坐标路径(道具面板帧,名字簇中心)
    result, ctrl = _run(test_context, monkeypatch, (_SCREEN, '道具面板-奇巧零食'),
                        CwChimeraPanelPick(test_context, card_cx=922, card_cy=302))
    assert result.success, result.status
    assert ctrl.events[:2] == [('mouse_move', (922, 302)), ('click', (922, 302))]
    assert ctrl.click_hit_area(_SCREEN, '按钮-确认选择')
    # 非本画面:round_fail 带画面名,零点击
    result, ctrl = _run(test_context, monkeypatch, _PREP_FRAME,
                        CwChimeraPanelPick(test_context, slot=1))
    assert not result.success and '不在奇兽花园选择画面' in result.status, result.status
    assert ctrl.recorded_clicks == []


def test_refresh_clicks_refresh_or_fails_without_area(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """5 档面板:点「按钮-刷新」;3 档面板(无刷新区):round_fail 带 area 名,零点击。"""
    result, ctrl = _run(test_context, monkeypatch, (_SCREEN, '5档-可刷新'),
                        CwChimeraPanelRefresh(test_context))
    assert result.success, result.status
    assert len(ctrl.recorded_clicks) == 1 and ctrl.click_hit_area(_SCREEN, '按钮-刷新')
    result, ctrl = _run(test_context, monkeypatch, (_SCREEN, '3档-未选择'),
                        CwChimeraPanelRefresh(test_context))
    assert not result.success and '按钮-刷新' in result.status, result.status
    assert ctrl.recorded_clicks == []


def test_drag_item_to_banner_center_with_tool_drag_timing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """拖道具:起点 = 传入坐标,终点 = 横幅 area 中心 + 落点偏移;时序 = 工具族三常量;越界坐标 → ValueError。"""
    from sr_od.application.currency_war.kernel.cw_obs_core import _area_rect

    banner = _area_rect(test_context, '区域-奇兽花园横幅', '货币战争-备战')
    assert banner is not None, '依赖横幅识别线的备战档 area「区域-奇兽花园横幅」已入库'
    result, ctrl = _run(test_context, monkeypatch, _PREP_FRAME,
                        CwUseChimeraItemOnBanner(test_context, 1611, 164, item_name='奇巧零食'))
    assert result.success, result.status
    c = banner.center
    assert ctrl.drags == [{
        'start': (1611, 164),
        'end': (c.x + BANNER_DROP_OFFSET[0], c.y + BANNER_DROP_OFFSET[1]),
        'press': TOOL_DRAG_PRESS_WAIT_S, 'move': TOOL_DRAG_MOVE_DURATION_S}]
    assert result.data['post_wait'] == TOOL_DRAG_POST_WAIT_S
    with pytest.raises(ValueError, match='画面内'):
        CwUseChimeraItemOnBanner(test_context, -1, 164)
    # 常量值不随抽取漂移(穿装/工具两 op 同用)。
    assert (TOOL_DRAG_PRESS_WAIT_S, TOOL_DRAG_MOVE_DURATION_S, TOOL_DRAG_POST_WAIT_S,
            PREP_DRAG_SETTLE_WAIT_S) == (0.5, 1.3, 1.5, 0.5)
