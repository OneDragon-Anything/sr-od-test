"""DivUniChooseMiracle(选差分宇宙奇迹)测试。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-12.md,
2026-12-16 实机回填):
- 构造守卫:slot 不在 1-3 时构造抛 ValueError;
- 对局中途的愿力满盈(站点出口走到):选卡 → 确认可点出现 → 点确认 →
  无弹窗帧连续两轮看不到关闭文字(期间不点空白)→ 落点在选择下一站,
  成功收尾(status=停在选择下一站)。
开局版(选完面具的愿力满盈,落点在选择方程)不写:与中途版只差落点帧,
同一判定节点换一帧即覆盖,由实机验证盯防。
落点在选择站点卡(奇迹选到「指定 1 个区域」类,实机验证后修改 R3)锁一条:
判定落点要认出第三页、状态=停在选择站点卡。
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

from sr_od.application.div_uni.operations.entry.div_uni_choose_miracle import (
    DivUniChooseMiracle,
)

_MIRACLE_UNSELECTED: tuple[str, str] = ('差分宇宙-愿力满盈', '未选')
_MIRACLE_SELECTED: tuple[str, str] = ('差分宇宙-愿力满盈', '已选')
_NEXT_STATION_FRAME: tuple[str, str] = ('差分宇宙-选择下一站', '未选')
_CARD_PAGE_FRAME: tuple[str, str] = ('差分宇宙-选择站点卡', '指定区域附加信标')


class _WatchedDivUniChooseMiracle(WatchdogOperationMixin, DivUniChooseMiracle):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniChooseMiracle.__init__(self, ctx, slot=1)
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


def test_construction_rejects_invalid_slot(test_context: SrTestContext) -> None:
    """slot 不在 1-3 时构造抛 ValueError(调用方改参即可过)。"""
    for bad in (0, 4, -1):
        with pytest.raises(ValueError, match='1-3'):
            DivUniChooseMiracle(test_context, slot=bad)
    op = DivUniChooseMiracle(test_context, slot=3)
    assert op.slot == 3


def test_mid_run_miracle_lands_on_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """对局中途的愿力满盈:点第 1 张奇迹卡 → 确认可点出现 → 点确认 →
    落点帧是选择下一站(无弹窗帧连续两轮看不到关闭文字,期间不点空白)→
    成功收尾,status=停在选择下一站。"""
    frames = [_MIRACLE_UNSELECTED, _MIRACLE_SELECTED, _NEXT_STATION_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _MIRACLE_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '奇迹-1')},
        {'frame': _MIRACLE_SELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '按钮-确认')},
        {'frame': _NEXT_STATION_FRAME},
    ])
    op = _WatchedDivUniChooseMiracle(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'中途愿力满盈应落在选择下一站收尾:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == DivUniChooseMiracle.STATUS_AT_NEXT_STATION, (
        f'status 应为停在选择下一站:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-愿力满盈', '奇迹-1'), (
        '未点奇迹-1')
    assert fixture_controller.click_hit_area('差分宇宙-愿力满盈', '按钮-确认'), (
        '「确认」未被识别,流程没走到确认节点')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到选择下一站帧:phase_idx={fixture_controller.phase_idx}')
    # 未见弹窗时不点空白(点空白 = 点到「点击空白处关闭」文字本身)
    assert not fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), (
        '未见弹窗时不应点空白关闭')


def test_miracle_lands_on_card_page(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """奇迹选到「指定 1 个区域」类(实机验证后修改 R3):选卡 → 确认 →
    落点帧是选择站点卡 → 成功收尾,status=停在选择站点卡。"""
    frames = [_MIRACLE_UNSELECTED, _MIRACLE_SELECTED, _CARD_PAGE_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _MIRACLE_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '奇迹-1')},
        {'frame': _MIRACLE_SELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '按钮-确认')},
        {'frame': _CARD_PAGE_FRAME},
    ])
    op = _WatchedDivUniChooseMiracle(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'落到选择站点卡页应成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx}')
    assert result.status == DivUniChooseMiracle.STATUS_AT_CARD_PAGE, (
        f'status 应为停在选择站点卡:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-愿力满盈', '奇迹-1'), '未点奇迹-1'
    assert fixture_controller.click_hit_area('差分宇宙-愿力满盈', '按钮-确认'), '「确认」未点'
    assert fixture_controller.phase_idx == 2, (
        f'应推进到选择站点卡帧:phase_idx={fixture_controller.phase_idx}')
