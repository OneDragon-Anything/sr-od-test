"""GuideCheckPower 流程测试（桩识别跑完整节点图，锁节点的分支与汇总）。

锁的约定见 src/sr_od/interastral_peace_guide/guide_check_power.py 的节点与边（读数解析的
真实识别链归 test_power_resource_reader.py）：

- check_power 读「顶栏-资源条」得开拓力 / 沉浸器（两格排布没有沉浸器那格，按 0），
  整条读不到时重试、重试耗尽整个操作按失败结束；
- read_supplement 为假：check_power 读完这一次顶栏后就不再读、不点加号、不开弹窗
  （历战余响等调用方行为不变；开关的取值由调用方决定）；
- read_supplement 为真：读顶栏后备 → 点一次加号（按开拓力文字左边缘挑）→ 读弹窗的
  后备和燃料（弹窗的后备覆盖顶栏的）→ 关窗（点取消）→ 汇总；
- 弹窗已经打开时不再点加号；开拓力读不到时不点加号；
- 弹窗四轮没打开 / 燃料读不到：先关窗再汇总，燃料按 0 算，照样成功；
- 弹窗关不掉：整个操作按失败结束。

图标和数字怎么配成一张卡（TestCardNumberPairing）直调配对方法，锁「只有图标正下方的数才算
这张卡的」；弹窗读数的真实识别链（TestGuideCheckPowerRealScreens）用 screens/开拓力补充弹窗/ 的
两卡、三卡存档帧直调 read_supplement_counts。

识别读数与关窗打桩：顶栏与弹窗读数桩在模块 / 实例层；关窗给 SrOperation 补同签名替身，
为的是按剧本控制返回值（close_popup 自身的「不在直接过 / 点取消 / 三次关不掉」归
test_sr_operation.py 锁）。配置不打桩：开关只由构造参数 read_supplement 决定。
真实识别不打桩的用例（TestGuideCheckPowerRealScreens）用 screens/指南-生存索引/ 的
三格、两格排布存档帧直调 check_power，锁两种版式的开拓力 / 沉浸器读数映射。
"""

import pytest

import sr_od.interastral_peace_guide.guide_check_power as guide_check_power_module
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.screen.screen_utils import FindAreaResultEnum
from sr_od.interastral_peace_guide.guid_choose_tab import GuideChooseTab
from sr_od.interastral_peace_guide.guide_check_power import (
    GuideCheckPower,
    GuidePowerResult,
)
from sr_od.interastral_peace_guide.guide_choose_category import GuideChooseCategory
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

#: 剧本只有一帧：流程用例的识别读数都打了桩，帧内容不参与判定（真图用例直调 check_power）
FRAME: tuple[str, str] = ('指南-生存索引', '默认')
READABLE_BAR: ResourceBarReadings = ResourceBarReadings(power=23, reserve=47, power_x=1502)
#: 带沉浸器读数的顶栏（三格排布），锁 qty 直接取沉浸器数值
IMMERSIFIER_BAR: ResourceBarReadings = ResourceBarReadings(power=23, reserve=0, immersifier=5, power_x=1502)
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
        read_deep_immersifier: bool = False,
        choose_category_ok: bool = True,
        deep_banner_results: list[int | None] | None = None,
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
        monkeypatch.setattr(GuideOpen, 'execute', lambda _s: OperationResult(success=True))
        monkeypatch.setattr(GuideChooseTab, 'execute', lambda _s: OperationResult(success=True))

        self.top_bar_reads: list[str] = []
        self.supplement_reads: int = 0
        self.title_checks: int = 0
        self.area_clicks: list[tuple[str, str]] = []
        self.close_calls: list[tuple[str, str, str]] = []
        self.choose_calls: int = 0
        self.banner_reads: int = 0

        bars = list(top_bar_results or [])
        titles = list(title_found or [])
        choose_ok = choose_category_ok
        banners = list(deep_banner_results or [])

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

        def _fake_choose_category_execute(_self) -> OperationResult:
            self.choose_calls += 1
            return OperationResult(success=choose_ok)

        monkeypatch.setattr(GuideChooseCategory, 'execute', _fake_choose_category_execute)

        def _fake_close_popup(_self, screen_name: str, title_area: str, cancel_area: str) -> bool:
            self.close_calls.append((screen_name, title_area, cancel_area))
            return bool(_repeat(close_ok or [True], len(self.close_calls)))

        monkeypatch.setattr(SrOperation, 'close_popup', _fake_close_popup, raising=False)

        sup = list(supplement_results or [])
        self.op: GuideCheckPower = _WatchedGuideCheckPower(
            test_context, read_supplement=read_supplement,
            read_deep_immersifier=read_deep_immersifier)
        self.op._init_watchdog()  # type: ignore[attr-defined]

        def _fake_click(screen_name: str, area_name: str, **_kw) -> object:
            self.area_clicks.append((screen_name, area_name))
            return self.op.round_success(area_name)

        self.op.round_by_click_area = _fake_click  # type: ignore[method-assign]

        def _fake_supplement(_screen) -> tuple[int | None, int | None]:
            self.supplement_reads += 1
            value = _repeat(sup, self.supplement_reads)
            return value if value is not None else (None, None)

        self.op.read_supplement_counts = _fake_supplement  # type: ignore[method-assign]

        def _fake_banner(_screen) -> int | None:
            self.banner_reads += 1
            return _repeat(banners, self.banner_reads)

        self.op._read_deep_banner = _fake_banner  # type: ignore[method-assign]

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


class TestCardNumberPairing:
    """卡片图标和它正下方数字的配对（直调配对方法，坐标取自弹窗的实机截图）。

    - 数字只在图标正下方才算这张卡的：两卡排布燃料图标 891 / 星琼数字 1013，
      三卡排布后备 827 / 燃料 958 / 星琼 1094；
    - 燃料图标还在、它下面没读到数字（一条龙日志里燃料剩 1 个时的形态，数量带只读出星琼的数）：
      燃料算读不到（None），不拿旁边星琼卡的数顶替；
    - 一张燃料图标都没命中（燃料是 0，这种卡不显示）：燃料读 0。
    """

    def test_two_cards(self) -> None:
        """两卡排布没有后备卡：后备图标一个都没命中，后备读不到；燃料读自己下面的数。"""
        numbers = [(892, 29), (1013, 11928)]
        assert GuideCheckPower._nearest_number(numbers, []) is None
        assert GuideCheckPower._sum_nearest_numbers(numbers, [891]) == 29

    def test_three_cards(self) -> None:
        numbers = [(826, 47), (958, 33), (1094, 11748)]
        assert GuideCheckPower._nearest_number(numbers, [827]) == 47
        assert GuideCheckPower._sum_nearest_numbers(numbers, [958]) == 33
        assert GuideCheckPower._sum_nearest_numbers(numbers, [827, 958]) == 80

    def test_fuel_number_gone_is_unread(self) -> None:
        numbers = [(1013, 11928)]
        assert GuideCheckPower._sum_nearest_numbers(numbers, [891]) is None
        assert GuideCheckPower._nearest_number(numbers, [891]) is None

    def test_zero_under_icon_counts_as_zero(self) -> None:
        assert GuideCheckPower._sum_nearest_numbers([(891, 0), (1013, 11928)], [891]) == 0
        assert GuideCheckPower._nearest_number([(827, 0)], [827]) == 0

    def test_no_fuel_card_counts_zero(self) -> None:
        """一张燃料图标都没命中（这种卡不显示 = 数量是 0）：燃料读 0，不读成「读不到」；后备同理没有卡时是 None。"""
        numbers = [(958, 11988)]
        assert GuideCheckPower._sum_nearest_numbers(numbers, []) == 0
        assert GuideCheckPower._nearest_number(numbers, []) is None


class TestGuideCheckPowerFlow:
    """打桩跑完整 execute()。"""

    def test_without_supplement_result_same_and_one_bar_read(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """read_supplement 为假：check_power 读一次顶栏，qty 取沉浸器，之后不读、不点、不开窗。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=False,
                   top_bar_results=[IMMERSIFIER_BAR])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 5, 0, 0)
        assert rig.top_bar_reads == ['指南-生存索引']
        assert rig.plus_clicks() == []
        assert rig.title_checks == 0
        assert rig.supplement_reads == 0
        assert rig.close_calls == []

    def test_reads_bar_dialog_and_cancels(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """开关开着：读顶栏后备 → 点一次加号（左边缘 1502 < 1600 选三胶囊）→ 读弹窗两个数 → 点取消。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   top_bar_results=[READABLE_BAR],
                   title_found=[False, True],
                   supplement_results=[(40, 33)],
                   close_ok=[True])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        # 弹窗读到的后备 40 覆盖顶栏的 47
        assert (data.power, data.qty, data.reserve_power, data.fuel_count) == (23, 0, 40, 33)
        assert rig.top_bar_reads, '应读过顶栏后备'
        assert rig.plus_clicks() == [('指南-生存索引', '按钮-开拓力加号-三胶囊')]
        assert rig.supplement_reads == 1
        assert rig.close_calls == [('开拓力补充弹窗', '标题-开拓力补充弹窗', '按钮-取消')]

    def test_dialog_already_open_no_plus_click(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """弹窗已经打开：不再点加号，直接读数。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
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
                   top_bar_results=[READABLE_BAR, READABLE_BAR, UNREADABLE_BAR],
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

    def test_bar_unreadable_whole_op_fails(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """顶栏整条读不到：check_power 重试耗尽，整个操作按失败结束，不点加号、不开窗。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   top_bar_results=[UNREADABLE_BAR],
                   title_found=[False],
                   close_ok=[True])
        result = rig.run(test_context)
        assert not result.success
        assert result.status == '检测开拓力和沉浸器数量失败'
        assert rig.plus_clicks() == []
        assert rig.supplement_reads == 0
        assert rig.close_calls == []

    def test_popup_wont_close_fails(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """弹窗关不掉：整个操作按失败结束，状态「补充弹窗关不掉」。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=True,
                   top_bar_results=[READABLE_BAR],
                   title_found=[False, True],
                   supplement_results=[(47, 33)],
                   close_ok=[False])
        result = rig.run(test_context)
        assert not result.success
        assert result.status == '补充弹窗关不掉'
        assert rig.plus_clicks() == [('指南-生存索引', '按钮-开拓力加号-三胶囊')]
        assert rig.supplement_reads == 1


class TestGuideCheckPowerDeepRead:
    """read_deep_immersifier 的分支：选「饰品提取」分类 → 读横幅 → 读不到原地重读，
    所有的读不到都不算失败、按 0 算（深度沉浸器读数约定，
    出处 src/sr_od/interastral_peace_guide/guide_check_power.py 的读数节点与边）。
    横幅读数打桩喂序列；横幅解析的真实识别链归 test_power_resource_reader.py。
    """

    def test_banner_read_first_try(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """横幅第一次就读到：调过选「饰品提取」分类，deep_qty 是横幅上的数。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=False,
                   read_deep_immersifier=True,
                   choose_category_ok=True,
                   deep_banner_results=[11],
                   top_bar_results=[IMMERSIFIER_BAR])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.deep_qty) == (23, 5, 11)
        assert rig.choose_calls == 1, '应调一次选「饰品提取」分类'
        assert rig.banner_reads == 1

    def test_banner_reread_in_place_then_read(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """第一次读不到、原地重读读到：读了 2 次，deep_qty 是横幅上的数。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=False,
                   read_deep_immersifier=True,
                   choose_category_ok=True,
                   deep_banner_results=[None, 12],
                   top_bar_results=[IMMERSIFIER_BAR])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert data.deep_qty == 12
        assert data.power == 23
        assert rig.choose_calls == 1
        assert rig.banner_reads == 2

    @pytest.mark.parametrize('label_found', [False, True])
    def test_banner_never_readable_counts_zero(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture, label_found: bool,
    ) -> None:
        """重试用尽整行还是找不到（或数字读不出）：deep_qty 是 0，不算失败，开拓力照常读出。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=False,
                   read_deep_immersifier=True,
                   choose_category_ok=True,
                   deep_banner_results=[None],
                   title_found=[label_found],
                   top_bar_results=[IMMERSIFIER_BAR])
        with caplog.at_level(10):
            result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.deep_qty) == (23, 5, 0)
        assert rig.banner_reads == 4, '重试 3 次用尽,连初读共读 4 次'
        if label_found:
            assert '看到持有深度沉浸器横幅，数量读不出' in caplog.text
        else:
            assert '没看到持有深度沉浸器横幅' in caplog.text

    def test_choose_category_fails_counts_zero(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """选分类的操作单元失败：deep_qty 是 0，不算失败，接着读了开拓力，日志有那一句。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=False,
                   read_deep_immersifier=True,
                   choose_category_ok=False,
                   top_bar_results=[IMMERSIFIER_BAR])
        with caplog.at_level(10):
            result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.deep_qty) == (23, 5, 0)
        assert rig.choose_calls == 1
        assert rig.banner_reads == 0, '分类没选上不应去读横幅'
        assert '没选上饰品提取分类，深度沉浸器按 0 算' in caplog.text

    def test_without_new_param_skips_deep_reading(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """不传新参数：不调选分类、不读横幅，deep_qty 是缺省 0（现状）。"""
        rig = _Rig(test_context, monkeypatch, read_supplement=False,
                   top_bar_results=[IMMERSIFIER_BAR])
        result = rig.run(test_context)
        assert result.success
        data: GuidePowerResult = result.data
        assert (data.power, data.qty, data.deep_qty) == (23, 5, 0)
        assert rig.choose_calls == 0
        assert rig.banner_reads == 0


class TestGuideCheckPowerRealScreens:
    """真实存档帧直调识别方法，走真实识别锁两种顶栏版式的读数映射和补充窗口的读数。

    顶栏样本见 screens/指南-生存索引/（三格 = 选中「饰品提取」，两格 = 其他类别，无沉浸器格）；
    预期开拓力取自实机记录里的顶栏数字；解析规则本身归 test_power_resource_reader.py。
    补充窗口样本见 screens/开拓力补充弹窗/，预期取自实机当时的截图。
    """

    def _check_power_on(self, test_context: SrTestContext, state: str) -> GuideCheckPower:
        op = GuideCheckPower(test_context)
        op.last_screenshot = test_context.load_screen('指南-生存索引', state)
        result = op.check_power()
        assert result.is_success, f'{state}: check_power 未成功（{result.status}）'
        return op

    def test_three_capsules_shipintiqu(self, test_context: SrTestContext) -> None:
        """三格排布（饰品提取）：开拓力 10、沉浸器 0/12 → qty 0。"""
        op = self._check_power_on(test_context, '三格-饰品提取')
        assert (op.power, op.qty) == (10, 0)

    def test_three_capsules_power7(self, test_context: SrTestContext) -> None:
        """三格排布（饰品提取）：开拓力 7、沉浸器 0。"""
        op = self._check_power_on(test_context, '三格-饰品提取-开拓力7')
        assert (op.power, op.qty) == (7, 0)

    def test_two_capsules_qinshisuidong(self, test_context: SrTestContext) -> None:
        """两格排布（侵蚀隧洞）：开拓力 10、没有沉浸器格 → qty 按 0。"""
        op = self._check_power_on(test_context, '两格-侵蚀隧洞')
        assert (op.power, op.qty) == (10, 0)

    def test_two_capsules_power11(self, test_context: SrTestContext) -> None:
        """两格排布（侵蚀隧洞）：开拓力 11、qty 按 0。"""
        op = self._check_power_on(test_context, '两格-侵蚀隧洞-开拓力11')
        assert (op.power, op.qty) == (11, 0)

    def test_two_capsules_ningzhixuying(self, test_context: SrTestContext) -> None:
        """两格排布（凝滞虚影）：开拓力 12、qty 按 0。"""
        op = self._check_power_on(test_context, '两格-凝滞虚影')
        assert (op.power, op.qty) == (12, 0)

    def test_two_capsules_nizaohuajiao_chi(self, test_context: SrTestContext) -> None:
        """两格排布（拟造花萼赤）：开拓力 12、qty 按 0。"""
        op = self._check_power_on(test_context, '两格-拟造花萼赤')
        assert (op.power, op.qty) == (12, 0)

    def test_two_capsules_nizaohuajiao_jin(self, test_context: SrTestContext) -> None:
        """两格排布（拟造花萼金）：开拓力 12、qty 按 0。"""
        op = self._check_power_on(test_context, '两格-拟造花萼金')
        assert (op.power, op.qty) == (12, 0)

    def test_supplement_dialog_three_cards(self, test_context: SrTestContext) -> None:
        """补充窗口三卡排布：后备 47、燃料 33，各读自己正下方的数，星琼的数不参与。"""
        op = GuideCheckPower(test_context)
        screen = test_context.load_screen('开拓力补充弹窗', '默认')
        assert op.read_supplement_counts(screen) == (47, 33)

    def test_supplement_dialog_fuel_one(self, test_context: SrTestContext) -> None:
        """补充窗口两卡排布、燃料剩 1 个：数量带原尺寸只认得出星琼的数，燃料的「1」靠图标下那一小块放大再认读出。

        一条龙日志里燃料剩 1 个时这一步读错过：星琼的数被当成燃料数，开拓力应用空派 3 次后报失败。
        """
        op = GuideCheckPower(test_context)
        screen = test_context.load_screen('开拓力补充弹窗', '两卡-燃料剩1')
        assert op.read_supplement_counts(screen) == (None, 1)

    def test_supplement_dialog_fuel_zero(self, test_context: SrTestContext) -> None:
        """补充窗口只剩星琼一张卡（后备 0、燃料 0）：燃料图标不命中，燃料读 0；星琼的数落在三卡排布里燃料卡的位置，不被当成燃料数。"""
        op = GuideCheckPower(test_context)
        screen = test_context.load_screen('开拓力补充弹窗', '一卡-燃料0只剩星琼')
        assert op.read_supplement_counts(screen) == (None, 0)

    def test_read_deep_banner_on_real_frames(self, test_context: SrTestContext) -> None:
        """深度沉浸器横幅走生产路径（取画面档里的框、先裁再认、解析）：右栏在页顶读 12，
        右栏拖过两屏、横幅不随列表滚动还是读 11；三格排布的旧存档帧读 8。"""
        op = GuideCheckPower(test_context)
        assert op._read_deep_banner(
            test_context.load_screen('指南-生存索引', '页顶-横幅12')) == 12
        assert op._read_deep_banner(
            test_context.load_screen('指南-生存索引', '右栏拖过两屏-横幅11')) == 11
        assert op._read_deep_banner(
            test_context.load_screen('指南-生存索引', '三格-饰品提取')) == 8
