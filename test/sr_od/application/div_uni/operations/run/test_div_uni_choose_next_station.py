"""DivUniChooseNextStation(差分宇宙选择下一站)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
(标题 / 确定按钮亮态 / 说明弹窗关闭文字),选卡点击走「区域-站点卡带」白底
现找(真实识别,样本图归档于 fixtures/div_uni)。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-17.md):
- 进页面先判「按钮-确定-可点」:已选过卡就不点,直接去确定;
- 现找各张卡,点第 N 张;抽到的张数不够时失败「只抽到 M 张」;
- 「重抽」永不点;
- 点确定 → 「失去站点卡」说明弹窗点空白关掉 → 回到对局探索成功收场;
- 确定没生效(标题还在)重按,按满 3 次失败;
- 等加载自己数轮数(round_wait,不花节点重试预算),加载 10 轮也照常等到
  对局探索出现(实机验证后修改 R4)。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.div_uni.operations.run.div_uni_choose_next_station import (
    DivUniChooseNextStation,
)

_NEXT_UNSELECTED: tuple[str, str] = ('差分宇宙-选择下一站', '未选')
_NEXT_SELECTED: tuple[str, str] = ('差分宇宙-选择下一站', '已选')
_LOST_CARD_POPUP: tuple[str, str] = ('差分宇宙-失去站点卡', '失去数量1')
_EXPLORE_CLEAR: tuple[str, str] = ('差分宇宙-探索', '战后')
# 「加载中」替身帧(实机验证后修改 R4):标题、楼层类型、说明弹窗都不命中
_LOADING: tuple[str, str] = ('大世界', '普通')
_OTHER: tuple[str, str] = ('差分宇宙-探索', '战后')


class _WatchedDivUniChooseNextStation(WatchdogOperationMixin, DivUniChooseNextStation):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx: SrTestContext, slot: int = 2) -> None:
        DivUniChooseNextStation.__init__(self, ctx, slot=slot)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


@pytest.fixture()
def fixture_controller(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> FixtureController:
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(ctrl, 'mouse_move', lambda pos: None, raising=False)
    return ctrl


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def test_wrong_start_screen_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点不是选择下一站页:直接失败「起点不对」,不点任何东西。"""
    _require_screens(test_context, [_OTHER])
    fixture_controller.set_phases([{'frame': _OTHER}])
    op = _WatchedDivUniChooseNextStation(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点不对' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'起点不对不应点击:{fixture_controller.recorded_clicks}')


def test_select_card_confirm_popup_then_enter_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """未选卡页选第 2 张 → 确定变亮点确定 → 「失去站点卡」弹窗点空白关掉
    → 回对局探索成功收场;「重抽」全程不点。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _LOST_CARD_POPUP, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 点卡的位置是现找的,任意 click 推进(点完落在卡带内由断言核)
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _LOST_CARD_POPUP,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 主断言:选卡点击落在卡带范围里(现找的段中心);确定被点;弹窗被点空白关掉;
    # 重抽全程未点;成功收场
    assert fixture_controller.click_hit_area(
        '差分宇宙-选择下一站', '区域-站点卡带'), '选卡点击应落在站点卡带范围里'
    assert fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-确定'), (
        '「确定」未被点')
    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '「失去站点卡」弹窗未被点空白关闭'
    assert not fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-重抽'), (
        '「重抽」会换卡并消耗碎片,全程不应点')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'进下一站应成功:status={result.status!r}'
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_fails_when_slot_exceeds_cards(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """只抽到 4 张时要第 5 张:失败并写明「只抽到 4 张」,不点卡。"""
    _require_screens(test_context, [_NEXT_UNSELECTED])
    fixture_controller.set_phases([{'frame': _NEXT_UNSELECTED}])
    op = _WatchedDivUniChooseNextStation(test_context, slot=5)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'张数不够应失败:status={result.status!r}'
    assert '只抽到 4 张' in (result.status or ''), (
        f'失败状态应写明只抽到几张:status={result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'没有第 5 张不应点击:{fixture_controller.recorded_clicks}')


def test_already_selected_page_skips_card_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """进页面「确定」已亮(已选过卡):不点卡直接去确定;确定点了画面没变
    (标题还在),重按满 3 次有界失败,全程不点「重抽」。"""
    _require_screens(test_context, [_NEXT_SELECTED])
    fixture_controller.set_phases([{'frame': _NEXT_SELECTED}])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 「确定」点了 3 次(初按 + 重按 2 次)都没生效,有界失败
    assert not result.success, f'确定没反应应有界失败:status={result.status!r}'
    assert '确定点了 3 次没反应' in (result.status or ''), (
        f'失败状态应写明确定没生效:status={result.status!r}')
    assert not fixture_controller.click_hit_area('差分宇宙-选择下一站', '站点卡-2'), (
        '已选过卡不应再点卡')
    assert fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-确定'), (
        '已选过卡应直接去点确定')
    assert not fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-重抽'), (
        '「重抽」全程不应点')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_loading_ten_rounds_then_enters(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点确定后加载 10 轮才到下一站(实机验证后修改 R4):等加载自己数轮数、
    不花节点重试预算,楼层类型一出现就照常成功进下一站。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _LOADING, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 点卡的位置是现找的,任意 click 推进
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        # 加载画面停 10 轮(on_polls 第 10 次截图返回旧帧并推进)
        {'frame': _LOADING, 'exit': ('on_polls', 10)},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'加载 10 轮也应等到位:status={result.status!r}'
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-确定'), (
        '「确定」未被点')
    assert not fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-重抽'), (
        '「重抽」全程不应点')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
