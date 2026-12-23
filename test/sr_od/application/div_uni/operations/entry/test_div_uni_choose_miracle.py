"""DivUniChooseMiracle(选差分宇宙奇迹)测试。

锁的设计约定:
- 构造守卫:slot 不在 1-3 时构造抛 ValueError;
- 对局中途的愿力满盈(站点出口走到):选卡 → 确认可点出现 → 点确认 →
  无弹窗帧连续两轮看不到关闭文字(期间不点空白)→ 落点在选择下一站,
  成功收尾(status=停在选择下一站)。
开局版(选完面具的愿力满盈,落点在选择方程)不写:与中途版只差落点帧,
同一判定节点换一帧即覆盖,由实机验证盯防。
落点在选择站点卡(奇迹选到「指定 1 个区域」类)锁一条:
判定落点要认出第三页、状态=停在选择站点卡。
落点前先停在过路页「站点卡升级」锁一条:判定落点认出它就点空白关掉,
接着判出选择下一站、状态=停在选择下一站。
点「确认」游戏没接受、画面停在愿力满盈页锁两条:
第一次点确认画面不动(仍已选帧)时,判定落点认出本页 → 回选卡重做
(「确认」还亮,不重选卡)→ 第二次点确认生效,成功收尾;
连续 3 次点确认都不动时,重做封顶 2 次后如实失败,
状态=连续 3 次点确认都还停在愿力满盈页。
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
_CARD_UPGRADE_FRAME: tuple[str, str] = ('差分宇宙-站点卡升级', '默认')
#: 过路帧:标题与关闭文字都不命中,让「关说明弹窗」先收尾,过路页留给判定落点认
_BLANK_FRAME: tuple[str, str] = ('大世界', '普通')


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


def _click_count(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    screen_name: str,
    area_name: str,
) -> int:
    """记录到的、落在指定 area 点击区内的点击次数(重做路径断言用)。"""
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'画面档缺区域:{screen_name}/{area_name}'
    rect = area.pc_rect
    return sum(
        1 for p in fixture_controller.recorded_clicks
        if rect.x1 <= p.x <= rect.x2 and rect.y1 <= p.y <= rect.y2
    )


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
    """奇迹选到「指定 1 个区域」类:选卡 → 确认 →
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


def test_card_upgrade_page_closed_then_lands_on_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """选完奇迹先停在过路页「站点卡升级」:判定落点认出它就点空白关掉,
    接着判出选择下一站,成功收尾(status=停在选择下一站)。过路帧前垫两轮
    空白帧,让「关说明弹窗」先收尾,保证关过路页这一下出自判定落点。"""
    frames = [_MIRACLE_UNSELECTED, _MIRACLE_SELECTED, _BLANK_FRAME,
              _CARD_UPGRADE_FRAME, _NEXT_STATION_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _MIRACLE_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '奇迹-1')},
        {'frame': _MIRACLE_SELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '按钮-确认')},
        # 空白帧停 2 轮(on_polls 第 2 次截图返回旧帧并推进):关弹窗连等两轮
        # 看不到关闭文字,收尾「说明弹窗已关完」
        {'frame': _BLANK_FRAME, 'exit': ('on_polls', 2)},
        {'frame': _CARD_UPGRADE_FRAME,
         'exit': ('on_click_in', '差分宇宙-站点卡升级', '文本-点击空白处关闭')},
        {'frame': _NEXT_STATION_FRAME},
    ])
    op = _WatchedDivUniChooseMiracle(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'关掉站点卡升级过路页后应落在选择下一站:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx}')
    assert result.status == DivUniChooseMiracle.STATUS_AT_NEXT_STATION, (
        f'status 应为停在选择下一站:status={result.status!r}')
    assert fixture_controller.click_hit_area(
        '差分宇宙-站点卡升级', '文本-点击空白处关闭'), (
        '判定落点应点空白关掉过路页「站点卡升级」')
    assert fixture_controller.phase_idx == 4, (
        f'应推进到选择下一站帧:phase_idx={fixture_controller.phase_idx}')


def test_confirm_not_accepted_retried_then_lands(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """第一次点「确认」游戏没接受(画面停在已选帧):判定落点认出还在
    愿力满盈页 → 回选卡重做(「确认」还亮,不重选卡)→ 第二次点确认生效,
    落在选择下一站收尾(status=停在选择下一站)。「确认」共点 2 次,
    奇迹卡只点 1 次。已选帧出口 on_polls=8:前 7 轮截图走完等确认亮 →
    点确认 → 关弹窗两轮 → 判落点重做 → 跳过选卡 → 第二次点确认,
    第 8 轮截图后才翻落点帧。"""
    frames = [_MIRACLE_UNSELECTED, _MIRACLE_SELECTED, _NEXT_STATION_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _MIRACLE_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '奇迹-1')},
        {'frame': _MIRACLE_SELECTED, 'exit': ('on_polls', 8)},
        {'frame': _NEXT_STATION_FRAME},
    ])
    op = _WatchedDivUniChooseMiracle(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'第一次确认没生效应重做后成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == DivUniChooseMiracle.STATUS_AT_NEXT_STATION, (
        f'status 应为停在选择下一站:status={result.status!r}')
    assert _click_count(test_context, fixture_controller,
                        '差分宇宙-愿力满盈', '按钮-确认') == 2, (
        f'「确认」应恰好点 2 次:clicks={fixture_controller.recorded_clicks}')
    assert _click_count(test_context, fixture_controller,
                        '差分宇宙-愿力满盈', '奇迹-1') == 1, (
        f'重做时不应重选卡,奇迹-1 应只点 1 次:'
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到选择下一站帧:phase_idx={fixture_controller.phase_idx}')


def test_confirm_never_accepted_fails_after_cap(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """连续 3 次点「确认」画面都停在已选帧:判定落点每次都认出还在
    愿力满盈页,重做封顶 2 次(共 3 次确认)后如实失败,状态=
    「连续 3 次点确认都还停在愿力满盈页」。已选帧不设出口,永不翻页。"""
    frames = [_MIRACLE_UNSELECTED, _MIRACLE_SELECTED]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _MIRACLE_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '奇迹-1')},
        {'frame': _MIRACLE_SELECTED},
    ])
    op = _WatchedDivUniChooseMiracle(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, (
        f'连续 3 次确认都没生效应失败:status={result.status!r} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == '连续 3 次点确认都还停在愿力满盈页', (
        f'失败状态应为封顶句:status={result.status!r}')
    assert _click_count(test_context, fixture_controller,
                        '差分宇宙-愿力满盈', '按钮-确认') == 3, (
        f'「确认」应恰好点 3 次:clicks={fixture_controller.recorded_clicks}')
    assert _click_count(test_context, fixture_controller,
                        '差分宇宙-愿力满盈', '奇迹-1') == 1, (
        f'重做时不应重选卡,奇迹-1 应只点 1 次:'
        f'clicks={fixture_controller.recorded_clicks}')
