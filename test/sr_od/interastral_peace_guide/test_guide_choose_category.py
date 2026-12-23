"""GuideChooseCategory 流程测试(fixture 剧本 + 真实归档帧,不连真游戏)。

锁设计约定(出处:src/sr_od/interastral_peace_guide/guide_choose_category.py
的节点图与类说明;帧素材 = 测试仓 screens/指南-生存索引/ 的实机归档帧):

- 「分类列表」一个字都没识别到(画面还没画完):不做任何拖动、等 1 秒重试,
  下一帧识别到目标后选上(空帧识别用桩:第一次区域 OCR 返回空,其余走真实识别);
- 左列有字但没找到目标(目标不在可见类目里):先把列表往回拖到顶部再重认,
  下一帧有目标就选上,不往深处拖。

识别与点击走真实 OCR(帧一「三格-饰品提取」左列无「历战余响」、帧二
「历战余响-无目标」左列有,经实帧核对)。拖拽用桩记录方向与落点,推进
靠框架轮次截图(on_polls)。
"""

from __future__ import annotations

import pytest
from cv2.typing import MatLike

from one_dragon.base.geometry.point import Point
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from sr_od.interastral_peace_guide.guide_choose_category import (
    GuideChooseCategory,
)
from sr_od.interastral_peace_guide.guide_def import GuideCategory
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

SCREEN = '指南-生存索引'
FRAME_ORNAMENT = (SCREEN, '三格-饰品提取')
FRAME_ECHO = (SCREEN, '历战余响-无目标')


class _DragRecorder:
    """记录拖拽(方向与参数);不推进剧本,画面推进由 on_polls 负责。"""

    def __init__(self, monkeypatch: pytest.MonkeyPatch,
                 fixture_controller: FixtureController) -> None:
        self.drags: list[tuple[Point, Point | None, float]] = []
        ctrl = fixture_controller

        def _record_drag(end: Point, start: Point | None = None,
                         duration: float = 0.5) -> None:
            self.drags.append((end, start, duration))

        monkeypatch.setattr(ctrl, 'drag_to', _record_drag)


class _WatchedChoose(WatchdogOperationMixin, GuideChooseCategory):
    """带看门狗 + 关闭游戏窗口前置(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 30

    def __init__(self, ctx: SrTestContext, target: GuideCategory) -> None:
        GuideChooseCategory.__init__(self, ctx, target)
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


def _run_execute(test_context: SrTestContext, op: GuideChooseCategory) -> OperationRoundResult:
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


def _make_category(test_context: SrTestContext, cn: str) -> GuideCategory:
    tab = test_context.guide_data.best_match_tab_by_name('生存索引')
    return test_context.guide_data.best_match_category_by_name(cn, tab)


def _category_click_in_list(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> bool:
    return fixture_controller.click_hit_area('星际和平指南', '分类列表')


def test_empty_category_list_waits_then_chooses(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第一帧「分类列表」一个字都没识别到:不拖动、等下一帧重试;识别到目标后选上。"""
    _require_screens(test_context, [FRAME_ORNAMENT])
    recorder = _DragRecorder(monkeypatch, fixture_controller)
    real_get = test_context.ocr_service.get_ocr_result_map
    calls = {'n': 0}

    def _empty_first_call(image: MatLike, **kwargs) -> dict:
        calls['n'] += 1
        if calls['n'] == 1:  # 第一次=第一轮空帧的区域识别
            return {}
        return real_get(image=image, **kwargs)

    monkeypatch.setattr(test_context.ocr_service, 'get_ocr_result_map', _empty_first_call)
    fixture_controller.set_phases([{'frame': FRAME_ORNAMENT}])
    op = _WatchedChoose(test_context, _make_category(test_context, '培养目标'))
    result = _run_execute(test_context, op)

    assert result.success, f'下一帧有目标应选上:status={result.status!r}'
    assert recorder.drags == [], f'空帧上不应有任何拖动:{recorder.drags}'
    assert len(fixture_controller.recorded_clicks) == 1, (
        f'应只点一次类目:{fixture_controller.recorded_clicks}'
    )
    assert _category_click_in_list(test_context, fixture_controller), (
        f'点击应落在分类列表内:{fixture_controller.recorded_clicks}'
    )


def test_not_at_top_drags_back_then_chooses(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第一帧左列有别的类目但没有目标:先往回拖到顶部再重认;下一帧有目标就选上,
    不往深处拖。"""
    _require_screens(test_context, [FRAME_ORNAMENT, FRAME_ECHO])
    recorder = _DragRecorder(monkeypatch, fixture_controller)
    # 轮次推进:等待画面加载、第一轮找类目(帧一无目标,拖回顶)共两次框架截图
    fixture_controller.set_phases([
        {'frame': FRAME_ORNAMENT, 'exit': ('on_polls', 2)},
        {'frame': FRAME_ECHO},
    ])
    op = _WatchedChoose(test_context, _make_category(test_context, '历战余响'))
    result = _run_execute(test_context, op)

    assert result.success, f'回顶后下一帧有目标应选上:status={result.status!r}'
    assert len(recorder.drags) == 2, (
        f'回顶应连拖两次、不应往深处拖:{recorder.drags}'
    )
    for end, start, _duration in recorder.drags:
        assert start is not None and end.y > start.y, (
            f'回顶拖拽应手指下滑(终点在下),不该往深处拖:{recorder.drags}'
        )
    assert len(fixture_controller.recorded_clicks) == 1, (
        f'应只点一次类目:{fixture_controller.recorded_clicks}'
    )
    assert _category_click_in_list(test_context, fixture_controller), (
        f'点击应落在分类列表内:{fixture_controller.recorded_clicks}'
    )
