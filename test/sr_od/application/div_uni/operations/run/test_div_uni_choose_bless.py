"""DivUniChooseBless(差分宇宙选祝福)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
与「按钮-确认-可点」的颜色筛选,挑卡走真实数据表比对。

锁的设计约定(开发 skill ``sr-od-dev-div-uni`` 的 ``SKILL.md`` §3):
- 点的是规则挑中的那张卡(战后-未选帧 3 张卡星级 2/1/1,规则应挑星级最高的
  第 1 张),确认后亮色「确认」消失 → 成功,返回数据带本页选项和选中序号;
- 点卡后「确认」没亮 = 没选中:重新读卡重点,第二次选中后推进到确认节点;
- 点满 3 次「确认」仍未亮:有界失败,状态写明点了几次;
- 点确认后亮色「确认」一直在(确认没生效):连等到封顶有界失败;
- 进来时已有卡被选中(素材战后-已选帧,亮色「确认」在):不点卡、直接去
  确认;返回数据里 options、chosen_slot 都是 None;
- 进来时本页正在消失(等淡入后读不到卡、独有标题也认不出):什么都不点,
  成功收场「本页已离开,没挑卡」(读卡与独有标题判定按剧本打桩——页面
  消失是一瞬,没有真帧素材);
- 起点认不出本页:等满 3 轮后失败,等待期间不点任何东西;头一轮认不出、
  下一轮认出 → 照常选卡;
- 祝福优先级名单里有第 2 张时点第 2 张(名单里的排前面,星级让位;读卡
  用替身、策略数据手搓,经 op 的 _current_strategy 注入)。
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

import sr_od.application.div_uni.operations.run.div_uni_choose_bless as bless_mod
from sr_od.application.div_uni.obs.recognizers.div_uni_choose_common import CardRead
from sr_od.application.div_uni.operations.run.div_uni_choose_bless import (
    DivUniChooseBless,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import StationCard
from sr_od.application.div_uni.operations.run.div_uni_strategy import DivUniStrategy
from sr_od.context.sr_context import SrContext

_UNSELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')
_SELECTED: tuple[str, str] = ('差分宇宙-选择祝福', '战后-已选')
# 「确认已生效、亮色确认消失」的替身帧:同为祝福页但未选中状态(亮色确认不在)
_NEXT_PAGE: tuple[str, str] = ('差分宇宙-选择祝福', '首领后-2卡-未选')
_EVENT_DIALOG: tuple[str, str] = ('差分宇宙-事件对话', '对话中')

#: 战后-未选帧 3 张卡星级 2/1/1(激箭流星远/唇须/感知:白发与珍珠),规则挑第 1 张
_CHOSEN_SLOT: int = 1


class _WatchedDivUniChooseBless(WatchdogOperationMixin, DivUniChooseBless):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniChooseBless.__init__(self, ctx)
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
    # 本文件的挑卡期望按「无名单(原规则)」写死:策略配置一律取不到,
    # 不让出厂预设名单的内容变化影响挑卡结果
    monkeypatch.setattr(
        SrContext, 'div_uni_strategy_config', property(lambda self: None))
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


def _count_clicks_in_area(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    screen_name: str,
    area_name: str,
) -> int:
    """落在指定画面区域内的点击次数。"""
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'画面档缺少区域 ({screen_name}, {area_name})'
    rect = area.pc_rect
    region = (rect.x1, rect.y1, rect.x2, rect.y2)
    return sum(1 for p in fixture_controller.recorded_clicks
               if region[0] <= p.x <= region[2] and region[1] <= p.y <= region[3])


def _strategy_with_bless(names: list[str]) -> DivUniStrategy:
    """手搓策略数据:只填祝福优先级名单,其余字段给空/默认值。"""
    return DivUniStrategy(
        event_option_priority={'prefer': [], 'avoid': []},
        shop_type_priority=[], level_type_priority=[],
        bless_priority=list(names), curio_priority=[], curio_blacklist=[],
        equation_priority=[],
        bless_buy_priority_only=True, curio_buy_priority_only=True,
        equation_buy_priority_only=True)


def test_priority_list_picks_listed_card(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """祝福优先级名单里有第 2 张时点第 2 张:名单里的排前面,星级让位
    (读卡用替身,策略数据手搓,经 op 的 _current_strategy 注入;替身卡
    「唇须」在数据表里,名单对得上,不触名单警告)。"""
    frames = [_UNSELECTED, _SELECTED, _NEXT_PAGE]
    _require_screens(test_context, frames)
    reads = [
        CardRead(card=StationCard(290, 250, 680, 840, 480, 500), slot=1,
                 name='激箭流星远',
                 entries=[{'id': 123, 'name': '激箭流星远', 'rarity': 3,
                           'path': '巡猎', 'seasons': ['乐园漫记'], 'desc': 'd'}]),
        CardRead(card=StationCard(770, 250, 1150, 840, 960, 500), slot=2,
                 name='唇须',
                 entries=[{'id': 238, 'name': '唇须', 'rarity': 1,
                           'path': '繁育', 'seasons': ['乐园漫记'], 'desc': 'd'}]),
        CardRead(card=StationCard(1250, 250, 1630, 840, 1440, 500), slot=3,
                 name=None, entries=None),
    ]
    strategy = _strategy_with_bless(['唇须'])
    monkeypatch.setattr(bless_mod, 'read_bless_cards', lambda ctx, screen: reads)

    fixture_controller.set_phases([
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-2')},
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _NEXT_PAGE},
    ])
    op = _WatchedDivUniChooseBless(test_context)
    monkeypatch.setattr(op, '_current_strategy', lambda: strategy)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '祝福卡-2'), (
        '未点名单里的第 2 张卡(名单里的排前面,星级让位)')
    assert _count_clicks_in_area(
        test_context, fixture_controller, '差分宇宙-选择祝福', '祝福卡-1') == 0, (
        '名单外的 3 星卡不应被点')
    assert result.success, f'选卡确认应成功收场:status={result.status!r}'
    assert '已选第 2 张' in (result.status or ''), (
        f'收场状态应写明选了第 2 张:status={result.status!r}')
    assert result.data['chosen_slot'] == 2, f'返回的选中序号应为 2:{result.data}'


def test_pick_by_rule_then_confirm_succeeds_with_data(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """未选页选卡 → 确认 → 亮色「确认」消失:成功,返回数据带本页选项和
    选中序号;点的是规则挑中的第 1 张(星级最高)。"""
    frames = [_UNSELECTED, _SELECTED, _NEXT_PAGE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-1')},
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _NEXT_PAGE},
    ])
    op = _WatchedDivUniChooseBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '祝福卡-1'), (
        '未点规则挑中的第 1 张卡(星级最高的)')
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '按钮-确认'), (
        '亮色确认未被识别,流程没走到确认节点')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到亮色确认消失的帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'确认生效应成功收场:status={result.status!r}'
    assert f'已选第 {_CHOSEN_SLOT} 张' in (result.status or ''), (
        f'收场状态应写明选了第几张:status={result.status!r}')
    data = result.data
    assert isinstance(data, dict) and set(data.keys()) == {'options', 'chosen_slot'}, (
        f'返回数据形态不对:{data}')
    assert data['chosen_slot'] == _CHOSEN_SLOT, f'选中序号应为第 1 张:{data}'
    options = data['options']
    assert options is not None and len(options) == 3, f'应带本页 3 个选项:{data}'
    assert [o['slot'] for o in options] == [1, 2, 3], f'选项序号应从 1 连续:{data}'
    assert options[0]['name'] == '激箭流星远', f'第 1 张卡名:{data}'
    assert options[0]['blessing'][0]['rarity'] == 2, f'第 1 张星级:{data}'
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按任何键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_first_click_missed_then_reclick_selects(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """第一次点卡「确认」没亮(没选中):重新读卡再重点,第二次选中后推进
    到确认节点并点确认。"""
    _require_screens(test_context, [_UNSELECTED, _SELECTED])
    fixture_controller.set_phases([
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-1')},
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-1')},
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _SELECTED},
    ])
    op = _WatchedDivUniChooseBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    card_clicks = _count_clicks_in_area(
        test_context, fixture_controller, '差分宇宙-选择祝福', '祝福卡-1')
    assert card_clicks == 2, f'第一次没选中应重点一次(共点 2 次):实际 {card_clicks} 次'
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '按钮-确认'), (
        '第二次选中后未推进到确认节点')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到确认后的已选帧:phase_idx={fixture_controller.phase_idx}')
    # 无「亮色确认消失」样本:确认后的 until_not 连等被封顶拦下,有界失败
    assert not result.success, (
        f'无下一帧样本应封顶失败而非伪成功:status={result.status!r}')
    assert '连续等待' in (result.status or ''), (
        f'应以连等封顶收尾:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_three_clicks_never_selects_bounded_fail(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点满 3 次「确认」仍未亮:有界失败,状态写明点了几次。"""
    _require_screens(test_context, [_UNSELECTED])
    fixture_controller.set_phases([
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-1')},
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-1')},
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-1')},
        {'frame': _UNSELECTED},
    ])
    op = _WatchedDivUniChooseBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    card_clicks = _count_clicks_in_area(
        test_context, fixture_controller, '差分宇宙-选择祝福', '祝福卡-1')
    assert card_clicks == 3, (
        f'应恰好点 3 次卡:实际 {card_clicks} 次')
    assert not fixture_controller.click_hit_area('差分宇宙-选择祝福', '按钮-确认'), (
        '未选中时不应去点确认')
    assert not result.success, f'点满 3 次未选中应失败:status={result.status!r}'
    assert '点了 3 次' in (result.status or ''), (
        f'失败状态应写明点了几次:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_confirm_never_effective_bounded_fail(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点确认后亮色「确认」一直在(确认没生效):连等到封顶有界失败。"""
    _require_screens(test_context, [_UNSELECTED, _SELECTED])
    fixture_controller.set_phases([
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-1')},
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _SELECTED},
    ])
    op = _WatchedDivUniChooseBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '按钮-确认'), (
        '应点过确认')
    assert not result.success, f'确认不生效应封顶失败而非伪成功:status={result.status!r}'
    assert '点确认后页面未切换' in (result.status or ''), (
        f'失败状态应写明确认没生效:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_pre_selected_confirms_without_picking(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """进来时已有卡被选中(亮色「确认」在):不点卡、直接去确认;返回数据里
    options、chosen_slot 都是 None,状态写明没挑卡。"""
    frames = [_SELECTED, _NEXT_PAGE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _NEXT_PAGE},
    ])
    op = _WatchedDivUniChooseBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    for card_area in ('祝福卡-1', '祝福卡-2', '祝福卡-3'):
        assert _count_clicks_in_area(
            test_context, fixture_controller, '差分宇宙-选择祝福', card_area) == 0, (
            f'已有卡被选中时不应点卡({card_area})')
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '按钮-确认'), (
        '应直接去点确认')
    assert result.success, f'已有选中应确认后成功收场:status={result.status!r}'
    assert '发起时已有卡被选中' in (result.status or ''), (
        f'收场状态应写明没挑卡:status={result.status!r}')
    data = result.data
    assert isinstance(data, dict), f'应带返回数据:{data}'
    assert data['options'] is None and data['chosen_slot'] is None, (
        f'没读卡时两项都应是 None:{data}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_page_gone_while_fading_succeeds_without_clicks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """进来时本页正在消失(等淡入后读不到卡、独有标题也认不出):什么都不
    点,成功收场「本页已离开,没挑卡」。读卡与独有标题判定打桩(页面消失是
    一瞬,没有真帧素材);亮色「确认」判定走真实识别。"""
    _require_screens(test_context, [_UNSELECTED])
    fixture_controller.set_phases([
        {'frame': _UNSELECTED, 'exit': ('on_polls', 1)},
        {'frame': _UNSELECTED},
    ])
    monkeypatch.setattr(bless_mod, 'read_bless_cards',
                        lambda ctx, screen: None)

    op = _WatchedDivUniChooseBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]
    orig_find = op.round_by_find_area

    def fake_find_area(screen, screen_name, area_name, **kwargs):
        if (screen_name, area_name) == ('差分宇宙-选择祝福', '标题-选择祝福'):
            return op.round_fail(status='标题不在(页面已消失)')
        return orig_find(screen, screen_name, area_name, **kwargs)

    monkeypatch.setattr(op, 'round_by_find_area', fake_find_area)

    result = _run_execute(test_context, op)

    assert fixture_controller.recorded_clicks == [], (
        f'页面正在消失时不应点任何东西:{fixture_controller.recorded_clicks}')
    assert result.success, f'页面正在消失应成功收场:status={result.status!r}'
    assert result.status == DivUniChooseBless.STATUS_PAGE_GONE, (
        f'收场状态应为「本页已离开,没挑卡」:status={result.status!r}')
    data = result.data
    assert isinstance(data, dict), f'应带返回数据:{data}'
    assert data['options'] is None and data['chosen_slot'] is None, (
        f'没读卡时两项都应是 None:{data}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_unknown_first_round_then_recognized_proceeds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点头一轮认不出本页(画面还在淡入)、下一轮认出:再等一轮后照常
    选卡、确认收场。"""
    frames = [_EVENT_DIALOG, _UNSELECTED, _SELECTED, _NEXT_PAGE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EVENT_DIALOG, 'exit': ('on_polls', 1)},
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择祝福', '祝福卡-1')},
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择祝福', '按钮-确认')},
        {'frame': _NEXT_PAGE},
    ])
    op = _WatchedDivUniChooseBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'头一轮没认出下一轮认出应照常收场:status={result.status!r}'
    assert fixture_controller.click_hit_area('差分宇宙-选择祝福', '祝福卡-1'), (
        '认出本页后应照常选卡')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到亮色确认消失的帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_never_recognized_fails_without_clicks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点一直认不出本页:等满 3 轮(每轮 1 秒)后有界失败,等待期间不点
    任何东西,状态写明起点不对。"""
    _require_screens(test_context, [_EVENT_DIALOG])
    fixture_controller.set_phases([{'frame': _EVENT_DIALOG}])
    op = _WatchedDivUniChooseBless(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.recorded_clicks == [], (
        f'起点等待期间不应点任何东西:{fixture_controller.recorded_clicks}')
    assert not result.success, f'起点一直认不出应失败:status={result.status!r}'
    assert result.status == DivUniChooseBless.STATUS_WRONG_START, (
        f'失败状态应为「起点不对」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseBless.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
