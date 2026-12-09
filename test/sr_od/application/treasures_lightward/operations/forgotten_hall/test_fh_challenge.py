"""TlForgottenHallChallenge 流程测试(fixture 剧本,不连真游戏;两个子 op 打桩)。

锁设计约定(见 src/sr_od/application/treasures_lightward/operations/forgotten_hall/challenge.py 类 docstring):
- 名单必须恰好 8 人:少了、或 12 人(子 op 都接受,但那是没适配的星启布局)在构造时拒绝;
- 入口只认忘却之庭-编队:不在编队屏显式失败、零点击,消息写明前置(跑进关操作单元
  TlFhEnterStage);
- 全链:认出编队屏 → 填人 → 点「按钮-最终开始」并验证编队屏标题行消失 → 战斗;
  子 op 的返回状态原样透传成整个 op 的结果,名单按前 4 人/后 4 人切成两个节点交给战斗 op;
- 点「最终开始」走三步统一写法:先验编队屏标题行消失、再查连点上限 6、最后才点
  (不传 until);编队屏不走点到上限就失败,找不到按钮的重试轮不计入点击计数。

填人和战斗两个子 op 是已实机验证的独立 op,这里替换成桩,只测本 op 的入口判定、串联、
点击与透传。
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
    TlFhBattleOp,
)
from sr_od.application.treasures_lightward.operations.forgotten_hall.challenge import (
    TlForgottenHallChallenge,
)
from sr_od.application.treasures_lightward.operations.forgotten_hall.team_fill import (
    TlFhTeamFillOp,
)

_TEAM_FRAME = ('忘却之庭-编队', '编队屏-角色列表')
_SELECT_FRAME = ('逐光捡金', '选关屏-物竞天择-其十3星-30星')
_TEAM_SCREEN = '忘却之庭-编队'


class _WatchedChallenge(WatchdogOperationMixin, TlForgottenHallChallenge):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。

    走真实构造函数(名单校验、子 op 构造都是真的),构造后关掉「检测游戏窗口」前置链。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx, team_names: list[str]) -> None:
        TlForgottenHallChallenge.__init__(self, ctx, team_names)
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


def _eight_names(test_context: SrTestContext) -> list[str]:
    """账号数据里前 8 个角色的中文名(名单只要长度和真实,不依赖具体是谁)。"""
    return [c.cn for c in test_context.character_service.characters[:8]]


def _stub_sub_ops(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """把两个子 op 的 execute 换成桩:记录调用次数,战斗桩记下它拿到的分节点名单。"""
    calls: dict[str, object] = {'fill': 0, 'battle': 0, 'battle_teams': []}

    def fake_fill(self) -> OperationResult:
        calls['fill'] = int(calls['fill']) + 1
        return OperationResult(True, TlFhTeamFillOp.STATUS_ALL_FILLED)

    def fake_battle(self) -> OperationResult:
        calls['battle'] = int(calls['battle']) + 1
        calls['battle_teams'] = [[c.cn for c in team] for team in self.teams]
        return OperationResult(True, TlFhBattleOp.STATUS_SUCCESS)

    monkeypatch.setattr(TlFhTeamFillOp, 'execute', fake_fill)
    monkeypatch.setattr(TlFhBattleOp, 'execute', fake_battle)
    return calls


def _clicks_in(ctrl: FixtureController, screen_name: str, area_name: str) -> int:
    """记录过的点击里,落在指定 area 内的次数。"""
    rect = ctrl.ctx.screen_loader.get_area(screen_name, area_name).pc_rect
    return sum(
        1 for p in ctrl.recorded_clicks
        if rect.x1 <= p.x <= rect.x2 and rect.y1 <= p.y <= rect.y2
    )


@pytest.mark.parametrize('count', [7, 12])
def test_team_names_must_be_eight(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    count: int,
) -> None:
    """名单不是 8 人:构造时抛 ValueError。12 人是子 op 都接受、但没适配的星启布局,
    必须在本层拦住。"""
    _stub_sub_ops(monkeypatch)
    names = [c.cn for c in test_context.character_service.characters[:count]]

    with pytest.raises(ValueError):
        TlForgottenHallChallenge(test_context, names)


def test_not_on_team_screen_fails_without_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点在选关屏(调用方没跑进关操作单元):入口认不出编队屏,显式失败且零点击。"""
    _require_screens(test_context, [_SELECT_FRAME])
    fixture_controller.set_phases([{'frame': _SELECT_FRAME}])
    op = _WatchedChallenge(test_context, _eight_names(test_context))
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, '不在编队屏应显式失败而非假装成功'
    assert not fixture_controller.recorded_clicks, (
        f'不在编队屏不应有任何点击:{fixture_controller.recorded_clicks}')
    assert 'TlFhEnterStage' in (result.status or ''), (
        f'失败消息应指向进关操作单元 TlFhEnterStage:{result.status!r}')


def test_full_chain_passes_sub_op_results_through(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """全链:认出编队屏 → 填人(桩)→ 点「最终开始」,编队屏标题行消失 → 战斗(桩)→ 成功。

    第二帧用选关帧表示「编队屏已消失」;战斗桩拿到的名单应是前 4 人/后 4 人两个节点,
    它的返回状态原样成为整个 op 的结果。"""
    _require_screens(test_context, [_TEAM_FRAME, _SELECT_FRAME])
    fixture_controller.set_phases([
        # 编队屏:点「最终开始」→ 编队屏消失
        {'frame': _TEAM_FRAME,
         'exit': ('on_click_in', _TEAM_SCREEN, '按钮-最终开始')},
        {'frame': _SELECT_FRAME},
    ])
    names = _eight_names(test_context)
    calls = _stub_sub_ops(monkeypatch)
    op = _WatchedChallenge(test_context, names)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'全链未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == TlFhBattleOp.STATUS_SUCCESS, (
        f'整个 op 的结果状态应透传战斗 op 的:{result.status!r}')
    assert fixture_controller.phase_idx == 1, (
        f'应推进到编队屏消失后的帧:phase_idx={fixture_controller.phase_idx}')
    assert _clicks_in(fixture_controller, _TEAM_SCREEN, '按钮-最终开始') == 1, (
        f'应恰好点一次「最终开始」:{fixture_controller.recorded_clicks}')
    assert calls['fill'] == 1 and calls['battle'] == 1, (
        f'填人、战斗各应跑一次:{calls}')
    assert calls['battle_teams'] == [names[:4], names[4:]], (
        f'战斗 op 应拿到前 4 人/后 4 人两个节点:{calls["battle_teams"]}')


def test_start_click_capped_when_team_screen_stays(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点了「最终开始」编队屏不走:点到上限就失败,不进战斗,不会无限点下去。"""
    _require_screens(test_context, [_TEAM_FRAME])
    fixture_controller.set_phases([{'frame': _TEAM_FRAME}])
    calls = _stub_sub_ops(monkeypatch)
    op = _WatchedChallenge(test_context, _eight_names(test_context))
    op._init_watchdog()
    result = _run_execute(test_context, op)

    limit = TlForgottenHallChallenge._START_CLICK_LIMIT
    assert not result.success, '编队屏不走应失败而非一直点'
    assert '编队屏没有消失' in (result.status or ''), (
        f'失败消息应说明编队屏没消失:{result.status!r}')
    assert _clicks_in(fixture_controller, _TEAM_SCREEN, '按钮-最终开始') == limit, (
        f'「最终开始」应恰好点到上限 {limit} 次:{fixture_controller.recorded_clicks}')
    assert calls['battle'] == 0, f'没离开编队屏不应进战斗:{calls}'


def test_start_sixth_click_leaving_team_screen_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第 6 次点完「最终开始」编队屏才离开:节点算成功、流向「节点战斗」,
    不再点第 7 次(上限判断若写在到达验证之前,第 6 次的结果就验不到)。"""
    _require_screens(test_context, [_TEAM_FRAME, _SELECT_FRAME])
    limit = TlForgottenHallChallenge._START_CLICK_LIMIT
    fixture_controller.set_phases(
        [{'frame': _TEAM_FRAME,
          'exit': ('on_click_in', _TEAM_SCREEN, '按钮-最终开始')}] * limit
        + [{'frame': _SELECT_FRAME}])
    calls = _stub_sub_ops(monkeypatch)
    op = _WatchedChallenge(test_context, _eight_names(test_context))
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'第 {limit} 次点完编队屏离开应算成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx}')
    assert result.status == TlFhBattleOp.STATUS_SUCCESS, (
        f'成功后应照常流向节点战斗并透传其结果:{result.status!r}')
    assert calls['battle'] == 1, f'编队屏离开后应进战斗:{calls}'
    assert _clicks_in(fixture_controller, _TEAM_SCREEN, '按钮-最终开始') == limit, (
        f'第 {limit} 次点完后不应再点第 {limit + 1} 次:{fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == limit, (
        f'应推进到编队屏离开后的帧:phase_idx={fixture_controller.phase_idx}')


def test_start_not_found_retries_not_counted_as_clicks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """找不到「按钮-最终开始」的重试轮不计入点击计数:重试到节点上限转失败时,
    点击计数仍是 0、一次都没点过,失败状态是「未找到」而不是连点上限的文案。"""
    _require_screens(test_context, [_TEAM_FRAME])
    fixture_controller.set_phases([{'frame': _TEAM_FRAME}])
    calls = _stub_sub_ops(monkeypatch)

    def fake_find_and_click_area(self, screen=None, screen_name=None, area_name=None, **kwargs):
        return self.round_retry(f'未找到 {area_name}', wait=2)

    monkeypatch.setattr(
        TlForgottenHallChallenge, 'round_by_find_and_click_area', fake_find_and_click_area)
    op = _WatchedChallenge(test_context, _eight_names(test_context))
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, '找不到按钮重试到上限应失败'
    assert '未找到' in (result.status or ''), (
        f'失败状态应是重试文案(未找到按钮):{result.status!r}')
    assert '编队屏没有消失' not in (result.status or ''), (
        f'找不到按钮的重试轮不计入点击计数,不应触达连点上限的失败文案:{result.status!r}')
    assert op._start_clicks == 0, (
        f'找不到按钮的重试轮不应计入点击计数:_start_clicks={op._start_clicks}')
    assert not fixture_controller.recorded_clicks, (
        f'找不到按钮不应有任何点击:{fixture_controller.recorded_clicks}')
    assert calls['battle'] == 0, f'没发起挑战不应进战斗:{calls}'


def test_fh_return_to_top_verified(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TlFhTeamFillOp 回顶验证到位:循环快拖并扫页签,相邻两次非空页签相同(钳住)才停;
    到循环上限仍未钳住时显式失败,不静默清除 _need_top。"""
    from one_dragon.base.geometry.point import Point
    from one_dragon.base.operation.operation_round_result import (
        OperationRoundResultEnum,
    )
    from sr_od.application.treasures_lightward.operations import team_list_scroll

    _require_screens(test_context, [_TEAM_FRAME])
    img = test_context.load_screen(*_TEAM_FRAME)

    # 1) 正常回顶:真实存档帧识别页签,相邻两次页签相同即钳住停下
    op = TlFhTeamFillOp(test_context, _eight_names(test_context))
    op._need_top = True
    drags: list[tuple[Point, Point]] = []
    monkeypatch.setattr(op.ctx.controller, 'drag_to',
                        lambda end, start, duration=0.2: drags.append((start, end)))
    monkeypatch.setattr(op.ctx.controller, 'screenshot', lambda: (0.0, img))
    with fast_sleep(op):
        result = op._return_to_top()
    assert result.result == OperationRoundResultEnum.WAIT
    assert len(drags) == team_list_scroll.TOP_DRAG_COUNT * 2, (
        f'页签首轮记录、次轮钳住,应恰好拖 2 轮({team_list_scroll.TOP_DRAG_COUNT * 2} 次):{len(drags)}')
    assert all(s.y < e.y for s, e in drags), (
        '回顶拖动方向错:手指应自上而下')
    assert op._need_top is False, '回顶验证到位后应清除回顶标记'

    # 2) 到循环上限仍不在顶:页签持续变化,返回 FAIL 且保留 _need_top
    op_fail = TlFhTeamFillOp(test_context, _eight_names(test_context))
    op_fail._need_top = True
    drags_fail: list[tuple[Point, Point]] = []
    seq = iter(f'页签{i}' for i in range(team_list_scroll.TOP_MAX_ROUNDS + 2))
    monkeypatch.setattr(op_fail.ctx.controller, 'drag_to',
                        lambda end, start, duration=0.2: drags_fail.append((start, end)))
    monkeypatch.setattr(op_fail.ctx.controller, 'screenshot', lambda: (0.0, img))
    monkeypatch.setattr(team_list_scroll, 'scan_page_sig', lambda ctx, image: next(seq))
    with fast_sleep(op_fail):
        res_fail = op_fail._return_to_top()
    assert res_fail.result == OperationRoundResultEnum.FAIL, (
        f'到循环上限仍未钳住应失败而非静默继续:{res_fail}')
    assert len(drags_fail) == team_list_scroll.TOP_DRAG_COUNT * team_list_scroll.TOP_MAX_ROUNDS
    assert op_fail._need_top is True, '回顶失败不得清除回顶标记'
