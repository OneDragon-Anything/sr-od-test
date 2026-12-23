"""GuideTransport 分流测试(fixture 剧本,不连真游戏)。

锁设计约定(出处:src/sr_od/interastral_peace_guide/guide_transport.py 的节点图):

- 入口型条目(五个「按养成目标」各测一次):「选择分类」选的是 target_page
  (培养目标页),「选择副本」走 GuideEnterCultivationTargetRow,筛行参数
  max_power / ornament_qty 原样透传,选中行与 band_at_bottom、candidate_rows
  转存到 target_row / target_band_above / target_rows;
- 其余条目走 GuideChooseMission、选自己的分类;
- 普通副本 GuideChooseMission 成功以后走到「等待加载」节点(「选择副本」的边
  带上状态以后普通副本没有断)。

子操作单元全部桩成记录构造参数的假实现;「等待加载」的区域查找桩成命中
(无等待加载归档帧,识别归实机验证)。

提前解锁提示框两条用例(帧素材 = screens/星际和平指南-提前解锁提示/ +
screens/挑战副本-历战余响/):选择副本后画面是提示框 → 点一次「确认」→
画面出现「等待加载-历战余响」区域才算成功;提示框一直在则重试到上限失败、
「确认」封顶 1 次——这两条的等待加载区域查找与点击走真实识别,不走桩。
"""

from __future__ import annotations

import pytest

import sr_od.interastral_peace_guide.guide_transport as guide_transport_module
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.interastral_peace_guide.guide_data import SrGuideData
from sr_od.interastral_peace_guide.guide_def import CultivationTargetBand, GuideMission
from sr_od.interastral_peace_guide.guide_enter_cultivation_target_row import (
    GuideEnterCultivationTargetRow,
)
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController

STATUS_ENTERED = GuideEnterCultivationTargetRow.STATUS_ENTERED

SELECTED_ROW_MARKER = 'selected-row-marker'
BAND_ABOVE_MARKER = CultivationTargetBand.CAVERN
CANDIDATE_ROWS = ('row-1', 'row-2')

FRAME_PROMPT = ('星际和平指南-提前解锁提示', '弹窗-提前解锁')
FRAME_ECHO_PANEL = ('挑战副本-历战余响', '挑战面板')
PROMPT_SCREEN = '星际和平指南-提前解锁提示'


class _Recorder:
    """记录子操作单元的构造参数与顺序。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []


def _install_fakes(monkeypatch: pytest.MonkeyPatch, recorder: _Recorder,
                   enter_status: str = STATUS_ENTERED) -> None:

    class FakeOpen:
        def __init__(self, ctx) -> None:
            recorder.calls.append(('open',))

        def execute(self) -> OperationResult:
            return OperationResult(success=True)

    class FakeTab:
        def __init__(self, ctx, tab) -> None:
            recorder.calls.append(('tab', tab.cn))

        def execute(self) -> OperationResult:
            return OperationResult(success=True)

    class FakeCategory:
        def __init__(self, ctx, target) -> None:
            recorder.calls.append(('category', target.cn))

        def execute(self) -> OperationResult:
            return OperationResult(success=True)

    class FakeChooseMission:
        def __init__(self, ctx, mission) -> None:
            recorder.calls.append(('choose_mission', mission.unique_id))

        def execute(self) -> OperationResult:
            return OperationResult(success=True)

    class FakeEnter:
        STATUS_IDLE = GuideEnterCultivationTargetRow.STATUS_IDLE

        def __init__(self, ctx, mission, max_power: int = 0, ornament_qty: int = 0,
                     deep_qty: int = 0) -> None:
            recorder.calls.append(('enter', mission.unique_id, max_power, ornament_qty))
            if enter_status == '培养目标页无可刷内容':
                self.selected_row = None
                self.band_at_bottom = CultivationTargetBand.MATERIAL
                self.candidate_rows = []
            else:
                self.selected_row = SELECTED_ROW_MARKER
                self.band_at_bottom = BAND_ABOVE_MARKER
                self.candidate_rows = list(CANDIDATE_ROWS)

        def execute(self) -> OperationResult:
            return OperationResult(success=True, status=enter_status)

    monkeypatch.setattr(guide_transport_module, 'GuideOpen', FakeOpen)
    monkeypatch.setattr(guide_transport_module, 'GuideChooseTab', FakeTab)
    monkeypatch.setattr(guide_transport_module, 'GuideChooseCategory', FakeCategory)
    monkeypatch.setattr(guide_transport_module, 'GuideChooseMission', FakeChooseMission)
    monkeypatch.setattr(guide_transport_module, 'GuideEnterCultivationTargetRow', FakeEnter)


@pytest.fixture()
def stub_wait_loading(monkeypatch: pytest.MonkeyPatch):
    """「等待加载」的区域查找桩成命中(无等待加载归档帧,识别归实机验证)。"""
    def fake(self, screen, screen_name, area_name, **kwargs):
        return self.round_success(status=area_name)

    monkeypatch.setattr(guide_transport_module.GuideTransport, 'round_by_find_area', fake)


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


def _in_rect(pos, rect: list[int]) -> bool:
    return rect[0] <= pos.x <= rect[2] and rect[1] <= pos.y <= rect[3]


def _area_rect(test_context: SrTestContext, screen_name: str, area_name: str) -> list[int]:
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'画面档缺失区域:{screen_name}.{area_name}'
    return [area.rect.x1, area.rect.y1, area.rect.x2, area.rect.y2]


def _run_transport(test_context: SrTestContext, mission: GuideMission,
                   max_power: int = 0, ornament_qty: int = 0) -> tuple[object, object]:
    from sr_od.interastral_peace_guide.guide_transport import GuideTransport

    op = GuideTransport(test_context, mission, max_power=max_power, ornament_qty=ornament_qty)
    op.need_check_game_win = False
    from test.harness.fixture_controller import (
        enter_running_state,
        fast_sleep,
        reset_running_state,
    )
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute(), op
    finally:
        reset_running_state(test_context, op)


@pytest.mark.parametrize('cate_name', ['拟造花萼（金）', '拟造花萼（赤）', '凝滞虚影', '侵蚀隧洞', '饰品提取'])
def test_entry_mission_goes_new_op(stub_wait_loading, test_context: SrTestContext,
                                   monkeypatch: pytest.MonkeyPatch, cate_name: str) -> None:
    """入口型条目:分类选 target_page(培养目标页),副本走新操作单元并转存选行结果。"""
    recorder = _Recorder()
    _install_fakes(monkeypatch, recorder)
    data = SrGuideData()
    mission = data.get_mission_by_unique_id(f'生存索引 {cate_name} 按养成目标 None')
    assert mission is not None and mission.target_entry

    result, op = _run_transport(test_context, mission, max_power=240, ornament_qty=2)

    assert result.success, f'入口型传送应成功:{result.status!r}'
    assert recorder.calls[0] == ('open',)
    assert recorder.calls[2] == ('category', '培养目标'), f'分类应选培养目标页:{recorder.calls}'
    assert recorder.calls[3][:2] == ('enter', mission.unique_id), f'应走新操作单元:{recorder.calls}'
    assert recorder.calls[3][2] == 240 and recorder.calls[3][3] == 2, f'筛行参数应透传:{recorder.calls}'
    assert op.target_row == SELECTED_ROW_MARKER
    assert op.target_band_above == BAND_ABOVE_MARKER
    assert op.target_rows == CANDIDATE_ROWS


def test_entry_mission_idle_stops_without_wait(
    stub_wait_loading, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """入口型条目无可刷内容(STATUS_IDLE):传送以该状态成功结束,不走等待加载。"""
    recorder = _Recorder()
    _install_fakes(monkeypatch, recorder, enter_status='培养目标页无可刷内容')
    data = SrGuideData()
    mission = data.get_mission_by_unique_id('生存索引 侵蚀隧洞 按养成目标 None')

    result, op = _run_transport(test_context, mission)

    assert result.success and result.status == '培养目标页无可刷内容', f'{result.status!r}'
    assert op.target_row is None  # STATUS_IDLE 时选中的行是 None


def test_normal_mission_goes_choose_mission(
    stub_wait_loading, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """普通副本:选自己的分类、走 GuideChooseMission,成功后走到等待加载。"""
    recorder = _Recorder()
    _install_fakes(monkeypatch, recorder)
    data = SrGuideData()
    mission = data.get_mission_by_guide_info('侵蚀隧洞', '密伶之径', '生研院')
    assert mission is not None and not mission.target_entry

    result, op = _run_transport(test_context, mission)

    assert result.success, f'普通副本传送应成功:{result.status!r}'
    assert result.status == '等待加载-侵蚀隧洞', \
        f'普通副本应走到「等待加载」节点(「选择副本」的边断了会以别的状态直接结束):{result.status!r}'
    assert recorder.calls[2] == ('category', '侵蚀隧洞'), f'分类应选自己的:{recorder.calls}'
    assert recorder.calls[3] == ('choose_mission', mission.unique_id), f'应走 GuideChooseMission:{recorder.calls}'
    assert op.target_row is None and op.target_rows == ()


def _echo_mission() -> GuideMission:
    data = SrGuideData()
    mission = data.get_mission_by_guide_info('历战余响', '贪欢的月亮·历战余响', '点星船')
    assert mission is not None and not mission.target_entry
    return mission


def test_prompt_confirmed_then_waits_loading(
    fixture_controller: FixtureController,
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """历战余响条目:选择副本后画面是提示框 → 点一次「确认」→ 画面出现
    「等待加载-历战余响」区域 → 以该状态成功结束(识别走真实归档帧)。"""
    frames = [FRAME_PROMPT, FRAME_ECHO_PANEL]
    missing = [f for f in frames if not test_context.has_screen(*f)]
    if missing:
        pytest.skip(f'存档截图缺失:{missing}')
    recorder = _Recorder()
    _install_fakes(monkeypatch, recorder)
    fixture_controller.set_phases([
        {'frame': FRAME_PROMPT, 'exit': ('on_click_in', PROMPT_SCREEN, '按钮-确认')},
        {'frame': FRAME_ECHO_PANEL},
    ])

    result, op = _run_transport(test_context, _echo_mission())

    assert result.success and result.status == '等待加载-历战余响', \
        f'提示框点确认后应等到等待加载区域:{result.status!r}'
    rect_confirm = _area_rect(test_context, PROMPT_SCREEN, '按钮-确认')
    confirm_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, rect_confirm)]
    assert len(confirm_clicks) == 1, f'「确认」只应点一次:{fixture_controller.recorded_clicks}'


def test_prompt_stuck_confirms_at_most_once(
    fixture_controller: FixtureController,
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """提示框一直在(点完也不走):回到原等待逻辑重试到上限失败,「确认」最多点 1 次。"""
    if not test_context.has_screen(*FRAME_PROMPT):
        pytest.skip(f'存档截图缺失:{FRAME_PROMPT}')
    recorder = _Recorder()
    _install_fakes(monkeypatch, recorder)
    fixture_controller.set_phases([{'frame': FRAME_PROMPT}])

    result, op = _run_transport(test_context, _echo_mission())

    assert not result.success, f'提示框一直挡着应重试到上限失败:{result.status!r}'
    rect_confirm = _area_rect(test_context, PROMPT_SCREEN, '按钮-确认')
    confirm_clicks = [p for p in fixture_controller.recorded_clicks if _in_rect(p, rect_confirm)]
    assert len(confirm_clicks) <= 1, f'「确认」封顶最多点 1 次:{fixture_controller.recorded_clicks}'
