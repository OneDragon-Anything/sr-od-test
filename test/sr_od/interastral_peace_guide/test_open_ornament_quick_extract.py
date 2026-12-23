"""OpenOrnamentQuickExtract 流程测试(fixture 剧本 + 真实归档帧,不连真游戏)。

锁设计约定(出处:src/sr_od/interastral_peace_guide/open_ornament_quick_extract.py
的节点图与 docstring;帧素材 = 测试仓 screens/指南-生存索引/ 的实机归档帧 +
screens/指南-生存索引-快速提取弹窗/页顶.webp):

- 停在别的分类页:选完分类先刷新截图再找横幅(此时已停在饰品提取分类、
  横幅命中),只选一次分类;点一次「前往提取」,窗口标题出现才成功,
  返回右上真实识别读出的 12/12;
- 选完分类横幅没命中:重选一次分类、不拖右栏(这个分类页的横幅不跟着
  列表滚动),横幅命中才继续往下走;
- 点了「前往提取」窗口一直没出来:等满 POPUP_WAIT_ROUNDS 轮按
  「快速提取弹窗没打开」失败,「前往提取」只点了一次。

导航三步桩成假实现;横幅识别、「前往提取」点击、窗口标题识别、右上数量
识别走真实识别。op 的 mouse_move 用桩补(FixtureController 基类缺位,
先例 test_shop_buy_goods.py)。
"""

from __future__ import annotations

import pytest

import sr_od.interastral_peace_guide.open_ornament_quick_extract as op_module
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.interastral_peace_guide.open_ornament_quick_extract import (
    OpenOrnamentQuickExtract,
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
SCREEN_WINDOW = '指南-生存索引-快速提取弹窗'
FRAME_OTHER = (SCREEN, '两格-侵蚀隧洞')
FRAME_ORNAMENT = (SCREEN, '三格-饰品提取')
FRAME_WINDOW = (SCREEN_WINDOW, '页顶')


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


class _WatchedOpen(WatchdogOperationMixin, OpenOrnamentQuickExtract):
    """带看门狗 + 关闭游戏窗口前置(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx) -> None:
        OpenOrnamentQuickExtract.__init__(self, ctx)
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


def _in_rect(pos, rect: list[int]) -> bool:
    return rect[0] <= pos.x <= rect[2] and rect[1] <= pos.y <= rect[3]


def _area_rect(test_context: SrTestContext, screen_name: str, area_name: str) -> list[int]:
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'画面档缺失区域:{screen_name}.{area_name}'
    return [area.rect.x1, area.rect.y1, area.rect.x2, area.rect.y2]


def test_other_category_opens_window_with_single_category_choice(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """停在别的分类页:选完分类刷新截图后横幅已命中,只选一次分类;
    点一次「前往提取」,窗口标题出现才成功,返回右上读出的 12/12。"""
    _require_screens(test_context, [FRAME_OTHER, FRAME_ORNAMENT, FRAME_WINDOW])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    # 轮数推进:打开指南、选生存索引、选分类轮的框架截图共三次都在别的分类页,
    # 选分类节点里刷新的那次截图起已是饰品提取分类页
    fixture_controller.set_phases([
        {'frame': FRAME_OTHER, 'exit': ('on_polls', 3)},
        {'frame': FRAME_ORNAMENT, 'exit': ('on_click_in', SCREEN, '按钮-前往提取')},
        {'frame': FRAME_WINDOW},
    ])
    op = _WatchedOpen(test_context)
    result = _run_execute(test_context, op)

    assert result.success, f'应开窗并读出数量:status={result.status!r}'
    assert result.data == {'deep_qty': 12, 'deep_limit': 12}, f'data={result.data!r}'
    assert recorder.calls == ['open', 'tab', 'category'], (
        f'刷新截图后横幅应命中,只选一次分类:{recorder.calls}')
    rect_goto = _area_rect(test_context, SCREEN, '按钮-前往提取')
    goto_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, rect_goto)]
    assert len(goto_clicks) == 1, f'「前往提取」只应点一次:{fixture_controller.recorded_clicks}'
    assert len(fixture_controller.recorded_clicks) == 1, (
        f'横幅命中时只该点「前往提取」,不该有别的点击:{fixture_controller.recorded_clicks}')


def test_banner_missing_rechooses_without_drag(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """选完分类横幅没命中:重选一次分类、不拖右栏(这个分类页的横幅不跟着列表滚动),
    横幅命中才继续,之后照常开窗读数。"""
    _require_screens(test_context, [FRAME_OTHER, FRAME_ORNAMENT, FRAME_WINDOW])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    # 轮数推进:打开指南、选生存索引、选分类第一轮的框架截图和刷新截图共四次都在别的分类页,
    # 重选后的框架截图起才是饰品提取分类页
    fixture_controller.set_phases([
        {'frame': FRAME_OTHER, 'exit': ('on_polls', 4)},
        {'frame': FRAME_ORNAMENT, 'exit': ('on_click_in', SCREEN, '按钮-前往提取')},
        {'frame': FRAME_WINDOW},
    ])
    op = _WatchedOpen(test_context)
    result = _run_execute(test_context, op)

    assert result.success, f'应开窗并读出数量:status={result.status!r}'
    assert result.data == {'deep_qty': 12, 'deep_limit': 12}, f'data={result.data!r}'
    assert recorder.calls == ['open', 'tab', 'category', 'category'], (
        f'横幅没命中应再选一次分类:{recorder.calls}')
    assert len(fixture_controller.recorded_clicks) == 1, (
        f'重选分类不应拖动右栏,只应点一次前往提取:{fixture_controller.recorded_clicks}')
    rect_goto = _area_rect(test_context, SCREEN, '按钮-前往提取')
    goto_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, rect_goto)]
    assert len(goto_clicks) == 1, f'「前往提取」只应点一次:{fixture_controller.recorded_clicks}'


def test_window_never_opens_fails_once_clicked(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点了「前往提取」画面一直是分类页:等满 4 轮按「快速提取弹窗没打开」失败,
    「前往提取」只点了一次。"""
    _require_screens(test_context, [FRAME_ORNAMENT])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    fixture_controller.set_phases([
        {'frame': FRAME_ORNAMENT, 'exit': ('on_click_in', SCREEN, '按钮-前往提取')},
        {'frame': FRAME_ORNAMENT},
    ])
    op = _WatchedOpen(test_context)
    result = _run_execute(test_context, op)

    assert not result.success, f'窗口一直没出现应以失败结束:{result.status!r}'
    assert result.status == '快速提取弹窗没打开', f'status={result.status!r}'
    assert recorder.calls == ['open', 'tab', 'category'], f'导航三步:{recorder.calls}'
    rect_goto = _area_rect(test_context, SCREEN, '按钮-前往提取')
    goto_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, rect_goto)]
    assert len(goto_clicks) == 1, f'「前往提取」只应点一次,等窗不重点:{fixture_controller.recorded_clicks}'
