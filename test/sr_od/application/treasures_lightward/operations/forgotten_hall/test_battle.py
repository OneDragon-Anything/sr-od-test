"""TlFhBattleOp 流程测试(fixture 剧本,不连真游戏;开战子 op 打桩)。

锁设计约定(见 src/sr_od/application/treasures_lightward/operations/forgotten_hall/battle.py 类 docstring):
- 星启模式(三个节点)每个节点打完先出节点结算页:从结算页起跑不空等,点一次「按钮-前往节点二」,
  到了节点画面待命态就接着打下一个节点(待命态上不再点结算页的按钮);
- 「前往节点二」是带到达验证的点击:点了待命态一直不出现时,点到上限就失败,不会无限点下去;
  第 6 次点完待命态出现算到达,不再点第 7 次(带到达验证的点击在验证不过时是等待,
  不计节点重试预算,封顶要节点自己设)。

开战子 op StartFightForElite 要操作真游戏画面,这里换成桩:记下它拿到的队伍,
返回失败让本 op 在「接着打下一个节点」这一步收尾——失败消息「节点 N 开战失败」
只有走进开战分支才会发出,拿它当「到了待命态并开打」的证据。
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

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.treasures_lightward.operations.forgotten_hall.battle import (
    _NEXT_NODE_CLICK_LIMIT,
    TlFhBattleOp,
)
from sr_od.operations.battle.start_fight_for_elite import StartFightForElite

_RESULT_SCREEN = '末日幻影-节点结算'
_NEXT_NODE_AREA = '按钮-前往节点二'
# 混沌回忆星启模式节点一打完的结算页(实机现场帧)
_FH_ARC_RESULT_FRAME = (_RESULT_SCREEN, '节点结算-混沌回忆星启节点一')
# 末日幻影节点一打完的结算页:和混沌回忆的星启结算页是同一画面、同一组区域
_AS_RESULT_FRAME = (_RESULT_SCREEN, '节点结算-退出按钮')
_STANDBY_FRAME = ('忘却之庭-节点画面', '待命态')


class _WatchedBattle(WatchdogOperationMixin, TlFhBattleOp):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。

    走真实构造函数,构造后关掉「检测游戏窗口」前置链。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx, node_teams: list[list[str]]) -> None:
        TlFhBattleOp.__init__(self, ctx, node_teams)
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
    monkeypatch.setattr(ctrl, 'mouse_move', lambda pos: None, raising=False)
    # 待命态分支开战前会前进一步;假控制器没有 move(真控制器 SrPcController 才有),
    # 不补的话这一步抛异常,被框架吞成重试,本 op 空转到看门狗超限
    monkeypatch.setattr(ctrl, 'move', lambda direction, press_time=0, run=False: None, raising=False)
    return ctrl


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _two_node_names(test_context: SrTestContext) -> list[list[str]]:
    """账号数据里前 8 个角色中文名,4 人一组分成两个节点(名单只要长度和真实,不依赖具体是谁)。"""
    names = [c.cn for c in test_context.character_service.characters[:8]]
    return [names[:4], names[4:8]]


def _stub_start_fight(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """把开战子 op 的 execute 换成桩:记下每次拿到的队伍中文名,返回失败让本 op 收尾。"""
    teams: list[list[str]] = []

    def fake_start_fight(self) -> OperationResult:
        teams.append([c.cn for c in (self.character_list_from_param or [])])
        return OperationResult(False, '测试桩:不进战斗')

    monkeypatch.setattr(StartFightForElite, 'execute', fake_start_fight)
    return teams


def _clicks_in(ctrl: FixtureController, screen_name: str, area_name: str) -> int:
    """记录过的点击里,落在指定 area 内的次数。"""
    rect = ctrl.ctx.screen_loader.get_area(screen_name, area_name).pc_rect
    return sum(
        1 for p in ctrl.recorded_clicks
        if rect.x1 <= p.x <= rect.x2 and rect.y1 <= p.y <= rect.y2
    )


def test_node_result_page_goes_to_next_node(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """从节点结算页起跑:点一次「前往节点二」→ 到节点画面待命态 → 接着打下一个节点。"""
    _require_screens(test_context, [_FH_ARC_RESULT_FRAME, _STANDBY_FRAME])
    fixture_controller.set_phases([
        # 节点结算页:点「前往节点二」→ 节点画面待命态
        {'frame': _FH_ARC_RESULT_FRAME,
         'exit': ('on_click_in', _RESULT_SCREEN, _NEXT_NODE_AREA)},
        {'frame': _STANDBY_FRAME},
    ])
    teams = _stub_start_fight(monkeypatch)
    node_teams = _two_node_names(test_context)
    op = _WatchedBattle(test_context, node_teams)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert '节点 1 开战失败' in (result.status or ''), (
        f'从结算页起跑没有走到「待命态 → 开战」这一步:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 1, (
        f'应推进到节点画面待命态帧:phase_idx={fixture_controller.phase_idx}')
    assert len(fixture_controller.recorded_clicks) == _clicks_in(
        fixture_controller, _RESULT_SCREEN, _NEXT_NODE_AREA) == 1, (
        f'全程应只点一次「前往节点二」、且落在它的建档区域里:{fixture_controller.recorded_clicks}')
    assert teams == [node_teams[0]], (
        f'待命态上应接着打下一个节点(用第一支还没打的队伍开战):{teams}')


@pytest.mark.parametrize(
    'result_frame',
    [_FH_ARC_RESULT_FRAME, _AS_RESULT_FRAME],
    ids=['fh_arc', 'as'],
)
def test_next_node_click_limit_and_sixth_attempt(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    result_frame: tuple[str, str],
) -> None:
    """锁结算页「前往节点二」的连点上限(防等待清零节点重试次数导致死循环):
    1) 点了以后待命态一直不出现:点满上限转失败、不再点第 7 次;
    2) 第 6 次点完待命态出现:下一轮验得到,接着打下一个节点,不再点第 7 次。"""
    _require_screens(test_context, [result_frame, _STANDBY_FRAME])
    node_teams = _two_node_names(test_context)
    limit = _NEXT_NODE_CLICK_LIMIT

    # 1) 一直停在结算页 → 点满上限转失败,不进开战分支
    fixture_controller.set_phases([{'frame': result_frame}])
    teams_fail = _stub_start_fight(monkeypatch)
    op_fail = _WatchedBattle(test_context, node_teams)
    op_fail._init_watchdog()
    res_fail = _run_execute(test_context, op_fail)
    fail_clicks = _clicks_in(fixture_controller, _RESULT_SCREEN, _NEXT_NODE_AREA)
    assert not res_fail.success, '待命态不出现应转失败而非一直点'
    assert f'点了 {limit} 次 {_NEXT_NODE_AREA}' in (res_fail.status or ''), (
        f'失败消息应写明点了什么、等的是什么:{res_fail.status!r}')
    assert fail_clicks == limit, (
        f'应点满 {limit} 次即停,实际={fail_clicks}:{fixture_controller.recorded_clicks}')
    assert teams_fail == [], f'没到待命态不应开战:{teams_fail}'

    # 2) 第 6 次点完切到待命态 → 验得到并接着打下一个节点,不再点第 7 次
    fixture_controller.set_phases(
        [{'frame': result_frame, 'exit': ('on_click_in', _RESULT_SCREEN, _NEXT_NODE_AREA)}] * limit
        + [{'frame': _STANDBY_FRAME}])
    teams_ok = _stub_start_fight(monkeypatch)
    op_ok = _WatchedBattle(test_context, node_teams)
    op_ok._init_watchdog()
    res_ok = _run_execute(test_context, op_ok)
    ok_clicks = _clicks_in(fixture_controller, _RESULT_SCREEN, _NEXT_NODE_AREA)
    assert '节点 1 开战失败' in (res_ok.status or ''), (
        f'第 {limit} 次点完到达待命态,应接着打下一个节点,实际 status={res_ok.status!r}')
    assert ok_clicks == limit, (
        f'第 {limit} 次点完后不应再点,实际点了 {ok_clicks} 次:{fixture_controller.recorded_clicks}')
    assert teams_ok == [node_teams[0]], f'到达待命态后应开战一次:{teams_ok}'
