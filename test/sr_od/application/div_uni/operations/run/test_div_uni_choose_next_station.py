"""DivUniChooseNextStation(差分宇宙选择下一站)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
(标题 / 确定按钮亮态 / 说明弹窗关闭文字 / 人才管理阶段标志),选卡点击走
「区域-站点卡带」白底现找(真实识别,样本图归档于 fixtures/div_uni)。

锁的设计约定:
- 进页面先判「按钮-确定-可点」:已选过卡就不点,直接去确定;
- 现找各张卡,点第 N 张;抽到的张数不够时失败「只抽到 M 张」;
- follow_priority 开着:点卡前按「楼层类型优先级」名单挑卡(卡面读数用替身给,
  名单从上下文策略配置替身读),选中哪张点哪张;抽到的张数按实际要点的序号查
  (比参数 slot 少不算失败,名单里挑得出就点);不传(默认关):点参数 slot
  那张、卡面读数一次都不做;
- follow_priority 开着、传 runnable_types(能走名单):先筛「能走的卡」(类型
  读得出、类型在名单里),只在能走的卡里挑,挑不出取能走的卡里左起第一张
  (不回参数 slot);能走的卡一张都没有、或名单是空的,照原办法;
- 终点验证走 is_in_explore:「选择下一站」页的截图上不判「进下一站了」;
- 「重抽」永不点;
- 点确定后先认两种中间页:人才管理阶段页按参数点第 N 张区域卡、点「确认」
  (「这一页消失」才算成);优化阶段的选择站点卡页只点「确定」不重新挑卡;
- 「获得站点卡」「失去站点卡」说明弹窗、进冒险站接着弹的挑战说明弹窗点空白
  关掉(标准弹窗点自己的关闭文字,挑战弹窗点下方空白区)→ 回到对局探索成功收场;
- 确定没生效(标题还在)重按,按满 3 次失败;
- 刚到页读到 0 张卡按「页面没出齐」连等再读,读到卡才点;0 张那几轮不点卡
  也不算失败,连等封顶才失败;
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

from sr_od.application.div_uni.operations.run import (
    div_uni_choose_next_station as choose_next_station_module,
)
from sr_od.application.div_uni.operations.run.div_uni_choose_next_station import (
    DivUniChooseNextStation,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    find_station_cards,
    is_in_explore,
)
from sr_od.context.sr_context import SrContext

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

    def __init__(self, ctx: SrTestContext, slot: int = 2, recruit_slot: int = 1,
                 follow_priority: bool = False,
                 runnable_types: list[str] | None = None) -> None:
        DivUniChooseNextStation.__init__(
            self, ctx, slot=slot, recruit_slot=recruit_slot,
            follow_priority=follow_priority, runnable_types=runnable_types)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


class _StubStrategyConfig:
    """策略配置替身:只带挑卡要用到的字段(优先级名单)。"""

    def __init__(self, priority: list[str]) -> None:
        self.level_type_priority: list[str] = priority


def _stub_card_reads(monkeypatch: pytest.MonkeyPatch,
                     reads: list[dict] | None) -> list[int]:
    """替掉 op 模块里的卡面读取(替身按 slot 给读数)与行范围加载;
    reads 传 None 时替身只记账不返回。返回记账列表(读了几张卡)。"""
    calls: list[int] = []

    def _fake_read(ctx, image, slot, card, areas) -> dict | None:
        calls.append(slot)
        if reads is None:
            return None
        if slot <= len(reads):
            return reads[slot - 1]
        # 样本帧抽到的卡比替身名单多:多余的卡给类型读不出的读数(不在名单里)
        return {'slot': slot, 'type': None, 'level': None, 'level_bonus': None,
                'selected': False, 'has_beacon': False}

    monkeypatch.setattr(
        choose_next_station_module, 'load_station_card_areas', lambda ctx: None)
    monkeypatch.setattr(choose_next_station_module, 'read_station_card', _fake_read)
    return calls


def _stub_strategy_config(monkeypatch: pytest.MonkeyPatch,
                          priority: list[str]) -> None:
    """把上下文的「当前策略配置」换成只带优先级名单的替身(类属性替换,
    测试结束自动还原)。"""
    stub = _StubStrategyConfig(priority)
    monkeypatch.setattr(
        SrContext, 'div_uni_strategy_config', property(lambda self: stub))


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


def test_follow_priority_picks_card_by_priority(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """follow_priority=True:卡面读数替身给「第 1 张事件、第 2 张财富」,
    名单「财富、事件」→ 点第 2 张卡(财富),后续照常确定、关弹窗、进下一站。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _LOST_CARD_POPUP, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    read_calls = _stub_card_reads(monkeypatch, [
        {'slot': 1, 'type': '事件', 'level': 1, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
        {'slot': 2, 'type': '财富', 'level': 2, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
    ])
    _stub_strategy_config(monkeypatch, ['财富', '事件'])
    fixture_controller.set_phases([
        # 点卡的位置是现找的,任意 click 推进
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _LOST_CARD_POPUP,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=1, follow_priority=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    screen = test_context.load_screen(*_NEXT_UNSELECTED)
    cards = find_station_cards(test_context, screen)
    clicked_slots = [idx for idx, card in enumerate(cards, start=1)
                     if any(p.x == card.click_x and p.y == card.click_y
                            for p in fixture_controller.recorded_clicks)]
    assert result.success and result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'按优先级挑卡后应照常进下一站:status={result.status!r}')
    assert clicked_slots == [2], (
        f'名单财富在事件前,应点第 2 张卡(财富),实际点了第 {clicked_slots} 张:'
        f'{fixture_controller.recorded_clicks}')
    assert read_calls == list(range(1, len(cards) + 1)), (
        f'挑卡应现读一次卡面(每卡一张读数):{read_calls}')


def test_follow_priority_ignores_param_slot_when_fewer_cards(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """follow_priority=True、参数 slot=3、替身让现找只给出 2 张:张数按实际
    要点的序号查,替身读数第 1 张是名单里的类型 → 点第 1 张、照常进下一站,
    不报「只抽到 2 张」(参数 slot 只是挑不出来时的保底)。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    # 样本帧(未选)现找出 4 张,替身只留前 2 张,当「这一批只抽到 2 张」
    real_cards = find_station_cards(
        test_context, test_context.load_screen(*_NEXT_UNSELECTED))
    monkeypatch.setattr(
        choose_next_station_module, 'find_station_cards',
        lambda ctx, image: real_cards[:2])
    read_calls = _stub_card_reads(monkeypatch, [
        {'slot': 1, 'type': '财富', 'level': 1, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
        {'slot': 2, 'type': '事件', 'level': 2, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
    ])
    _stub_strategy_config(monkeypatch, ['财富', '事件'])
    fixture_controller.set_phases([
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=3, follow_priority=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    clicked_slots = [idx for idx, card in enumerate(real_cards[:2], start=1)
                     if any(p.x == card.click_x and p.y == card.click_y
                            for p in fixture_controller.recorded_clicks)]
    assert result.success and result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'只抽到 2 张但名单挑得出,应点第 1 张照常进下一站:status={result.status!r}')
    assert '只抽到 2 张' not in (result.status or ''), (
        f'张数该按实际要点的序号查,不应报只抽到 2 张:status={result.status!r}')
    assert clicked_slots == [1], (
        f'应点替身读数里名单命中的第 1 张卡,实际点了第 {clicked_slots} 张:'
        f'{fixture_controller.recorded_clicks}')
    assert read_calls == [1, 2], f'应现读这 2 张卡各一次:{read_calls}'


def test_runnable_types_picks_runnable_over_priority(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """follow_priority=True、传 runnable_types:卡是「事件、冒险」,能走名单
    只有冒险(事件走不了)→ 点冒险那张;优先级名单把事件排在前面也不能落回
    走不了的层。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_card_reads(monkeypatch, [
        {'slot': 1, 'type': '事件', 'level': 1, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
        {'slot': 2, 'type': '冒险', 'level': 2, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
    ])
    _stub_strategy_config(monkeypatch, ['事件', '冒险'])
    fixture_controller.set_phases([
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=1, follow_priority=True,
                                         runnable_types=['战斗', '冒险'])
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    screen = test_context.load_screen(*_NEXT_UNSELECTED)
    cards = find_station_cards(test_context, screen)
    clicked_slots = [idx for idx, card in enumerate(cards, start=1)
                     if any(p.x == card.click_x and p.y == card.click_y
                            for p in fixture_controller.recorded_clicks)]
    assert result.success and result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'传能走名单应照常进下一站:status={result.status!r}')
    assert clicked_slots == [2], (
        f'能走名单里只有冒险,应点第 2 张卡(冒险)而不是优先级在前的事件,'
        f'实际点了第 {clicked_slots} 张:{fixture_controller.recorded_clicks}')


def test_runnable_types_takes_leftmost_runnable_when_priority_misses(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """能走的只有一张(战斗)、它不在「楼层类型优先级」名单里(名单只有事件):
    挑不出优先级取能走的卡里左起第一张,不回参数 slot(参数 slot=1 是走不了的
    事件那张)。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_card_reads(monkeypatch, [
        {'slot': 1, 'type': '事件', 'level': 1, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
        {'slot': 2, 'type': '战斗', 'level': 2, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
    ])
    _stub_strategy_config(monkeypatch, ['事件'])
    fixture_controller.set_phases([
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=1, follow_priority=True,
                                         runnable_types=['战斗'])
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    screen = test_context.load_screen(*_NEXT_UNSELECTED)
    cards = find_station_cards(test_context, screen)
    clicked_slots = [idx for idx, card in enumerate(cards, start=1)
                     if any(p.x == card.click_x and p.y == card.click_y
                            for p in fixture_controller.recorded_clicks)]
    assert result.success and result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'能走的卡不在优先级名单里也应点它进下一站:status={result.status!r}')
    assert clicked_slots == [2], (
        f'应取能走的卡里左起第一张(第 2 张战斗),不按参数 slot 选第 1 张,'
        f'实际点了第 {clicked_slots} 张:{fixture_controller.recorded_clicks}')


def test_runnable_types_no_runnable_uses_original_way(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """抽到的卡都走不了(事件、财富,能走名单只有战斗):照原办法按「楼层
    类型优先级」挑全部卡(财富在名单前)点财富那张。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_card_reads(monkeypatch, [
        {'slot': 1, 'type': '事件', 'level': 1, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
        {'slot': 2, 'type': '财富', 'level': 2, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
    ])
    _stub_strategy_config(monkeypatch, ['财富', '事件'])
    fixture_controller.set_phases([
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=1, follow_priority=True,
                                         runnable_types=['战斗'])
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    screen = test_context.load_screen(*_NEXT_UNSELECTED)
    cards = find_station_cards(test_context, screen)
    clicked_slots = [idx for idx, card in enumerate(cards, start=1)
                     if any(p.x == card.click_x and p.y == card.click_y
                            for p in fixture_controller.recorded_clicks)]
    assert result.success and result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'没有能走的卡应照原办法进下一站:status={result.status!r}')
    assert clicked_slots == [2], (
        f'没有能走的卡应按优先级点第 2 张卡(财富),'
        f'实际点了第 {clicked_slots} 张:{fixture_controller.recorded_clicks}')


def test_runnable_types_empty_same_as_not_passed(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """runnable_types 传空名单等于不传:照原办法按优先级挑全部卡
    (事件在名单前)点事件那张,不做能走筛选。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    _stub_card_reads(monkeypatch, [
        {'slot': 1, 'type': '事件', 'level': 1, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
        {'slot': 2, 'type': '财富', 'level': 2, 'level_bonus': None,
         'selected': False, 'has_beacon': False},
    ])
    _stub_strategy_config(monkeypatch, ['事件', '财富'])
    fixture_controller.set_phases([
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=2, follow_priority=True,
                                         runnable_types=[])
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    screen = test_context.load_screen(*_NEXT_UNSELECTED)
    cards = find_station_cards(test_context, screen)
    clicked_slots = [idx for idx, card in enumerate(cards, start=1)
                     if any(p.x == card.click_x and p.y == card.click_y
                            for p in fixture_controller.recorded_clicks)]
    assert result.success and result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'空名单应照原办法进下一站:status={result.status!r}')
    assert clicked_slots == [1], (
        f'空名单等于不传,应按优先级点第 1 张卡(事件)而不是参数 slot=2,'
        f'实际点了第 {clicked_slots} 张:{fixture_controller.recorded_clicks}')


def test_next_station_page_not_judged_as_entered(
    test_context: SrTestContext,
) -> None:
    """终点验证走 is_in_explore:在「选择下一站」页的截图上判「进下一站了」
    不成立(楼层文字和左面板面具等级、方程名两行在选卡页都认不出)。"""
    if not test_context.has_screen(*_NEXT_UNSELECTED):
        pytest.skip(f'存档截图缺失:screens/{_NEXT_UNSELECTED[0]}/{_NEXT_UNSELECTED[1]}.webp')

    frame = test_context.load_screen(*_NEXT_UNSELECTED)
    assert not is_in_explore(test_context, frame), (
        '「选择下一站」页不应判成已进对局探索(误判会提前报「已进入下一站」)')


def test_without_follow_priority_clicks_param_slot_and_skips_reading(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """follow_priority 不传(默认关):固定点参数 slot 那张(slot=1 → 第 1 张),
    卡面读数一次都不做。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    read_calls = _stub_card_reads(monkeypatch, None)
    fixture_controller.set_phases([
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    screen = test_context.load_screen(*_NEXT_UNSELECTED)
    cards = find_station_cards(test_context, screen)
    clicked_slots = [idx for idx, card in enumerate(cards, start=1)
                     if any(p.x == card.click_x and p.y == card.click_y
                            for p in fixture_controller.recorded_clicks)]
    assert result.success and result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'默认行为应照常进下一站:status={result.status!r}')
    assert clicked_slots == [1], (
        f'不传 follow_priority 应点参数 slot 那张(第 1 张),实际点了第 {clicked_slots} 张:'
        f'{fixture_controller.recorded_clicks}')
    assert read_calls == [], '默认关着时不应做卡面读数'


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


def test_zero_cards_first_read_waits_then_picks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """刚到页第一次读到 0 张卡(页面没出齐):等一下再读,第二次读到 4 张就
    照常点第 1 张、确定、进下一站;0 张那几轮不点卡、不报「只抽到 0 张」。"""
    frames = [_NEXT_UNSELECTED, _NEXT_SELECTED, _EXPLORE_CLEAR]
    _require_screens(test_context, frames)
    real_cards = find_station_cards(
        test_context, test_context.load_screen(*_NEXT_UNSELECTED))
    find_calls: list[int] = []

    def _fake_find(ctx, image):
        find_calls.append(1)
        return [] if len(find_calls) == 1 else real_cards

    monkeypatch.setattr(choose_next_station_module, 'find_station_cards', _fake_find)
    fixture_controller.set_phases([
        {'frame': _NEXT_UNSELECTED, 'exit': ('on_action',)},
        {'frame': _NEXT_SELECTED, 'exit': ('on_click_in', '差分宇宙-选择下一站', '按钮-确定')},
        {'frame': _EXPLORE_CLEAR},
    ])
    op = _WatchedDivUniChooseNextStation(test_context, slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, (
        f'0 张后等到卡应照常进下一站(重试机会留给真失败):status={result.status!r}')
    assert result.status == DivUniChooseNextStation.STATUS_ENTERED, (
        f'收场状态应为「已进入下一站」:status={result.status!r}')
    assert '只抽到' not in (result.status or ''), (
        f'读到 0 张是页面没出齐,不应报张数不够:status={result.status!r}')
    assert len(find_calls) >= 2, f'0 张应再读而不是失败:find_calls={find_calls}'
    clicked_positions = fixture_controller.recorded_clicks
    assert len(clicked_positions) == 2, (
        f'0 张那几轮不应有点击,全程只应点卡和确定各一次:{clicked_positions}')
    assert (clicked_positions[0].x == real_cards[0].click_x
            and clicked_positions[0].y == real_cards[0].click_y), (
        f'第一笔点击应是现找的第 1 张卡段中心:{clicked_positions[0]} '
        f'期待 {real_cards[0].click_x},{real_cards[0].click_y}')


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
