"""DivUniEnter(进入差分宇宙入口)流程测试。

fixture 剧本驱动完整 ``execute()``(假控制器 + 测试仓归档样本图),识别走
真实 OCR/模板;三个指南子 op(GuideOpen/GuideChooseTab/GuideChooseCategory)
是现成独立单元,桩掉 execute 只锁本 op 的调用序与路由。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-1.md):
- 起点判定:先排除「在对局里」(对局探索帧与「大世界-普通」双精准命中,
  画面判定兜不住,靠「差分宇宙-探索」的「楼层类型」识别);已在「差分宇宙」
  直接成功(零点击、子 op 不跑);在「大世界-普通」走指南链;其它画面显式失败;
- 子 op 调用序:打开指南 → 选旷宇纷争页签 → 选差分宇宙分类;
- 终点跳转:点「指南-旷宇纷争」的「按钮-前往参与」,以「差分宇宙」的
  「标题-差分宇宙」出现为到达证据。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import one_dragon.base.operation.operation as operation_module
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.screen.screen_utils import FindAreaResultEnum, OcrClickResultEnum
from sr_od.application.div_uni.operations.entry.div_uni_enter import DivUniEnter
from sr_od.interastral_peace_guide.guid_choose_tab import GuideChooseTab
from sr_od.interastral_peace_guide.guide_choose_category import GuideChooseCategory
from sr_od.interastral_peace_guide.open_guide import GuideOpen

_WORLD_FRAME: tuple[str, str] = ('大世界', '普通')
_GUIDE_FRAME: tuple[str, str] = ('指南-旷宇纷争', '默认')
_ENTRY_FRAME: tuple[str, str] = ('差分宇宙', '入口')
_EXPLORE_FLOOR_ANCHOR: tuple[str, str] = ('差分宇宙-探索', '楼层类型')


class _WatchedDivUniEnter(WatchdogOperationMixin, DivUniEnter):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniEnter.__init__(self, ctx)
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


def _stub_guide_ops(monkeypatch: pytest.MonkeyPatch, calls: list[str]) -> None:
    """桩三个指南子 op 的 execute:记录调用序并返回成功。"""

    def _make_fake(name: str):
        def _fake_execute(self) -> OperationResult:
            calls.append(name)
            return OperationResult(success=True, status=f'{name}成功')
        return _fake_execute

    monkeypatch.setattr(GuideOpen, 'execute', _make_fake('GuideOpen'))
    monkeypatch.setattr(GuideChooseTab, 'execute', _make_fake('GuideChooseTab'))
    monkeypatch.setattr(GuideChooseCategory, 'execute', _make_fake('GuideChooseCategory'))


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


def test_enter_from_normal_world(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """从大世界走全链:起点判定 → 打开指南 → 页签 → 分类 → 前往参与 → 入口。

    页签/分类两个子 op 节点不读屏(桩),帧推进靠 screenshot 轮询
    (每个节点进前截一帧);「前往参与」点击落到建档 rect 内才推进到入口帧。"""
    frames = [_WORLD_FRAME, _GUIDE_FRAME, _GUIDE_FRAME, _GUIDE_FRAME, _ENTRY_FRAME]
    _require_screens(test_context, frames)
    calls: list[str] = []
    _stub_guide_ops(monkeypatch, calls)
    fixture_controller.set_phases([
        # 起点判定帧:大世界(下一帧由打开指南节点的截图轮询消费)
        {'frame': _WORLD_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _GUIDE_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _GUIDE_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _GUIDE_FRAME, 'exit': ('on_click_in', '指南-旷宇纷争', '按钮-前往参与')},
        {'frame': _ENTRY_FRAME},
    ])
    op = _WatchedDivUniEnter(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'入口全链未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == DivUniEnter.STATUS_REACHED_ENTRY, (
        f'应以「已到差分宇宙入口」收尾:status={result.status!r}')
    assert calls == ['GuideOpen', 'GuideChooseTab', 'GuideChooseCategory'], (
        f'指南子 op 调用序漂移:{calls}')
    assert fixture_controller.click_hit_area('指南-旷宇纷争', '按钮-前往参与'), (
        '「前往参与」点击缺失')
    assert fixture_controller.phase_idx == 4, (
        f'应推进到差分宇宙入口帧:phase_idx={fixture_controller.phase_idx}')


def test_already_at_entry_short_circuits(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点已是差分宇宙入口:直接成功,零点击、指南子 op 不跑。"""
    _require_screens(test_context, [_ENTRY_FRAME])
    calls: list[str] = []
    _stub_guide_ops(monkeypatch, calls)
    fixture_controller.set_phases([{'frame': _ENTRY_FRAME}])
    op = _WatchedDivUniEnter(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'已在入口应直接成功:status={result.status!r}'
    assert result.status == DivUniEnter.STATUS_AT_ENTRY, (
        f'status 应为已在入口:status={result.status!r}')
    assert calls == [], f'已在入口不应调用指南子 op:{calls}'
    assert fixture_controller.recorded_clicks == [], (
        f'已在入口不应有任何点击:{fixture_controller.recorded_clicks}')


def test_in_run_start_fails_without_any_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点在对局探索画面:先判「差分宇宙-探索」的「楼层类型」命中 → 显式失败,
    零点击、不开指南、不走画面判定(对局探索帧与「大世界-普通」双精准命中,
    画面判定兜不住,排除判定必须在前)。

    样本缺口说明:「差分宇宙-探索」帧未归档进测试仓,按节点级识别桩手法
    (同 test_wait_mission_loaded)只伪造该 area 命中,其余走真实 execute();
    画面判定函数改为必炸桩,锁「排除判定先于画面判定」的次序。"""
    _require_screens(test_context, [_ENTRY_FRAME])  # 任意归档帧当底,识别已桩
    calls: list[str] = []
    _stub_guide_ops(monkeypatch, calls)
    stub_clicks: list[tuple[str, str]] = []

    def _fake_find_area(ctx, screen, screen_name, area_name, **kwargs):
        return (FindAreaResultEnum.TRUE
                if (screen_name, area_name) == _EXPLORE_FLOOR_ANCHOR
                else FindAreaResultEnum.FALSE)

    def _fake_find_and_click_area(ctx, screen, screen_name, area_name, **kwargs):
        stub_clicks.append((screen_name, area_name))
        return OcrClickResultEnum.OCR_CLICK_SUCCESS

    def _forbidden_get_match_screen_name(ctx, screen, screen_name_list=None,
                                         crop_first=True):
        raise AssertionError('对局内起点应在画面判定之前就失败,不应走到画面判定')

    monkeypatch.setattr(operation_module, 'screen_utils', SimpleNamespace(
        find_area=_fake_find_area,
        find_and_click_area=_fake_find_and_click_area,
        get_match_screen_name=_forbidden_get_match_screen_name,
    ))
    fixture_controller.set_phases([{'frame': _ENTRY_FRAME}])
    op = _WatchedDivUniEnter(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, (
        f'在对局内起步应显式失败:status={result.status!r}')
    assert result.status == '当前在差分宇宙对局内，要先暂离', (
        f'失败 status 应为对局内提示:status={result.status!r}')
    assert fixture_controller.recorded_clicks == [] and stub_clicks == [], (
        f'对局内起步不应有任何点击:{fixture_controller.recorded_clicks} {stub_clicks}')
    assert calls == [], f'对局内起步不应调用指南子 op:{calls}'
