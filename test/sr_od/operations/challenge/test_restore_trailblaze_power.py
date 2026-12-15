"""RestoreTrailblazePower(补充开拓力)的剧本测试。

锁的设计约定(src/sr_od/operations/challenge/restore_trailblaze_power.py):
- 入口判定:画面级判定,弹窗不在按「开拓力补充弹窗不在」失败,不点任何东西;
- 选卡顺序:先后备、不够再燃料;没点过确认且缺口 ≤0 直接关窗按「补不了」返回;
- 星琼红线:点完卡两道核对——说明整段最像的必须是刚点的那张(星琼说明里也有
  「兑换60开拓力」,认字核对会漏,靠整段相似度),再拿「卡-星琼图标-选中」模板
  (建档阈值 0.9)看星琼那张有没有被选中;两道任一不过都不点「确认」;
- 「后备试过没有」「已点过几张燃料」只在「确认」节点点成功以后才改;
- 归位:弹窗还在带「还要补充」回选卡(上限 cost//60+2),编队/面板/大世界三种落点;
- 选卡/确认的失败、异常走失败方向的边到「出错就关窗」,关掉按「补不了」返回,
  关不掉按「弹窗关不掉」失败。

画面事实出处 = sr-od-test/screens/ 的存档帧:开拓力补充弹窗/默认(实机帧,弹窗
默认选中后备那张,顶栏开拓力 23、后备 47、燃料 33,说明「取出等量后备开拓力」)、
拟造花萼-金/编队 与 成功结算、挑战副本/拟造花萼-金-面板行未上移、大世界/普通。
真实弹窗帧经框架画面判定精准命中「开拓力补充弹窗」、「卡-星琼图标-选中」模板
(阈值 0.9)在该帧(星琼未选中)不命中,均实测。
"""
from __future__ import annotations

from collections import deque

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_round_result import OperationRoundResultEnum
from sr_od.interastral_peace_guide.power_resource_reader import ResourceBarReadings
from sr_od.operations.challenge import restore_trailblaze_power
from sr_od.operations.challenge.restore_trailblaze_power import (
    _DESC_FUEL,
    _DESC_RESERVE,
    _DESC_STELLAR_JADE,
    _KNOWN_DESCRIPTIONS,
    RestoreTrailblazePower,
)

_POPUP_FRAME = ('开拓力补充弹窗', '默认')
_TEAM_FRAME = ('拟造花萼-金', '编队')
_PANEL_FRAME = ('挑战副本', '拟造花萼-金-面板行未上移')
_WORLD_FRAME = ('大世界', '普通')
_SETTLE_FRAME = ('拟造花萼-金', '成功结算')

_SCREEN = '开拓力补充弹窗'
_CONFIRM_RECT = (1100, 705, 1250, 765)
_CANCEL_RECT = (590, 707, 905, 759)
_RESERVE_RECT = (780, 450, 875, 545)
"""后备卡图标两份模板命中位置的并集区域,剧本用它判定「点了后备卡」"""
_FUEL_RECT = (915, 450, 1005, 545)
"""燃料卡图标两份模板命中位置的并集区域"""

_REAL_POWER = 23
_REAL_RESERVE = 47
"""弹窗默认帧顶栏的真实读数(宽的模式解析)"""


class _WatchedRestore(WatchdogOperationMixin, RestoreTrailblazePower):
    """带看门狗 + 免游戏窗口检查(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 300

    def __init__(self, ctx, cost: int, allow_reserve: bool, allow_fuel: bool) -> None:
        RestoreTrailblazePower.__init__(
            self, ctx, cost=cost, allow_reserve=allow_reserve, allow_fuel=allow_fuel)
        self.need_check_game_win = False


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


def _require_frames(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run(test_context: SrTestContext, op: RestoreTrailblazePower):
    """跑完整 op,返回运行结果。"""
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _clicks_in_rect(fixture_controller: FixtureController,
                    rect: tuple[int, int, int, int]) -> int:
    x1, y1, x2, y2 = rect
    return sum(
        1 for p in fixture_controller.recorded_clicks
        if x1 <= p.x <= x2 and y1 <= p.y <= y2
    )


def _fake_top_bar(power: int | None, reserve: int = _REAL_RESERVE):
    """顶栏读数桩:按给定开拓力造读数,power=None 模拟读不到。"""
    def _fake(ctx, screen, screen_name, ticket_leading: bool = False) -> ResourceBarReadings:
        return ResourceBarReadings(power=power, reserve=reserve)
    return _fake


def _fake_desc_queue(texts: list[str | None]):
    """说明读取桩:按队列依次返回,用尽后重复最后一项。"""
    queue = deque(texts)

    def _fake(self, screen) -> str | None:
        if len(queue) > 1:
            return queue.popleft()
        return queue[0]
    return _fake


def test_entry_popup_missing_fails(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> None:
    """入口弹窗不在(编队帧):按「开拓力补充弹窗不在」失败,不点任何东西。"""
    _require_frames(test_context, [_TEAM_FRAME])
    fixture_controller.set_phases([{'frame': _TEAM_FRAME}])
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=False)
    result = _run(test_context, op)
    assert not result.success
    assert result.status == '开拓力补充弹窗不在'
    assert fixture_controller.recorded_clicks == []


def test_reserve_enough_real_chain_lands_on_team(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> None:
    """后备够缺口,全真实链路:点后备卡(真实模板匹配)、说明真实识别出后备那段、
    星琼模板(阈值 0.9)真实不命中,点确认一次,落到编队帧按「已补充-在编队」返回;
    全程没点取消、没碰燃料卡和星琼卡。
    """
    _require_frames(test_context, [_POPUP_FRAME, _TEAM_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CONFIRM_RECT))},
        {'frame': _TEAM_FRAME},
    ])
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=False)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_RESTORED_TEAM
    assert _clicks_in_rect(fixture_controller, _RESERVE_RECT) == 1
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 1
    assert _clicks_in_rect(fixture_controller, _CANCEL_RECT) == 0
    assert _clicks_in_rect(fixture_controller, _FUEL_RECT) == 0


def test_reserve_short_then_fuel(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """后备不够缺口:先选后备、点确认,弹窗还在带着「后备试过了」回来改选燃料、
    再点确认,这次落到面板按「已补充-在面板」返回;确认点了两轮。
    """
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CONFIRM_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_FUEL_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CONFIRM_RECT))},
        {'frame': _PANEL_FRAME},
    ])
    monkeypatch.setattr(RestoreTrailblazePower, '_read_selected_description',
                        _fake_desc_queue([_DESC_RESERVE, _DESC_FUEL]))
    op = _WatchedRestore(test_context, cost=100, allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_RESTORED_PANEL
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 2
    assert _clicks_in_rect(fixture_controller, _RESERVE_RECT) == 1
    assert _clicks_in_rect(fixture_controller, _FUEL_RECT) == 1


def test_nothing_allowed_closes_and_cannot_restore(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> None:
    """后备燃料都不允许(或都没有):关窗并按「补不了」成功返回,
    只点过一次取消、没碰任何卡和确认。
    """
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CANCEL_RECT))},
        {'frame': _PANEL_FRAME},
    ])
    op = _WatchedRestore(test_context, cost=40, allow_reserve=False, allow_fuel=False)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_CANNOT_RESTORE
    assert _clicks_in_rect(fixture_controller, _CANCEL_RECT) == 1
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 0
    assert _clicks_in_rect(fixture_controller, _RESERVE_RECT) == 0
    assert _clicks_in_rect(fixture_controller, _FUEL_RECT) == 0


def test_gap_not_positive_before_confirm_closes(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """没点过确认、顶栏开拓力已经够缺口:不需要补充,关窗按「补不了」返回。"""
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CANCEL_RECT))},
        {'frame': _PANEL_FRAME},
    ])
    monkeypatch.setattr(restore_trailblaze_power, 'read_resource_bar',
                        _fake_top_bar(100))
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_CANNOT_RESTORE
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 0
    assert _clicks_in_rect(fixture_controller, _RESERVE_RECT) == 0
    assert _clicks_in_rect(fixture_controller, _CANCEL_RECT) == 1


def test_after_confirm_power_enough_closes_without_card(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点过确认回来、顶栏说够了弹窗还在:不选卡、不点确认,关窗按「补不了」返回。"""
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CONFIRM_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CANCEL_RECT))},
        {'frame': _PANEL_FRAME},
    ])
    bar_reads = {'n': 0}

    def _scripted_bar(ctx, screen, screen_name, ticket_leading: bool = False) -> ResourceBarReadings:
        bar_reads['n'] += 1
        return ResourceBarReadings(power=_REAL_POWER if bar_reads['n'] <= 1 else 100,
                                   reserve=_REAL_RESERVE)

    monkeypatch.setattr(restore_trailblaze_power, 'read_resource_bar', _scripted_bar)
    monkeypatch.setattr(RestoreTrailblazePower, '_read_selected_description',
                        _fake_desc_queue([_DESC_RESERVE]))
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_CANNOT_RESTORE
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 1
    assert _clicks_in_rect(fixture_controller, _RESERVE_RECT) == 1
    assert _clicks_in_rect(fixture_controller, _CANCEL_RECT) == 1


def test_stellar_jade_typo_best_match_is_jade() -> None:
    """星琼说明「星琼」被认错成别的字时,整段最像的仍是星琼那段,不是燃料段
    (星琼说明里也有「兑换60开拓力」,这正是不能认字、要整段比的原因)。
    """
    typo_text = '消耗50星琮可兑换60开拓力，还能兑换8次'
    best, _score = restore_trailblaze_power.find_best_match_by_similarity(
        typo_text, _KNOWN_DESCRIPTIONS, threshold=0)
    assert best == _DESC_STELLAR_JADE


def test_fuel_desc_mismatch_retries_without_confirm(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点燃料后说明最像的是星琼段(认错字场景):不点确认,重试每轮重新点卡,
    重试用尽关窗按「补不了」返回;确认一次都没点过。
    """
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_FUEL_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_FUEL_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_FUEL_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_FUEL_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CANCEL_RECT))},
        {'frame': _PANEL_FRAME},
    ])
    monkeypatch.setattr(RestoreTrailblazePower, '_read_selected_description',
                        _fake_desc_queue(['消耗50星琮可兑换60开拓力，还能兑换8次']))
    op = _WatchedRestore(test_context, cost=40, allow_reserve=False, allow_fuel=True)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_CANNOT_RESTORE
    assert _clicks_in_rect(fixture_controller, _FUEL_RECT) == 4
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 0


def test_jade_selected_blocks_confirm(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点燃料后说明过了、但星琼那张被「卡-星琼图标-选中」认出来:
    不点确认,去「出错就关窗」关掉弹窗按「补不了」返回,燃料卡只点过一次。
    """
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_FUEL_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CANCEL_RECT))},
        {'frame': _PANEL_FRAME},
    ])
    monkeypatch.setattr(RestoreTrailblazePower, '_read_selected_description',
                        _fake_desc_queue([_DESC_FUEL]))
    monkeypatch.setattr(RestoreTrailblazePower, '_jade_selected', lambda self, screen: True)
    op = _WatchedRestore(test_context, cost=40, allow_reserve=False, allow_fuel=True)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_CANNOT_RESTORE
    assert _clicks_in_rect(fixture_controller, _FUEL_RECT) == 1
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 0


def test_jade_selected_template_not_hit_on_real_frame(
    test_context: SrTestContext,
) -> None:
    """真实弹窗帧(星琼未选中)上「卡-星琼图标-选中」模板(阈值 0.9)不命中:
    星琼核对不误报。"""
    _require_frames(test_context, [_POPUP_FRAME])
    screen = test_context.load_screen(*_POPUP_FRAME)
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=False)
    assert op._jade_selected(screen) is False


def test_desc_unreadable_retries_and_still_reserve(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点卡后说明读不出文字:重试且不点确认,「后备试过没有」只在确认点成功后改,
    所以重试每轮仍然先选后备(4 轮全点后备卡、没碰燃料卡),用尽后关窗按「补不了」返回。
    """
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CANCEL_RECT))},
        {'frame': _PANEL_FRAME},
    ])
    monkeypatch.setattr(RestoreTrailblazePower, '_read_selected_description',
                        _fake_desc_queue([None]))
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_CANNOT_RESTORE
    assert _clicks_in_rect(fixture_controller, _RESERVE_RECT) == 4
    assert _clicks_in_rect(fixture_controller, _FUEL_RECT) == 0
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 0


def test_top_bar_unreadable_retries_then_closes(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """顶栏读不到:重试用尽后去「出错就关窗」,关掉弹窗按「补不了」返回;
    重试期间不点任何东西。"""
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CANCEL_RECT))},
        {'frame': _PANEL_FRAME},
    ])
    monkeypatch.setattr(restore_trailblaze_power, 'read_resource_bar',
                        _fake_top_bar(None))
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_CANNOT_RESTORE
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 0
    assert _clicks_in_rect(fixture_controller, _RESERVE_RECT) == 0
    assert _clicks_in_rect(fixture_controller, _CANCEL_RECT) == 1


@pytest.mark.parametrize('land_frame, expected_status', [
    (_TEAM_FRAME, RestoreTrailblazePower.STATUS_RESTORED_TEAM),
    (_PANEL_FRAME, RestoreTrailblazePower.STATUS_RESTORED_PANEL),
    (_WORLD_FRAME, RestoreTrailblazePower.STATUS_RESTORED_FIGHTING),
])
def test_confirm_lands_on_known_screens(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    land_frame: tuple[str, str],
    expected_status: str,
) -> None:
    """确认后落到编队 / 面板 / 大世界三种画面,各按对应「已补充-」状态返回。"""
    _require_frames(test_context, [_POPUP_FRAME, land_frame])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CONFIRM_RECT))},
        {'frame': land_frame},
    ])
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=False)
    result = _run(test_context, op)
    assert result.success
    assert result.status == expected_status


def test_settle_waits_when_no_known_screen(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """归位时弹窗、编队、面板、大世界的标志都不在(结算帧):不误判,进入等待
    (框架的 10 秒超时负责失败,此处锁等待分支本身)。"""
    _require_frames(test_context, [_SETTLE_FRAME])
    fixture_controller.set_phases([{'frame': _SETTLE_FRAME}])
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=False)
    with fast_sleep(op):
        op.screenshot()
        round_result = op.settle()
    assert round_result.result == OperationRoundResultEnum.WAIT


def test_select_back_over_limit_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """确认后弹窗一直在,回「选卡」的次数超过上限(cost//60+2):按
    「补充的轮数超过上限」失败结束。cost=60 → 上限 3,第 4 次归位见到弹窗即失败。"""
    _require_frames(test_context, [_POPUP_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CONFIRM_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_FUEL_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CONFIRM_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_FUEL_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CONFIRM_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_FUEL_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CONFIRM_RECT))},
        {'frame': _POPUP_FRAME},
    ])
    monkeypatch.setattr(RestoreTrailblazePower, '_read_selected_description',
                        _fake_desc_queue(
                            [_DESC_RESERVE, _DESC_FUEL, _DESC_FUEL, _DESC_FUEL]))
    op = _WatchedRestore(test_context, cost=60, allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)
    assert not result.success
    assert result.status == '补充的轮数超过上限'
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 4


def test_popup_unclosable_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """关窗三次点不掉(点满 6 次取消弹窗一直在):选卡里的关窗失败后去
    「出错就关窗」,由它按「弹窗关不掉」失败结束。"""
    _require_frames(test_context, [_POPUP_FRAME])
    fixture_controller.set_phases([{'frame': _POPUP_FRAME}])
    op = _WatchedRestore(test_context, cost=40, allow_reserve=False, allow_fuel=False)
    result = _run(test_context, op)
    assert not result.success
    assert result.status == '弹窗关不掉'
    assert _clicks_in_rect(fixture_controller, _CANCEL_RECT) == 6


def test_select_card_exception_routes_to_close_on_error(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """选卡节点抛异常:走失败方向的边到「出错就关窗」,关掉弹窗按「补不了」返回,
    确认一次都没点过。"""
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CANCEL_RECT))},
        {'frame': _PANEL_FRAME},
    ])

    def _raise(self, screen) -> int:
        raise RuntimeError('boom')

    monkeypatch.setattr(RestoreTrailblazePower, '_read_fuel_count', _raise)
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=True)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_CANNOT_RESTORE
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 0


def test_confirm_exception_routes_to_close_on_error(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """确认节点抛异常:走失败方向的边到「出错就关窗」,关掉弹窗按「补不了」返回;
    确认按钮一次都没点上。"""
    _require_frames(test_context, [_POPUP_FRAME, _PANEL_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_RESERVE_RECT))},
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', list(_CANCEL_RECT))},
        {'frame': _PANEL_FRAME},
    ])
    real_find_and_click = restore_trailblaze_power.find_and_click_area

    def _raise_on_confirm(**kwargs):
        if kwargs.get('area_name') == '按钮-确认':
            raise RuntimeError('boom')
        return real_find_and_click(**kwargs)

    monkeypatch.setattr(restore_trailblaze_power, 'find_and_click_area', _raise_on_confirm)
    op = _WatchedRestore(test_context, cost=40, allow_reserve=True, allow_fuel=False)
    result = _run(test_context, op)
    assert result.success
    assert result.status == RestoreTrailblazePower.STATUS_CANNOT_RESTORE
    assert _clicks_in_rect(fixture_controller, _CONFIRM_RECT) == 0


def test_card_counted_once_across_two_templates(test_context: SrTestContext) -> None:
    """同一张卡的「未选中」「选中」两份模板会同时命中(拿另一状态的模板去认也有 0.7 以上):
    燃料数和卡下后备数按卡算,不翻倍(默认帧燃料 33、后备 47)。"""
    _require_frames(test_context, [_POPUP_FRAME])
    op = RestoreTrailblazePower(test_context, cost=1, allow_reserve=True, allow_fuel=True)
    screen = test_context.load_screen(*_POPUP_FRAME)
    assert op._read_fuel_count(screen) == 33
    assert op._read_reserve_on_card(screen) == 47
