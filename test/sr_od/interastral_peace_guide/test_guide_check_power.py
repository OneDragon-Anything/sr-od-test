"""GuideCheckPower 流程测试（桩识别跑完整节点图，锁新节点的分支与汇总）。

锁的约定见 src/sr_od/interastral_peace_guide/guide_check_power.py 的节点与边（读数解析的
真实识别链归 test_power_resource_reader.py）：

- read_supplement 为假：结果与原来一致（power/qty 原样，后备、燃料为 0），配置允许也
  不读顶栏、不点加号、不开弹窗（历战余响等调用方行为不变）；
- 允许后备：读顶栏后备，不开弹窗；允许燃料：点一次加号（按开拓力文字左边缘挑）、
  读弹窗的后备和燃料（弹窗的后备覆盖顶栏的）、关窗（点取消）后汇总；
- 弹窗已经打开时不再点加号；开拓力读不到时不点加号；
- 弹窗四轮没打开 / 燃料读不到 / 后备读不到：先关窗再汇总，按 0 算，照样成功；
- 弹窗关不掉：整个操作按失败结束。

识别读数与关窗打桩：顶栏与弹窗读数桩在模块 / 实例层；关窗给 SrOperation 补同签名替身，
为的是按剧本控制返回值（close_popup 自身的「不在直接过 / 点取消 / 三次关不掉」归
test_sr_operation.py 锁）。配置不打桩：按场景把 restore_power 钉住，走真实的
allow_reserve_power / allow_fuel 派生属性。
"""

import pytest

import sr_od.interastral_peace_guide.guide_check_power as guide_check_power_module
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.screen.screen_utils import FindAreaResultEnum
from sr_od.application.trailblaze_power.trailblaze_power_config import (
    RestorePowerEnum,
    TrailblazePowerConfig,
)
from sr_od.interastral_peace_guide.guid_choose_tab import GuideChooseTab
from sr_od.interastral_peace_guide.guide_check_power import (
    GuideCheckPower,
    GuidePowerResult,
)
from sr_od.interastral_peace_guide.open_guide import GuideOpen
from sr_od.interastral_peace_guide.power_resource_reader import ResourceBarReadings
from sr_od.operations.sr_operation import SrOperation
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

#: 剧本只有一帧：所有识别读数都打了桩，帧内容不参与判定
FRAME: tuple[str, str] = ('指南-生存索引', '默认')
POWER_QTY: tuple[int, int] = (23, 0)
READABLE_BAR: ResourceBarReadings = ResourceBarReadings(power=23, reserve=47, power_x=1502)
UNREADABLE_BAR: ResourceBarReadings = ResourceBarReadings(power=None, reserve=None, power_x=None)


class _WatchedGuideCheckPower(WatchdogOperationMixin, GuideCheckPower):
    """带看门狗的读数操作（流程测试防无限轮）。"""


def _repeat(seq: list, call_idx: int):
    """按调用序号取值，用尽后重复最后一项。"""
    if not seq:
        return None
    return seq[min(len(seq) - 1, call_idx - 1)]


class _Rig:
    """一个场景的装配：打桩、记录动作，跑完整 execute()。"""

    def __init__(
        self,
        test_context: SrTestContext,
        monkeypatch: pytest.MonkeyPatch,
        *,
        read_supplement: bool,
        allow_reserve: bool = False,
        allow_fuel: bool = False,
        top_bar_results: list[ResourceBarReadings] | None = None,
        supplement_results: list[tuple[int | None, int | None]] | None = None,
        title_found: list[bool] | None = None,
        close_ok: list[bool] | None = None,
    ) -> None:
        ctrl = FixtureController(
            ctx=test_context,
            standard_width=test_context.project_config.screen_standard_width,
            standard_height=test_context.project_config.screen_standard_height,
        )
        monkeypatch.setattr(test_context, 'controller', ctrl)
        ctrl.set_phases([{'frame': FRAME}])
        if allow_fuel:
            option = RestorePowerEnum.RESERVE_AND_FUEL
        elif allow_reserve:
            option = RestorePowerEnum.RESERVE_ONLY
        else:
            option = RestorePowerEnum.NONE
        monkeypatch.setattr(TrailblazePowerConfig, 'restore_power',
                            property(lambda _s: option.value.value), raising=False)
        monkeypatch.setattr(GuideOpen, 'execute', lambda _s: OperationResult(success=True))
        monkeypatch.setattr(GuideChooseTab, 'execute', lambda _s: OperationResult(success=True))

        self.top_bar_reads: list[str] = []
        self.supplement_reads: int = 0
        self.title_checks: int = 0
        self.area_clicks: list[tuple[str, str]] = []
        self.close_calls: list[tuple[str, str, str]] = []

        bars = list(top_bar_results or [])
        titles = list(title_found or [])

        def _fake_read_resource_bar(_ctx, _screen, screen_name: str,
                                    ticket_leading: bool = False) -> ResourceBarReadings | None:
            self.top_bar_reads.append(screen_name)
            return _repeat(bars, len(self.top_bar_reads))

        def _fake_find_area(ctx, screen, screen_name: str, area_name: str,
                            crop_first: bool = True, **_kw) -> FindAreaResultEnum:
            self.title_checks += 1
            hit = bool(_repeat(titles, self.title_checks))
            return FindAreaResultEnum.TRUE if hit else FindAreaResultEnum.FALSE

        monkeypatch.setattr(guide_check_power_module, 'read_resource_bar', _fake_read_resource_bar)
        monkeypatch.setattr(guide_check_power_module, 'find_area', _fake_find_area)

        def _fake_close_popup(_self, screen_name: str, title_area: str, cancel_area: str) -> bool:
            self.close_calls.append((screen_name, title_area, cancel_area))
            return bool(_repeat(close_ok or [True], len(self.close_calls)))

        monkeypatch.setattr(SrOperation, 'close_popup', _fake_close_popup, raising=False)

        sup = list(supplement_results or [])
        self.op: GuideCheckPower = _WatchedGuideCheckPower(test_context, read_supplement=read_supplement)
        self.op._init_watchdog()  # type: ignore[attr-defined]

        self.op.get_power_and_qty = lambda _screen: POWER_QTY

        def _fake_click(screen_name: str, area_name: str, **_kw) -> object:
            self.area_clicks.append((screen_name, area_name))
            return self.op.round_success(area_name)

        self.op.round_by_click_area = _fake_click  # type: ignore[method-assign]

        def _fake_supplement(_screen) -> tuple[int | None, int | None]:
            self.supplement_reads += 1
            value = _repeat(sup, self.supplement_reads)
            return value if value is not None else (None, None)

        self.op.read_supplement_counts = _fake_supplement  # type: ignore[method-assign]

    def run(self, test_context: SrTestContext) -> OperationResult:
        enter_running_state(test_context)
        try:
            with fast_sleep(self.op):
                return self.op.execute()
        finally:
            reset_running_state(test_context, self.op)

    def plus_clicks(self) -> list[tuple[str, str]]:
        return [click for click in self.area_clicks if '加号' in click[1]]


class TestGuideCheckPowerDeclarations:
    """节点声明与结果结构。"""

    def test_node_declarations(self, test_context: SrTestContext) -> None:
        op = GuideCheckPower(test_context)
        op._init_network()
        assert op._node_map['打开补充弹窗'].timeout_seconds == 30
        assert op._node_map['打开补充弹窗'].node_max_retry_times == 4
        assert op._node_map['读后备开拓力'].node_max_retry_times == 3
        assert op._node_map['读补充弹窗'].node_max_retry_times == 3

    def test_result_defaults(self) -> None:
        result = GuidePowerResult(1, 2)
        assert (result.power, result.qty, result.reserve_power, result.fuel_count) == (1, 2, 0, 0)


class TestGuideCheckPowerFlow:
    """九条剧本（打桩跑完整 execute()）。"""

    def test_without_supplement_result_same_and_no_click(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """read_supplement 为假：结果和原来一致，不读顶栏、不点加号、不开弹窗。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=False,
                   allow_reserve=False, allow_fuel=False)
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 0, 0)
        assert rig.top_bar_reads == []
        assert rig.plus_clicks() == []
        assert rig.title_checks == 0
        assert rig.supplement_reads == 0
        assert rig.close_calls == []

    def test_gate_closed_even_when_config_allows(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """read_supplement 为假、配置允许燃料：照样不读、不点，燃料为 0（历战余响等调用方不变）。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=False,
                   allow_reserve=True, allow_fuel=True,
                   top_bar_results=[READABLE_BAR],
                   title_found=[True],
                   supplement_results=[(40, 33)])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 0, 0)
        assert rig.top_bar_reads == []
        assert rig.plus_clicks() == []
        assert rig.title_checks == 0
        assert rig.supplement_reads == 0
        assert rig.close_calls == []

    def test_reserve_read_no_plus_click(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """只允许后备：读顶栏后备，不开弹窗、不点加号。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   allow_reserve=True, allow_fuel=False,
                   top_bar_results=[READABLE_BAR])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 47, 0)
        assert rig.top_bar_reads == ['指南-生存索引']
        assert rig.plus_clicks() == []
        assert rig.close_calls == []

    def test_fuel_allowed_clicks_plus_once_reads_and_cancels(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """允许燃料：点一次加号（左边缘 1502 < 1600 选三胶囊）、读两个数、点取消。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   allow_reserve=True, allow_fuel=True,
                   top_bar_results=[READABLE_BAR],
                   title_found=[False, True],
                   supplement_results=[(40, 33)],
                   close_ok=[True])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        # 弹窗读到的后备 40 覆盖顶栏的 47
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 40, 33)
        assert rig.plus_clicks() == [('指南-生存索引', '按钮-开拓力加号-三胶囊')]
        assert rig.supplement_reads == 1
        assert rig.close_calls == [('开拓力补充弹窗', '标题-开拓力补充弹窗', '按钮-取消')]

    def test_dialog_already_open_no_plus_click(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """弹窗已经打开：不再点加号，直接读数。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   allow_reserve=True, allow_fuel=True,
                   top_bar_results=[READABLE_BAR],
                   title_found=[True],
                   supplement_results=[(47, 33)],
                   close_ok=[True])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 47, 33)
        assert rig.plus_clicks() == []
        assert rig.supplement_reads == 1
        assert rig.close_calls == [('开拓力补充弹窗', '标题-开拓力补充弹窗', '按钮-取消')]

    def test_power_unreadable_no_plus_click(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """打开弹窗时开拓力读不到：重试用尽，一次加号都不点，燃料按 0 照常汇总。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   allow_reserve=True, allow_fuel=True,
                   top_bar_results=[READABLE_BAR, UNREADABLE_BAR],
                   title_found=[False],
                   close_ok=[True])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 47, 0)
        assert rig.plus_clicks() == []
        assert rig.supplement_reads == 0
        assert len(rig.close_calls) == 1

    def test_dialog_never_opens_close_and_zero_fuel(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """四轮没弹出弹窗：关窗（弹窗不在就直接过），燃料按 0 照常汇总。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   allow_reserve=True, allow_fuel=True,
                   top_bar_results=[READABLE_BAR],
                   title_found=[False],
                   close_ok=[True])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 47, 0)
        assert rig.plus_clicks() == [('指南-生存索引', '按钮-开拓力加号-三胶囊')]
        assert rig.supplement_reads == 0
        assert rig.close_calls == [('开拓力补充弹窗', '标题-开拓力补充弹窗', '按钮-取消')]

    def test_fuel_unreadable_close_then_zero_fuel(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """燃料读不到：先关窗再汇总，燃料按 0。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   allow_reserve=True, allow_fuel=True,
                   top_bar_results=[READABLE_BAR],
                   title_found=[False, True],
                   supplement_results=[(47, None)],
                   close_ok=[True])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 47, 0)
        assert rig.supplement_reads >= 1
        assert len(rig.close_calls) == 1

    def test_reserve_unreadable_still_reads_fuel_as_zero(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """顶栏整条读不到：后备按 0，照样去走读燃料的路（弹窗读数桩接手不了就没开弹窗）。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   allow_reserve=True, allow_fuel=True,
                   top_bar_results=[UNREADABLE_BAR],
                   title_found=[False],
                   close_ok=[True])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 0, 0)
        assert rig.plus_clicks() == []
        assert len(rig.close_calls) == 1

    def test_popup_wont_close_fails(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """弹窗关不掉：整个操作按失败结束，状态「补充弹窗关不掉」。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   allow_reserve=True, allow_fuel=True,
                   top_bar_results=[READABLE_BAR],
                   title_found=[False, True],
                   supplement_results=[(47, 33)],
                   close_ok=[False])
        result = rig.run(test_context)
        assert not result.success
        assert result.status == '补充弹窗关不掉'
        assert rig.plus_clicks() == [('指南-生存索引', '按钮-开拓力加号-三胶囊')]
        assert rig.supplement_reads == 1
