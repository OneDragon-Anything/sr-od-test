"""DivUniChooseMask(选差分宇宙面具)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-4.md,
2026-12-16 重写版):
- 选面具以已选子态的「确定」按钮出现为选中证据(until 单组锚);
- 「确定面具」不带 until(点完交给弹窗循环);
- 「关说明弹窗」有界循环:连续两轮看不到「点击空白处关闭」才算关完,
  没看到弹窗时**不点空白**;
- 落点判定无样本可落时按封顶**有界失败**(不无限等)。
「关弹窗 → 停在选择方程/愿力满盈」的后半段不写:弹窗帧与两张落点页
(「差分宇宙-说明弹窗」「差分宇宙-愿力满盈」)都未归档样本图进测试仓,
无法驱动,由实机验证盯防。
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

from sr_od.application.div_uni.operations.entry.div_uni_choose_mask import (
    DivUniChooseMask,
)

_UNSELECTED: tuple[str, str] = ('差分宇宙-欢愉假面', '未选面具')
_SELECTED: tuple[str, str] = ('差分宇宙-欢愉假面', '已选面具')


class _WatchedDivUniChooseMask(WatchdogOperationMixin, DivUniChooseMask):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniChooseMask.__init__(self, ctx, mask_slot=2)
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


def test_construction_rejects_invalid_mask_slot(test_context: SrTestContext) -> None:
    """mask_slot 不在 1-3 时构造抛 ValueError(列表滚动未支持,调用方改参即可过)。"""
    for bad in (0, 4, -1):
        with pytest.raises(ValueError, match='1-3'):
            DivUniChooseMask(test_context, mask_slot=bad)
    op = DivUniChooseMask(test_context, mask_slot=2)
    assert op.mask_slot == 2


def test_select_then_confirm_then_bounded_landing_fail(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """未选 → 点第 2 行面具 → 「确定」出现才算选中 → 点确定(不带 until)→
    无弹窗帧连续两轮看不到关闭文字(期间不点空白)→ 落点判定封顶有界失败。"""
    frames = [_UNSELECTED, _SELECTED]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _UNSELECTED, 'exit': ('on_click_in', '差分宇宙-欢愉假面', '面具-2')},
        {'frame': _SELECTED},
    ])
    op = _WatchedDivUniChooseMask(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    # 主断言:选面具点击发生、「确定」被识别(流程走到确定节点)、确定点击发生
    assert fixture_controller.click_hit_area('差分宇宙-欢愉假面', '面具-2'), (
        '未点面具-2')
    assert fixture_controller.click_hit_area('差分宇宙-欢愉假面', '按钮-确定'), (
        '「确定」未被识别,流程没走到确定节点')
    assert fixture_controller.phase_idx == 1, (
        f'应推进到已选帧:phase_idx={fixture_controller.phase_idx}')
    # 没看到弹窗时不点空白(点空白 = 点到「点击空白处关闭」文字本身)
    assert not fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), (
        '未见弹窗时不应点空白关闭')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按任何键:{fixture_controller.recorded_btn_taps}')

    # 终态:没有落点页样本,判定落点按封顶有界失败(不是无限等)
    assert not result.success, (
        f'无落点样本应封顶失败而非伪成功:status={result.status!r}')
    assert '连续等待' in (result.status or ''), (
        f'应以判定落点封顶收尾:status={result.status!r}')
