"""DivUniClaimBless(差分宇宙选择祝福)「选卡后确认由灰变亮」单步测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
与「按钮-确认-可点」的颜色筛选。

只锁选卡这一步(operation-flow-7.md):
- 确认是灰色(战后-未选)时不点确认,先点「祝福卡-2」;
- 点卡后亮色「确认」出现(战后-已选)才算选卡成功,流程推进到「确认」节点
  (确认点击被记录 = 亮色确认被真实识别到);
- 测试仓没有「差分宇宙-探索」样本图,完整链(确认 → 回对局探索)无法驱动,
  末尾停在已选帧,由确认节点的连等封顶有界失败收场——这同时锁住了
  「带 until 的点击不无限空转」这条纪律。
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
