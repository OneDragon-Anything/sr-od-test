"""DivUniDoEventPage(差分宇宙做完一个事件页)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实
OCR 与「标志-选项星标」的模板匹配(与 test_div_uni_screen_areas 同一识别链)。

锁的场景(设计 §11 事件页三条):
- 主线:对话翻段 → 点「选择」→ 选第 1 个选项 → 点「确定」→ 说明弹窗点掉
  → 回对局探索,以「已回对局探索」成功收场;选项点的是现找星标右边 60
  像素的位置,不在固定行位点。
- 第 N 个选项不可选:点了没反应、「确定」不出现,点满 3 次有界失败,状态
  写明「多半是灰色不可选」。
- 翻段点满 20 次没出「选择」:有界失败,状态写明次数。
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

import sr_od.application.div_uni.operations.run.div_uni_do_event_page as event_mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_choose_bless import (
    DivUniChooseBless,
)
from sr_od.application.div_uni.operations.run.div_uni_do_event_page import (
    DivUniDoEventPage,
)

_DIALOG_ARROW: tuple[str, str] = ('差分宇宙-事件对话', '对话中')
_DIALOG_CHOICE: tuple[str, str] = ('差分宇宙-事件对话', '读完待选择')
_OPTIONS_3: tuple[str, str] = ('差分宇宙-事件选项', '3个选项')
_OPTIONS_3_SELECTED: tuple[str, str] = ('差分宇宙-事件选项', '3个选项-已选第1个')
_OPTIONS_4_UNAVAILABLE: tuple[str, str] = ('差分宇宙-事件选项', '4个选项-首个不可选')
_POPUP: tuple[str, str] = ('差分宇宙-说明弹窗', '获得站点卡')
_EXPLORE: tuple[str, str] = ('差分宇宙-探索', '默认')
_BLESS_UNSELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')

#: 「3个选项」帧上第 1 个星标中心 (1370, 317),点击点 = 星标右边 60 像素
_OPT1_CLICK: tuple[int, int, int, int] = (1410, 300, 1450, 335)
#: 「4个选项-首个不可选」帧上第 1 个星标中心 (1370, 180)
_UNAVAILABLE_OPT1_CLICK: tuple[int, int, int, int] = (1410, 165, 1450, 195)
#: 「对话中」帧上继续箭头的点击点(区域中心)
_ARROW_CLICK: tuple[int, int, int, int] = (1548, 700, 1608, 755)


class _WatchedDivUniDoEventPage(WatchdogOperationMixin, DivUniDoEventPage):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniDoEventPage.__init__(self, ctx)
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


def _count_clicks_in_region(
    fixture_controller: FixtureController, region: tuple[int, int, int, int]
) -> int:
    x1, y1, x2, y2 = region
    return sum(1 for p in fixture_controller.recorded_clicks
               if x1 <= p.x <= x2 and y1 <= p.y <= y2)


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def test_main_line_to_explore(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """主线:对话翻段 → 点「选择」→ 选第 1 个选项 → 点「确定」→ 说明弹窗
    点掉 → 回对局探索,成功收场;选项点在现找星标右边的标题行上。"""
    frames = [_DIALOG_ARROW, _DIALOG_CHOICE, _OPTIONS_3, _OPTIONS_3_SELECTED,
              _POPUP, _EXPLORE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _DIALOG_ARROW, 'exit': ('on_click_in', '差分宇宙-事件对话', '箭头-继续')},
        {'frame': _DIALOG_CHOICE, 'exit': ('on_click_in', '差分宇宙-事件对话', '按钮-选择')},
        {'frame': _OPTIONS_3, 'exit': ('on_click_in', list(_OPT1_CLICK))},
        {'frame': _OPTIONS_3_SELECTED,
         'exit': ('on_click_in', '差分宇宙-事件选项', '按钮-确定')},
        {'frame': _POPUP,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 主断言:每一步的点击都发生,且推进到对局探索帧成功收场
    assert fixture_controller.click_hit_area('差分宇宙-事件对话', '箭头-继续'), (
        '未点继续箭头(没翻段)')
    assert fixture_controller.click_hit_area('差分宇宙-事件对话', '按钮-选择'), (
        '未点「选择」按钮')
    assert _count_clicks_in_region(fixture_controller, _OPT1_CLICK) == 1, (
        '应恰好点一次第 1 个选项的标题行(现找星标右边 60 像素处)')
    assert fixture_controller.click_hit_area('差分宇宙-事件选项', '按钮-确定'), (
        '未点「确定」按钮')
    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '未点说明弹窗关闭空白处'
    assert fixture_controller.phase_idx == 5, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'主线应成功收场:status={result.status!r}'
    assert result.status == DivUniDoEventPage.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按任何键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_unavailable_option_fails_after_three_clicks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """第 1 个选项灰色不可选:点了没反应、「确定」不出现在那一行,点满 3 次
    有界失败,状态写明「多半是灰色不可选」。"""
    _require_screens(test_context, [_OPTIONS_4_UNAVAILABLE])
    fixture_controller.set_phases(
        [{'frame': _OPTIONS_4_UNAVAILABLE,
          'exit': ('on_click_in', list(_UNAVAILABLE_OPT1_CLICK))}]
        * DivUniDoEventPage.MAX_PICK_CLICKS
        + [{'frame': _OPTIONS_4_UNAVAILABLE}])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert _count_clicks_in_region(
        fixture_controller, _UNAVAILABLE_OPT1_CLICK) == DivUniDoEventPage.MAX_PICK_CLICKS, (
        f'应恰好点 {DivUniDoEventPage.MAX_PICK_CLICKS} 次选项')
    assert not fixture_controller.click_hit_area('差分宇宙-事件选项', '按钮-确定'), (
        '「确定」没出现,不应去点确定')
    assert not result.success, f'不可选选项应失败:status={result.status!r}'
    assert '灰色不可选' in (result.status or ''), (
        f'失败状态应写明灰色不可选:status={result.status!r}')
    assert f'点了 {DivUniDoEventPage.MAX_PICK_CLICKS} 次' in (result.status or ''), (
        f'失败状态应写明点了几次:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_turn_page_cap_twenty_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """对话一直停在箭头态:翻段点满 20 次「选择」还没出,有界失败,状态
    写明次数。"""
    _require_screens(test_context, [_DIALOG_ARROW])
    fixture_controller.set_phases(
        [{'frame': _DIALOG_ARROW, 'exit': ('on_click_in', '差分宇宙-事件对话', '箭头-继续')}]
        * DivUniDoEventPage.MAX_TURN_CLICKS
        + [{'frame': _DIALOG_ARROW}])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert _count_clicks_in_region(fixture_controller, _ARROW_CLICK) == (
        DivUniDoEventPage.MAX_TURN_CLICKS), (
        f'应恰好点 {DivUniDoEventPage.MAX_TURN_CLICKS} 次继续箭头')
    assert not result.success, f'点满封顶应失败:status={result.status!r}'
    assert (result.status or '') == (
        f'对话点了 {DivUniDoEventPage.MAX_TURN_CLICKS} 次还没出「选择」按钮'), (
        f'失败状态应写明次数:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_two_bless_pages_then_back_to_event_dialog(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """事件里连弹两页祝福 → 回事件对话页:选祝福子 op 被发起两次(一页
    一派发),最后认出对话页、翻段点箭头后回对局探索收场。"""
    frames = [_DIALOG_ARROW, _BLESS_UNSELECTED, _BLESS_UNSELECTED, _DIALOG_ARROW,
              _EXPLORE]
    _require_screens(test_context, frames)
    bless_calls: list[int] = []

    class _StubBless:
        def __init__(self, ctx, **kwargs) -> None:
            bless_calls.append(1)

        def execute(self) -> OperationResult:
            fixture_controller._advance_phase()
            return OperationResult(success=True, status='已选第 1 张「X」,已确认')

    monkeypatch.setattr(event_mod, 'DivUniChooseBless', _StubBless)
    fixture_controller.set_phases([
        {'frame': _DIALOG_ARROW, 'exit': ('on_click_in', '差分宇宙-事件对话', '箭头-继续')},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _BLESS_UNSELECTED},
        {'frame': _DIALOG_ARROW, 'exit': ('on_click_in', '差分宇宙-事件对话', '箭头-继续')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(bless_calls) == 2, f'两页祝福应各派一次子 op:{bless_calls}'
    assert fixture_controller.click_hit_area('差分宇宙-事件对话', '箭头-继续'), (
        '翻段箭头应被点过(起点与结尾各一次翻段)')
    assert result.success, f'两页祝福后回对话页应正常收场:status={result.status!r}'
    assert result.status == DivUniDoEventPage.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
    assert fixture_controller.phase_idx == 4, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_consecutive_wrong_start_fails_on_fourth(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """选祝福子 op 连续报起点不对:前 3 次回判断去向重新派,第 4 次有界
    失败,状态带「连续 4 次」。"""
    frames = [_DIALOG_ARROW, _BLESS_UNSELECTED]
    _require_screens(test_context, frames)
    calls: list[int] = []

    class _StubWrongStart:
        STATUS_WRONG_START = DivUniChooseBless.STATUS_WRONG_START

        def __init__(self, ctx, **kwargs) -> None:
            calls.append(1)

        def execute(self) -> OperationResult:
            return OperationResult(success=False,
                                   status=DivUniChooseBless.STATUS_WRONG_START)

    monkeypatch.setattr(event_mod, 'DivUniChooseBless', _StubWrongStart)
    fixture_controller.set_phases([
        {'frame': _DIALOG_ARROW, 'exit': ('on_click_in', '差分宇宙-事件对话', '箭头-继续')},
        {'frame': _BLESS_UNSELECTED},
    ])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(calls) == DivUniDoEventPage.WRONG_START_MAX_ROUNDS + 1, (
        f'前 3 次回判断去向再派,第 4 次失败(共派 4 次):{calls}')
    assert not result.success, f'连续起点不对应第 4 次失败:status={result.status!r}'
    assert '连续 4 次' in (result.status or ''), (
        f'失败状态应带「连续 4 次」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_confirm_button_gone_hands_back_without_reclick(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点「确定」后按钮已不在(实机:页面已切走但旧判据把 op 拖住空点了
    5 轮):「确定」找不到时交回判断去向,不再空点——「确定」区只点一次,
    控制权回到判断去向后又派去选选项(选项列继续被点),不再报「点了 5 轮
    「确定」」。"""
    frames = [_OPTIONS_3_SELECTED, _OPTIONS_3]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _OPTIONS_3_SELECTED,
         'exit': ('on_click_in', '差分宇宙-事件选项', '按钮-确定')},
        {'frame': _OPTIONS_3},
    ])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    confirm_area = (1600, 240, 1815, 960)  # 画面档「按钮-确定」的范围
    confirm_clicks = _count_clicks_in_region(fixture_controller, confirm_area)
    assert confirm_clicks == 1, (
        f'「确定」只在还在时点过一次,消失后不再空点:{confirm_clicks}')
    option_clicks = _count_clicks_in_region(fixture_controller, _OPT1_CLICK)
    assert option_clicks >= 2, (
        f'交回判断去向后应重新派去选选项(第 1 个选项被继续点):{option_clicks}')
    assert not result.success, (
        f'页面停在选项页、确定不再出现,最终应走选选项的有界失败:status={result.status!r}')
    assert '点了 5 轮「确定」' not in (result.status or ''), (
        f'不应再报「点了 5 轮确定」的旧失败:status={result.status!r}')
    assert '没有出现在它那一行' in (result.status or ''), (
        f'最终应停在选选项的有界失败:status={result.status!r}')
