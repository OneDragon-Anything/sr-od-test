"""DivUniChooseMask(选差分宇宙面具)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR。
存档图「差分宇宙-欢愉假面/已选面具」的选中行在第 1 行(囧之面具,名字右滑到
x>570),选错行 / 回点的用例用别的行位触发。

锁的设计约定:
- 点行后「确定」按钮出现只算有选中;选中的是哪一行由「核对选中」按
  详情区面具名与目标行的纵向位置判定(选中行右滑后名字超出行右边界);
- 核对没选中目标行时回「选择面具」再点,回点封顶后失败并写明要的行位
  与右边显示的名字;
- 「确定面具」不带 until(点完交给弹窗循环);
- 「关说明弹窗」有界循环:连续两轮看不到「点击空白处关闭」才算关完,
  没看到弹窗时不点空白;
- 落点两页都没出现时先回看说明弹窗(晚出的层),仍没有才按封顶有界失败;
  回环的总次数也封顶,弹窗反复弹不会无限关下去。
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
_NOTICE: tuple[str, str] = ('差分宇宙-说明弹窗', '获得站点卡')
_WILL_POWER: tuple[str, str] = ('差分宇宙-愿力满盈', '未选')
_CLOSE_AREA: tuple[str, str] = ('差分宇宙-说明弹窗', '文本-点击空白处关闭')

_MASK_SCREEN: str = '差分宇宙-欢愉假面'


class _WatchedDivUniChooseMask(WatchdogOperationMixin, DivUniChooseMask):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext, mask_slot: int) -> None:
        DivUniChooseMask.__init__(self, ctx, mask_slot=mask_slot)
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


def _count_clicks_in(ctrl: FixtureController, screen_name: str, area_name: str) -> int:
    """统计落在指定 area 内的 click 次数。"""
    area = ctrl.ctx.screen_loader.get_area(screen_name, area_name)
    rect = area.pc_rect
    region = (rect.x1, rect.y1, rect.x2, rect.y2)
    return sum(
        1 for p in ctrl.recorded_clicks
        if region[0] <= p.x <= region[2] and region[1] <= p.y <= region[3]
    )


def test_construction_rejects_invalid_mask_slot(test_context: SrTestContext) -> None:
    """mask_slot 不在 1-3 时构造抛 ValueError(列表滚动未支持,调用方改参即可过)。"""
    for bad in (0, 4, -1):
        with pytest.raises(ValueError, match='1-3'):
            DivUniChooseMask(test_context, mask_slot=bad)
    op = DivUniChooseMask(test_context, mask_slot=2)
    assert op.mask_slot == 2


def test_verify_pass_then_confirm_then_land_at_will_power(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点第 1 行(存档图的选中行)→ 核对选中通过(详情名落在第 1 行纵向内)
    → 点确定 → 未见弹窗连续两轮不点空白 → 落点愿力满盈,成功收场。"""
    frames = [_UNSELECTED, _SELECTED, _WILL_POWER]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _UNSELECTED, 'exit': ('on_click_in', _MASK_SCREEN, '面具-1')},
        {'frame': _SELECTED, 'exit': ('on_click_in', _MASK_SCREEN, '按钮-确定')},
        {'frame': _WILL_POWER},
    ])
    op = _WatchedDivUniChooseMask(test_context, mask_slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert fixture_controller.click_hit_area(_MASK_SCREEN, '面具-1'), '未点面具-1'
    assert fixture_controller.click_hit_area(_MASK_SCREEN, '按钮-确定'), (
        '「确定」未被识别,流程没走到确定节点')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到愿力满盈帧:phase_idx={fixture_controller.phase_idx}')
    assert not fixture_controller.click_hit_area(*_CLOSE_AREA), (
        '未见弹窗时不应点空白关闭')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按任何键:{fixture_controller.recorded_btn_taps}')

    assert result.success, f'关完弹窗落点愿力满盈应成功:status={result.status!r}'
    assert result.status == DivUniChooseMask.STATUS_AT_WILL_POWER, (
        f'状态应为停在愿力满盈:status={result.status!r}')


def test_verify_wrong_row_repoints_then_bounded_fail(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """要第 3 行但存档图选中的是第 1 行:核对不通过回「选择面具」再点,
    回点封顶 3 次后失败,状态写明要的行位与右边显示的名字。"""
    frames = [_UNSELECTED, _SELECTED]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _UNSELECTED, 'exit': ('on_click_in', _MASK_SCREEN, '面具-3')},
        {'frame': _SELECTED},
    ])
    op = _WatchedDivUniChooseMask(test_context, mask_slot=3)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    # 首次点行 + 封顶内 3 次回点,共 4 次;始终没走到「确定」
    assert _count_clicks_in(fixture_controller, _MASK_SCREEN, '面具-3') == 4, (
        f'面具-3 应被点 4 次(首次 + 3 次回点):'
        f'{_count_clicks_in(fixture_controller, _MASK_SCREEN, "面具-3")}')
    assert not fixture_controller.click_hit_area(_MASK_SCREEN, '按钮-确定'), (
        '核对不通过时不应点确定')

    assert not result.success, f'连错应封顶失败而非伪成功:status={result.status!r}'
    assert '要第 3 行' in (result.status or ''), (
        f'失败状态应写明要的行位:status={result.status!r}')
    assert '囧之面具' in (result.status or ''), (
        f'失败状态应带上读到的名字:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseMask.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_landing_reenters_popup_then_lands_after_five_layers(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """第一层弹窗晚出:关弹窗判「关完」后落点两页未出,回看发现弹窗、
    回弹窗循环;连弹 5 层逐层点空白关完,落点愿力满盈成功收场。

    phase 3 用 on_polls 模拟「点完确定后弹窗隔几轮才出来」;5 个弹窗 phase
    复用同一张「获得站点卡」样本,模拟一层开局连弹 5 层。
    """
    frames = [_UNSELECTED, _SELECTED, _SELECTED, _WILL_POWER]
    _require_screens(test_context, frames)
    popup_exit = ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')
    phases: list[dict] = [
        {'frame': _UNSELECTED, 'exit': ('on_click_in', _MASK_SCREEN, '面具-1')},
        {'frame': _SELECTED, 'exit': ('on_click_in', _MASK_SCREEN, '按钮-确定')},
        {'frame': _SELECTED, 'exit': ('on_polls', 6)},
    ]
    phases += [{'frame': _NOTICE, 'exit': popup_exit} for _ in range(5)]
    phases.append({'frame': _WILL_POWER})
    fixture_controller.set_phases(phases)
    op = _WatchedDivUniChooseMask(test_context, mask_slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert _count_clicks_in(fixture_controller, *_CLOSE_AREA) == 5, (
        f'5 层弹窗应各点一次空白:'
        f'{_count_clicks_in(fixture_controller, *_CLOSE_AREA)}')
    assert fixture_controller.phase_idx == len(phases) - 1, (
        f'应推进到愿力满盈帧:phase_idx={fixture_controller.phase_idx}')

    assert result.success, f'连弹 5 层关完应成功落点:status={result.status!r}'
    assert result.status == DivUniChooseMask.STATUS_AT_WILL_POWER, (
        f'状态应为停在愿力满盈:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseMask.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_landing_popup_loop_capped_when_popups_keep_reappearing(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """说明弹窗关完又反复弹、两页落点一直不出:回环每走一遍都清零弹窗计数,
    靠回环总次数封顶有界失败,不会无限关下去。"""

    class _LongWatchdogDivUniChooseMask(_WatchedDivUniChooseMask):
        watchdog_max_rounds: int = 200

    frames = [_UNSELECTED, _SELECTED, _NOTICE]
    _require_screens(test_context, frames)
    popup_exit = ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')
    phases: list[dict] = [
        {'frame': _UNSELECTED, 'exit': ('on_click_in', _MASK_SCREEN, '面具-1')},
        {'frame': _SELECTED, 'exit': ('on_click_in', _MASK_SCREEN, '按钮-确定')},
        {'frame': _SELECTED, 'exit': ('on_polls', 6)},
    ]
    # 比封顶多两轮的「弹窗 → 空档 → 又弹」
    phases += [{'frame': _NOTICE, 'exit': popup_exit},
               {'frame': _SELECTED, 'exit': ('on_polls', 3)}] * (
                   DivUniChooseMask.MAX_POPUP_AGAIN + 2)
    fixture_controller.set_phases(phases)
    op = _LongWatchdogDivUniChooseMask(test_context, mask_slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert not result.success, f'弹窗反复弹应封顶失败:status={result.status!r}'
    assert '说明弹窗关了' in (result.status or ''), (
        f'应以回环总次数封顶收尾:status={result.status!r}')
    assert _count_clicks_in(fixture_controller, *_CLOSE_AREA) == DivUniChooseMask.MAX_POPUP_AGAIN, (
        f'封顶前每轮弹窗各点一次空白:'
        f'{_count_clicks_in(fixture_controller, *_CLOSE_AREA)}')
    assert op._watchdog_round_count < op.watchdog_max_rounds, (
        '应由回环封顶拦住,而不是烧到看门狗')


def test_landing_bounded_fail_when_no_landing_and_no_popup(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """选中核对通过、弹窗也判关完,但画面停在假面页(两页落点与弹窗都不出):
    判定落点按封顶有界失败,不无限等。"""
    frames = [_UNSELECTED, _SELECTED]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _UNSELECTED, 'exit': ('on_click_in', _MASK_SCREEN, '面具-1')},
        {'frame': _SELECTED, 'exit': ('on_click_in', _MASK_SCREEN, '按钮-确定')},
        {'frame': _SELECTED},
    ])
    op = _WatchedDivUniChooseMask(test_context, mask_slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert fixture_controller.click_hit_area(_MASK_SCREEN, '面具-1'), '未点面具-1'
    assert not fixture_controller.click_hit_area(*_CLOSE_AREA), (
        '未见弹窗时不应点空白关闭')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按任何键:{fixture_controller.recorded_btn_taps}')

    assert not result.success, (
        f'无落点页应封顶失败而非伪成功:status={result.status!r}')
    assert '连续等待' in (result.status or ''), (
        f'应以判定落点封顶收尾:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseMask.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
