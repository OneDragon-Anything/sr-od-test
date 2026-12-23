"""DivUniChooseEquation(选择差分宇宙方程)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
(标题/请选择方程双 id_mark 的画面级判定、楼层类型、选择祝福画面级判定)。

锁的设计约定:
- 起点只认差分宇宙-选择方程,其它画面有界失败,零动作;
- 开局用法行为不变:选卡 → 点确认 → 关说明弹窗 → 落点对局探索,
  成功「已进对局探索」;
- 位面首领后连出两页:每页选卡点确认后认出「又是选择方程」自动接着选
  (状态「又出一页选择方程」),选完落在选择祝福,成功「停在选择祝福页」;
- 连出页数超过封顶(MAX_CONSECUTIVE_PAGES=4)有界失败,状态写明连续了几页;
- 落点判定顺序:对局探索楼层类型先于两张选择页的画面级判定;
- back_to_event=True(事件里调用):确认后落回事件选项页时,以「方程选完、
  已回事件页」成功收场;
- 不传 equation_slot:按「方程优先级」名单挑(读卡用替身、策略数据手搓,
  经 op 的 _current_strategy 注入),名单里有第 2 张时点第 2 张,op 名是
  「按优先级」;一张卡的卡名都读不出时退回左起第 1 张;
- 传了 equation_slot:只点指定的那张,不读卡名、不查名单,op 名带第几张。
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

import sr_od.application.div_uni.operations.entry.div_uni_choose_equation as eq_mod
from sr_od.application.div_uni.obs.recognizers.div_uni_choose_common import CardRead
from sr_od.application.div_uni.operations.entry.div_uni_choose_equation import (
    DivUniChooseEquation,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import StationCard
from sr_od.application.div_uni.operations.run.div_uni_strategy import DivUniStrategy

_EQ_P1: tuple[str, str] = ('差分宇宙-选择方程', '默认')
_EQ_P2: tuple[str, str] = ('差分宇宙-选择方程', '首领后-第2页')
_EQ_SCREEN: str = '差分宇宙-选择方程'
_BLESS_BOSS: tuple[str, str] = ('差分宇宙-选择祝福', '首领后-未选')
_BLESS_OTHER: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')
_EXPLORE: tuple[str, str] = ('差分宇宙-探索', '默认')
_EVENT_OPTIONS: tuple[str, str] = ('差分宇宙-事件选项', '3个选项')


class _WatchedDivUniChooseEquation(WatchdogOperationMixin, DivUniChooseEquation):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx: SrTestContext, equation_slot: int | None = 1) -> None:
        DivUniChooseEquation.__init__(self, ctx, equation_slot=equation_slot)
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


def test_wrong_start_screen_fails_bounded(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点不是选择方程页:有界失败,状态写明起点不对,全程零动作。"""
    _require_screens(test_context, [_BLESS_OTHER])
    fixture_controller.set_phases([{'frame': _BLESS_OTHER}])
    op = _WatchedDivUniChooseEquation(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点不对' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'起点不对不应有任何点击:{fixture_controller.recorded_clicks}')


def test_single_page_lands_on_explore(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """开局用法行为不变:选卡 → 点确认 → 关说明弹窗 → 落点对局探索,
    成功「已进对局探索」。"""
    frames = [_EQ_P1, _EXPLORE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EQ_P1, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniChooseEquation(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'开局选方程应落对局探索收尾:status={result.status!r}'
    assert result.status == DivUniChooseEquation.STATUS_IN_EXPLORE, (
        f'收场状态应为「已进对局探索」:status={result.status!r}')
    assert fixture_controller.click_hit_area(_EQ_SCREEN, '方程-1'), '未点方程卡'
    assert fixture_controller.click_hit_area(_EQ_SCREEN, '按钮-确认'), '未点确认'
    assert fixture_controller.phase_idx == 1, (
        f'应推进到对局探索帧:phase_idx={fixture_controller.phase_idx}')


def test_boss_two_pages_then_bless_page(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """位面首领后连出两页方程:第 1 页选完认出「又是选择方程」接着选
    (状态「又出一页选择方程」),第 2 页选完落在选择祝福,
    成功「停在选择祝福页」。"""
    frames = [_EQ_P1, _EQ_P2, _BLESS_BOSS]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EQ_P1, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EQ_P2, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _BLESS_BOSS},
    ])
    op = _WatchedDivUniChooseEquation(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 两页的方程卡都点过(每页都按 equation_slot 选),确认都点过
    assert fixture_controller.click_hit_area(_EQ_SCREEN, '方程-1'), '未点方程卡'
    assert fixture_controller.click_hit_area(_EQ_SCREEN, '按钮-确认'), '未点确认'
    assert fixture_controller.phase_idx == 2, (
        f'应推进到选择祝福帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'两页方程后停在选择祝福应成功:status={result.status!r}'
    assert result.status == DivUniChooseEquation.STATUS_AT_BLESS, (
        f'收场状态应为「停在选择祝福页」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseEquation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_too_many_pages_bounded_fail(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """连出页数超过封顶(MAX_CONSECUTIVE_PAGES=4):第 5 页出现时有界失败,
    状态写明连续了几页,不无限选下去。"""
    frames = [_EQ_P1, _EQ_P2, _EQ_P1, _EQ_P2, _EQ_P1]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EQ_P1, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EQ_P2, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EQ_P1, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EQ_P2, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EQ_P1},
    ])
    op = _WatchedDivUniChooseEquation(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, (
        f'连出页数超封顶应失败而非继续选:status={result.status!r}')
    assert f'连续出现 {DivUniChooseEquation.MAX_CONSECUTIVE_PAGES + 1} 页' in (result.status or ''), (
        f'失败状态应写明连续了几页:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseEquation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


class _WatchedBackToEventEquation(WatchdogOperationMixin, DivUniChooseEquation):
    """带看门狗、开 back_to_event 的被测 op(事件里调用的形态)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniChooseEquation.__init__(self, ctx, equation_slot=1, back_to_event=True)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


def test_back_to_event_succeeds_on_event_options_page(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """back_to_event=True(事件里调用):确认后落回事件选项页时,
    以「方程选完、已回事件页」成功收场。"""
    frames = [_EQ_P1, _EVENT_OPTIONS]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _EQ_P1, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EVENT_OPTIONS},
    ])
    op = _WatchedBackToEventEquation(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area(_EQ_SCREEN, '方程-1'), '未点方程卡'
    assert fixture_controller.click_hit_area(_EQ_SCREEN, '按钮-确认'), '未点确认'
    assert fixture_controller.phase_idx == 1, (
        f'应推进到事件选项帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'落回事件选项页应成功收场:status={result.status!r}'
    assert result.status == DivUniChooseEquation.STATUS_BACK_EVENT, (
        f'收场状态应为「方程选完、已回事件页」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedBackToEventEquation.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def _equation_reads() -> list[CardRead]:
    """替身读数:3 张方程卡,前两张对上数据表真名(第 1 张 3 星、第 2 张
    3 星,同页星级一样),第 3 张名字读不出;点击序号由画面档卡位决定,
    坐标占位。"""
    return [
        CardRead(card=StationCard(290, 250, 690, 600, 490, 420), slot=1,
                 name='概念献祭典仪',
                 entries=[{'id': 56, 'name': '概念献祭典仪', 'rarity': 3}]),
        CardRead(card=StationCard(760, 250, 1160, 600, 960, 420), slot=2,
                 name='黄昏金时大剧院',
                 entries=[{'id': 89, 'name': '黄昏金时大剧院', 'rarity': 3}]),
        CardRead(card=StationCard(1230, 250, 1630, 600, 1430, 420), slot=3,
                 name=None, entries=None),
    ]


def _strategy_with_equation(names: list[str]) -> DivUniStrategy:
    """手搓策略数据:只填方程优先级名单,其余字段给空/默认值。"""
    return DivUniStrategy(
        event_option_priority={'prefer': [], 'avoid': []},
        shop_type_priority=[], level_type_priority=[],
        bless_priority=[], curio_priority=[], curio_blacklist=[],
        equation_priority=list(names),
        bless_buy_priority_only=True, curio_buy_priority_only=True,
        equation_buy_priority_only=True)


def test_priority_mode_picks_listed_card(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """不传 equation_slot:按「方程优先级」名单挑,名单里有第 2 张时点
    第 2 张(替身卡名在数据表里,名单对得上);op 名是「按优先级」。"""
    frames = [_EQ_P1, _EXPLORE]
    _require_screens(test_context, frames)
    monkeypatch.setattr(eq_mod, 'read_equation_cards',
                        lambda ctx, screen: _equation_reads())

    fixture_controller.set_phases([
        {'frame': _EQ_P1, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniChooseEquation(test_context, equation_slot=None)
    monkeypatch.setattr(op, '_current_strategy',
                        lambda: _strategy_with_equation(['黄昏金时大剧院']))
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert op.op_name == '选择差分宇宙方程 按优先级', (
        f'按优先级模式的 op 名:op_name={op.op_name!r}')
    assert fixture_controller.click_hit_area(_EQ_SCREEN, '方程-2'), (
        '未点名单里的第 2 张卡')
    for other in ('方程-1', '方程-3'):
        assert not fixture_controller.click_hit_area(_EQ_SCREEN, other), (
            f'不该点{other}(名单外的卡)')
    assert fixture_controller.click_hit_area(_EQ_SCREEN, '按钮-确认'), '未点确认'
    assert result.success, f'按名单选完应照常落对局探索:status={result.status!r}'
    assert result.status == DivUniChooseEquation.STATUS_IN_EXPLORE, (
        f'收场状态应为「已进对局探索」:status={result.status!r}')


def test_priority_mode_all_names_unread_falls_back_to_first(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """不传 equation_slot、一张卡的卡名都读不出:按名单挑不起来,退回
    左起第 1 张(替身读数全部 name=None)。"""
    frames = [_EQ_P1, _EXPLORE]
    _require_screens(test_context, frames)
    unread = [CardRead(card=StationCard(290, 250, 690, 600, 490, 420), slot=1,
                       name=None, entries=None),
              CardRead(card=StationCard(760, 250, 1160, 600, 960, 420), slot=2,
                       name=None, entries=None),
              CardRead(card=StationCard(1230, 250, 1630, 600, 1430, 420), slot=3,
                       name=None, entries=None)]
    monkeypatch.setattr(eq_mod, 'read_equation_cards', lambda ctx, screen: unread)

    fixture_controller.set_phases([
        {'frame': _EQ_P1, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniChooseEquation(test_context, equation_slot=None)
    monkeypatch.setattr(op, '_current_strategy',
                        lambda: _strategy_with_equation(['流星批发商']))
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area(_EQ_SCREEN, '方程-1'), (
        '卡名都读不出时应退回左起第 1 张')
    assert not fixture_controller.click_hit_area(_EQ_SCREEN, '方程-2'), (
        '卡名都读不出时不应点第 2 张')
    assert result.success, f'退回左起第 1 张应照常收场:status={result.status!r}'


def test_manual_slot_clicks_given_card_without_reading(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """传了 equation_slot:只点指定的那张(等于现状),不读卡名、不查名单;
    op 名带第几张。"""
    frames = [_EQ_P1, _EXPLORE]
    _require_screens(test_context, frames)
    read_calls: list[object] = []
    monkeypatch.setattr(eq_mod, 'read_equation_cards',
                        lambda ctx, screen: read_calls.append(screen))

    fixture_controller.set_phases([
        {'frame': _EQ_P1, 'exit': ('on_click_in', _EQ_SCREEN, '按钮-确认')},
        {'frame': _EXPLORE},
    ])
    op = _WatchedDivUniChooseEquation(test_context, equation_slot=2)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert op.op_name == '选择差分宇宙方程 第2张', (
        f'人工指定模式的 op 名:op_name={op.op_name!r}')
    assert fixture_controller.click_hit_area(_EQ_SCREEN, '方程-2'), (
        '未点指定的第 2 张卡')
    assert read_calls == [], '人工指定序号时不应读卡名'
    assert result.success, f'人工指定选完应照常落对局探索:status={result.status!r}'
