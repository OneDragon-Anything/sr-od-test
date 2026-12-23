"""TlFhEnterStage 流程测试(fixture 剧本,不连真游戏)。

锁设计约定(`docs/develop/sr_od/application/treasures_lightward/design.md` §6.1、§6.2):
- 入口只认逐光捡金:不在选关屏显式失败、零点击零拖拽,不做导航;
- 拖水晶带固定 N 次(TlFhEnterStage.DRAG_TO_END_TIMES),不靠识别判断到没到头;
  每次起点在「区域-水晶带」右半边、终点在左半边(手指从右往左);
- 「认布局」零点击:清单里的画面一种一种认(每次只传一个画面名),
  认出哪个就点那个画面档里的水晶区域;看满三张没认出就零点击失败;
- 点水晶走三步统一写法:先验编队屏双锚,再查连点上限 6,最后才点(不传 until)。

认画面在测试里打桩、不跑真识别;点水晶与编队屏双锚照存档帧真识别。
「水晶带最右」帧两档画面都认得出(双命中属画面事实,正本 §6.1),桩按调用方问的
画面名回答,与生产「传哪个名单出哪个名字」语义一致。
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

from sr_od.application.treasures_lightward.operations.forgotten_hall.select_stage import (
    TlFhEnterStage,
)

_CLEARED_FRAME = ('逐光捡金-通关后', '选关屏-物竞天择-水晶带最右')
_NO_PANEL_FRAME = ('逐光捡金', '选关屏-物竞天择-其十一零星')
_TEAM_FRAME = ('忘却之庭-编队', '编队屏-角色列表')
_CLEARED_SCREEN = '逐光捡金-通关后'
_SELECT_SCREEN = '逐光捡金'
_TEAM_SCREEN = '忘却之庭-编队'
_STAGE = 11

#: 各存档帧支持的画面名(双命中帧列全部,桩按调用方传的名单回答)
_FRAME_SCREENS: dict[tuple[str, str], tuple[str, ...]] = {
    _CLEARED_FRAME: (_SELECT_SCREEN, _CLEARED_SCREEN),
    _NO_PANEL_FRAME: (_SELECT_SCREEN,),
    _TEAM_FRAME: (_TEAM_SCREEN,),
}


class _WatchedEnterStage(WatchdogOperationMixin, TlFhEnterStage):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx, stage: int) -> None:
        TlFhEnterStage.__init__(self, ctx, stage)
        self.need_check_game_win = False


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


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _stub_screen_check(
    monkeypatch: pytest.MonkeyPatch,
    fixture_controller: FixtureController,
    phases: list[dict],
) -> list[list[str] | None]:
    """认画面打桩:按剧本当前帧支持的画面名回答,名字不在传进来的列表里返回
    None(与框架认不出画面一致)。顺带记下每次调用收到的画面名单(「认布局」每次
    只传一个画面名的断言用)。"""
    seen_lists: list[list[str] | None] = []

    def _fake_check_screen(self, screen=None, screen_name_list=None, crop_first=True):
        seen_lists.append(list(screen_name_list) if screen_name_list is not None else None)
        phase = phases[min(fixture_controller.phase_idx, len(phases) - 1)]
        names = _FRAME_SCREENS.get(phase['frame'], ())
        if screen_name_list is not None:
            for name in screen_name_list:
                if name in names:
                    return name
            return None
        return names[0] if names else None

    monkeypatch.setattr(TlFhEnterStage, 'check_and_update_current_screen',
                        _fake_check_screen)
    return seen_lists


def _stub_drags(fixture_controller: FixtureController,
                monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, object]]:
    """拖拽打桩:记录 (start, end),不让 FixtureController 把拖拽终点记成点击。"""
    drags: list[tuple[object, object]] = []
    monkeypatch.setattr(
        fixture_controller, 'drag_to',
        lambda end, start=None, duration=0.5: drags.append((start, end)))
    return drags


def _clicks_in(fixture_controller: FixtureController,
               test_context: SrTestContext,
               screen_name: str, area_name: str) -> int:
    """记录过的点击里,落在指定 area 内的次数。"""
    rect = test_context.screen_loader.get_area(screen_name, area_name).pc_rect
    return sum(
        1 for p in fixture_controller.recorded_clicks
        if rect.x1 <= p.x <= rect.x2 and rect.y1 <= p.y <= rect.y2
    )


def test_enter_stage_full_chain_cleared_layout(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """流程(通关后布局):拖 TlFhEnterStage.DRAG_TO_END_TIMES 次 → 认出「逐光捡金-通关后」→
    点它的「水晶-关卡11」→ 到编队屏,成功。断言拖的次数、每次起点终点都在
    「区域-水晶带」的右半边到左半边、「认布局」每回只传一个画面名、点击落进水晶区域。"""
    _require_screens(test_context, [_CLEARED_FRAME, _TEAM_FRAME])
    phases = [
        {'frame': _CLEARED_FRAME,
         'exit': ('on_click_in', _CLEARED_SCREEN, '水晶-关卡11')},
        {'frame': _TEAM_FRAME},
    ]
    fixture_controller.set_phases(phases)
    seen_lists = _stub_screen_check(monkeypatch, fixture_controller, phases)
    drags = _stub_drags(fixture_controller, monkeypatch)
    op = _WatchedEnterStage(test_context, _STAGE)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'全链未成功:status={result.status!r} phase_idx={fixture_controller.phase_idx} '
        f'drags={drags} clicks={fixture_controller.recorded_clicks}')
    assert len(drags) == TlFhEnterStage.DRAG_TO_END_TIMES, (
        f'应恰好拖 {TlFhEnterStage.DRAG_TO_END_TIMES} 次:{drags}')
    band = test_context.screen_loader.get_area(_SELECT_SCREEN, '区域-水晶带').pc_rect
    band_mid = (band.x1 + band.x2) / 2
    for start, end in drags:
        assert start.x > band_mid and end.x < band_mid, (
            f'拖拽应从带子右半边到左半边(手指从右往左):start={start} end={end}')
    layout_lists = [lst for lst in seen_lists if lst == [_CLEARED_SCREEN]]
    assert layout_lists, f'「认布局」应向「{_CLEARED_SCREEN}」发过认画面调用:{seen_lists}'
    assert all(len(lst) == 1 for lst in seen_lists if lst is not None), (
        f'「认布局」每回应只传一个画面名:{seen_lists}')
    assert _clicks_in(fixture_controller, test_context,
                      _CLEARED_SCREEN, '水晶-关卡11') == 1, (
        f'应恰好点一次「水晶-关卡11」:{fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 1, (
        f'应推进到编队屏帧:phase_idx={fixture_controller.phase_idx}')


def test_not_on_select_screen_fails_without_input(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点不在选关屏(站在编队屏):入口显式失败,零点击零拖拽。"""
    _require_screens(test_context, [_TEAM_FRAME])
    phases = [{'frame': _TEAM_FRAME}]
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, fixture_controller, phases)
    drags = _stub_drags(fixture_controller, monkeypatch)
    op = _WatchedEnterStage(test_context, _STAGE)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, '不在选关屏应显式失败而非假装成功'
    assert not fixture_controller.recorded_clicks, (
        f'不在选关屏不应有任何点击:{fixture_controller.recorded_clicks}')
    assert not drags, f'不在选关屏不应有任何拖拽:{drags}'
    assert _SELECT_SCREEN in (result.status or ''), (
        f'失败消息应写明前置画面:{result.status!r}')


def test_stage_without_crystal_area_rejected(
    test_context: SrTestContext,
) -> None:
    """传 9:画面档里没有「水晶-关卡9」区域,构造抛 ValueError,
    消息里列出每个布局画面档现有的水晶区域(第 10、11 关)。"""
    with pytest.raises(ValueError) as exc_info:
        TlFhEnterStage(test_context, 9)
    message = str(exc_info.value)
    assert '水晶-关卡9' in message, f'失败消息应写明要找的区域:{message!r}'
    assert '水晶-关卡10' in message and '水晶-关卡11' in message, (
        f'失败消息应列出可用的水晶区域:{message!r}')


def test_crystal_click_capped_then_sixth_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点水晶三步统一写法的上限与边界:
    1) 编队屏双锚一直不出现:点满 6 次转失败,不再点第 7 次;
    2) 第 6 次点完编队屏出现:节点算成功,不再点第 7 次
       (上限判断若写在到达验证之前,第 6 次的结果就验不到)。"""
    _require_screens(test_context, [_CLEARED_FRAME, _TEAM_FRAME])
    limit = TlFhEnterStage._CRYSTAL_CLICK_LIMIT

    # 1) 页面不动:点满上限转失败
    phases_stay = [{'frame': _CLEARED_FRAME}]
    fixture_controller.set_phases(phases_stay)
    _stub_screen_check(monkeypatch, fixture_controller, phases_stay)
    _stub_drags(fixture_controller, monkeypatch)
    op = _WatchedEnterStage(test_context, _STAGE)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, '编队屏不出现应转失败而非一直点'
    assert f'点了 {limit} 次' in (result.status or ''), (
        f'失败消息应写明点了几次:{result.status!r}')
    assert '水晶-关卡11' in (result.status or ''), (
        f'失败消息应写明点的是哪个区域:{result.status!r}')
    assert '忘却之庭-编队 没出现' in (result.status or ''), (
        f'失败消息应写明等的到达证据:{result.status!r}')
    assert _clicks_in(fixture_controller, test_context,
                      _CLEARED_SCREEN, '水晶-关卡11') == limit, (
        f'应点满 {limit} 次即停,不再点第 {limit + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    assert len(fixture_controller.recorded_clicks) == limit, (
        f'不应点别处:{fixture_controller.recorded_clicks}')

    # 2) 第 6 次点完编队屏出现:成功且恰好 6 次点击
    phases_arrive = [
        {'frame': _CLEARED_FRAME,
         'exit': ('on_click_in', _CLEARED_SCREEN, '水晶-关卡11')},
    ] * limit + [{'frame': _TEAM_FRAME}]
    fixture_controller.set_phases(phases_arrive)
    _stub_screen_check(monkeypatch, fixture_controller, phases_arrive)
    _stub_drags(fixture_controller, monkeypatch)
    op2 = _WatchedEnterStage(test_context, _STAGE)
    op2._init_watchdog()
    result2 = _run_execute(test_context, op2)

    assert result2.success, (
        f'第 {limit} 次点完编队屏出现应算成功:status={result2.status!r} '
        f'phase_idx={fixture_controller.phase_idx}')
    assert _clicks_in(fixture_controller, test_context,
                      _CLEARED_SCREEN, '水晶-关卡11') == limit, (
        f'第 {limit} 次点完后不应再点第 {limit + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == limit, (
        f'应推进到编队屏帧:phase_idx={fixture_controller.phase_idx}')


def test_layout_not_recognized_fails_without_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """拖完认不出布局(停在末关未解锁的帧,没有星启面板):「认布局」看满三张
    零点击失败,消息列着认过的布局画面名,带着「不要按坐标点水晶」。"""
    _require_screens(test_context, [_NO_PANEL_FRAME])
    phases = [{'frame': _NO_PANEL_FRAME}]
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, fixture_controller, phases)
    drags = _stub_drags(fixture_controller, monkeypatch)
    op = _WatchedEnterStage(test_context, _STAGE)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, '认不出布局应零点击失败,而不是往下点'
    assert not fixture_controller.recorded_clicks, (
        f'认不出布局不应点击:{fixture_controller.recorded_clicks}')
    assert len(drags) == TlFhEnterStage.DRAG_TO_END_TIMES, (
        f'失败发生在拖完以后的「认布局」,拖拽应已做完:{len(drags)}')
    assert _CLEARED_SCREEN in (result.status or ''), (
        f'失败消息应列着认过的布局画面名:{result.status!r}')
    assert '不要按坐标点水晶' in (result.status or ''), (
        f'失败消息应带着「不要按坐标点水晶」:{result.status!r}')
