"""DivUniReachNextStationPage(差分宇宙过门后到选择下一站)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
(面具升级 / 信标已部署 / 说明弹窗关闭文字 / 选择站点卡标题),点击走假控制器
记录;愿力满盈选奇迹的子 op 按用例打桩或走真实页面。

锁的设计约定:
- 起点收窄到过门以后的页面(选择下一站 / 面具升级 / 愿力满盈 / 选择站点卡 /
  信标已部署 / 对局探索 / 说明弹窗类浮层含挑战说明弹窗),其它画面失败并写明
  认出的画面名;
- 弹窗链不假设顺序,出哪个处理哪个:面具升级 / 信标已部署 / 说明弹窗点空白
  关掉(公共循环),愿力满盈交子 op 选奇迹,「选择站点卡」页网格现找第 N 张、
  点确定,到选择下一站页成功收场;
- 还在对局探索(按门的动画没开始)只等一小段,连等 3 轮失败「随意门还没按」;
- 现找张数不够第 card_slot 张时失败并写明找到几张;
- 刚到站点卡页读到 0 张卡按「页面没出齐」连等再读,读到卡才点;0 张那几轮
  不点卡也不算失败,连等封顶才失败。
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

import sr_od.application.div_uni.operations.run.div_uni_reach_next_station_page as reach_mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_reach_next_station_page import (
    DivUniReachNextStationPage,
)

_MASK_UPGRADE: tuple[str, str] = ('差分宇宙-面具升级', '面具已升级')
_MIRACLE_UNSELECTED: tuple[str, str] = ('差分宇宙-愿力满盈', '未选')
_MIRACLE_SELECTED: tuple[str, str] = ('差分宇宙-愿力满盈', '已选')
_CARD_PAGE: tuple[str, str] = ('差分宇宙-选择站点卡', '指定区域附加信标')
_BEACON: tuple[str, str] = ('差分宇宙-信标已部署', '默认')
_CHALLENGE_NOTICE: tuple[str, str] = ('差分宇宙-挑战说明弹窗', '敲罐子挑战')
_NEXT_STATION: tuple[str, str] = ('差分宇宙-选择下一站', '未选')
_EXPLORE: tuple[str, str] = ('差分宇宙-探索', '默认')
_EVENT_OPTIONS: tuple[str, str] = ('差分宇宙-事件选项', '1个选项')


class _WatchedDivUniReach(WatchdogOperationMixin, DivUniReachNextStationPage):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx: SrTestContext, card_slot: int = 1) -> None:
        DivUniReachNextStationPage.__init__(self, ctx, miracle_slot=1, card_slot=card_slot)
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


def _stub_miracle_op(
    monkeypatch: pytest.MonkeyPatch,
    ctrl: FixtureController,
    record: list[dict],
    success: bool = True,
) -> None:
    """愿力满盈选奇迹的子 op 打桩:记录构造参数,execute 推进剧本画面。"""

    class _StubMiracleOp:
        def __init__(self, ctx, slot: int = 1) -> None:
            record.append({'slot': slot})

        def execute(self) -> OperationResult:
            if success:
                ctrl._advance_phase()
            return OperationResult(success=success,
                                   status='已选奇迹' if success else '子 op 失败')

    monkeypatch.setattr(reach_mod, 'DivUniChooseMiracle', _StubMiracleOp)


def test_popup_chain_to_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点是面具升级弹窗 → 点空白关掉 → 信标已部署弹窗点空白关掉 →
    停在选择下一站页成功收场。"""
    frames = [_MASK_UPGRADE, _BEACON, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _MASK_UPGRADE,
         'exit': ('on_click_in', '差分宇宙-面具升级', '文本-点击空白处关闭')},
        {'frame': _BEACON,
         'exit': ('on_click_in', '差分宇宙-信标已部署', '文本-点击空白处关闭')},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniReach(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area(
        '差分宇宙-面具升级', '文本-点击空白处关闭'), '面具升级弹窗未被点空白关闭'
    assert fixture_controller.click_hit_area(
        '差分宇宙-信标已部署', '文本-点击空白处关闭'), '信标已部署弹窗未被点空白关闭'
    assert fixture_controller.phase_idx == 2, (
        f'应推进到选择下一站帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'弹窗链走完应成功:status={result.status!r}'
    assert result.status == DivUniReachNextStationPage.STATUS_AT_NEXT_STATION, (
        f'收场状态应为「已到选择下一站页」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniReach.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_challenge_notice_popup_as_start_screen(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点是挑战说明弹窗:起点判定靠说明弹窗类浮层的「点击空白处关闭」
    文字兜底认出画面组,不判「起点画面未认出」;点下方空白区关掉 →
    停在选择下一站页成功收场。"""
    frames = [_CHALLENGE_NOTICE, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _CHALLENGE_NOTICE,
         'exit': ('on_click_in', '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭')},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniReach(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area(
        '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭'), '挑战说明弹窗未被点空白区关闭'
    assert fixture_controller.phase_idx == 1, (
        f'应推进到选择下一站帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'弹窗关完应到选择下一站:status={result.status!r}'
    assert result.status == DivUniReachNextStationPage.STATUS_AT_NEXT_STATION, (
        f'收场状态应为「已到选择下一站页」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniReach.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_miracle_page_handled_by_sub_op(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点是面具升级弹窗 → 关掉 → 愿力满盈页交子 op 选奇迹(打桩,按位置
    选第 1 张)→ 停在选择下一站页成功收场。"""
    frames = [_MASK_UPGRADE, _MIRACLE_UNSELECTED, _NEXT_STATION]
    _require_screens(test_context, frames)
    miracle_record: list[dict] = []
    _stub_miracle_op(monkeypatch, fixture_controller, miracle_record)
    fixture_controller.set_phases([
        {'frame': _MASK_UPGRADE,
         'exit': ('on_click_in', '差分宇宙-面具升级', '文本-点击空白处关闭')},
        {'frame': _MIRACLE_UNSELECTED},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniReach(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'愿力满盈交子 op 后应走到收场:status={result.status!r}'
    assert result.status == DivUniReachNextStationPage.STATUS_AT_NEXT_STATION, (
        f'收场状态应为「已到选择下一站页」:status={result.status!r}')
    assert miracle_record == [{'slot': 1}], (
        f'子 op 应按参数位置选奇迹:{miracle_record}')
    assert fixture_controller.click_hit_area(
        '差分宇宙-面具升级', '文本-点击空白处关闭'), '面具升级弹窗未被点空白关闭'
    assert fixture_controller.phase_idx == 2, (
        f'应推进到选择下一站帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniReach.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_miracle_sub_op_failure_propagates(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """选奇迹子 op 失败:本 op 失败且状态同它。"""
    frames = [_MASK_UPGRADE, _MIRACLE_UNSELECTED]
    _require_screens(test_context, frames)
    miracle_record: list[dict] = []
    _stub_miracle_op(monkeypatch, fixture_controller, miracle_record, success=False)
    fixture_controller.set_phases([
        {'frame': _MASK_UPGRADE,
         'exit': ('on_click_in', '差分宇宙-面具升级', '文本-点击空白处关闭')},
        {'frame': _MIRACLE_UNSELECTED},
    ])
    op = _WatchedDivUniReach(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'子 op 失败本 op 应失败:status={result.status!r}'
    assert result.status == '子 op 失败', (
        f'失败状态应同子 op:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniReach.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_chain_through_card_page_selects_card(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """链上多一页「选择站点卡」:面具升级点空白 → 愿力满盈(真实页面选奇迹)
    → 站点卡页整片网格现找第 1 张点确定 → 信标已部署点空白 → 选择下一站
    成功收场。"""
    frames = [_MASK_UPGRADE, _MIRACLE_UNSELECTED, _MIRACLE_SELECTED,
              _CARD_PAGE, _BEACON, _NEXT_STATION]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _MASK_UPGRADE,
         'exit': ('on_click_in', '差分宇宙-面具升级', '文本-点击空白处关闭')},
        {'frame': _MIRACLE_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '奇迹-1')},
        {'frame': _MIRACLE_SELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '按钮-确认')},
        # 点卡的点击是现找的、落卡框而非「确定」,不应推进;点确定才推进
        {'frame': _CARD_PAGE,
         'exit': ('on_click_in', '差分宇宙-选择站点卡', '按钮-确定')},
        {'frame': _BEACON,
         'exit': ('on_click_in', '差分宇宙-信标已部署', '文本-点击空白处关闭')},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniReach(test_context, card_slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'带选卡链应走到收场:status={result.status!r}'
    assert result.status == DivUniReachNextStationPage.STATUS_AT_NEXT_STATION, (
        f'收场状态应为「已到选择下一站页」:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-选择站点卡', '区域-卡片网格'), (
        '站点卡应点在卡片网格里(第 1 张卡的现找中心)')
    assert fixture_controller.click_hit_area('差分宇宙-选择站点卡', '按钮-确定'), (
        '选卡后的「确定」未点')
    assert fixture_controller.click_hit_area('差分宇宙-面具升级', '文本-点击空白处关闭'), (
        '面具升级弹窗未被点空白关闭')
    assert fixture_controller.click_hit_area('差分宇宙-信标已部署', '文本-点击空白处关闭'), (
        '信标已部署弹窗未被点空白关闭')
    assert fixture_controller.recorded_btn_taps == [], (
        f'过门后处理不按交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 5, (
        f'应推进到选择下一站帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniReach.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_zero_cards_first_read_waits_then_picks_card(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """刚到「选择站点卡」页第一次现找读到 0 张卡(页面没出齐):等一下再读,
    第二次读到卡就照常点第 1 张、点确定走完弹窗链;0 张那几轮不点卡、
    不报「站点卡只找到 0 张」。"""
    frames = [_MASK_UPGRADE, _MIRACLE_UNSELECTED, _CARD_PAGE, _BEACON, _NEXT_STATION]
    _require_screens(test_context, frames)
    real_cards = reach_mod.find_cards_in_grid(
        test_context, test_context.load_screen(*_CARD_PAGE))
    find_calls: list[int] = []

    def _fake_find(ctx, image):
        find_calls.append(1)
        return [] if len(find_calls) == 1 else real_cards

    monkeypatch.setattr(reach_mod, 'find_cards_in_grid', _fake_find)
    miracle_record: list[dict] = []
    _stub_miracle_op(monkeypatch, fixture_controller, miracle_record)
    fixture_controller.set_phases([
        {'frame': _MASK_UPGRADE,
         'exit': ('on_click_in', '差分宇宙-面具升级', '文本-点击空白处关闭')},
        {'frame': _MIRACLE_UNSELECTED},
        # 点卡的点击是现找的、落卡框而非「确定」,不应推进;点确定才推进
        {'frame': _CARD_PAGE,
         'exit': ('on_click_in', '差分宇宙-选择站点卡', '按钮-确定')},
        {'frame': _BEACON,
         'exit': ('on_click_in', '差分宇宙-信标已部署', '文本-点击空白处关闭')},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniReach(test_context, card_slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'0 张后等到卡应照常走完链:status={result.status!r}')
    assert result.status == DivUniReachNextStationPage.STATUS_AT_NEXT_STATION, (
        f'收场状态应为「已到选择下一站页」:status={result.status!r}')
    assert '只找到' not in (result.status or ''), (
        f'读到 0 张是页面没出齐,不应报张数不够:status={result.status!r}')
    assert len(find_calls) >= 2, f'0 张应再读而不是失败:find_calls={find_calls}'
    clicked_positions = fixture_controller.recorded_clicks
    # 面具弹窗、卡、确定、信标弹窗各一下;卡是第 2 笔,落第 1 张卡现找中心
    assert len(clicked_positions) == 4, (
        f'0 张那几轮不应有点击,全程应四笔点击:{clicked_positions}')
    assert fixture_controller.click_hit_area('差分宇宙-选择站点卡', '区域-卡片网格'), (
        '站点卡应点在卡片网格里(第 1 张卡的现找中心)')
    assert (clicked_positions[1].x == real_cards[0].click_x
            and clicked_positions[1].y == real_cards[0].click_y), (
        f'第 2 笔点击应是现找的第 1 张卡段中心:{clicked_positions[1]} '
        f'期待 {real_cards[0].click_x},{real_cards[0].click_y}')
    assert fixture_controller.click_hit_area('差分宇宙-选择站点卡', '按钮-确定'), (
        '选卡后的「确定」未点')
    assert op._watchdog_round_count <= _WatchedDivUniReach.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_card_slot_beyond_found_cards_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """要第 15 张、页上现找只有 13 张:失败并写明「只找到 13 张」,不点确定。"""
    frames = [_MASK_UPGRADE, _MIRACLE_UNSELECTED, _MIRACLE_SELECTED, _CARD_PAGE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _MASK_UPGRADE,
         'exit': ('on_click_in', '差分宇宙-面具升级', '文本-点击空白处关闭')},
        {'frame': _MIRACLE_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '奇迹-1')},
        {'frame': _MIRACLE_SELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '按钮-确认')},
        {'frame': _CARD_PAGE},
    ])
    op = _WatchedDivUniReach(test_context, card_slot=15)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'张数不够应失败:status={result.status!r}'
    assert '站点卡只找到 13 张' in (result.status or ''), (
        f'失败状态应写明只找到几张:status={result.status!r}')
    assert '第 15 张' in (result.status or ''), (
        f'失败状态应写明要的是第几张:status={result.status!r}')
    assert not fixture_controller.click_hit_area('差分宇宙-选择站点卡', '按钮-确定'), (
        '没有第 15 张不应点确定')
    assert op._watchdog_round_count <= _WatchedDivUniReach.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_still_on_explore_fails_after_short_wait(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点是对局探索、画面一直不变(门没被按):只等一小段,连等 3 轮
    失败「随意门还没按」,零点击。"""
    _require_screens(test_context, [_EXPLORE])
    fixture_controller.set_phases([{'frame': _EXPLORE}])
    op = _WatchedDivUniReach(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'门没按应有界失败:status={result.status!r}'
    assert '随意门还没按' in (result.status or ''), (
        f'失败状态应写明随意门还没按:status={result.status!r}')
    assert 'DivUniEnterDoor 或 DivUniRunCombatRegion' in (result.status or ''), (
        f'失败状态应写明按门归谁:status={result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'门没按不应点击:{fixture_controller.recorded_clicks}')
    assert op._watchdog_round_count <= _WatchedDivUniReach.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_unrelated_start_screen_fails_with_name(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点是和过门无关的页面(事件选项页):起点失败,状态带认出的画面名,
    零点击。"""
    _require_screens(test_context, [_EVENT_OPTIONS])
    fixture_controller.set_phases([{'frame': _EVENT_OPTIONS}])
    op = _WatchedDivUniReach(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点画面不是过门以后的页面' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert '差分宇宙-事件选项' in (result.status or ''), (
        f'失败状态应带上认出的画面名:status={result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'起点不对不应点击:{fixture_controller.recorded_clicks}')
    assert op._watchdog_round_count <= _WatchedDivUniReach.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
