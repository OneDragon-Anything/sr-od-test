"""TlFhBattleOp 流程测试(fixture 剧本,不连真游戏;开战子 op 打桩)。

锁设计约定(见 src/sr_od/application/treasures_lightward/operations/forgotten_hall/battle.py 类 docstring):
- 星启模式(三个节点)每个节点打完先出节点结算页:从结算页起跑不空等,点一次「按钮-前往节点二」,
  到了节点画面待命态就接着打下一个节点(待命态上不再点结算页的按钮);
- 「前往节点二」是带到达验证的点击:点了待命态一直不出现时,点到上限就失败,不会无限点下去;
  第 6 次点完待命态出现算到达,不再点第 7 次(带到达验证的点击在验证不过时是等待,
  不计节点重试预算,封顶要节点自己设);
- 最后一个节点打完的最终结算页(只有「重新挑战」「返回忘却之庭」):点一次「按钮-返回忘却之庭」
  回到选关屏算成功,全程没有点击落进「按钮-重新挑战」「按钮-退出」的矩形;
  「返回忘却之庭」同样是带到达验证的点击(到达证据 = 选关屏 FH_TITLE,点过一次以后才认),
  连点上限 6 次;认出结算页标题但两个按钮都不认识时,有限次重试后失败,零点击;
- 三个战斗操作单元(忘却之庭/末日幻影/虚构叙事)都设了操作单元级超时。

开战子 op StartFightForElite 要操作真游戏画面,这里换成桩:记下它拿到的队伍,
返回失败让本 op 在「接着打下一个节点」这一步收尾——失败消息「节点 N 开战失败」
只有走进开战分支才会发出,拿它当「到了待命态并开打」的证据。
"""
from __future__ import annotations

import cv2
import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.treasures_lightward.operations.apocalyptic_shadow.battle import (
    _BATTLE_TIMEOUT_SECONDS as _AS_BATTLE_TIMEOUT_SECONDS,
)
from sr_od.application.treasures_lightward.operations.apocalyptic_shadow.battle import (
    TlAsBattleOp,
)
from sr_od.application.treasures_lightward.operations.forgotten_hall.battle import (
    _BATTLE_TIMEOUT_SECONDS as _FH_BATTLE_TIMEOUT_SECONDS,
)
from sr_od.application.treasures_lightward.operations.forgotten_hall.battle import (
    _NEXT_NODE_CLICK_LIMIT,
    TlFhBattleOp,
)
from sr_od.application.treasures_lightward.operations.pure_fiction.battle import (
    _BATTLE_TIMEOUT_SECONDS as _PF_BATTLE_TIMEOUT_SECONDS,
)
from sr_od.application.treasures_lightward.operations.pure_fiction.battle import (
    TlPfBattleOp,
)
from sr_od.operations.battle.start_fight_for_elite import StartFightForElite

_RESULT_SCREEN = '末日幻影-节点结算'
_SELECT_SCREEN = '逐光捡金'
_NEXT_NODE_AREA = '按钮-前往节点二'
_FINAL_BACK_AREA = '按钮-返回忘却之庭'
# 混沌回忆星启模式节点一打完的结算页(实机现场帧)
_FH_ARC_RESULT_FRAME = (_RESULT_SCREEN, '节点结算-混沌回忆星启节点一')
# 末日幻影节点一打完的结算页:和混沌回忆的星启结算页是同一画面、同一组区域
_AS_RESULT_FRAME = (_RESULT_SCREEN, '节点结算-退出按钮')
# 混沌回忆星启三个节点打完的最终结算页(实机现场帧;按钮只有「重新挑战」「返回忘却之庭」)
_FINAL_RESULT_FRAME = (_RESULT_SCREEN, '最终结算-混沌回忆星启')
# 最终结算页点「返回忘却之庭」以后的到达帧:逐光捡金选关屏(FH_TITLE 命中)
_SELECT_FRAME = (_SELECT_SCREEN, '选关屏-物竞天择-水晶带最右')
_STANDBY_FRAME = ('忘却之庭-节点画面', '待命态')
# 造出来的「不认识的结算页」:最终结算页帧涂掉两个按钮后的画面(测试内注入,不落盘)
_UNKNOWN_RESULT_FRAME = (_RESULT_SCREEN, '造图-结算页无按钮')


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


def test_final_page_clicks_back_to_select(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """从最终结算页起跑:点一次「返回忘却之庭」→ 到选关屏 → 成功。

    锁头等大事「别点错按钮」:全程唯一一次点击落在「按钮-返回忘却之庭」的建档矩形里,
    没有任何点击落进「按钮-重新挑战」「按钮-退出」的矩形(最终结算页上「重新挑战」
    在左、「返回忘却之庭」在右,点错左键会重开一局)。"""
    _require_screens(test_context, [_FINAL_RESULT_FRAME, _SELECT_FRAME])
    fixture_controller.set_phases([
        # 最终结算页:点「返回忘却之庭」→ 选关屏
        {'frame': _FINAL_RESULT_FRAME,
         'exit': ('on_click_in', _RESULT_SCREEN, _FINAL_BACK_AREA)},
        {'frame': _SELECT_FRAME},
    ])
    teams = _stub_start_fight(monkeypatch)
    op = _WatchedBattle(test_context, _two_node_names(test_context))
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'点「返回忘却之庭」到选关屏应成功,status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    # 走到收尾节点「点击返回忘却之庭」就是「节点循环 →(挑战成功)→」这条唯一入边的证据,
    # 收尾节点返回的是无状态的成功,op 结果的 status 为 None 是既有形态,不另锁字面值
    assert fixture_controller.phase_idx == 1, (
        f'应推进到选关屏帧:phase_idx={fixture_controller.phase_idx}')
    assert len(fixture_controller.recorded_clicks) == _clicks_in(
        fixture_controller, _RESULT_SCREEN, _FINAL_BACK_AREA) == 1, (
        f'全程应只点一次「返回忘却之庭」、且落在它的建档区域里:{fixture_controller.recorded_clicks}')
    assert _clicks_in(fixture_controller, _RESULT_SCREEN, '按钮-重新挑战') == 0, (
        f'不应点「重新挑战」:{fixture_controller.recorded_clicks}')
    assert _clicks_in(fixture_controller, _RESULT_SCREEN, '按钮-退出') == 0, (
        f'不应点「退出」:{fixture_controller.recorded_clicks}')
    assert teams == [], f'最终结算页不应开战:{teams}'


def test_final_back_click_limit_and_sixth_attempt(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """锁最终结算页「返回忘却之庭」的连点上限(上限 6 是设计值,不取自被测代码常量):
    1) 画面一直停在最终结算页:点满 6 次转失败、不再点第 7 次,且没点过「重新挑战」「退出」;
    2) 第 6 次点完切到选关屏:算到达成功,不再点第 7 次。"""
    _require_screens(test_context, [_FINAL_RESULT_FRAME, _SELECT_FRAME])
    limit = 6

    # 1) 一直停在最终结算页 → 点满上限转失败
    fixture_controller.set_phases([{'frame': _FINAL_RESULT_FRAME}])
    teams_fail = _stub_start_fight(monkeypatch)
    op_fail = _WatchedBattle(test_context, _two_node_names(test_context))
    op_fail._init_watchdog()
    res_fail = _run_execute(test_context, op_fail)
    fail_clicks = _clicks_in(fixture_controller, _RESULT_SCREEN, _FINAL_BACK_AREA)
    assert not res_fail.success, '选关屏不出现应转失败而非一直点'
    assert f'点了 {limit} 次 {_FINAL_BACK_AREA}' in (res_fail.status or ''), (
        f'失败消息应写明点了什么、等的是什么:{res_fail.status!r}')
    assert fail_clicks == limit, (
        f'应点满 {limit} 次即停,实际={fail_clicks}:{fixture_controller.recorded_clicks}')
    assert _clicks_in(fixture_controller, _RESULT_SCREEN, '按钮-重新挑战') == 0, (
        f'不应点「重新挑战」:{fixture_controller.recorded_clicks}')
    assert _clicks_in(fixture_controller, _RESULT_SCREEN, '按钮-退出') == 0, (
        f'不应点「退出」:{fixture_controller.recorded_clicks}')
    assert teams_fail == [], f'没到选关屏不应开战:{teams_fail}'

    # 2) 第 6 次点完切到选关屏 → 到达算成功,不再点第 7 次
    fixture_controller.set_phases(
        [{'frame': _FINAL_RESULT_FRAME,
          'exit': ('on_click_in', _RESULT_SCREEN, _FINAL_BACK_AREA)}] * limit
        + [{'frame': _SELECT_FRAME}])
    teams_ok = _stub_start_fight(monkeypatch)
    op_ok = _WatchedBattle(test_context, _two_node_names(test_context))
    op_ok._init_watchdog()
    res_ok = _run_execute(test_context, op_ok)
    ok_clicks = _clicks_in(fixture_controller, _RESULT_SCREEN, _FINAL_BACK_AREA)
    assert res_ok.success, (
        f'第 {limit} 次点完到达选关屏算成功,实际 status={res_ok.status!r}')
    assert ok_clicks == limit, (
        f'第 {limit} 次点完后不应再点,实际点了 {ok_clicks} 次:{fixture_controller.recorded_clicks}')
    assert teams_ok == [], f'到达选关屏不应开战:{teams_ok}'


def test_unknown_result_page_fails_without_clicking(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """不认识的结算页(标题认得、两个按钮都不认识):有限次重试后失败,零点击。

    造图 = 最终结算页帧涂掉两个按钮的矩形(测试内注入,不落盘);
    零点击锁的是「不点这一页上的任何东西」。"""
    _require_screens(test_context, [_FINAL_RESULT_FRAME])
    real_load = test_context.load_screen
    base = real_load(*_FINAL_RESULT_FRAME)
    painted = _paint_out_buttons(base)

    def fake_load_screen(screen_name: str, state: str) -> MatLike:
        if (screen_name, state) == _UNKNOWN_RESULT_FRAME:
            return painted
        return real_load(screen_name, state)

    monkeypatch.setattr(test_context, 'load_screen', fake_load_screen)
    fixture_controller.set_phases([{'frame': _UNKNOWN_RESULT_FRAME}])
    teams = _stub_start_fight(monkeypatch)
    op = _WatchedBattle(test_context, _two_node_names(test_context))
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, '按钮全不认识的结算页应转失败而非一直等'
    assert '结算页上没找到认识的按钮' in (result.status or ''), (
        f'失败消息应写明结算页上没找到认识的按钮:{result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'不认识的结算页上不应有任何点击:{fixture_controller.recorded_clicks}')
    assert teams == [], f'不应开战:{teams}'


def test_battle_ops_timeout_seconds(test_context: SrTestContext) -> None:
    """三个战斗操作单元都设了操作单元级超时,等于各自模块常量;4200 秒是设计值,
    写死在这里(常量被改松时用例要红)。"""
    fh = TlFhBattleOp(test_context, _two_node_names(test_context))
    as_op = TlAsBattleOp(test_context)
    pf = TlPfBattleOp(test_context)
    assert fh.timeout_seconds == _FH_BATTLE_TIMEOUT_SECONDS == 4200, (
        f'忘却之庭战斗操作单元的超时应为 4200 秒:{fh.timeout_seconds!r}')
    assert as_op.timeout_seconds == _AS_BATTLE_TIMEOUT_SECONDS == 4200, (
        f'末日幻影战斗操作单元的超时应为 4200 秒:{as_op.timeout_seconds!r}')
    assert pf.timeout_seconds == _PF_BATTLE_TIMEOUT_SECONDS == 4200, (
        f'虚构叙事战斗操作单元的超时应为 4200 秒:{pf.timeout_seconds!r}')


def _paint_out_buttons(base: MatLike) -> MatLike:
    """把最终结算页帧上两个按钮的矩形涂成背景色,得到「不认识的结算页」造图。

    按钮带是深色面板,采样色取「退出」按钮左侧的背景像素;涂掉
    「重新挑战」[528,875,1060,985] 和「返回忘却之庭」[1109,875,1395,985] 两块,
    标题「挑战结束」仍在,按钮识别全部落空。"""
    frame = base.copy()
    color = frame[930, 480].tolist()
    for x1, y1, x2, y2 in ((528, 875, 1060, 985), (1109, 875, 1395, 985)):
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, -1)
    return frame
