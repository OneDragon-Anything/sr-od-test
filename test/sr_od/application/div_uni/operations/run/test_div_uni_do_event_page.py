"""DivUniDoEventPage(差分宇宙做完一个事件页)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实
OCR 与「标志-选项星标」的模板匹配(与 test_div_uni_screen_areas 同一识别链)。
策略配置一律取不到(夹具把 ``div_uni_strategy_config`` 打成 None):涉及
清单优先级的用例另用手搓策略替换 ``_current_strategy``,不让出厂预设名单
的内容变化影响结果。

锁的场景(出处:`DivUniDoEventPage` 的类说明):
- 主线:对话翻段 → 点「选择」→ 选选项 → 点「确定」→ 说明弹窗点掉 → 回
  对局探索,以「已回对局探索」成功收场。
- 默认模式按排好的顺序逐个试:清单里优先选的先试(手搓策略);灰色的排
  最后、只点 1 次;点到能选的「确定」出现在它那一行就选中;全试完都没
  选中才失败,状态文字按试的先后列每个选项点了几次。
- 传 option_slot 只试那一行:「确定」停在别的行照点第 M 个;已在第 M 行
  直接点「确定」;页上没有第 M 个也失败。
- 页面切走:「选选项」连着几轮没找到星标交回「判断去向」,由它认后面的
  页面;连续交回的计数在认出别的页面时清零。
- 翻段点满 20 次没出「选择」:有界失败,状态写明次数。
- 事件里进的战斗:战斗画面按画面档认(全程都在的波次小旗、暂停按钮),
  不靠只在轮到方行动时出现的行动标识文字;停在无状态条的战斗画面上,
  判断去向认成「在战斗里」、派一次打完战斗。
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
from sr_od.application.div_uni.operations.run.div_uni_strategy import (
    DivUniStrategy,
    EventOptionEntry,
)
from sr_od.context.sr_context import SrContext

_DIALOG_ARROW: tuple[str, str] = ('差分宇宙-事件对话', '对话中')
_DIALOG_CHOICE: tuple[str, str] = ('差分宇宙-事件对话', '读完待选择')
_EMBED_2OPT: tuple[str, str] = ('差分宇宙-事件对话选项', '像素世界-2个选项')
_OPTIONS_3: tuple[str, str] = ('差分宇宙-事件选项', '3个选项')
_OPTIONS_3_SELECTED: tuple[str, str] = ('差分宇宙-事件选项', '3个选项-已选第1个')
_OPTIONS_4_UNAVAILABLE: tuple[str, str] = ('差分宇宙-事件选项', '4个选项-首个不可选')
_OPTIONS_4_SELECTED_2ND: tuple[str, str] = ('差分宇宙-事件选项', '4个选项-已选第2个')
_POPUP: tuple[str, str] = ('差分宇宙-说明弹窗', '获得站点卡')
_EXPLORE: tuple[str, str] = ('差分宇宙-探索', '默认')
_BLESS_UNSELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')
_BATTLE_NO_STATUS: tuple[str, str] = ('差分宇宙-战斗', '事件战斗中-无状态条')

# 点击矩形 = 星标中心 (1370, y) 往右 60 像素,取中心上下 17 像素(实机核对:
# 「3个选项」帧星标 y 317/495/674;「4个选项-首个不可选」帧 y 180/390/601/779)
_OPT1_CLICK: tuple[int, int, int, int] = (1410, 300, 1450, 335)
_OPT2_CLICK: tuple[int, int, int, int] = (1410, 478, 1450, 512)
_OPT3_CLICK: tuple[int, int, int, int] = (1410, 657, 1450, 691)
#: 「4个选项-首个不可选」帧上第 1 个星标中心 (1370, 180)
_UNAVAILABLE_OPT1_CLICK: tuple[int, int, int, int] = (1410, 165, 1450, 195)
_UNAVAILABLE_OPT2_CLICK: tuple[int, int, int, int] = (1410, 373, 1450, 407)
_UNAVAILABLE_OPT3_CLICK: tuple[int, int, int, int] = (1410, 584, 1450, 618)
_UNAVAILABLE_OPT4_CLICK: tuple[int, int, int, int] = (1410, 762, 1450, 796)
#: 「对话中」帧上继续箭头的点击点(区域中心)
_ARROW_CLICK: tuple[int, int, int, int] = (1548, 700, 1608, 755)
#: 「像素世界-2个选项」帧第 1 行选项的行框(点击点 = 行前箭头图标中心
# (1373, 738) 往右 60 像素)
_EMBED_ROW1_CLICK: tuple[int, int, int, int] = (1345, 709, 1820, 772)


class _WatchedDivUniDoEventPage(WatchdogOperationMixin, DivUniDoEventPage):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx: SrTestContext,
                 option_slot: int | None = None) -> None:
        DivUniDoEventPage.__init__(self, ctx, option_slot=option_slot)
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
    # 本文件的期望按「无名单(默认做法)」写死:策略配置一律取不到,不让
    # 出厂预设名单的内容变化影响逐个试的顺序;要清单的用例另手搓策略
    monkeypatch.setattr(
        SrContext, 'div_uni_strategy_config', property(lambda self: None))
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


def test_embed_options_pick_then_dialog_continues(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """对话选项页上点一行、行没了以后交回判断去向,对话接着翻(出处:
    `DivUniDoEventPage` 的类说明):「像素世界-2个选项」按顺序点第 1 行
    (点在行前箭头图标中心往右 60 像素处)页面切到「对话中」,点内嵌选项
    连着几轮一行都没有交回判断去向;判断去向认出对话页、点继续箭头翻段,
    到对局探索成功收场;全程没按过键。"""
    frames = [_EMBED_2OPT, _DIALOG_ARROW, _EXPLORE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EMBED_2OPT, 'exit': ('on_click_in', list(_EMBED_ROW1_CLICK))},
        {'frame': _DIALOG_ARROW, 'exit': ('on_click_in', '差分宇宙-事件对话', '箭头-继续')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'点内嵌选项后对话接着翻应成功收场:status={result.status!r}'
    assert result.status == DivUniDoEventPage.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
    assert fixture_controller.recorded_clicks, '应有点击记录'
    first = fixture_controller.recorded_clicks[0]
    assert _pos_in_rect(first, _EMBED_ROW1_CLICK), (
        f'第一次点击应落在第 1 行的行框里:{first}')
    assert abs(first.x - 1433) <= 3, (
        f'第一次点击横坐标应在 1433 上下 3 像素:{first}')
    assert fixture_controller.click_hit_area('差分宇宙-事件对话', '箭头-继续'), (
        '内嵌选项点完后对话应继续翻段(点继续箭头)')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按任何键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_all_options_tried_then_bounded_fail(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """默认模式(不传 option_slot)、无配置:画面顺序 2/3/4 各点 3 次、灰色
    的第 1 个排最后只点 1 次,全试完都没选中才失败;状态文字按试的先后
    列每个选项,失败 data 带各选项档位与点了几次。"""
    _require_screens(test_context, [_OPTIONS_4_UNAVAILABLE])
    fixture_controller.set_phases([{'frame': _OPTIONS_4_UNAVAILABLE}])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    order_regions = [_UNAVAILABLE_OPT2_CLICK, _UNAVAILABLE_OPT2_CLICK,
                     _UNAVAILABLE_OPT2_CLICK, _UNAVAILABLE_OPT3_CLICK,
                     _UNAVAILABLE_OPT3_CLICK, _UNAVAILABLE_OPT3_CLICK,
                     _UNAVAILABLE_OPT4_CLICK, _UNAVAILABLE_OPT4_CLICK,
                     _UNAVAILABLE_OPT4_CLICK, _UNAVAILABLE_OPT1_CLICK]
    actual_regions = [
        next(r for r in (_UNAVAILABLE_OPT1_CLICK, _UNAVAILABLE_OPT2_CLICK,
                         _UNAVAILABLE_OPT3_CLICK, _UNAVAILABLE_OPT4_CLICK)
             if _pos_in_rect(p, r))
        for p in fixture_controller.recorded_clicks
    ]
    assert actual_regions == order_regions, (
        f'点击先后应为 第2×3 → 第3×3 → 第4×3 → 灰色第1×1:'
        f'{actual_regions}')
    assert not fixture_controller.click_hit_area('差分宇宙-事件选项', '按钮-确定'), (
        '「确定」没出现,不应去点确定')
    assert not result.success, f'全试完没选中应失败:status={result.status!r}'
    assert '按顺序试过都没选中' in (result.status or ''), (
        f'失败状态应写明按顺序试过:status={result.status!r}')
    assert '第 2 个「讲一个压箱底的笑话。」(点了 3 次)' in (result.status or ''), (
        f'失败状态应按试的先后列选项:status={result.status!r}')
    assert '第 1 个「讲一个针对有机体的笑话。」(灰色不可选,点了 1 次)' in (result.status or ''), (
        f'失败状态应写明灰色只点了 1 次:status={result.status!r}')
    assert result.data is not None, '失败应带 data'
    assert result.data['tried'] == [
        {'slot': 2, 'clicks': 3}, {'slot': 3, 'clicks': 3},
        {'slot': 4, 'clicks': 3}, {'slot': 1, 'clicks': 1},
    ], f'data.tried 应按试的先后带点了几次:{result.data}'
    assert [o['tier'] for o in result.data['options']] == [None, None, None, None], (
        f'无配置时各选项档位应为空:{result.data["options"]}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def _pos_in_rect(
    pos: object, rect: tuple[int, int, int, int]
) -> bool:
    """点击点是否落在矩形里(流程测试断言用)。"""
    x1, y1, x2, y2 = rect
    return x1 <= pos.x <= x2 and y1 <= pos.y <= y2


def test_battle_screen_recognized_without_turn_marks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """事件里进的战斗停在无状态条的战斗画面(轮到方行动的两行字不在):
    判断去向按画面档认出「在战斗里」,派一次打完战斗;打完回对局探索
    成功收场。"""
    frames = [_DIALOG_ARROW, _BATTLE_NO_STATUS, _EXPLORE]
    _require_screens(test_context, frames)
    fight_calls: list[dict] = []

    class _StubFight:
        def __init__(self, ctx, **kwargs) -> None:
            fight_calls.append(dict(kwargs))

        def execute(self) -> OperationResult:
            fixture_controller._advance_phase()
            return OperationResult(success=True, status='附近没有敌人了')

    monkeypatch.setattr(event_mod, 'DivUniEnterFight', _StubFight)
    fixture_controller.set_phases([
        {'frame': _DIALOG_ARROW, 'exit': ('on_click_in', '差分宇宙-事件对话', '箭头-继续')},
        {'frame': _BATTLE_NO_STATUS},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(fight_calls) == 1, (
        f'无状态条战斗画面应认成「在战斗里」并派一次打完战斗:{fight_calls}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'打完应回对局探索收场:status={result.status!r}'
    assert result.status == DivUniDoEventPage.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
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
    assert '按顺序试过都没选中' in (result.status or ''), (
        f'最终应停在逐个试的有界失败:status={result.status!r}')


def _event_strategy(prefer: list[tuple[str, str]],
                    avoid: list[tuple[str, str]] | None = None) -> DivUniStrategy:
    """手搓只有事件选项清单的策略数据(其余名单给空,写入端同 to_strategy 的纯数据口径)。"""
    return DivUniStrategy(
        event_option_priority={
            'prefer': [EventOptionEntry('prefer', e, o) for e, o in prefer],
            'avoid': [EventOptionEntry('avoid', e, o) for e, o in (avoid or [])],
        },
        shop_type_priority=[], level_type_priority=[], bless_priority=[],
        curio_priority=[], curio_blacklist=[], equation_priority=[],
        bless_buy_priority_only=True, curio_buy_priority_only=True,
        equation_buy_priority_only=True)


def _click_regions_in_order(
    fixture_controller: FixtureController,
    regions: list[tuple[int, int, int, int]],
) -> list[tuple[int, int, int, int]]:
    """把记录的点击逐个归到它落在的矩形,得点击先后对应的矩形序列。"""
    return [next(r for r in regions if _pos_in_rect(p, r))
            for p in fixture_controller.recorded_clicks]


def test_listed_option_is_tried_first(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """清单里优先选的排第一(出处:`DivUniDoEventPage` 的类说明):手搓策略
    prefer「海之声/靠气势突破海洋！」(画面上是第 3 个),逐个试的顺序变成
    第 3 个 3 次 → 第 1 个 3 次 → 第 2 个 3 次;全试完有界失败,状态文字以
    「按顺序试过都没选中:第 3 个…」开头。"""
    _require_screens(test_context, [_OPTIONS_3])
    fixture_controller.set_phases([{'frame': _OPTIONS_3}])
    op = _WatchedDivUniDoEventPage(test_context)
    monkeypatch.setattr(op, '_current_strategy',
                        lambda: _event_strategy([('海之声', '靠气势突破海洋！')]))
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    order_regions = [_OPT3_CLICK, _OPT3_CLICK, _OPT3_CLICK,
                     _OPT1_CLICK, _OPT1_CLICK, _OPT1_CLICK,
                     _OPT2_CLICK, _OPT2_CLICK, _OPT2_CLICK]
    actual = _click_regions_in_order(
        fixture_controller, [_OPT1_CLICK, _OPT2_CLICK, _OPT3_CLICK])
    assert actual == order_regions, f'应先试清单里优先选的第 3 个:{actual}'
    assert not result.success, f'全试完没选中应失败:status={result.status!r}'
    assert (result.status or '').startswith(
        '在事件「海之声」的选项页,共 3 个选项,按顺序试过都没选中:'
        '第 3 个「靠气势突破海洋！」(点了 3 次)'), (
        f'失败状态应以优先选的那项开头:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_grey_ranks_last_and_selectable_one_is_picked(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """灰的不先点、点到能选的就选中(出处:`DivUniDoEventPage` 的类说明):
    「4个选项-首个不可选」灰色的第 1 个排最后,先点能选的第 2 个,下一轮
    「确定」已在第 2 行 → 点「确定」回对局探索成功收场。"""
    frames = [_OPTIONS_4_UNAVAILABLE, _OPTIONS_4_SELECTED_2ND, _EXPLORE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _OPTIONS_4_UNAVAILABLE,
         'exit': ('on_click_in', list(_UNAVAILABLE_OPT2_CLICK))},
        {'frame': _OPTIONS_4_SELECTED_2ND,
         'exit': ('on_click_in', '差分宇宙-事件选项', '按钮-确定')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'点到能选的就应做完收场:status={result.status!r}'
    assert result.status == DivUniDoEventPage.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
    assert _count_clicks_in_region(
        fixture_controller, _UNAVAILABLE_OPT2_CLICK) == 1, '第 2 个应恰好点 1 次就选中'
    for region in (_UNAVAILABLE_OPT1_CLICK, _UNAVAILABLE_OPT3_CLICK,
                   _UNAVAILABLE_OPT4_CLICK):
        assert _count_clicks_in_region(fixture_controller, region) == 0, (
            '灰色的第 1 个与没轮到的第 3、4 个都不应被点')
    confirm_area = (1600, 240, 1815, 960)  # 画面档「按钮-确定」的范围
    assert _count_clicks_in_region(fixture_controller, confirm_area) == 1, (
        '「确定」应恰好点 1 次')
    assert fixture_controller.recorded_clicks and _pos_in_rect(
        fixture_controller.recorded_clicks[0], _UNAVAILABLE_OPT2_CLICK), (
        f'第一次点击应落在第 2 个选项的标题行:{fixture_controller.recorded_clicks[0]}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_option_slot_tries_only_that_row(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """传了 option_slot 只试那一行(出处:`DivUniDoEventPage` 的类说明):
    option_slot=2 时第 2 个点满 3 次、第 1、3 个不点,有界失败,状态文字
    逐字等于「只试了指定的第 2 个」。"""
    _require_screens(test_context, [_OPTIONS_3])
    fixture_controller.set_phases([{'frame': _OPTIONS_3}])
    op = _WatchedDivUniDoEventPage(test_context, option_slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert _count_clicks_in_region(fixture_controller, _OPT2_CLICK) == 3, (
        '指定的第 2 个应点满 3 次')
    assert _count_clicks_in_region(fixture_controller, _OPT1_CLICK) == 0, '第 1 个不应被点'
    assert _count_clicks_in_region(fixture_controller, _OPT3_CLICK) == 0, '第 3 个不应被点'
    assert not result.success, f'指定行没选中应失败:status={result.status!r}'
    assert (result.status or '') == (
        '在事件「海之声」的选项页,只试了指定的第 2 个,没选中:'
        '第 2 个「与眷属们对唱。」(点了 3 次)'), (
        f'失败状态应逐字符合:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_options_gone_hands_back_to_check_where(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """页面切走交回判断去向(出处:`DivUniDoEventPage` 的类说明):点第 1 个
    后画面切到对局探索,「选选项」连着几轮没找到星标(第 3 轮)交回,
    「判断去向」认出探索页成功收场;页面切走以后没再点选项。"""
    _require_screens(test_context, [_OPTIONS_3, _EXPLORE])
    fixture_controller.set_phases([
        {'frame': _OPTIONS_3, 'exit': ('on_click_in', list(_OPT1_CLICK))},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'切走后交回判断去向应正常收场:status={result.status!r}'
    assert result.status == DivUniDoEventPage.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
    assert _count_clicks_in_region(fixture_controller, _OPT1_CLICK) == 1, (
        '第 1 个只应点 1 次(页面切走以后没再点选项)')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_option_slot_leftover_selection_tries_that_row(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """指定模式、「确定」已在别的行:只点第 M 个,不点别的选项、不点「确定」,
    点到「确定」落到第 M 行才算选中。本条的全形态要帧「4个选项-已选第3个」
    (「确定」亮在第 3 行),源图待实机验证时取证;源图到位前按失败形态锁:
    一帧「4个选项-已选第2个」(确定
    停在第 2 行)到底,option_slot=3 照点第 3 个 3 次、不点确定,有界失败。"""
    _require_screens(test_context, [_OPTIONS_4_SELECTED_2ND])
    fixture_controller.set_phases([{'frame': _OPTIONS_4_SELECTED_2ND}])
    op = _WatchedDivUniDoEventPage(test_context, option_slot=3)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'确定停在别的行、第 3 个点不满应失败:status={result.status!r}'
    assert _count_clicks_in_region(
        fixture_controller, _UNAVAILABLE_OPT3_CLICK) == 3, '只应点指定的第 3 个,共 3 次'
    for region in (_UNAVAILABLE_OPT1_CLICK, _UNAVAILABLE_OPT2_CLICK,
                   _UNAVAILABLE_OPT4_CLICK):
        assert _count_clicks_in_region(fixture_controller, region) == 0, (
            '别的行都不应被点')
    assert not fixture_controller.click_hit_area('差分宇宙-事件选项', '按钮-确定'), (
        '「确定」停在别的行,不应去点确定')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_option_slot_confirm_already_in_row_confirms_directly(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """指定模式、「确定」已在第 M 行:直接去点「确定」(出处:`DivUniDoEventPage`
    的类说明):「4个选项-已选第2个」进帧时确定就在第 2 行,
    option_slot=2 → 一个选项都不点、确定点 1 次,回对局探索成功收场。"""
    _require_screens(test_context, [_OPTIONS_4_SELECTED_2ND, _EXPLORE])
    fixture_controller.set_phases([
        {'frame': _OPTIONS_4_SELECTED_2ND,
         'exit': ('on_click_in', '差分宇宙-事件选项', '按钮-确定')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniDoEventPage(test_context, option_slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'确定已在指定行应直接做完收场:status={result.status!r}'
    assert result.status == DivUniDoEventPage.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
    for region in (_UNAVAILABLE_OPT1_CLICK, _UNAVAILABLE_OPT2_CLICK,
                   _UNAVAILABLE_OPT3_CLICK, _UNAVAILABLE_OPT4_CLICK):
        assert _count_clicks_in_region(fixture_controller, region) == 0, (
            '一个选项都不应被点')
    confirm_area = (1600, 240, 1815, 960)  # 画面档「按钮-确定」的范围
    assert _count_clicks_in_region(fixture_controller, confirm_area) == 1, (
        '「确定」应恰好点 1 次')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_options_gone_counter_resets_on_other_screen(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """连续交回的计数在「判断去向」认出别的页面时清零(出处:
    `DivUniDoEventPage` 的类说明):选项页 → 交回 → 认出对话页(计数清零、点「选择」回选项页)
    → 再交回 → 再认出对话页 → 再回选项页 → 交回 → 认出探索页收场。全程
    交回计数最多到 1,不会触发「反复出现又消失」的封顶失败;第 1 个共点
    3 次。"""
    frames = [_OPTIONS_3, _DIALOG_CHOICE, _EXPLORE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _OPTIONS_3, 'exit': ('on_click_in', list(_OPT1_CLICK))},
        {'frame': _DIALOG_CHOICE,
         'exit': ('on_click_in', '差分宇宙-事件对话', '按钮-选择')},
        {'frame': _OPTIONS_3, 'exit': ('on_click_in', list(_OPT1_CLICK))},
        {'frame': _DIALOG_CHOICE,
         'exit': ('on_click_in', '差分宇宙-事件对话', '按钮-选择')},
        {'frame': _OPTIONS_3, 'exit': ('on_click_in', list(_OPT1_CLICK))},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniDoEventPage(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'轮间切换应正常做完收场:status={result.status!r}'
    assert result.status == DivUniDoEventPage.STATUS_BACK_EXPLORE, (
        f'收场状态应为「已回对局探索」:status={result.status!r}')
    assert '反复出现又消失' not in (result.status or ''), (
        f'计数清零后不应触发反复出现的封顶失败:status={result.status!r}')
    assert _count_clicks_in_region(fixture_controller, _OPT1_CLICK) == 3, (
        '三轮进选项页各点 1 次,第 1 个共点 3 次')
    assert op._watchdog_round_count <= _WatchedDivUniDoEventPage.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
