"""GuideReadEchoOfWarTarget 流程测试(fixture 剧本 + 真实归档帧,不连真游戏)。

锁设计约定(出处:src/sr_od/interastral_peace_guide/guide_read_echo_of_war_target.py
的节点图与 docstring;帧素材 = 测试仓 screens/指南-生存索引/ 的实机归档帧):

- 没目标那一帧从头演到尾:导航三步全委托子操作单元、「回到页顶」拖拽后读取,
  状态 STATUS_NO_TARGET,data 是三键字典(boss_name 空串、mission_id 空串),
  全程没有任何点击落在「首领首行-进入」的位置上;
- 帧上一直读不到横幅(下滚到底帧):读取重试到上限以后以 STATUS_UNREADABLE
  成功结束(不是失败),读取结果不存到属性。

子操作单元桩成记录调用顺序的假实现;读取走真实识别函数。
"""

from __future__ import annotations

import pytest

import sr_od.interastral_peace_guide.guide_read_echo_of_war_target as op_module
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.interastral_peace_guide.guide_enter_cultivation_target_row import (
    BACK_TO_TOP_DRAG_TIMES,
)
from sr_od.interastral_peace_guide.guide_read_echo_of_war_target import (
    GuideReadEchoOfWarTarget,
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
FRAME_NO_TARGET = (SCREEN, '历战余响-无目标')
FRAME_SCROLLED = (SCREEN, '历战余响-下滚到底')

# 画面档「首领首行-进入」的位置框,点击落点断言用
RECT_ENTER = [1480, 540, 1660, 612]

# 数据字典的三键,类说明写定的对外契约
DATA_KEYS = {'boss_name', 'mission_id', 'detail'}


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
                recorder.calls.append(f'tab:{tab.cn}')

            def execute(self) -> OperationResult:
                return OperationResult(success=True)

        class FakeCategory:
            def __init__(self, ctx, target) -> None:
                recorder.calls.append(f'category:{target.cn}')

            def execute(self) -> OperationResult:
                return OperationResult(success=True)

        monkeypatch.setattr(op_module, 'GuideOpen', FakeOpen)
        monkeypatch.setattr(op_module, 'GuideChooseTab', FakeTab)
        monkeypatch.setattr(op_module, 'GuideChooseCategory', FakeCategory)


class _WatchedRead(WatchdogOperationMixin, GuideReadEchoOfWarTarget):
    """带看门狗 + 关闭游戏窗口前置(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 30

    def __init__(self, ctx) -> None:
        GuideReadEchoOfWarTarget.__init__(self, ctx)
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


@pytest.fixture()
def drag_calls(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> list:
    """独立记录 drag_to 调用(FixtureController 把拖拽混进 recorded_clicks)。"""
    calls: list = []

    def spy(end, start=None, duration: float = 0.5) -> None:
        calls.append((end, start))

    monkeypatch.setattr(test_context.controller, 'drag_to', spy)
    return calls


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


def test_no_target_frame_full_flow(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    drag_calls: list,
) -> None:
    """没目标那一帧从头演到尾:三步导航按序委托、读取后以没有培养目标结束,零点击。"""
    _require_screens(test_context, [FRAME_NO_TARGET])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    fixture_controller.set_phases([{'frame': FRAME_NO_TARGET}])
    op = _WatchedRead(test_context)
    result = _run_execute(test_context, op)

    assert result.success and result.status == GuideReadEchoOfWarTarget.STATUS_NO_TARGET, (
        f'应读出没有培养目标:status={result.status!r} data={result.data!r}')
    assert recorder.calls == ['open', 'tab:生存索引', 'category:历战余响'], (
        f'导航三步应按序委托子操作单元:{recorder.calls}')
    assert len(drag_calls) == BACK_TO_TOP_DRAG_TIMES, f'应先拖回页顶:{drag_calls}'
    assert set(result.data.keys()) == DATA_KEYS, f'data 应是三键字典:{result.data!r}'
    assert result.data['boss_name'] == '' and result.data['mission_id'] == '', (
        f'没目标不读名字、无对上关卡:{result.data!r}')
    enter_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, RECT_ENTER)]
    assert enter_clicks == [], f'读页签零消耗,不应有任何点击落在「进入」上:{fixture_controller.recorded_clicks}'
    assert op.reading is not None and op.reading.boss_name == '', f'读取结果应存到属性:{op.reading!r}'


def test_unreadable_after_retry(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """帧上一直读不到横幅:重试到上限以后以页签没读出来成功结束,不是失败。"""
    _require_screens(test_context, [FRAME_SCROLLED])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    fixture_controller.set_phases([{'frame': FRAME_SCROLLED}])
    op = _WatchedRead(test_context)
    result = _run_execute(test_context, op)

    assert result.success and result.status == GuideReadEchoOfWarTarget.STATUS_UNREADABLE, (
        f'读不出应是成功结束的页签没读出来:status={result.status!r}')
    assert result.data['boss_name'] == '' and result.data['mission_id'] == '', (
        f'没读出来时名字与关卡都是空:{result.data!r}')
    assert op.reading is None, f'页签没读出来时不存读取结果:{op.reading!r}'
