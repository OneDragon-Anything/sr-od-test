"""DivUniRunGame(差分宇宙一局)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),认画面与
认层走真实识别链(画面档 + OCR);层操作单元与选面具、选奇迹、选方程、
打完眼前战斗、回出生点、结束并结算、过门弹窗链、选下一站全部打桩——
按剧本回成功或失败、记录构造参数与调用次序。

锁的设计约定(细节见被测 op 的类说明和设计正本
docs/develop/sr_od/application/div_uni/run-game.md):
- 顺利的一局:各层按认出的类型调对层操作单元;不是最后一站返回后直接
  过门弹窗链、不等;最后一站等到通关结算页以「已通关,停在结算页」成功,
  重进 0 次;选下一站传 follow_priority=True 与能走类型名单;
- 层操作单元返回时已在通关结算页:不管成败、不管是不是最后一站都成功收场;
- 「中途被结算的结算页」读两遍才退出:第一遍 INTERRUPTED 第二遍 CLEARED
  以通关收场(结束并结算 0 次);两遍都 INTERRUPTED 才调结束并结算、失败收场;
- 站数读不出按「可能是最后一站」:先等结算页,等不到照常过门弹窗链;
  上一站读到过站数、这一站读不出也一样(逐层记录这一站写「第几站未知」);
- 层操作单元失败:先调打完眼前战斗收回对局探索,再调一次回出生点;同一层
  重进最多 1 次,再失败调结束并结算、状态带层失败原因;重进次数选下一站
  成功后按层清零;
- 失败后停在两层说明弹窗:空档那一轮不回出生点,公共关弹窗函数报「关完」
  才回出生点(恰好 1 次);
- 没有层操作单元的层(奖励):不重进,直接结束并结算,回出生点 0 次;
- 层类型连等几轮读不出:重进一次,重进后重新连等——读出来了接着认层跑这
  一层,仍读不出才结束并结算;
- 「看现在在哪」回环(关完弹窗)后再遇认不出画面:重新连等满轮数才失败;
- 起步分流:选择下一站页直接选站不认层;暂停菜单先回出生点且这一次不算
  重进;欢愉假面页走选面具(第 1 行)、选方程(不传序号);选面具失败画面
  还在假面页交回「没开起来」;说明弹窗先关掉再认画面;
- 开关 stop_on_fail 开着:层失败、没有层操作单元的层、起步在战后页面、
  下一站层类型连等读不出(不沿用上一站的类型),都以「停下交还」失败
  收场——不回出生点、不结算、不收战后页面,状态带第几站、类型、原因、
  停在哪一页,data.stopped 同样四样。
"""

from __future__ import annotations

from typing import Any

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import sr_od.application.div_uni.operations.run.div_uni_run_game as run_game_mod
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.div_uni_screen_state import (
    DivUniScreenState,
    DivUniSettleState,
)
from sr_od.application.div_uni.operations.entry.div_uni_choose_equation import (
    DivUniChooseEquation,
)
from sr_od.application.div_uni.operations.entry.div_uni_choose_mask import (
    DivUniChooseMask,
)
from sr_od.application.div_uni.operations.run.div_uni_run_game import DivUniRunGame
from sr_od.application.div_uni.operations.run.div_uni_run_utils import STATIONS_PER_GAME

# 各帧的实认结果(离线用认画面的函数核过):探索帧的类型与括号站数
_EXPLORE_BATTLE: tuple[str, str] = ('差分宇宙-探索', '默认')  # 战斗 (1,13)
_EXPLORE_ADVENTURE: tuple[str, str] = ('差分宇宙-探索', '挑战倒计时')  # 冒险 (2,13)
_EXPLORE_BOSS: tuple[str, str] = ('差分宇宙-探索', '首领站出生点')  # 首领 (9,13)
_EXPLORE_EVENT: tuple[str, str] = ('差分宇宙-探索', '事件站')  # 事件 (2,13)
_EXPLORE_REWARD: tuple[str, str] = ('差分宇宙-探索', '奖励站')  # 奖励 (7,13)
_BATTLE_AFTER: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')
_NEXT_STATION: tuple[str, str] = ('差分宇宙-选择下一站', '未选')
_PAUSE_MENU: tuple[str, str] = ('差分宇宙-暂停菜单', '默认')
_MASK: tuple[str, str] = ('差分宇宙-欢愉假面', '未选面具')
_SETTLE: tuple[str, str] = ('差分宇宙-结算', 'settle-success')
# 说明弹窗样本:归档的「差分宇宙-说明弹窗」帧被认画面的函数认成过门途中
# (与「差分宇宙-获得站点卡」标志相同),认弹窗走关闭文字,两处照样命中
_NOTICE1: tuple[str, str] = ('差分宇宙-挑战说明弹窗', '敲罐子挑战')
_NOTICE2: tuple[str, str] = ('差分宇宙-说明弹窗', '获得站点卡')
# 认不出画面的帧(不在任何画面档的标志里,认画面回 UNKNOWN)
_UNKNOWN: tuple[str, str] = ('差分宇宙-挑战结束', '击破0未达成')


class _StubRecord:
    """一个子操作单元假实现的账:构造参数与每次运行的成败。"""

    def __init__(self, label: str) -> None:
        self.label: str = label
        self.init_kwargs: list[dict] = []  # 每次构造收到的不含 ctx 的参数
        self.calls: list[OperationResult] = []  # 每次 execute 的返回


def _stub_sub_op(monkeypatch: pytest.MonkeyPatch, attr: str, label: str,
                 results: list[tuple[bool, str]],
                 ctrl: FixtureController | None = None,
                 call_log: list[str] | None = None,
                 advance: str = 'always') -> _StubRecord:
    """把 run_game 模块里的子操作单元换成假实现。

    results 按构造次序逐次消耗、用尽后重复最后一条;advance 决定 execute
    是否推进剧本画面:always=成败都推进(层操作单元,失败后人停在哪一帧)、
    success=只在成功时推进、never=不推进(过门弹窗链,推进由选下一站做)。
    """
    record = _StubRecord(label)
    state = {'next': 0}
    original = getattr(run_game_mod, attr, None)

    class _Stub:
        def __init__(self, ctx, **kwargs) -> None:
            record.init_kwargs.append(dict(kwargs))

        def execute(self) -> OperationResult:
            idx = min(state['next'], len(results) - 1)
            state['next'] += 1
            success, status = results[idx]
            result = OperationResult(success=success, status=status)
            record.calls.append(result)
            if call_log is not None:
                call_log.append(label)
            if ctrl is not None and (advance == 'always'
                                     or (advance == 'success' and success)):
                ctrl._advance_phase()
            return result

    # op 运行期会读原类的状态常量(如按交回状态分流),桩带上同名的常量
    if original is not None:
        for name in dir(original):
            if name.startswith('STATUS') and isinstance(
                    getattr(original, name), str):
                setattr(_Stub, name, getattr(original, name))

    monkeypatch.setattr(run_game_mod, attr, _Stub)
    return record


def _stub_layer_ops(monkeypatch: pytest.MonkeyPatch,
                    ctrl: FixtureController | None, call_log: list[str] | None,
                    combat: list[tuple[bool, str]] | None = None,
                    adventure: list[tuple[bool, str]] | None = None,
                    event: list[tuple[bool, str]] | None = None,
                    passthrough: list[tuple[bool, str]] | None = None,
                    ) -> dict[str, _StubRecord]:
    """四种层操作单元的假实现(战斗 / 冒险 / 事件 / 走到门前按门)。"""
    return {
        'combat': _stub_sub_op(monkeypatch, 'DivUniRunCombatRegion', 'combat',
                               combat or [(False, '不应调到战斗层')],
                               ctrl, call_log),
        'adventure': _stub_sub_op(monkeypatch, 'DivUniRunAdventureRegion', 'adventure',
                                  adventure or [(False, '不应调到冒险层')],
                                  ctrl, call_log),
        'event': _stub_sub_op(monkeypatch, 'DivUniRunEventRegion', 'event',
                              event or [(False, '不应调到事件层')],
                              ctrl, call_log),
        'passthrough': _stub_sub_op(monkeypatch, 'DivUniRunPassThroughRegion',
                                    'passthrough',
                                    passthrough or [(False, '不应调到按门层')],
                                    ctrl, call_log),
    }


def _stub_entry_ops(monkeypatch: pytest.MonkeyPatch,
                    ctrl: FixtureController | None, call_log: list[str] | None,
                    mask: list[tuple[bool, str]] | None = None,
                    miracle: list[tuple[bool, str]] | None = None,
                    equation: list[tuple[bool, str]] | None = None,
                    ) -> dict[str, _StubRecord]:
    """开局三个选择页的子操作单元假实现。"""
    return {
        'mask': _stub_sub_op(monkeypatch, 'DivUniChooseMask', 'mask',
                             mask or [(False, '不应调到选面具')], ctrl, call_log,
                             advance='success'),
        'miracle': _stub_sub_op(monkeypatch, 'DivUniChooseMiracle', 'miracle',
                                miracle or [(False, '不应调到选奇迹')], ctrl, call_log,
                                advance='success'),
        'equation': _stub_sub_op(monkeypatch, 'DivUniChooseEquation', 'equation',
                                 equation or [(False, '不应调到选方程')], ctrl, call_log,
                                 advance='never'),
    }


def _stub_run_helpers(monkeypatch: pytest.MonkeyPatch,
                      ctrl: FixtureController | None, call_log: list[str] | None,
                      chain: list[tuple[bool, str]] | None = None,
                      choose: list[tuple[bool, str]] | None = None,
                      fight: list[tuple[bool, str]] | None = None,
                      reenter: list[tuple[bool, str]] | None = None,
                      end: list[tuple[bool, str]] | None = None,
                      ) -> dict[str, _StubRecord]:
    """过门弹窗链、选下一站、打完眼前战斗、回出生点、结束并结算的假实现。

    过门弹窗链不推进画面(推进由选下一站做);回出生点成功后推进(下一帧
    是回到出生点要认层的画面)。
    """
    return {
        'chain': _stub_sub_op(monkeypatch, 'DivUniReachNextStationPage', 'chain',
                              chain or [(False, '不应调到过门弹窗链')], ctrl, call_log,
                              advance='never'),
        'choose': _stub_sub_op(monkeypatch, 'DivUniChooseNextStation', 'choose',
                               choose or [(False, '不应调到选下一站')], ctrl, call_log,
                               advance='success'),
        'fight': _stub_sub_op(monkeypatch, 'DivUniEnterFight', 'fight',
                              fight or [(False, '不应调到打完眼前战斗')], ctrl, call_log,
                              advance='success'),
        'reenter': _stub_sub_op(monkeypatch, 'DivUniReturnToSpawn', 'reenter',
                                reenter or [(False, '不应调到回出生点')], ctrl, call_log,
                                advance='success'),
        'end': _stub_sub_op(monkeypatch, 'DivUniEndAndSettle', 'end',
                            end or [(False, '不应调到结束并结算')], None, call_log),
    }


class _WatchedDivUniRunGame(WatchdogOperationMixin, DivUniRunGame):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 300

    def __init__(self, ctx: SrTestContext, **kwargs) -> None:
        DivUniRunGame.__init__(self, ctx, **kwargs)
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


def _run_execute(test_context: SrTestContext, op: DivUniRunGame) -> Any:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _patch_last_station_progress(monkeypatch: pytest.MonkeyPatch) -> None:
    """首领站出生点帧的括号进度改读最后一站:测试仓没有 13/13 的存档帧
    (现有样本最深 9/13),类型仍走真实识别,只覆写这一帧的站数。"""
    real_progress = run_game_mod.read_station_progress

    def _last_station_progress(ctx, screen):
        real = real_progress(ctx, screen)
        if real == (9, 13):
            return (STATIONS_PER_GAME, STATIONS_PER_GAME)
        return real

    monkeypatch.setattr(run_game_mod, 'read_station_progress', _last_station_progress)


def test_smooth_game_layers_chain_choose_and_cleared(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """顺利的一局:战斗、事件、冒险、首领各按认出的类型调对层操作单元;不是
    最后一站返回后直接过门弹窗链、不等;最后一站返回后等到通关结算页,以
    「已通关,停在结算页」成功,重进 0 次;选下一站传 follow_priority=True
    与能走类型名单。"""
    # 每层占两帧:偶数位是认层帧(层操作单元成功推进到此帧做结算检查),
    # 奇数位是选下一站推进后的下一认层帧;首领是最后一站,它的下一帧
    # 直接是结算页
    frames = [_EXPLORE_BATTLE, _EXPLORE_ADVENTURE, _EXPLORE_EVENT,
              _EXPLORE_ADVENTURE, _EXPLORE_ADVENTURE, _EXPLORE_ADVENTURE,
              _EXPLORE_BOSS, _SETTLE]
    _require_screens(test_context, frames)
    _patch_last_station_progress(monkeypatch)
    call_log: list[str] = []
    layer_ops = _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                                combat=[(True, '已进入下一站')],
                                adventure=[(True, '挑战已开始')],
                                event=[(True, '已进入下一站')])
    adventure_rec = layer_ops['adventure']
    entries = _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        chain=[(True, '已到选择下一站页')],
        choose=[(True, '已进入下一站')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _EXPLORE_ADVENTURE},
        {'frame': _EXPLORE_EVENT},
        {'frame': _EXPLORE_ADVENTURE},
        {'frame': _EXPLORE_ADVENTURE},
        {'frame': _EXPLORE_ADVENTURE},
        {'frame': _EXPLORE_BOSS},
        {'frame': _SETTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'顺利一局应通关:status={result.status!r}'
    assert result.status == DivUniRunGame.STATUS_CLEARED, (
        f'收场状态应为「已通关,停在结算页」:status={result.status!r}')
    assert call_log == ['combat', 'chain', 'choose', 'event', 'chain', 'choose',
                        'adventure', 'chain', 'choose', 'combat'], (
        f'调用次序不符:{call_log}')
    combat_rec = layer_ops['combat']
    assert len(combat_rec.init_kwargs) == 2, f'战斗层操作单元应调 2 次:{combat_rec.init_kwargs}'
    assert combat_rec.init_kwargs[0] == {'technique_first': True, 'equation_slot': 1}, (
        f'战斗层 technique_first 应固定 True:{combat_rec.init_kwargs[0]}')
    assert combat_rec.init_kwargs[1]['equation_slot'] == 1
    assert (combat_rec.init_kwargs[1]['technique_first']
            == test_context.game_config.use_quirky_snacks), (
        f'首领层 technique_first 应读吃零食开关:{combat_rec.init_kwargs[1]}')
    assert len(adventure_rec.init_kwargs) == 1, '冒险层操作单元应调 1 次'
    assert layer_ops['event'].init_kwargs == [{'equation_slot': 1}], (
        f'事件层应固定 equation_slot=1:{layer_ops["event"].init_kwargs}')
    assert len(layer_ops['passthrough'].calls) == 0, '不应调到按门层'
    assert len(entries['mask'].calls) == 0 and len(entries['miracle'].calls) == 0
    assert len(entries['equation'].calls) == 0
    assert len(helpers['reenter'].calls) == 0, '顺利一局不应回出生点'
    assert len(helpers['end'].calls) == 0, '通关收场不应调结束并结算'
    assert len(helpers['fight'].calls) == 0
    choose_kwargs = helpers['choose'].init_kwargs[0]
    assert choose_kwargs['follow_priority'] is True, f'应按优先级挑卡:{choose_kwargs}'
    assert choose_kwargs['runnable_types'] == DivUniRunGame.RUNNABLE_TYPES, (
        f'能走名单应与表里有层操作单元的类型一致:{choose_kwargs}')
    data = result.data
    assert data.started is True, '起步在对局探索,这一局应算开起来了'
    assert [layer.level_type for layer in data.layers] == ['战斗', '事件', '冒险', '首领'], (
        f'逐层记录的类型应对:{data.layers}')
    assert all(layer.success for layer in data.layers), f'逐层记录应全成功:{data.layers}'
    assert data.stopped is None, '不是停下交还,stopped 应为空'


def test_layer_returning_on_cleared_settle_succeeds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """层操作单元返回时已经在通关结算页:不管它报的是失败、不管是第几站,
    都以成功收场,结束并结算一次都不调。"""
    _require_screens(test_context, [_EXPLORE_BATTLE, _SETTLE])
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(False, '转了一圈没看到随意门')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(monkeypatch, fixture_controller, call_log)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _SETTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'已在通关结算页应成功收场:status={result.status!r}'
    assert result.status == DivUniRunGame.STATUS_CLEARED, (
        f'收场状态应为「已通关,停在结算页」:{result.status!r}')
    assert call_log == ['combat'], f'调用次序不符:{call_log}'
    assert len(helpers['end'].calls) == 0, '通关收场不应调结束并结算'
    assert result.data.layers[0].success is False, '层操作单元报的失败应进逐层记录'


def test_interrupted_settle_confirmed_cleared_on_second_read(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """最后一站层操作单元成功返回,认结算页第一遍回「中途被结算」、第二遍
    回通关:以「已通关,停在结算页」成功收场,结束并结算一次都不调,认结算
    页的函数恰好调 2 遍。"""
    _require_screens(test_context, [_EXPLORE_BATTLE, _SETTLE])
    monkeypatch.setattr(run_game_mod, 'read_station_progress',
                        lambda ctx, screen: (STATIONS_PER_GAME, STATIONS_PER_GAME))
    settle_results = [DivUniSettleState.INTERRUPTED, DivUniSettleState.CLEARED]
    settle_calls: list[DivUniSettleState] = []

    def _fake_settle(ctx, screen):
        idx = min(len(settle_calls), len(settle_results) - 1)
        settle_calls.append(settle_results[idx])
        return settle_calls[-1]

    monkeypatch.setattr(run_game_mod, 'get_div_uni_settle_state', _fake_settle)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(monkeypatch, fixture_controller, call_log)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _SETTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'第二遍读出通关应成功收场:status={result.status!r}'
    assert result.status == DivUniRunGame.STATUS_CLEARED
    assert len(settle_calls) == 2, f'认结算页的函数应恰好调 2 遍:{settle_calls}'
    assert len(helpers['end'].calls) == 0, '通关收场不应调结束并结算'


def test_interrupted_settle_twice_quits_game(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """认结算页两遍都回「中途被结算的结算页」:调一次结束并结算,以失败收场。"""
    _require_screens(test_context, [_EXPLORE_BATTLE, _SETTLE])
    monkeypatch.setattr(run_game_mod, 'read_station_progress',
                        lambda ctx, screen: (STATIONS_PER_GAME, STATIONS_PER_GAME))
    settle_calls: list[DivUniSettleState] = []

    def _fake_settle(ctx, screen):
        settle_calls.append(DivUniSettleState.INTERRUPTED)
        return DivUniSettleState.INTERRUPTED

    monkeypatch.setattr(run_game_mod, 'get_div_uni_settle_state', _fake_settle)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        end=[(True, '已回到差分宇宙入口(结算总览)')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _SETTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, '确认被中途结算应以失败收场'
    assert len(settle_calls) == 2, f'认结算页的函数应恰好调 2 遍:{settle_calls}'
    assert len(helpers['end'].calls) == 1, '确认后应调一次结束并结算'
    assert '已退出当前局' in (result.status or ''), f'状态应写明已退出:{result.status!r}'
    assert '中途结算' in (result.status or ''), f'状态应带原因:{result.status!r}'


def test_station_unreadable_waits_settle_then_chains(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """站数读不出:层成功返回后按「可能是最后一站」先等结算页,等不到照常
    去过门弹窗链,不退出当前局。"""
    _require_screens(test_context, [_EXPLORE_BATTLE, _EXPLORE_ADVENTURE])
    monkeypatch.setattr(run_game_mod, 'read_station_progress',
                        lambda ctx, screen: None)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        chain=[(False, '停在过门动画'), (False, '停在过门动画')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _EXPLORE_ADVENTURE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(helpers['chain'].calls) == 2, (
        f'等不到结算页应照常过门弹窗链(重试一次):{helpers["chain"].calls}')
    assert len(helpers['end'].calls) == 0, '站数读不出不应退出当前局'
    assert len(helpers['reenter'].calls) == 0
    assert not result.success, f'过门弹窗链重试仍失败应有界失败:{result.status!r}'
    assert '过门弹窗链重试一次仍失败' in (result.status or ''), (
        f'失败状态应写明链重试失败:{result.status!r}')


def test_station_unreadable_this_station_waits_settle(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """上一站读到过站数、这一站读不出:站数置回空,层操作单元成功后按
    「可能是最后一站」先等结算页(等满轮数、等不到才去过门弹窗链),逐层
    记录这一站写「第几站未知」。"""
    frames = [_EXPLORE_BATTLE, _EXPLORE_ADVENTURE]
    _require_screens(test_context, frames)
    progress_results: list[tuple[int, int] | None] = [(1, 13), None]
    progress_reads: list[tuple[int, int] | None] = []

    def _scripted_progress(ctx, screen):
        idx = min(len(progress_reads), len(progress_results) - 1)
        progress_reads.append(progress_results[idx])
        return progress_reads[-1]

    monkeypatch.setattr(run_game_mod, 'read_station_progress', _scripted_progress)
    real_settle = run_game_mod.get_div_uni_settle_state
    settle_reads: list[DivUniSettleState] = []

    def _counting_settle(ctx, screen):
        state = real_settle(ctx, screen)
        settle_reads.append(state)
        return state

    monkeypatch.setattr(run_game_mod, 'get_div_uni_settle_state', _counting_settle)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(True, '已进入下一站')],
                    adventure=[(True, '挑战已开始')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        chain=[(True, '已到选择下一站页'), (False, '停在过门动画')],
        choose=[(True, '已进入下一站')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _EXPLORE_ADVENTURE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()

    result = _run_execute(test_context, op)

    assert progress_reads == [(1, 13), None], f'站数读取剧本不符:{progress_reads}'
    # 第 1 站层返回后认 1 遍结算页;第 2 站(站数读不出)层返回后等结算页
    # 等满 6 轮(每轮 1 遍)+ 层返回时认 1 遍 = 共 9 遍;不等到才去过门弹窗链
    assert len(settle_reads) == 9, (
        f'站数读不出应先等满结算页轮数:{settle_reads}')
    assert len(helpers['chain'].calls) == 3, (
        f'第 1 站过门 1 次,等不到结算页后过门弹窗链重试共 2 次:{helpers["chain"].calls}')
    assert len(helpers['end'].calls) == 0, '站数读不出不应退出当前局'
    assert len(helpers['reenter'].calls) == 0
    layers = result.data.layers
    assert layers[0].station == 1, f'第一站记录应带站数:{layers}'
    assert layers[1].station is None, (
        f'这一站站数读不出,记录应写「第几站未知」(置回空):{layers}')
    assert not result.success, f'收尾用过门弹窗链重试失败收场:{result.status!r}'


def test_layer_fail_once_collected_then_reenter_succeeds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """层操作单元第一次失败、人停在战后页面:先调一次打完眼前战斗收回对局
    探索,再调一次回出生点,第二次层成功。回出生点恰好调 1 次。"""
    frames = [_EXPLORE_BATTLE, _BATTLE_AFTER, _EXPLORE_BATTLE]
    _require_screens(test_context, frames)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(False, '战斗收尾失败'), (True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        fight=[(True, '附近没有敌人了')],
        reenter=[(True, '已回出生点')],
        chain=[(False, '停在过门动画'), (False, '停在过门动画')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _BATTLE_AFTER},
        {'frame': _EXPLORE_BATTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert call_log == ['combat', 'fight', 'reenter', 'combat', 'chain', 'chain'], (
        f'调用次序不符:{call_log}')
    assert len(helpers['fight'].calls) == 1, f'应恰好调一次打完眼前战斗:{helpers["fight"].calls}'
    assert len(helpers['reenter'].calls) == 1, f'回出生点应恰好调 1 次:{helpers["reenter"].calls}'
    assert len(helpers['end'].calls) == 0, '第二次成功后不应退出当前局'
    assert not result.success, f'收尾用过门弹窗链重试失败收场:{result.status!r}'


def test_layer_fail_on_two_notice_popups_closes_then_reenters(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """层操作单元失败后停在两层说明弹窗上:两层弹窗中间有一帧空档,空档那
    一轮不调回出生点;公共的关弹窗函数报「关完了」以后才调回出生点,恰好
    1 次。"""
    frames = [_EXPLORE_BATTLE, _NOTICE1, _NOTICE2, _EXPLORE_BATTLE]
    _require_screens(test_context, frames)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(False, '战斗收尾失败'), (True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        reenter=[(True, '已回出生点')],
        chain=[(False, '停在过门动画'), (False, '停在过门动画')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _NOTICE1,
         'exit': ('on_click_in', '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭')},
        {'frame': _NOTICE2,
         'exit': ('on_click_in', '差分宇宙-说明弹窗', '文本-点击空白处关闭')},
        {'frame': _EXPLORE_BATTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(helpers['reenter'].calls) == 1, (
        f'两层弹窗关完才回出生点,恰好 1 次:{helpers["reenter"].calls}')
    assert len(helpers['fight'].calls) == 0, '说明弹窗不是战后页面,不应调打完眼前战斗'
    assert fixture_controller.click_hit_area(
        '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭'), '第一层弹窗应点自己的关闭区'
    assert fixture_controller.click_hit_area(
        '差分宇宙-说明弹窗', '文本-点击空白处关闭'), '第二层弹窗应点关闭文字'
    assert not result.success, f'收尾用过门弹窗链重试失败收场:{result.status!r}'


def test_same_layer_failed_twice_quits_with_layer_reason(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同一层失败两次:第一次失败重进,再失败调结束并结算,以失败收场,
    状态带层操作单元的失败原因。"""
    frames = [_EXPLORE_BATTLE, _BATTLE_AFTER, _EXPLORE_BATTLE, _BATTLE_AFTER,
              _BATTLE_AFTER]
    _require_screens(test_context, frames)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(False, '转了一圈没看到随意门'),
                            (False, '转了一圈没看到随意门')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        fight=[(True, '附近没有敌人了')],
        reenter=[(True, '已回出生点')],
        end=[(True, '已回到差分宇宙入口(结算总览)')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _BATTLE_AFTER},
        {'frame': _EXPLORE_BATTLE},
        {'frame': _EXPLORE_BATTLE},
        {'frame': _BATTLE_AFTER},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert call_log == ['combat', 'fight', 'reenter', 'combat',
                        'end'], f'调用次序不符:{call_log}'
    assert len(helpers['end'].calls) == 1, '重进后再失败应调结束并结算'
    assert len(helpers['fight'].calls) == 1 and len(helpers['reenter'].calls) == 1, (
        '同一层只重进一次,第二次失败直接退出当前局')
    assert not result.success
    assert '层操作单元失败' in (result.status or ''), (
        f'状态应带失败原因:{result.status!r}')
    assert '转了一圈没看到随意门' in (result.status or ''), (
        f'状态应带层操作单元的失败状态:{result.status!r}')


def test_reenter_budget_resets_per_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """重进次数按层清零:第一层用过重进、过了门;第二层失败时还能重进一次。"""
    frames = [_EXPLORE_BATTLE, _BATTLE_AFTER, _EXPLORE_BATTLE, _EXPLORE_BATTLE,
              _EXPLORE_ADVENTURE, _BATTLE_AFTER, _BATTLE_AFTER,
              _EXPLORE_ADVENTURE]
    _require_screens(test_context, frames)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(False, '战斗收尾失败'), (True, '已进入下一站')],
                    adventure=[(False, '挑战没开始'), (True, '挑战已开始')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        chain=[(True, '已到选择下一站页'), (False, '停在过门动画')],
        choose=[(True, '已进入下一站')],
        fight=[(True, '附近没有敌人了')],
        reenter=[(True, '已回出生点')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _BATTLE_AFTER},
        {'frame': _EXPLORE_BATTLE},
        {'frame': _EXPLORE_BATTLE},
        {'frame': _EXPLORE_BATTLE},
        {'frame': _EXPLORE_ADVENTURE},
        {'frame': _BATTLE_AFTER},
        {'frame': _EXPLORE_BATTLE},
        {'frame': _EXPLORE_ADVENTURE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(helpers['reenter'].calls) == 2, (
        f'两层各重进一次:{helpers["reenter"].calls}')
    assert len(helpers['end'].calls) == 0, '第二层还有重进机会,不应退出当前局'
    assert len(helpers['fight'].calls) == 2, '两次失败都停在战后页面'
    assert not result.success, f'第二层跑完后用过门弹窗链重试失败收场:{result.status!r}'


def test_layer_without_region_op_quits_directly(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """认出没有层操作单元的层(抽到奖励层):不重进,直接结束并结算,
    回出生点一次都不调。"""
    _require_screens(test_context, [_EXPLORE_REWARD])
    call_log: list[str] = []
    layer_ops = _stub_layer_ops(monkeypatch, None, call_log)
    _stub_entry_ops(monkeypatch, None, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, None, call_log,
        end=[(True, '已回到差分宇宙入口(结算总览)')])
    fixture_controller.set_phases([{'frame': _EXPLORE_REWARD}])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(helpers['end'].calls) == 1, '应直接调一次结束并结算'
    assert len(helpers['reenter'].calls) == 0, '没有层操作单元的层不重进'
    assert all(len(rec.calls) == 0 for rec in layer_ops.values()), '不应调任何层操作单元'
    assert len(helpers['fight'].calls) == 0
    assert not result.success
    assert '奖励层没有层操作单元' in (result.status or ''), (
        f'状态应写明哪一层:{result.status!r}')
    assert result.data.layers == [], '没跑成层操作单元,逐层记录应为空'


def test_type_unreadable_reenters_then_recovers_and_runs_layer(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """层类型读不出:重进后重新连等——前几轮仍读不出、接着读出来了,应
    接着认层、跑这一层,不退局(锁「重进后重新连等满轮数」:连等余量不
    清零的实现第一轮就误判读不出、直接退局)。"""
    _require_screens(test_context, [_EXPLORE_BATTLE, _BATTLE_AFTER])
    type_script: list[str | None] = [None, None, None, None,
                                     None, None, None, '战斗']
    type_reads: list[str | None] = []

    def _scripted_type(ctx, screen):
        idx = min(len(type_reads), len(type_script) - 1)
        type_reads.append(type_script[idx])
        return type_reads[-1]

    monkeypatch.setattr(run_game_mod, 'read_region_type', _scripted_type)
    call_log: list[str] = []
    layer_ops = _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                                combat=[(True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        reenter=[(True, '已回出生点')],
        chain=[(False, '停在过门动画'), (False, '停在过门动画')])
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _EXPLORE_BATTLE},
        {'frame': _BATTLE_AFTER},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 重进前连等 3 轮读不出、第 4 轮报读不出;重进后重新连等 3 轮、
    # 第 4 轮读出——认层恰好读 8 遍(不清零的实现第 5 遍就误判)
    assert len(type_reads) == 8, f'重进后应重新连等,认层读 8 遍:{type_reads}'
    assert len(helpers['reenter'].calls) == 1, '读不出应重进一次'
    assert len(helpers['end'].calls) == 0, '重进后读出来不应退出当前局'
    assert len(layer_ops['combat'].calls) == 1, '读出来应跑这一层'
    assert result.data.layers[0].level_type == '战斗', (
        f'这一层应按读出的类型记录:{result.data.layers}')
    assert not result.success, f'层跑完后照常收尾:{result.status!r}'


def test_type_still_unreadable_after_reenter_quits(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """层类型读不出:重进一次后重新连等,仍一直读不出,才结束并结算;
    重进后同样等满轮数(认层读 8 遍)而不是重进后第一轮就报。"""
    _require_screens(test_context, [_EXPLORE_BATTLE])
    type_reads: list[str | None] = []

    def _always_none_type(ctx, screen):
        type_reads.append(None)
        return None

    monkeypatch.setattr(run_game_mod, 'read_region_type', _always_none_type)
    call_log: list[str] = []
    layer_ops = _stub_layer_ops(monkeypatch, None, call_log)
    _stub_entry_ops(monkeypatch, None, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, None, call_log,
        reenter=[(True, '已回出生点')],
        end=[(True, '已回到差分宇宙入口(结算总览)')])
    fixture_controller.set_phases([{'frame': _EXPLORE_BATTLE}])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert len(type_reads) == 8, f'重进后应重新连等,认层读 8 遍:{type_reads}'
    assert len(helpers['reenter'].calls) == 1, '读不出应重进一次'
    assert len(helpers['end'].calls) == 1, '重进后还读不出应结束并结算'
    assert all(len(rec.calls) == 0 for rec in layer_ops.values()), '不应调任何层操作单元'
    assert not result.success
    assert '层类型连续多轮读不出' in (result.status or ''), (
        f'状态应带原因:{result.status!r}')


def test_start_on_next_station_page_chooses_directly(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """从「选择下一站」页起步:不认层,直接选下一站进层。"""
    frames = [_NEXT_STATION, _EXPLORE_BATTLE]
    _require_screens(test_context, frames)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        choose=[(True, '已进入下一站')],
        chain=[(False, '停在过门动画'), (False, '停在过门动画')])
    fixture_controller.set_phases([
        {'frame': _NEXT_STATION},
        {'frame': _EXPLORE_BATTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert call_log[0] == 'choose', f'应先选下一站,不认层:{call_log}'
    assert len(helpers['choose'].calls) == 1
    assert call_log.index('choose') < call_log.index('combat'), (
        f'选下一站应先于层操作单元:{call_log}')
    assert helpers['choose'].init_kwargs[0]['follow_priority'] is True
    assert result.data.started is True, '续局起步在对局探索,这一局算开起来了'


def test_start_on_pause_menu_reenters_without_consuming_budget(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """从暂停菜单起步:调一次回出生点,回到对局探索后认层。这一次不算重进:
    接着这一层失败时,还能再重进一次。"""
    frames = [_PAUSE_MENU, _EXPLORE_BATTLE, _BATTLE_AFTER, _EXPLORE_BATTLE]
    _require_screens(test_context, frames)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(False, '战斗收尾失败'), (True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        fight=[(True, '附近没有敌人了')],
        reenter=[(True, '已回出生点')],
        chain=[(False, '停在过门动画'), (False, '停在过门动画')])
    fixture_controller.set_phases([
        {'frame': _PAUSE_MENU},
        {'frame': _EXPLORE_BATTLE},
        {'frame': _BATTLE_AFTER},
        {'frame': _EXPLORE_BATTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert call_log == ['reenter', 'combat', 'fight', 'reenter', 'combat',
                        'chain', 'chain'], f'调用次序不符:{call_log}'
    assert len(helpers['reenter'].calls) == 2, (
        f'暂停菜单那次不算重进,失败后还能重进:{helpers["reenter"].calls}')
    assert len(helpers['end'].calls) == 0
    assert not result.success, f'收尾用过门弹窗链重试失败收场:{result.status!r}'


def test_start_on_mask_page_picks_first_row_then_equation(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """从欢愉假面页起步的新局:选面具、选方程各调一次,传给选面具的是
    第 1 行、选方程不传序号;进了对局探索再认层。"""
    frames = [_MASK, _EXPLORE_BATTLE]
    _require_screens(test_context, frames)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(True, '已进入下一站')])
    entries = _stub_entry_ops(
        monkeypatch, fixture_controller, call_log,
        mask=[(True, DivUniChooseMask.STATUS_AT_EQUATION)],
        equation=[(True, DivUniChooseEquation.STATUS_IN_EXPLORE)])
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        chain=[(False, '停在过门动画'), (False, '停在过门动画')])
    fixture_controller.set_phases([
        {'frame': _MASK},
        {'frame': _EXPLORE_BATTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert call_log == ['mask', 'equation', 'combat', 'chain', 'chain'], (
        f'调用次序不符:{call_log}')
    assert len(helpers['chain'].calls) == 2, '收尾应经过门弹窗链(重试一次)'
    assert entries['mask'].init_kwargs == [{'mask_slot': 1}], (
        f'面具应选第 1 行:{entries["mask"].init_kwargs}')
    assert entries['equation'].init_kwargs == [{}], (
        f'选方程不应传序号:{entries["equation"].init_kwargs}')
    assert result.data.started is True, '选面具成功后这一局算开起来了'


def test_mask_not_confirmed_reports_not_started(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开局面具没确定:选面具失败、画面还在欢愉假面页,以失败收场并交回
    「这一局没开起来」;不调回出生点,不调结束并结算。"""
    _require_screens(test_context, [_MASK])
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, None, call_log)
    entries = _stub_entry_ops(
        monkeypatch, None, call_log,
        mask=[(False, '点面具后「确定」按钮未出现,连续等待 1 轮')])
    helpers = _stub_run_helpers(monkeypatch, None, call_log)
    fixture_controller.set_phases([{'frame': _MASK}])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success
    assert result.data.started is False, f'面具没确定,应交回没开起来:{result.data}'
    assert '没开起来' in (result.status or ''), f'状态应写明没开起来:{result.status!r}'
    assert len(helpers['reenter'].calls) == 0, '不应调回出生点'
    assert len(helpers['end'].calls) == 0, '不应调结束并结算'
    assert len(helpers['fight'].calls) == 0
    assert all(len(rec.calls) == 0 for rec in
               [helpers['choose'], helpers['chain']])
    assert len(entries['miracle'].calls) == 0 and len(entries['equation'].calls) == 0


def test_start_on_notice_screen_closes_then_reads_layer(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起步在说明弹窗:关掉弹窗,回到对局探索后认层。"""
    frames = [_NOTICE1, _EXPLORE_BATTLE]
    _require_screens(test_context, frames)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, fixture_controller, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, fixture_controller, call_log,
        chain=[(False, '停在过门动画'), (False, '停在过门动画')])
    fixture_controller.set_phases([
        {'frame': _NOTICE1, 'exit': ('on_action',)},
        {'frame': _EXPLORE_BATTLE},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area(
        '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭'), '应点弹窗的关闭区'
    assert 'combat' in call_log, f'关完弹窗后应认层并跑层:{call_log}'
    assert len(helpers['end'].calls) == 0
    assert not result.success, f'收尾用过门弹窗链重试失败收场:{result.status!r}'


def test_unknown_after_loopback_gets_full_wait_budget(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """「看现在在哪」先连等两轮认不出、认出说明弹窗走关弹窗回环、回环后
    又遇认不出画面:认出画面的那一轮把连等轮数清零,回环后重新连等满
    轮数(共 6 轮认不出)才失败,不带着起步用掉的旧余量提前失败。"""
    _require_screens(test_context, [_UNKNOWN, _NOTICE1])
    real_state = run_game_mod.get_div_uni_screen_state
    unknown_reads: list[DivUniScreenState] = []

    def _counting_state(ctx, screen):
        state = real_state(ctx, screen)
        if state == DivUniScreenState.UNKNOWN:
            unknown_reads.append(state)
        return state

    monkeypatch.setattr(run_game_mod, 'get_div_uni_screen_state', _counting_state)
    call_log: list[str] = []
    layer_ops = _stub_layer_ops(monkeypatch, None, call_log)
    _stub_entry_ops(monkeypatch, None, call_log)
    helpers = _stub_run_helpers(monkeypatch, None, call_log)
    fixture_controller.set_phases([
        # on_polls 的推进在取帧之后:前 2 轮读到的是本帧,第 3 轮才换到弹窗帧
        {'frame': _UNKNOWN, 'exit': ('on_polls', 2)},
        {'frame': _NOTICE1, 'exit': ('on_action',)},
        {'frame': _UNKNOWN},
    ])
    op = _WatchedDivUniRunGame(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 起步连等 2 轮认不出 → 第 3 轮认出弹窗(清零)→ 关完回环 → 重新连等
    # 4 轮认不出才失败;不清零的实现回环后 2 轮就提前失败(共 4 轮)
    assert len(unknown_reads) == 6, (
        f'回环后应重新连等满轮数,认不出共 6 轮:{len(unknown_reads)}')
    assert fixture_controller.click_hit_area(
        '差分宇宙-挑战说明弹窗', '区域-点击空白处关闭'), '应点弹窗的关闭区'
    assert not result.success, '连等满轮数后以失败收场'
    assert '认不出画面' in (result.status or ''), (
        f'状态应写明认不出:{result.status!r}')
    assert all(len(rec.calls) == 0 for rec in layer_ops.values())
    assert all(len(rec.calls) == 0 for rec in helpers.values()), (
        f'认不出画面阶段不应调任何子操作单元:{call_log}')


def test_stop_on_fail_layer_fail_yields_back(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开关开着、层操作单元失败:以「停下交还」结束,回出生点和结束并结算
    都不调;状态以「停下交还」开头,带第几站、类型、原因、停在哪一页,
    data 里也有这四样。"""
    frames = [_EXPLORE_BATTLE, _BATTLE_AFTER]
    _require_screens(test_context, frames)
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                    combat=[(False, '战斗收尾失败')])
    _stub_entry_ops(monkeypatch, None, call_log)
    helpers = _stub_run_helpers(monkeypatch, None, call_log)
    fixture_controller.set_phases([
        {'frame': _EXPLORE_BATTLE},
        {'frame': _BATTLE_AFTER},
    ])
    op = _WatchedDivUniRunGame(test_context, stop_on_fail=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, '停下交还算失败收场'
    assert (result.status or '').startswith('停下交还'), f'状态应以「停下交还」开头:{result.status!r}'
    assert '第1站' in result.status and '战斗' in result.status, (
        f'状态应带第几站与类型:{result.status!r}')
    assert '战斗收尾失败' in result.status, f'状态应带原因:{result.status!r}'
    assert '战后页面' in result.status, f'状态应带停在哪一页:{result.status!r}'
    stopped = result.data.stopped
    assert stopped is not None, 'data.stopped 应带四样'
    assert stopped.station == 1 and stopped.level_type == '战斗'
    assert stopped.page == '战后页面'
    assert '层操作单元失败' in stopped.reason
    assert len(helpers['reenter'].calls) == 0, '停下交还不应回出生点'
    assert len(helpers['end'].calls) == 0, '停下交还不应结算'
    assert len(helpers['fight'].calls) == 0, '停下交还不应收战后页面'


def test_stop_on_fail_layer_without_region_op_yields_back(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开关开着、认出没有层操作单元的层(抽到奖励层):以「停下交还」结束,
    哪个子操作单元都不调。"""
    _require_screens(test_context, [_EXPLORE_REWARD])
    call_log: list[str] = []
    layer_ops = _stub_layer_ops(monkeypatch, None, call_log)
    _stub_entry_ops(monkeypatch, None, call_log)
    helpers = _stub_run_helpers(monkeypatch, None, call_log)
    fixture_controller.set_phases([{'frame': _EXPLORE_REWARD}])
    op = _WatchedDivUniRunGame(test_context, stop_on_fail=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success
    assert (result.status or '').startswith('停下交还')
    assert '奖励' in result.status and '对局探索' in result.status, (
        f'状态应带类型与停在哪一页:{result.status!r}')
    stopped = result.data.stopped
    assert stopped is not None
    assert stopped.station == 7 and stopped.level_type == '奖励'
    assert stopped.page == '对局探索'
    assert all(len(rec.calls) == 0 for rec in layer_ops.values())
    assert all(len(rec.calls) == 0 for rec in helpers.values()), (
        f'哪个子操作单元都不应调:{[r.label for r in helpers.values() if r.calls]}')


def test_stop_on_fail_start_on_battle_after_yields_back(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开关开着、起步在战后页面:不调打完眼前战斗的操作单元,以「停下交还」
    结束,状态文字写明停在战后页面。"""
    _require_screens(test_context, [_BATTLE_AFTER])
    call_log: list[str] = []
    _stub_layer_ops(monkeypatch, None, call_log)
    _stub_entry_ops(monkeypatch, None, call_log)
    helpers = _stub_run_helpers(monkeypatch, None, call_log)
    fixture_controller.set_phases([{'frame': _BATTLE_AFTER}])
    op = _WatchedDivUniRunGame(test_context, stop_on_fail=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success
    assert (result.status or '').startswith('停下交还')
    assert '起步在战后页面' in result.status, f'状态应带原因:{result.status!r}'
    assert '战后页面' in result.status, f'状态应带停在哪一页:{result.status!r}'
    assert len(helpers['fight'].calls) == 0, '不应收战后页面'
    assert len(helpers['reenter'].calls) == 0 and len(helpers['end'].calls) == 0
    stopped = result.data.stopped
    assert stopped is not None
    assert stopped.station is None and stopped.level_type == '', (
        f'还没认过层,station 与类型应记空:{stopped}')
    assert stopped.page == '战后页面'


def test_stop_on_fail_type_unread_yields_unknown_type(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开关开着:上一站认出层类型(战斗),进下一站后层类型连等几轮都读
    不出,停下交还的状态要照实写「层类型未知」、data.stopped.level_type
    为空串——不清空状态的实现会沿用上一站的「战斗」,断言两种都能区分。"""
    _require_screens(test_context, [_EXPLORE_BATTLE])
    type_reads: list[str | None] = []

    def _known_then_none(ctx, screen):
        result = '战斗' if not type_reads else None
        type_reads.append(result)
        return result

    monkeypatch.setattr(run_game_mod, 'read_region_type', _known_then_none)
    call_log: list[str] = []
    layer_ops = _stub_layer_ops(monkeypatch, fixture_controller, call_log,
                                combat=[(True, '已进入下一站')])
    _stub_entry_ops(monkeypatch, None, call_log)
    helpers = _stub_run_helpers(
        monkeypatch, None, call_log,
        chain=[(True, '已到选择下一站页')],
        choose=[(True, '已进入下一站')])
    fixture_controller.set_phases([{'frame': _EXPLORE_BATTLE}])
    op = _WatchedDivUniRunGame(test_context, stop_on_fail=True)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 第 1 遍认出战斗、跑完过门选站;下一站连等 3 轮读不出,第 5 遍报读不出
    assert len(type_reads) == 5, f'下一站应连等满轮数再停下:{type_reads}'
    assert len(layer_ops['combat'].calls) == 1, '上一站应跑过一次战斗层'
    assert len(helpers['reenter'].calls) == 0 and len(helpers['end'].calls) == 0, (
        '停下交还不应回出生点、不应结算')
    assert not result.success
    assert (result.status or '').startswith('停下交还')
    assert '层类型未知' in result.status, (
        f'状态应照实写「层类型未知」:{result.status!r}')
    assert '战斗' not in result.status, f'不应沿用上一站的类型:{result.status!r}'
    stopped = result.data.stopped
    assert stopped is not None, 'data.stopped 应带四样'
    assert stopped.level_type == '', f'下一站类型读不出应记空串:{stopped}'
    assert stopped.page == '对局探索'
