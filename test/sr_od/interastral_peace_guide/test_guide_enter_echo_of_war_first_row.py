"""GuideEnterEchoOfWarFirstRow 流程测试(fixture 剧本 + 真实归档帧,不连真游戏)。

锁设计约定(出处:src/sr_od/interastral_peace_guide/guide_enter_echo_of_war_first_row.py
的节点图与 docstring;帧素材 = 测试仓 screens/指南-生存索引/ 的实机归档帧 +
screens/挑战副本-历战余响/挑战面板.webp):

- 页顶帧上点了「进入」、画面换成周本面板帧以后以「已进入首行」结束,
  「进入」只被点了一次(点完只验证落点,不重点);
- 点了以后画面一直是页顶帧:等面板重试到上限以后失败,状态
  「点了首行进入没落到挑战画面」,全程只点了一次;
- 点了以后画面换成提前解锁提示框帧(帧素材 = screens/星际和平指南-提前解锁提示/):
  等面板的轮次里点一次「确认」落到面板,不点「取消」,不碰勾选框。

导航三步桩成假实现;页顶识别、「进入」点击、提示框识别与点击、面板画面判定走真实识别。
"""

from __future__ import annotations

import pytest

import sr_od.interastral_peace_guide.guide_enter_echo_of_war_first_row as op_module
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.interastral_peace_guide.guide_enter_echo_of_war_first_row import (
    GuideEnterEchoOfWarFirstRow,
)
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

SCREEN = '指南-生存索引'
FRAME_TOP = (SCREEN, '历战余响-无目标')
FRAME_PANEL = ('挑战副本-历战余响', '挑战面板')
FRAME_PROMPT = ('星际和平指南-提前解锁提示', '弹窗-提前解锁')
PROMPT_SCREEN = '星际和平指南-提前解锁提示'

# 画面档「首领首行-进入」的位置框,点击落点断言用
RECT_ENTER = [1480, 540, 1660, 612]


class _Recorder:
    """记录子操作单元的调用顺序。"""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        recorder = self

        class FakeOpen:
            def __init__(self, ctx) -> None:
                recorder.calls.append('open')

            def execute(self) -> OperationResult:
                return OperationResult(success=True)

        class FakeTab:
            def __init__(self, ctx, tab) -> None:
                recorder.calls.append('tab')

            def execute(self) -> OperationResult:
                return OperationResult(success=True)

        class FakeCategory:
            def __init__(self, ctx, target) -> None:
                recorder.calls.append('category')

            def execute(self) -> OperationResult:
                return OperationResult(success=True)

        monkeypatch.setattr(op_module, 'GuideOpen', FakeOpen)
        monkeypatch.setattr(op_module, 'GuideChooseTab', FakeTab)
        monkeypatch.setattr(op_module, 'GuideChooseCategory', FakeCategory)


class _WatchedEnter(WatchdogOperationMixin, GuideEnterEchoOfWarFirstRow):
    """带看门狗 + 关闭游戏窗口前置(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx) -> None:
        GuideEnterEchoOfWarFirstRow.__init__(self, ctx)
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


def _in_rect(pos, rect: list[int]) -> bool:
    return rect[0] <= pos.x <= rect[2] and rect[1] <= pos.y <= rect[3]


def _area_rect(test_context: SrTestContext, screen_name: str, area_name: str) -> list[int]:
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'画面档缺失区域:{screen_name}.{area_name}'
    return [area.rect.x1, area.rect.y1, area.rect.x2, area.rect.y2]


def test_enter_panel_once(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """页顶点「进入」落面板:以已进入首行结束,进入只点一次。"""
    _require_screens(test_context, [FRAME_TOP, FRAME_PANEL])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    fixture_controller.set_phases([
        {'frame': FRAME_TOP, 'exit': ('on_click_in', RECT_ENTER)},
        {'frame': FRAME_PANEL},
    ])
    op = _WatchedEnter(test_context)
    result = _run_execute(test_context, op)

    assert result.success and result.status == GuideEnterEchoOfWarFirstRow.STATUS_ENTERED, (
        f'应点进入落到面板:status={result.status!r}')
    assert recorder.calls == ['open', 'tab', 'category'], f'导航三步应按序委托:{recorder.calls}'
    enter_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, RECT_ENTER)]
    assert len(enter_clicks) == 1, f'「进入」只应点一次:{fixture_controller.recorded_clicks}'


def test_panel_never_appears_fails_once_clicked(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点了以后画面一直是页顶帧:等面板重试到上限失败,全程只点一次。"""
    _require_screens(test_context, [FRAME_TOP])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    fixture_controller.set_phases([
        {'frame': FRAME_TOP, 'exit': ('on_click_in', RECT_ENTER)},
        {'frame': FRAME_TOP},
    ])
    op = _WatchedEnter(test_context)
    result = _run_execute(test_context, op)

    assert not result.success, f'面板一直不出现应以失败结束:{result.status!r}'
    assert result.status == '点了首行进入没落到挑战画面', f'status={result.status!r}'
    enter_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, RECT_ENTER)]
    assert len(enter_clicks) == 1, f'「进入」只应点一次,等面板不重点:{fixture_controller.recorded_clicks}'


def test_prompt_confirmed_once_then_enters(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点「进入」后画面是提前解锁提示框:点一次「确认」落到面板,以已进入首行结束;
    不点「取消」,不碰勾选框。"""
    _require_screens(test_context, [FRAME_TOP, FRAME_PROMPT, FRAME_PANEL])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    fixture_controller.set_phases([
        {'frame': FRAME_TOP, 'exit': ('on_click_in', RECT_ENTER)},
        {'frame': FRAME_PROMPT, 'exit': ('on_click_in', PROMPT_SCREEN, '按钮-确认')},
        {'frame': FRAME_PANEL},
    ])
    op = _WatchedEnter(test_context)
    result = _run_execute(test_context, op)

    assert result.success and result.status == GuideEnterEchoOfWarFirstRow.STATUS_ENTERED, (
        f'提示框点确认后应落到面板:status={result.status!r}')
    rect_confirm = _area_rect(test_context, PROMPT_SCREEN, '按钮-确认')
    confirm_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, rect_confirm)]
    assert len(confirm_clicks) == 1, f'「确认」只应点一次:{fixture_controller.recorded_clicks}'
    for area_name in ['按钮-取消', '勾选框-不再弹出']:
        rect = _area_rect(test_context, PROMPT_SCREEN, area_name)
        assert not any(_in_rect(p, rect) for p in fixture_controller.recorded_clicks), (
            f'不应点{area_name}:{fixture_controller.recorded_clicks}')
