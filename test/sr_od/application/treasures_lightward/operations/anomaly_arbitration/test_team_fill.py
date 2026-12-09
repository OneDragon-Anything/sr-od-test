"""TlAaFillKnightTeams 的构造校验、节点图与流程测试(任务 6.5)。

锁设计约定(details/anomaly-arbitration.md §5.2、details/three-modes-blockers.md §9 第 17 行):
- 构造三校验:人数不是 12 / 名单重复 / 未知角色名,均抛 ValueError;
- 节点图:切换角色列表 → 清空编队 → 填充循环,每个节点一条唯一的成功边;
- 流程:「未填人」帧起跑(页签已在「角色列表」),一键清空的点击落进
  「按钮-清空编队」,选第一行的点击落进「行1槽位头像-1」;
- 上限:页签切不过去(停在「预设编队」态)点满 6 次转失败、不再点第 7 次;
  第 6 次点完切到「角色列表」算成功。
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

from one_dragon.base.operation.operation_edge import OperationEdge
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from sr_od.application.treasures_lightward.operations.anomaly_arbitration.team_fill import (
    TlAaFillKnightTeams,
)

_AA_TEAM_SCREEN = '异相仲裁-编队'
_TEAM_FRAME = (_AA_TEAM_SCREEN, '未填人')
_PRESET_FRAME = (_AA_TEAM_SCREEN, '预设编队')
_CLICK_LIMIT = 6  #: 设计定的连点上限。故意写死、不从被测代码的常量取:常量被改时上限用例要变红
_STUB_FILL_STATUS = '桩:填充循环'  #: 填充桩的返回状态:它一出现就说明流程走到了「填充循环」

_AA_TEAM = ['海瑟音', '波提欧', '花火', '灵砂',
            '姬子•启行', '瓦尔特', '知更鸟', '丹恒•腾荒',
            '千冶•刃', '风堇', '长夜月', '椒丘']


def _default_edges(edges: list[OperationEdge], from_cn: str) -> list[OperationEdge]:
    """某节点的全部成功态无 status 出边(default 流转边)。"""
    return [e for e in edges
            if e.node_from.cn == from_cn and e.success and e.status is None]


def test_validate_team_names(test_context: SrTestContext) -> None:
    """构造三校验:人数不是 12、名单重复、未知角色名,均抛 ValueError。"""
    with pytest.raises(ValueError, match='12 人'):
        TlAaFillKnightTeams(test_context, _AA_TEAM[:11])
    with pytest.raises(ValueError, match='互不相同'):
        TlAaFillKnightTeams(test_context, _AA_TEAM[:11] + [_AA_TEAM[0]])
    with pytest.raises(ValueError, match='未知角色名'):
        TlAaFillKnightTeams(test_context, _AA_TEAM[:11] + ['不存在的角色'])


def test_node_graph_chain_unique(test_context: SrTestContext) -> None:
    """三节点链各自唯一:切换角色列表 → 清空编队 → 填充循环;
    起始节点在位,每个节点恰一条 default 成功出边。"""
    op = TlAaFillKnightTeams(test_context, _AA_TEAM)
    start, _, edges = op._analyse_node_annotations()
    assert start is not None and start.cn == '切换角色列表', f'起始节点应为切换角色列表:{start}'
    chain = [('切换角色列表', '清空编队'), ('清空编队', '填充循环')]
    for from_cn, to_cn in chain:
        d_edges = _default_edges(edges, from_cn)
        assert len(d_edges) == 1 and d_edges[0].node_to.cn == to_cn, (
            f'{from_cn} 应唯一流向 {to_cn}:{[e.node_to.cn for e in d_edges]}')


class _WatchedFill(WatchdogOperationMixin, TlAaFillKnightTeams):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx, team_names: list[str]) -> None:
        TlAaFillKnightTeams.__init__(self, ctx, team_names)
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


def _run_execute(test_context: SrTestContext, op: object) -> object:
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


def _clicks_in(
    test_context: SrTestContext, ctrl: FixtureController,
    screen_name: str, area_name: str,
) -> int:
    """记录过的点击里,落在指定 area 内的次数。"""
    rect = test_context.screen_loader.get_area(screen_name, area_name).rect
    return sum(
        1 for pt in ctrl.recorded_clicks
        if rect.x1 <= pt.x <= rect.x2 and rect.y1 <= pt.y <= rect.y2
    )


def _stub_fill_round(monkeypatch: pytest.MonkeyPatch) -> list[OperationRoundResult]:
    """把填充循环换成桩:记下每轮的返回并直接失败——「填充循环」没有失败出边,
    整个 op 就在这里停住(选人落位的细枝末节归公共件自己的测试)。"""
    rounds: list[OperationRoundResult] = []

    def fake_fill(self) -> OperationRoundResult:
        r = self.round_fail(_STUB_FILL_STATUS)
        rounds.append(r)
        return r

    monkeypatch.setattr(TlAaFillKnightTeams, 'fill_row_slot_round', fake_fill)
    return rounds


def _stub_diag_shot(monkeypatch: pytest.MonkeyPatch, op: TlAaFillKnightTeams) -> None:
    """逐页取证截图不落盘(测试零真实副作用:不往项目目录写文件)。"""
    monkeypatch.setattr(op, '_diag_shot', lambda tag: None)


def test_fill_flow_clicks_trash_and_first_slot(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """流程:「未填人」帧起跑(页签已在「角色列表」,切换节点零点击通过)→
    一键清空的点击落进「按钮-清空编队」→ 填充循环选第一行的点击落进
    「行1槽位头像-1」。找卡翻页照存档帧真跑,列表没有名单里的角色时
    以「列表到底未找到」收场(终局不是本用例的关注点)。"""
    _require_screens(test_context, [_TEAM_FRAME])
    fixture_controller.set_phases([{'frame': _TEAM_FRAME}])
    op = _WatchedFill(test_context, _AA_TEAM)
    _stub_diag_shot(monkeypatch, op)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert _clicks_in(test_context, fixture_controller,
                      _AA_TEAM_SCREEN, '按钮-清空编队') >= 1, (
        f'一键清空应点进「按钮-清空编队」:{fixture_controller.recorded_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _AA_TEAM_SCREEN, '行1槽位头像-1') >= 1, (
        f'选第一行应点进「行1槽位头像-1」:{fixture_controller.recorded_clicks}')
    trash_rect = test_context.screen_loader.get_area(_AA_TEAM_SCREEN, '按钮-清空编队').rect
    assert trash_rect.x1 <= fixture_controller.recorded_clicks[0].x <= trash_rect.x2 and (
        trash_rect.y1 <= fixture_controller.recorded_clicks[0].y <= trash_rect.y2), (
        f'第一次点击应是清空(流程先清空后选人):{fixture_controller.recorded_clicks}')
    assert op._current_node.cn == '填充循环', (
        f'流程应推进到填充循环:{op._current_node.cn}')
    assert not result.success, (
        f'名单角色不在列表,填充循环以找不到收场(非零点击假成功):{result.status!r}')


def test_tab_click_capped_when_tab_stays(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """页签切不过去(画面一直停在「预设编队」选中态):点满 6 次转失败、
    不再点第 7 次;失败消息写明点了什么。认页签与找按钮照存档帧真识别。"""
    _require_screens(test_context, [_PRESET_FRAME])
    fixture_controller.set_phases([{'frame': _PRESET_FRAME}])
    reached_fill = _stub_fill_round(monkeypatch)
    op = _WatchedFill(test_context, _AA_TEAM)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    limit = _CLICK_LIMIT
    assert not result.success, (
        f'页签切不过去应转失败,实际 success=True status={result.status!r}')
    assert f'{limit} 次 tab-角色列表' in (result.status or ''), (
        f'失败消息应写明点了 {limit} 次哪个按钮:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller,
                      _AA_TEAM_SCREEN, 'tab-角色列表') == limit, (
        f'应点满 {limit} 次即停,不再点第 {limit + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    assert len(fixture_controller.recorded_clicks) == limit, (
        f'不应点别处:{fixture_controller.recorded_clicks}')
    assert reached_fill == [], f'没切到「角色列表」不应进填充循环:{reached_fill}'


def test_tab_sixth_click_switches_through(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第 6 次点完「tab-角色列表」才切到「角色列表」态:切换节点算成功、
    流向清空编队,不再点第 7 次(上限判断若写在到达验证之前,第 6 次的
    结果就验不到)。清空编队随后被点到,流程止于填充循环桩。"""
    _require_screens(test_context, [_PRESET_FRAME, _TEAM_FRAME])
    limit = _CLICK_LIMIT
    fixture_controller.set_phases(
        [{'frame': _PRESET_FRAME,
          'exit': ('on_click_in', _AA_TEAM_SCREEN, 'tab-角色列表')}] * limit
        + [{'frame': _TEAM_FRAME}])
    reached_fill = _stub_fill_round(monkeypatch)
    op = _WatchedFill(test_context, _AA_TEAM)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert op._current_node.cn == '填充循环', (
        f'第 {limit} 次点完切过去,应经清空编队推进到填充循环:'
        f'{op._current_node.cn} status={result.status!r}')
    assert reached_fill, '填充循环桩应被调用(流程走通到填充循环)'
    assert _clicks_in(test_context, fixture_controller,
                      _AA_TEAM_SCREEN, 'tab-角色列表') == limit, (
        f'第 {limit} 次点完后不应再点第 {limit + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _AA_TEAM_SCREEN, '按钮-清空编队') >= 1, (
        f'切换成功后应点一键清空:{fixture_controller.recorded_clicks}')
