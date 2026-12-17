"""DivUniChooseNextStation(差分宇宙选择下一站)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
(标题 / 确定按钮亮态 / 说明弹窗关闭文字 / 人才管理阶段标志),选卡点击走
「区域-站点卡带」白底现找(真实识别,样本图归档于 fixtures/div_uni)。

锁的设计约定:
- 进页面先判「按钮-确定-可点」:已选过卡就不点,直接去确定;
- 现找各张卡,点第 N 张;抽到的张数不够时失败「只抽到 M 张」;
- 「重抽」永不点;
- 点确定后先认两种中间页:人才管理阶段页按参数点第 N 张区域卡、点「确认」
  (「这一页消失」才算成);优化阶段的选择站点卡页只点「确定」不重新挑卡;
- 「获得站点卡」「失去站点卡」说明弹窗、进冒险站接着弹的挑战说明弹窗点空白
  关掉(标准弹窗点自己的关闭文字,挑战弹窗点下方空白区)→ 回到对局探索成功收场;
- 确定没生效(标题还在)重按,按满 3 次失败;
- 等加载自己数轮数(round_wait,不花节点重试预算),加载 10 轮也照常等到
  对局探索出现;
- 优化阶段样本上「标题-选择下一站」不命中(否则会被当成确定没生效重按)。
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

from sr_od.application.div_uni.operations.run.div_uni_choose_next_station import (
    DivUniChooseNextStation,
)

_NEXT_UNSELECTED: tuple[str, str] = ('差分宇宙-选择下一站', '未选')
_NEXT_SELECTED: tuple[str, str] = ('差分宇宙-选择下一站', '已选')
_LOST_CARD_POPUP: tuple[str, str] = ('差分宇宙-失去站点卡', '失去数量1')
_GAIN_CARD_POPUP: tuple[str, str] = ('差分宇宙-获得站点卡', 'wealth-lv1')
_TALENT_3CARDS: tuple[str, str] = ('差分宇宙-人才管理阶段', 'recruit-3cards')
_TALENT_SELECTED: tuple[str, str] = ('差分宇宙-人才管理阶段', 'recruit-card2-selected')
_GAIN_CARD_ST06: tuple[str, str] = ('差分宇宙-获得站点卡', 'popup-st06')
_CHALLENGE_NOTICE: tuple[str, str] = ('差分宇宙-挑战说明弹窗', '敲罐子挑战')
_OPTIMIZE_ELITE: tuple[str, str] = ('差分宇宙-选择站点卡', 'optimize-delete-elite')
_EXPLORE_CLEAR: tuple[str, str] = ('差分宇宙-探索', '战后')
# 「加载中」替身帧:标题、楼层类型、说明弹窗都不命中
_LOADING: tuple[str, str] = ('大世界', '普通')
_OTHER: tuple[str, str] = ('差分宇宙-探索', '战后')


class _WatchedDivUniChooseNextStation(WatchdogOperationMixin, DivUniChooseNextStation):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx: SrTestContext, slot: int = 2, recruit_slot: int = 1) -> None:
        DivUniChooseNextStation.__init__(self, ctx, slot=slot, recruit_slot=recruit_slot)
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


def test_wrong_start_screen_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点不是选择下一站页:直接失败「起点不对」,不点任何东西。"""
    _require_screens(test_context, [_OTHER])
    fixture_controller.set_phases([{'frame': _OTHER}])
    op = _WatchedDivUniChooseNextStation(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点不对' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'起点不对不应点击:{fixture_controller.recorded_clicks}')


def test_select_card_confirm_popup_then_enter_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """未选卡页选第 2 张 → 确定变亮点确定 → 「失去站点卡」弹窗点空白关掉
    → 回对局探索成功收场;「重抽」全程不点。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _LOST_CARD_POPUP, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 点卡的位置是现找的,任意 click 推进(点完落在卡带内由断言核)
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _LOST_CARD_POPUP,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 主断言:选卡点击落在卡带范围里(现找的段中心);确定被点;弹窗被点空白关掉;
    # 重抽全程未点;成功收场
    assert fixture_controller.click_hit_area(
        '差分宇宙-选择下一站', '区域-站点卡带'), '选卡点击应落在站点卡带范围里'
    assert fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-确定'), (
        '「确定」未被点')
    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '「失去站点卡」弹窗未被点空白关闭'
    assert not fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-重抽'), (
        '「重抽」会换卡并消耗碎片,全程不应点')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'进下一站应成功:status={result.status!r}'
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_fails_when_slot_exceeds_cards(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """只抽到 4 张时要第 5 张:失败并写明「只抽到 4 张」,不点卡。"""
    _require_screens(test_context, [_NEXT_UNSELECTED])
    fixture_controller.set_phases([{'frame': _NEXT_UNSELECTED}])
    op = _WatchedDivUniChooseNextStation(test_context, slot=5)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'张数不够应失败:status={result.status!r}'
    assert '只抽到 4 张' in (result.status or ''), (
        f'失败状态应写明只抽到几张:status={result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'没有第 5 张不应点击:{fixture_controller.recorded_clicks}')


def test_already_selected_page_skips_card_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """进页面「确定」已亮(已选过卡):不点卡直接去确定;确定点了画面没变
    (标题还在),重按满 3 次有界失败,全程不点「重抽」。"""
    _require_screens(test_context, [_NEXT_SELECTED])
    fixture_controller.set_phases([{'frame': _NEXT_SELECTED}])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 「确定」点了 3 次(初按 + 重按 2 次)都没生效,有界失败
    assert not result.success, f'确定没反应应有界失败:status={result.status!r}'
    assert '确定点了 3 次没反应' in (result.status or ''), (
        f'失败状态应写明确定没生效:status={result.status!r}')
    assert not fixture_controller.click_hit_area('差分宇宙-选择下一站', '站点卡-2'), (
        '已选过卡不应再点卡')
    assert fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-确定'), (
        '已选过卡应直接去点确定')
    assert not fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-重抽'), (
        '「重抽」全程不应点')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_loading_ten_rounds_then_enters(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点确定后加载 10 轮才到下一站:等加载自己数轮数、
    不花节点重试预算,楼层类型一出现就照常成功进下一站。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _LOADING, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 点卡的位置是现找的,任意 click 推进
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        # 加载画面停 10 轮(on_polls 第 10 次截图返回旧帧并推进)
        {'frame': _LOADING, 'exit': ('on_polls', 10)},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'加载 10 轮也应等到位:status={result.status!r}'
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-确定'), (
        '「确定」未被点')
    assert not fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-重抽'), (
        '「重抽」全程不应点')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_gain_card_popup_closed_then_enters(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点确定后弹「获得站点卡」弹窗:点空白关掉 → 回对局探索成功收场。"""
    frames = [_NEXT_SELECTED, _GAIN_CARD_POPUP, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _GAIN_CARD_POPUP,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '「获得站点卡」弹窗未被点空白关闭'
    assert fixture_controller.phase_idx == 2, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'关完弹窗应进下一站:status={result.status!r}'
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_stacked_popups_closed_before_entering(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """进场时连弹好几层(实机见过「信标已部署」加「获得站点卡」两层),刚进场
    那几下点空白像没反应:连点封顶要留够,层数多也要关完才进下一站。"""
    frames = [_NEXT_SELECTED, _GAIN_CARD_POPUP, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    popup_phases = [
        {'frame': _GAIN_CARD_POPUP,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')}
        for _ in range(5)
    ]
    fixture_controller.set_phases([
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        *popup_phases,
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.phase_idx == 6, (
        f'五层弹窗都该点掉、推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'多层弹窗关完应进下一站:status={result.status!r}'
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_standard_then_challenge_popups_both_closed(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """进冒险站连弹两层:标准说明弹窗(「获得站点卡」)点自己的关闭文字关掉,
    接着弹挑战说明弹窗点下方空白区关掉;两层都关完、认出对局探索才报
    「已进入下一站」。挑战弹窗点的是已验证的空白区,不点它的关闭文字。"""
    frames = [_NEXT_SELECTED, _GAIN_CARD_POPUP, _CHALLENGE_NOTICE, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _GAIN_CARD_POPUP,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _CHALLENGE_NOTICE,
         'exit': ('on_click_in', '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '标准说明弹窗未被点空白关闭'
    assert fixture_controller.click_hit_area(
        '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭'), '挑战说明弹窗未被点空白区关闭'
    assert not fixture_controller.click_hit_area(
        '差分宇宙-挑战说明弹窗', '文本-点击空白处关闭'), (
        '挑战说明弹窗应点下方空白区,不点它的关闭文字')
    assert fixture_controller.phase_idx == 3, (
        f'两层弹窗关完应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'两层弹窗关完应进下一站:status={result.status!r}'
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_talent_page_recruit_region_then_enters(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点确定后弹「人才管理阶段」页(招聘):按参数点第 1 张区域卡 →
    「确认」变亮点确认 → 「获得站点卡」弹窗点空白关掉 → 回对局探索成功收场。"""
    frames = [_NEXT_SELECTED, _TALENT_3CARDS, _TALENT_SELECTED, _GAIN_CARD_ST06, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        # 区域卡是纯定位区,点位置框正中,落点即推进
        {'frame': _TALENT_3CARDS,
         'exit': ('on_click_in', '差分宇宙-人才管理阶段', '区域卡-1')},
        {'frame': _TALENT_SELECTED,
         'exit': ('on_click_in', '差分宇宙-人才管理阶段', '按钮-确认')},
        {'frame': _GAIN_CARD_ST06,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2, recruit_slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'招聘页处理完应进下一站:status={result.status!r}'
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-人才管理阶段', '区域卡-1'), (
        '应按参数点第 1 张区域卡')
    assert fixture_controller.click_hit_area('差分宇宙-人才管理阶段', '按钮-确认'), (
        '招聘页「确认」未点')
    assert not fixture_controller.click_hit_area('差分宇宙-人才管理阶段', '区域卡-2'), (
        'recruit_slot=1 不应点第 2 张区域卡')
    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '「获得站点卡」弹窗未被点空白关闭'
    assert fixture_controller.phase_idx == 4, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_optimize_page_only_confirms_without_picking(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点确定后出「选择站点卡」页(优化阶段,游戏已预选):只点「确定」、
    不点任何卡 → 回对局探索成功收场。"""
    frames = [_NEXT_SELECTED, _OPTIMIZE_ELITE, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _OPTIMIZE_ELITE,
         'exit': ('on_click_in', '差分宇宙-选择站点卡', '按钮-确定')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'优化阶段只点确定应进下一站:status={result.status!r}'
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-选择下一站', '按钮-确定'), (
        '「确定」未点(选择下一站页)')
    assert fixture_controller.click_hit_area('差分宇宙-选择站点卡', '按钮-确定'), (
        '优化阶段页「确定」未点')
    # 全程只有这两次确定点击:优化阶段页已预选,不应有第 3 次(点卡)点击
    # (区域-卡片网格的框罩住大半页,选下一站页的确定点击也落在框里,
    # 用点击总数断言「没点卡」)
    assert len(fixture_controller.recorded_clicks) == 2, (
        f'优化阶段只应点两次确定,不应点卡:{fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseNextStation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_next_station_title_not_matched_on_optimize_page(
    test_context: SrTestContext,
) -> None:
    """优化阶段样本上「标题-选择下一站」不命中:不然判断去向会把它当成
    确定没生效去重按确定。"""
    if not test_context.has_screen(*_OPTIMIZE_ELITE):
        pytest.skip(f'存档截图缺失:screens/{_OPTIMIZE_ELITE[0]}/{_OPTIMIZE_ELITE[1]}.webp')
    from one_dragon.base.screen.screen_utils import FindAreaResultEnum, find_area

    screen = test_context.load_screen(*_OPTIMIZE_ELITE)
    result = find_area(test_context, screen,
                       '差分宇宙-选择下一站', '标题-选择下一站')
    assert result != FindAreaResultEnum.TRUE, (
        '优化阶段页上「标题-选择下一站」不应命中')
