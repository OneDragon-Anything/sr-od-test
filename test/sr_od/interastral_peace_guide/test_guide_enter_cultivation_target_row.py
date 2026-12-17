"""GuideEnterCultivationTargetRow 流程测试(fixture 剧本,不连真游戏)。

锁设计约定(出处:src/sr_od/interastral_peace_guide/guide_enter_cultivation_target_row.py
的节点图与 docstring;帧素材 = 测试仓 screens/指南-生存索引/ 的实机归档帧):

- 从头读时「回到页顶」先点「条目-培养目标」、再把列表拖回顶部,拖拽次数等于常量、
  方向是手指从上往下;
- 有行时点选中行的「进入」正好一次(点击后只验证不再点);
- 没有可刷的行(STATUS_IDLE)时一次都不点「进入」;
- 第一屏没有可刷的行、自己看的段没读完:拖动一次列表再读,第二次读传的
  band_above 是上一屏的 band_at_bottom;
- 读到了排在后面段的小标题(自己看的段读完):不再续读拖拽,以 STATUS_IDLE 结束;
- 拖动以后读到的文字和拖以前一样(拖不动=到底):不再拖,以 STATUS_IDLE 结束;
- 传了 after_y(换行再进):不点「条目-培养目标」、不拖。

「等待加载-」区域的验证在无等待加载归档帧的环境下按区域名桩成命中:
锁的是「有加载证据就结束」的路由,识别归实机验证。
"""

from __future__ import annotations

import pytest

from one_dragon.base.operation.operation_round_result import OperationRoundResult
from sr_od.interastral_peace_guide.guide_def import (
    CultivationTargetBand,
    GuideCategory,
    GuideMission,
    GuideTab,
)
from sr_od.interastral_peace_guide.guide_enter_cultivation_target_row import (
    BACK_TO_TOP_DRAG_TIMES,
    GuideEnterCultivationTargetRow,
)
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

STATUS_ENTERED = GuideEnterCultivationTargetRow.STATUS_ENTERED
STATUS_IDLE = GuideEnterCultivationTargetRow.STATUS_IDLE

SCREEN = '指南-生存索引'
FRAME_WITH_TARGET = (SCREEN, '培养目标-有目标')
FRAME_FULL = (SCREEN, '培养目标-养满')
FRAME_SCROLLED = (SCREEN, '培养目标-下滚到底')

# 取证 13/10 记录的「进入」位置框(全屏坐标),点击落点断言用
RECT_CAVERN_1 = [1452, 693, 1635, 743]
RECT_CAVERN_2 = [1452, 828, 1635, 878]
RECT_ORNAMENT_1 = [1512, 658, 1635, 708]
# 画面档「条目-培养目标」的位置框,after_y 路不点它的断言用
RECT_ENTRY = [275, 290, 670, 400]

_TAB = GuideTab('生存索引')


def _make_mission(cate_name: str, bands: tuple[CultivationTargetBand, ...], power: int) -> GuideMission:
    cate = GuideCategory(_TAB, cate_name)
    return GuideMission(cate, '按养成目标', power,
                        target_page='培养目标', target_bands=bands, target_cate=cate_name)


class _WatchedEnter(WatchdogOperationMixin, GuideEnterCultivationTargetRow):
    """带看门狗 + 关闭游戏窗口前置(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 30

    def __init__(self, ctx, mission, max_power=0, ornament_qty=0, after_y=-1,
                 band_above=CultivationTargetBand.MATERIAL) -> None:
        GuideEnterCultivationTargetRow.__init__(
            self, ctx, mission, max_power=max_power, ornament_qty=ornament_qty,
            after_y=after_y, band_above=band_above)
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
    # op 的「进入」手法是 mouse_move 后 click()(不带 pos):把最近一次 mouse_move 的位置带给 click 供记录
    moved_pos: list = []

    def mouse_move_spy(pos) -> None:
        moved_pos.append(pos)

    raw_click = ctrl.click

    def click_with_pos(pos=None, press_time: float = 0, **kwargs):
        if pos is None and moved_pos:
            pos = moved_pos[-1]
        return raw_click(pos=pos, press_time=press_time, **kwargs)

    monkeypatch.setattr(ctrl, 'mouse_move', mouse_move_spy, raising=False)
    monkeypatch.setattr(ctrl, 'click', click_with_pos, raising=False)
    return ctrl


@pytest.fixture()
def drag_calls(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> list:
    """独立记录 drag_to 调用(FixtureController 把拖拽混进 recorded_clicks)。"""
    calls: list = []

    def spy(end, start=None, duration: float = 0.5) -> None:
        calls.append((end, start))

    monkeypatch.setattr(test_context.controller, 'drag_to', spy)
    return calls


@pytest.fixture()
def band_above_calls(monkeypatch: pytest.MonkeyPatch) -> list:
    """记录 op 每次读当前屏传的 band_above(操作单元模块命名空间里替换)。"""
    import sr_od.interastral_peace_guide.cultivation_target_reader as reader_module
    import sr_od.interastral_peace_guide.guide_enter_cultivation_target_row as op_module

    calls: list = []
    real = reader_module.read_cultivation_target_rows

    def spy(ctx, screen, band_above=CultivationTargetBand.MATERIAL):
        calls.append(band_above)
        return real(ctx, screen, band_above=band_above)

    monkeypatch.setattr(op_module, 'read_cultivation_target_rows', spy)
    return calls


def _stub_wait_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    """「等待加载-」区域查找桩成命中;其余区域查找走真实方法。"""
    from one_dragon.base.operation.operation import Operation
    from sr_od.interastral_peace_guide.guide_enter_cultivation_target_row import (
        GuideEnterCultivationTargetRow as cls,
    )

    def fake(self, screen, screen_name, area_name, **kwargs):
        if area_name.startswith('等待加载-'):
            return self.round_success(status=area_name)
        return Operation.round_by_find_area(self, screen, screen_name, area_name, **kwargs)

    monkeypatch.setattr(cls, 'round_by_find_area', fake)


def _run_execute(test_context: SrTestContext, op) -> OperationRoundResult:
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


def _is_back_to_top_drag(call) -> bool:
    """回顶拖拽的方向:手指从上往下(start 在上、end 在下),内容回到开头。"""
    end, start = call
    return end.y > start.y


def test_click_enter_once(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    drag_calls: list,
) -> None:
    """有行时点选中行的「进入」正好一次,以已进入行结束。"""
    _require_screens(test_context, [FRAME_WITH_TARGET])
    _stub_wait_loading(monkeypatch)
    fixture_controller.set_phases([
        {'frame': FRAME_WITH_TARGET, 'exit': ('on_click_in', RECT_CAVERN_1)},
    ])
    mission = _make_mission('侵蚀隧洞', (CultivationTargetBand.CAVERN,), 40)
    op = _WatchedEnter(test_context, mission, max_power=40)
    result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_ENTERED, (
        f'应点进入并结束于已进入行:status={result.status!r} data={result.data!r}')
    enter_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, RECT_CAVERN_1)]
    assert len(enter_clicks) == 1, f'点「进入」应正好一次:{fixture_controller.recorded_clicks}'
    assert len(drag_calls) == BACK_TO_TOP_DRAG_TIMES, f'从头读应先拖回顶部:{drag_calls}'
    assert all(_is_back_to_top_drag(call) for call in drag_calls), f'回顶拖拽应是手指从上往下:{drag_calls}'


def test_idle_clicks_nothing(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    drag_calls: list,
) -> None:
    """首屏材料行刷不起、材料段已读完(读到隧洞小标题):不点「进入」,以无可刷内容结束。"""
    _require_screens(test_context, [FRAME_WITH_TARGET])
    fixture_controller.set_phases([
        {'frame': FRAME_WITH_TARGET},
    ])
    mission = _make_mission('拟造花萼（金）', (CultivationTargetBand.MATERIAL,), 10)
    op = _WatchedEnter(test_context, mission, max_power=5)
    result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_IDLE, f'status={result.status!r} data={result.data!r}'
    assert result.data == '培养目标页的材料行里进到本类型副本的行刷不起', f'data={result.data!r}'
    assert len(fixture_controller.recorded_clicks) == 1, f'只应有点「条目-培养目标」一次:{fixture_controller.recorded_clicks}'
    assert fixture_controller.recorded_clicks[0].y < 500, f'不应点右栏的「进入」:{fixture_controller.recorded_clicks}'
    assert len(drag_calls) == BACK_TO_TOP_DRAG_TIMES, f'从头读应先拖回顶部:{drag_calls}'
    assert all(_is_back_to_top_drag(call) for call in drag_calls), f'回顶拖拽应是手指从上往下:{drag_calls}'


def test_scroll_then_read_with_band_above(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    drag_calls: list,
    band_above_calls: list,
) -> None:
    """首屏没有位面推荐行且段未读完:拖一次,第二次读传上一屏的 band_at_bottom,选中后点进入。"""
    _require_screens(test_context, [FRAME_WITH_TARGET, FRAME_SCROLLED])
    _stub_wait_loading(monkeypatch)
    fixture_controller.set_phases([
        {'frame': FRAME_WITH_TARGET, 'exit': ('on_polls', 3)},
        {'frame': FRAME_SCROLLED},
    ])
    mission = _make_mission('饰品提取', (CultivationTargetBand.ORNAMENT,), 40)
    op = _WatchedEnter(test_context, mission, max_power=240, ornament_qty=2)
    result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_ENTERED, f'status={result.status!r} data={result.data!r}'
    assert len(drag_calls) == BACK_TO_TOP_DRAG_TIMES + 1, f'应拖回顶部 4 次 + 续读 1 次:{drag_calls}'
    assert all(_is_back_to_top_drag(call) for call in drag_calls[:BACK_TO_TOP_DRAG_TIMES]), \
        f'前几次应都是回顶拖拽:{drag_calls}'
    assert not _is_back_to_top_drag(drag_calls[-1]), f'最后一次应是向下续读拖拽:{drag_calls[-1]}'
    assert band_above_calls == [CultivationTargetBand.CAVERN], (
        f'第二次读应传上一屏的 band_at_bottom(隧洞遗器推荐):{band_above_calls}')
    ornament_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, RECT_ORNAMENT_1)]
    assert len(ornament_clicks) == 1, f'应点第一行位面推荐一次:{fixture_controller.recorded_clicks}'
    assert op.band_at_bottom == CultivationTargetBand.ORNAMENT


def test_band_ended_no_scroll(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    drag_calls: list,
) -> None:
    """隧洞推荐行开拓力不够、本屏读到了位面小标题(段读完):不拖,以无可刷内容结束。"""
    _require_screens(test_context, [FRAME_FULL])
    fixture_controller.set_phases([
        {'frame': FRAME_FULL},
    ])
    mission = _make_mission('侵蚀隧洞', (CultivationTargetBand.CAVERN,), 40)
    op = _WatchedEnter(test_context, mission, max_power=20)
    result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_IDLE, f'status={result.status!r} data={result.data!r}'
    assert result.data == '开拓力不够刷隧洞遗器推荐行的任何一行', f'data={result.data!r}'
    assert len(drag_calls) == BACK_TO_TOP_DRAG_TIMES, f'只有回顶拖拽,段读完不应续读:{drag_calls}'
    assert all(_is_back_to_top_drag(call) for call in drag_calls), f'回顶拖拽应是手指从上往下:{drag_calls}'


def test_same_words_stop_scrolling(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    drag_calls: list,
) -> None:
    """位面推荐行刷不起、拖动后读到的文字和拖以前一样(到底):不再拖,以无可刷内容结束。"""
    _require_screens(test_context, [FRAME_FULL])
    fixture_controller.set_phases([
        {'frame': FRAME_FULL, 'exit': ('on_polls', 3)},
        {'frame': FRAME_FULL},
    ])
    mission = _make_mission('饰品提取', (CultivationTargetBand.ORNAMENT,), 40)
    op = _WatchedEnter(test_context, mission, max_power=20, ornament_qty=0)
    result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_IDLE, f'status={result.status!r} data={result.data!r}'
    assert result.data == '开拓力和沉浸器不够刷位面饰品推荐行', f'data={result.data!r}'
    assert len(drag_calls) == BACK_TO_TOP_DRAG_TIMES + 1, \
        f'回顶 4 次 + 续读 1 次,拖动前后文字一样后不再拖第二次:{drag_calls}'


def test_after_y_no_back_to_top_no_scroll(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    drag_calls: list,
) -> None:
    """传了 after_y(换行再进):不点「条目-培养目标」、不拖,选 after_y 下面的第一行点进入。"""
    _require_screens(test_context, [FRAME_WITH_TARGET])
    _stub_wait_loading(monkeypatch)
    fixture_controller.set_phases([
        {'frame': FRAME_WITH_TARGET, 'exit': ('on_click_in', RECT_CAVERN_2)},
    ])
    mission = _make_mission('侵蚀隧洞', (CultivationTargetBand.CAVERN,), 40)
    op = _WatchedEnter(test_context, mission, max_power=240, after_y=718)
    result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_ENTERED, f'status={result.status!r} data={result.data!r}'
    assert drag_calls == []
    assert len(fixture_controller.recorded_clicks) == 1, f'只应点「进入」一次:{fixture_controller.recorded_clicks}'
    assert _in_rect(fixture_controller.recorded_clicks[0], RECT_CAVERN_2), \
        f'应选 after_y 下面的第一行:{fixture_controller.recorded_clicks}'


def test_back_to_top_drag_count_and_direction(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    drag_calls: list,
) -> None:
    """从头读:回顶拖拽次数等于常量、方向手指从上往下;传 after_y:点条目 0 次、回顶拖拽 0 次。"""
    _require_screens(test_context, [FRAME_WITH_TARGET])
    _stub_wait_loading(monkeypatch)
    fixture_controller.set_phases([
        {'frame': FRAME_WITH_TARGET, 'exit': ('on_click_in', RECT_CAVERN_1)},
    ])
    mission = _make_mission('侵蚀隧洞', (CultivationTargetBand.CAVERN,), 40)
    op = _WatchedEnter(test_context, mission, max_power=40)
    result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_ENTERED, f'status={result.status!r} data={result.data!r}'
    assert len(drag_calls) == BACK_TO_TOP_DRAG_TIMES, f'回顶拖拽次数应等于常量:{drag_calls}'
    assert all(_is_back_to_top_drag(call) for call in drag_calls), f'回顶拖拽应是手指从上往下:{drag_calls}'

    drag_calls.clear()
    fixture_controller.set_phases([
        {'frame': FRAME_WITH_TARGET, 'exit': ('on_click_in', RECT_CAVERN_2)},
    ])
    op_after_y = _WatchedEnter(test_context, mission, max_power=40, after_y=718)
    result = _run_execute(test_context, op_after_y)

    assert result.success and result.status == STATUS_ENTERED, f'status={result.status!r} data={result.data!r}'
    assert drag_calls == [], f'传 after_y 不应有回顶拖拽:{drag_calls}'
    entry_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, RECT_ENTRY)]
    assert entry_clicks == [], f'传 after_y 不应点「条目-培养目标」:{fixture_controller.recorded_clicks}'
