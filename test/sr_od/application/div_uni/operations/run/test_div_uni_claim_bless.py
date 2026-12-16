"""DivUniClaimBless(差分宇宙选择祝福)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
与「按钮-确认-可点」的颜色筛选。

锁三个场景:
- 确认是灰色(战后-未选)时不点确认,先点「祝福卡-2」;点卡后亮色「确认」出现
  (战后-已选)才算选卡成功,流程推进到「确认」节点(确认点击被记录 = 亮色确认
  被真实识别到);测试仓没有「差分宇宙-探索」样本图,末尾停在已选帧,由确认
  节点的连等封顶有界失败收场——这同时锁住「带 until 的点击不无限空转」纪律。
- 两页确认完弹「说明弹窗」:点空白关掉,弹窗散后回到对局探索,以「已回对局
  探索」成功收场;同样缺「差分宇宙-探索」样本图,暂缺时 skip,采到后自动启用。
- 说明弹窗一直不散:关弹窗连点封顶,有界失败,状态写明「说明弹窗」。
- 祝福页确认后弹出「选择奇物」(实机验证后修改 S1):交给子 op
  DivUniChooseCurio 选掉,回对局探索后以「祝福领完、奇物选完、已回对局
  探索」成功收场。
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

from sr_od.application.div_uni.operations.run.div_uni_claim_bless import (
    DivUniClaimBless,
)

_UNSELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')
_SELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-已选')
_POPUP: tuple[str, str] = ('差分宇宙-说明弹窗', '获得站点卡')
_EXPLORE: tuple[str, str] = ('差分宇宙-探索', '默认')
_CURIO_UNSELECTED: tuple[str, str] = ('差分宇宙-选择奇物', '未选')
_CURIO_SELECTED: tuple[str, str] = ('差分宇宙-选择奇物', '已选')


class _WatchedDivUniClaimBless(WatchdogOperationMixin, DivUniClaimBless):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniClaimBless.__init__(self, ctx, slot=2)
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


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def test_select_card_turns_confirm_bright(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """灰色确认页选第 2 张卡:点卡 → 亮色确认出现才算选中 → 推进到确认节点;
    确认后无下一页样本,连等封顶有界失败(不无限点)。"""
    frames = [_UNSELECTED, _SELECTED]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _UNSELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-2')},
        {'frame': _SELECTED},
    ])
    op = _WatchedDivUniClaimBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    # 主断言:选卡点击发生、且推进到已选帧(亮色确认被识别,流程走到确认节点)
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '祝福卡-2'), (
        '未点祝福卡-2')
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '按钮-确认'), (
        '亮色确认未被识别,流程没走到确认节点')
    assert fixture_controller.phase_idx == 1, (
        f'应推进到已选帧:phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按任何键:{fixture_controller.recorded_btn_taps}')

    # 终态:没有「回对局探索」样本,确认后的 until_not 连等被封顶拦下,有界失败
    assert not result.success, (
        f'无下一页样本应封顶失败而非伪成功:status={result.status!r}')
    assert '连续等待' in (result.status or ''), (
        f'应以连等封顶收尾:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniClaimBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_last_page_popup_closed_then_back_to_explore(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """两页祝福确认完弹「说明弹窗」:点空白关掉,弹窗散后回对局探索成功收场。

    需「差分宇宙-探索」样本图,暂缺时 skip(采到后自动启用,无需改代码)。
    """
    frames = [_UNSELECTED, _SELECTED, _UNSELECTED, _SELECTED, _POPUP, _EXPLORE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _UNSELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-2')},
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _UNSELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-2')},
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _POPUP, 'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniClaimBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    # 主断言:弹窗被点空白关掉,流程推进到对局探索帧,以「已回对局探索」成功收场
    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '未点说明弹窗的关闭空白处'
    assert fixture_controller.phase_idx == 5, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'关完弹窗回对局探索应成功:status={result.status!r}'
    assert result.status == DivUniClaimBless.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniClaimBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_popup_never_clears_bounded_fail(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """说明弹窗一直不散:关弹窗连点封顶,有界失败,状态写明「说明弹窗」。"""
    frames = [_SELECTED, _POPUP]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _POPUP},
    ])
    op = _WatchedDivUniClaimBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    # 主断言:弹窗关闭文字被反复点过,最终以连点封顶有界失败收场
    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '未点说明弹窗的关闭空白处'
    assert not result.success, (
        f'弹窗不散应封顶失败而非伪成功:status={result.status!r}')
    assert '说明弹窗' in (result.status or ''), (
        f'失败状态应写明是说明弹窗:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniClaimBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_confirm_then_curio_page_handled_by_sub_op(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """祝福页确认后弹「选择奇物」(实机验证后修改 S1):子 op 选第 1 张
    奇物卡点确认,回对局探索后本 op 以「祝福领完、奇物选完、已回对局探索」
    成功收场。"""
    frames = [_UNSELECTED, _SELECTED, _CURIO_UNSELECTED, _CURIO_SELECTED, _EXPLORE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _UNSELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-2')},
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _CURIO_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择奇物', '奇物卡-1')},
        {'frame': _CURIO_SELECTED,
         'exit': ('on_click_in', '差分宇宙-选择奇物', '按钮-确认')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniClaimBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    # 主断言:子 op 点了奇物卡和奇物确认,流程推进到对局探索帧,以衔接成功状态收场
    assert fixture_controller.click_hit_area('差分宇宙-选择奇物', '奇物卡-1'), (
        '子 op 未点奇物卡-1')
    assert fixture_controller.click_hit_area('差分宇宙-选择奇物', '按钮-确认'), (
        '子 op 未点奇物确认')
    assert fixture_controller.phase_idx == 4, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'奇物衔接应成功收场:status={result.status!r}'
    assert result.status == DivUniClaimBless.STATUS_BLESS_CURIO_DONE, (
        f'收场状态应为「祝福领完、奇物选完、已回对局探索」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniClaimBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
