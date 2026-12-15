"""DivUniStartRun(开差分宇宙常规演算)流程测试。

fixture 剧本驱动完整 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-3.md,
2026-12-16 重写版):
- 构造守卫:star_rank 不在 1-5 时构造抛 ValueError(星阶 X 未支持);
- 已有进行中的对局(模式选择页出现「进行中」标签)→ 显式失败;
- 主路径:入口 → 开始游戏 → 模式选择 → 常规演算 → 点星阶格(纯定位,不验证
  选中态)→ 读「文本-难度标题」写进 status → 点启动(纯定位区,不带 until,
  弹窗开着时点它也算成功)→ 「等待欢愉假面」判定节点有界等待,停在选择面具页;
- 「无奖励」提示弹框路径:确认后照样开局,最终状态带上「该星阶无奖励」
  (「差分宇宙-常规演算」的弹窗态没有归档样本图,该路径按节点级识别桩手法
  驱动,同 test_div_uni_enter 的对局内起点用例)。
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

import one_dragon.base.screen.screen_utils as screen_utils_module
from one_dragon.base.screen.screen_utils import FindAreaResultEnum, OcrClickResultEnum
from sr_od.application.div_uni.operations.entry.div_uni_start_run import (
    DivUniStartRun,
)

_ENTRY_FRAME: tuple[str, str] = ('差分宇宙', '入口')
_MODE_DEFAULT_FRAME: tuple[str, str] = ('差分宇宙-模式选择', '默认')
_MODE_RUNNING_FRAME: tuple[str, str] = ('差分宇宙-模式选择', '进行中')
_CALC_FRAME: tuple[str, str] = ('差分宇宙-常规演算', '难度5')
_MASK_FRAME: tuple[str, str] = ('差分宇宙-欢愉假面', '未选面具')


class _WatchedDivUniStartRun(WatchdogOperationMixin, DivUniStartRun):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx: SrTestContext, star_rank: int = 5) -> None:
        DivUniStartRun.__init__(self, ctx, star_rank=star_rank)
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


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def test_construction_rejects_invalid_star_rank(test_context: SrTestContext) -> None:
    """star_rank 不在 1-5 时构造抛 ValueError(星阶 X 未支持,调用方改参即可过)。"""
    for bad in (0, 6, -1):
        with pytest.raises(ValueError, match='1-5'):
            DivUniStartRun(test_context, star_rank=bad)
    op = DivUniStartRun(test_context, star_rank=3)
    assert op.star_rank == 3


def test_running_exists_fails_explicitly(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """已有进行中的对局:模式选择页出现「进行中」标签 → 显式失败,不点模式卡。"""
    frames = [_ENTRY_FRAME, _MODE_RUNNING_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _ENTRY_FRAME, 'exit': ('on_click_in', '差分宇宙', '按钮-开始游戏')},
        {'frame': _MODE_RUNNING_FRAME},
    ])
    op = _WatchedDivUniStartRun(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, (
        f'已有进行中对局应显式失败:status={result.status!r}')
    assert result.status == DivUniStartRun.STATUS_RUNNING_EXISTS, (
        f'失败 status 应为已有进行中的对局:status={result.status!r}')
    assert not fixture_controller.click_hit_area('差分宇宙-模式选择', '模式-常规演算'), (
        '已有进行中对局不应点模式卡')


def test_full_chain_starts_new_run(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """主路径:入口 → 开始游戏 → 点常规演算 → 点星阶 5 → 读难度标题进 status →
    点启动 → 停在欢愉假面页。"""
    frames = [_ENTRY_FRAME, _MODE_DEFAULT_FRAME, _CALC_FRAME, _MASK_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _ENTRY_FRAME, 'exit': ('on_click_in', '差分宇宙', '按钮-开始游戏')},
        {'frame': _MODE_DEFAULT_FRAME,
         'exit': ('on_click_in', '差分宇宙-模式选择', '模式-常规演算')},
        # 星阶格点击不流转(静态帧);启动点击落到建档 rect 内才推进
        {'frame': _CALC_FRAME, 'exit': ('on_click_in', '差分宇宙-常规演算', '按钮-启动')},
        {'frame': _MASK_FRAME},
    ])
    op = _WatchedDivUniStartRun(test_context, star_rank=5)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'开局全链未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == DivUniStartRun.STATUS_AT_MASK, (
        f'应以停在选择面具页收尾:status={result.status!r}')
    assert result.data is not None and '难度' in result.data, (
        f'读到的难度标题应写进运行结果 data:data={result.data!r}')
    for screen_name, area_name in [
        ('差分宇宙', '按钮-开始游戏'),
        ('差分宇宙-模式选择', '模式-常规演算'),
        ('差分宇宙-常规演算', '星阶-5'),
        ('差分宇宙-常规演算', '按钮-启动'),
    ]:
        assert fixture_controller.click_hit_area(screen_name, area_name), (
            f'点击缺失:{screen_name}.{area_name}')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到欢愉假面帧:phase_idx={fixture_controller.phase_idx}')


def test_no_reward_run_reports_no_reward_status(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点启动后弹「无奖励」确认框:确认一次后照样开局,最终状态为
    「已停在欢愉假面页,该星阶无奖励」。

    弹窗态无归档样本图:主链走真实识别(归档帧),从「等待欢愉假面」起按
    节点级识别桩手法伪造「无奖励警告」命中与确认点击成功;确认后伪造
    欢愉假面标题命中,模拟确认生效进面具页。"""
    frames = [_ENTRY_FRAME, _MODE_DEFAULT_FRAME, _CALC_FRAME, _CALC_FRAME]
    _require_screens(test_context, frames)
    real_find_area = screen_utils_module.find_area
    real_find_and_click_area = screen_utils_module.find_and_click_area
    state = {'confirmed': False}
    stub_confirm_clicks: list[tuple[str, str]] = []

    def _fake_find_area(ctx, screen, screen_name, area_name, **kwargs):
        if (screen_name, area_name) == ('差分宇宙-常规演算', '提示弹框-无奖励警告'):
            return (FindAreaResultEnum.FALSE if state['confirmed']
                    else FindAreaResultEnum.TRUE)
        if (screen_name, area_name) == ('差分宇宙-欢愉假面', '标题-欢愉假面') \
                and state['confirmed']:
            return FindAreaResultEnum.TRUE
        return real_find_area(ctx, screen, screen_name, area_name, **kwargs)

    def _fake_find_and_click_area(ctx, screen, screen_name, area_name, **kwargs):
        if (screen_name, area_name) == ('差分宇宙-常规演算', '提示弹框-确认'):
            stub_confirm_clicks.append((screen_name, area_name))
            state['confirmed'] = True
            return OcrClickResultEnum.OCR_CLICK_SUCCESS
        return real_find_and_click_area(ctx, screen, screen_name, area_name, **kwargs)

    monkeypatch.setattr(screen_utils_module, 'find_area', _fake_find_area)
    monkeypatch.setattr(screen_utils_module, 'find_and_click_area',
                        _fake_find_and_click_area)

    fixture_controller.set_phases([
        {'frame': _ENTRY_FRAME, 'exit': ('on_click_in', '差分宇宙', '按钮-开始游戏')},
        {'frame': _MODE_DEFAULT_FRAME,
         'exit': ('on_click_in', '差分宇宙-模式选择', '模式-常规演算')},
        {'frame': _CALC_FRAME, 'exit': ('on_click_in', '差分宇宙-常规演算', '按钮-启动')},
        {'frame': _CALC_FRAME},
    ])
    op = _WatchedDivUniStartRun(test_context, star_rank=5)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'无奖励局应确认后照常开局:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == DivUniStartRun.STATUS_AT_MASK_NO_REWARD, (
        f'确认过无奖励提示框,最终状态应带上该星阶无奖励:status={result.status!r}')
    assert len(stub_confirm_clicks) == 1, (
        f'「无奖励」确认框应只确认一次:{stub_confirm_clicks}')
    assert fixture_controller.click_hit_area('差分宇宙-常规演算', '按钮-启动'), (
        '「启动」点击缺失')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到弹窗停留帧:phase_idx={fixture_controller.phase_idx}')
