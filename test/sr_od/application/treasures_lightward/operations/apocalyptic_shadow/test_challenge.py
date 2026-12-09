"""TlApocalypticShadowChallengeOp 节点图守卫测试(不跑流程,锁流转约定)。

锁设计约定(见 src/sr_od/application/treasures_lightward/operations/apocalyptic_shadow/challenge.py 节点图):
- 主 op 为组合 op:编队选人(TlAsTeamFillOp)/ 终焉公理装配(TlAsAxiomEquipOp) /
  战斗推进(TlAsBattleOp)为可独立 run_operation 的子 op,主 op 节点组合它们;
- 入口多态:进入编队屏的三种返回(成功/BANNER_UP/BATTLE_ONGOING)各有一条
  唯一出边,分别流向 编队选人 / 战斗推进 / 战斗推进;
- 首领信息页:入口认出它返回 BOSS_INFO 流向「首领信息翻页」,翻页节点到编队屏
  才成功流向「编队选人」;两个翻页按钮是带到达验证的点击,各设连点上限;
- 前往挑战的成功出边必须存在(到达简报/节点画面后由战斗推进接手);
- 同 (from, status) 的重复边会被框架后注册覆盖(实机故障:default 边被
  战斗循环的冗余边覆盖,入口成功直跳战斗循环,跳过清队/填队/装配)。

背景:实机跑 op 卡「编队屏上战斗进行中」空转,根因即节点图重复边,
本文件防回归。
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

from one_dragon.base.geometry.point import Point
from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.operation.operation_edge import OperationEdge
from one_dragon.base.operation.operation_round_result import (
    OperationRoundResult,
    OperationRoundResultEnum,
)
from sr_od.application.treasures_lightward.obs.tl_team_obs import (
    AnchorCell,
    MemberGuess,
)
from sr_od.application.treasures_lightward.operations.apocalyptic_shadow.challenge import (
    TlApocalypticShadowChallengeOp,
    TlAsTeamFillOp,
)

_TEAM = ['姬子•启行', '瓦尔特', '知更鸟', '丹恒•腾荒',
         '黄泉', '卡芙卡', '黑天鹅', '灵砂']


def _default_edges(edges: list[OperationEdge], from_cn: str) -> list[OperationEdge]:
    """某节点的全部成功态无 status 出边(default 流转边)。"""
    return [e for e in edges
            if e.node_from.cn == from_cn and e.success and e.status is None]


def _status_edge(edges: list[OperationEdge], from_cn: str, status: str) -> OperationEdge | None:
    """某节点指定 status 的出边(唯一性由调用方断言)。"""
    hits = [e for e in edges
            if e.node_from.cn == from_cn and e.success and e.status == status]
    return hits[0] if hits else None


def test_node_graph_default_edges_unique(test_context: SrTestContext) -> None:
    """default 出边每节点至多一条:重复边会被后注册覆盖(实机故障形态)。"""
    op = TlApocalypticShadowChallengeOp(test_context, _TEAM)
    _, _, edges = op._analyse_node_annotations()
    for from_cn in ('进入编队屏', '编队选人', '终焉公理装配', '前往挑战'):
        d_edges = _default_edges(edges, from_cn)
        assert len(d_edges) <= 1, (
            f'节点「{from_cn}」存在 {len(d_edges)} 条 default 出边,'
            f'后注册者会静默覆盖前者(实机故障形态):'
            f'{[e.node_to.cn for e in d_edges]}')


def test_node_graph_entry_dispatch(test_context: SrTestContext) -> None:
    """入口三态分流:成功→编队选人,BANNER_UP→战斗推进,BATTLE_ONGOING→战斗推进。"""
    op = TlApocalypticShadowChallengeOp(test_context, _TEAM)
    _, _, edges = op._analyse_node_annotations()

    d_edges = _default_edges(edges, '进入编队屏')
    assert len(d_edges) == 1 and d_edges[0].node_to.cn == '编队选人', (
        f'入口成功应唯一流向编队选人:{[e.node_to.cn for e in d_edges]}')

    banner = _status_edge(edges, '进入编队屏', 'BANNER_UP')
    assert banner is not None and banner.node_to.cn == '战斗推进', (
        f'BANNER_UP 应流向战斗推进:{banner and banner.node_to.cn}')

    ongoing = _status_edge(edges, '进入编队屏', 'BATTLE_ONGOING')
    assert ongoing is not None and ongoing.node_to.cn == '战斗推进', (
        f'BATTLE_ONGOING 应流向战斗推进:{ongoing and ongoing.node_to.cn}')


def test_node_graph_start_to_battle(test_context: SrTestContext) -> None:
    """前往挑战成功后必须接战斗推进(缺边 = _start 成功即 op 终止)。"""
    op = TlApocalypticShadowChallengeOp(test_context, _TEAM)
    _, _, edges = op._analyse_node_annotations()
    chain = [('编队选人', '终焉公理装配'), ('终焉公理装配', '前往挑战'),
             ('前往挑战', '战斗推进')]
    for from_cn, to_cn in chain:
        d_edges = _default_edges(edges, from_cn)
        assert len(d_edges) == 1 and d_edges[0].node_to.cn == to_cn, (
            f'{from_cn} 应唯一流向 {to_cn}:{[e.node_to.cn for e in d_edges]}')


def test_sub_ops_independent_start(test_context: SrTestContext) -> None:
    """三个子 op 可独立构造(start 节点在位):选人/装配/战斗推进。"""
    from sr_od.application.treasures_lightward.operations.apocalyptic_shadow.challenge import (
        TlAsAxiomEquipOp,
        TlAsBattleOp,
        TlAsTeamFillOp,
    )
    fill = TlAsTeamFillOp(test_context, _TEAM)
    equip = TlAsAxiomEquipOp(test_context, (1, 1))
    battle = TlAsBattleOp(test_context)
    for op in (fill, equip, battle):
        assert op._analyse_node_annotations()[0] is not None, (
            f'{type(op).__name__} 缺 start 节点')


# --------------------------------------------------------------------------
# 星启填人单卡判定(约定锁,机制出处 = tl_as_challenge 星启交互注释块):
# 列表卡点击是加/移开关——点已入队角色的卡会把人移出队伍,所以找卡绝不点击
# 带「队伍N」标记的卡;落位复验只认被点那张卡上的标记(与翻页无关)。
# --------------------------------------------------------------------------

_ARC_TEAM = ['海瑟音', '波提欧', '花火', '灵砂',
             '姬子•启行', '瓦尔特', '知更鸟', '丹恒•腾荒',
             '千冶•刃', '风堇', '长夜月', '椒丘']


def _mk_cell(x: int, y: int, guess: MemberGuess) -> AnchorCell:
    """测试格:头像区 90x95(真实验标几何),中心即点击中心。"""
    return AnchorCell(
        center=Point(x, y), guess=guess,
        rect=Rect(x - 45, y - 47, x + 45, y + 48))


def test_arc_fill_skips_badged_cell(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """批量点卡不点带标记的卡:列表卡点击是加/移开关,点已入队卡 = 拆队。"""
    op = TlAsTeamFillOp(test_context, _ARC_TEAM)
    op._need_top = False
    op._char_idx = 2  # 行 1 目标 = [花火, 灵砂]
    badged = _mk_cell(300, 300, MemberGuess('花火', True, [('花火', 0.9)]))
    unbadged = _mk_cell(600, 300, MemberGuess(None, False, [('花火', 0.8)]))
    clicks: list[Point] = []
    paged: list[str] = []
    monkeypatch.setattr(op, '_team_tag_boxes', lambda image: [badged.rect.center])
    monkeypatch.setattr(op.ctx.controller, 'click',
                        lambda point, press_time=0.1: clicks.append(point))
    monkeypatch.setattr(op, '_page_down',
                        lambda cells, target, row_no: paged.append(target))
    with fast_sleep(op):
        result = op._arc_fill_round(None, [badged, unbadged], 1)
    assert result.result == OperationRoundResultEnum.WAIT
    assert clicks == [unbadged.center], f'点了带标记的卡:{clicks}'
    assert op._char_idx == 3, '点完花火应推进到灵砂'


def test_arc_fill_only_badged_skips_cursor(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """队首目标只剩带标记命中 = 已入队(重复生效的点击),跳过游标不点。"""
    op = TlAsTeamFillOp(test_context, _ARC_TEAM)
    op._need_top = False
    op._char_idx = 2
    badged = _mk_cell(300, 300, MemberGuess('花火', True, [('花火', 0.9)]))
    clicks: list[Point] = []
    paged: list[str] = []
    monkeypatch.setattr(op, '_team_tag_boxes', lambda image: [badged.rect.center])
    monkeypatch.setattr(op.ctx.controller, 'click',
                        lambda point, press_time=0.1: clicks.append(point))
    monkeypatch.setattr(op, '_page_down',
                        lambda cells, target, row_no: paged.append(target))
    with fast_sleep(op):
        op._arc_fill_round(None, [badged], 1)
        op._arc_fill_round(None, [badged], 1)
    assert clicks == [], '点了带标记的卡(拆队行为)'
    assert op._char_idx == 3, '队首已带标记应跳过游标'
    assert paged == ['灵砂'], '跳过后应继续找下一目标'


def test_arc_batch_clicks_in_row_order(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """整页批量点卡必须按队伍顺序(列表卡点击落进选中行首个空槽,
    跳名点击会错槽):页面出现顺序与队伍顺序无关。"""
    op = TlAsTeamFillOp(test_context, _ARC_TEAM)
    op._need_top = False
    # 页面位置:波提欧在上、海瑟音在下(与队伍顺序相反)
    bo = _mk_cell(300, 200, MemberGuess('波提欧', True, [('波提欧', 0.9)]))
    hai = _mk_cell(300, 400, MemberGuess('海瑟音', True, [('海瑟音', 0.9)]))
    clicks: list[Point] = []
    monkeypatch.setattr(op, '_team_tag_boxes', lambda image: [])
    monkeypatch.setattr(op.ctx.controller, 'click',
                        lambda point, press_time=0.1: clicks.append(point))
    with fast_sleep(op):
        result = op._arc_fill_round(None, [bo, hai], 1)
    assert result.result == OperationRoundResultEnum.WAIT
    assert clicks == [hai.center, bo.center], f'点击顺序错:{clicks}'
    assert op._char_idx == 2, '应推进两个目标'
    assert op._need_top, '点完应回顶继续'


def test_arc_prefix_break_missing_head(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """队首目标不在本页时,后面的目标再可见也不点(保槽位顺序),转翻页。"""
    op = TlAsTeamFillOp(test_context, _ARC_TEAM)
    op._need_top = False
    bo = _mk_cell(300, 200, MemberGuess('波提欧', True, [('波提欧', 0.9)]))
    clicks: list[Point] = []
    paged: list[str] = []
    monkeypatch.setattr(op, '_team_tag_boxes', lambda image: [])
    monkeypatch.setattr(op.ctx.controller, 'click',
                        lambda point, press_time=0.1: clicks.append(point))
    monkeypatch.setattr(op, '_page_down',
                        lambda cells, target, row_no: paged.append(target))
    with fast_sleep(op):
        # 首见页先重扫一轮(多帧合并语义),第二帧仍无目标才翻页
        op._arc_fill_round(None, [bo], 1)
        op._arc_fill_round(None, [bo], 1)
    assert clicks == [], '队首缺席时不得点后续目标'
    assert paged == ['海瑟音'], '应翻页找队首'


def test_arc_return_to_top_fixed_drags(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """回顶验证到位:循环快拖并扫页签,相邻两次非空页签相同(钳住)才停;
    到循环上限仍未钳住时显式失败,不静默清除 _need_top。"""
    from sr_od.application.treasures_lightward.operations import team_list_scroll

    frame = ('忘却之庭-编队', '编队屏-角色列表')
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    img = test_context.load_screen(*frame)

    # 1) 正常回顶:真实存档帧识别页签,相邻两次页签相同即钳住停下
    op = TlAsTeamFillOp(test_context, _ARC_TEAM)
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
        '回顶拖动方向错:手指应自上而下(上滑=向后翻页,反写会冲向列表尾)')
    assert op._need_top is False, '回顶验证到位后应清除回顶标记'

    # 2) 到循环上限仍不在顶:页签持续变化,不静默成功,返回 FAIL 且保留 _need_top
    op_fail = TlAsTeamFillOp(test_context, _ARC_TEAM)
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


# --------------------------------------------------------------------------
# 首领信息页翻页(出处 = challenge.py「首领信息翻页」节点,
# docs/game/screens/末日幻影-首领信息.md):两个翻页按钮是带到达验证的点击,各设连点上限。
# --------------------------------------------------------------------------

_BOSS_INFO_SCREEN = '末日幻影-首领信息'
_TEAM_SCREEN = '末日幻影-编队'
_BOSS_INFO_FRAME_1 = ('末日幻影-首领信息', '节点一')
_BOSS_INFO_FRAME_2 = ('末日幻影-首领信息', '节点二')
_AS_TEAM_FRAME = ('末日幻影-编队', '默认')
_CLICK_LIMIT = 6  #: 设计定的连点上限。故意写死、不从被测代码的常量取:常量被改时上限用例要变红
_FILL_STUB_STATUS = '桩:编队选人'  #: 填人桩的返回状态:它一出现就说明流程走到了「编队选人」


class _WatchedChallenge(WatchdogOperationMixin, TlApocalypticShadowChallengeOp):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。

    走真实构造函数,构造后关掉「检测游戏窗口」前置链。"""

    watchdog_max_rounds: int = 40

    def __init__(self, ctx, team_names: list[str]) -> None:
        TlApocalypticShadowChallengeOp.__init__(self, ctx, team_names)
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


def _stub_fill_op(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """把填人子 op 换成桩:记下它被调用时剧本走到第几帧,并返回失败——「编队选人」
    没有失败边,整个 op 就在这里停住(到了编队屏以后的填人、装配、战斗不在这些用例的范围)。"""
    reached: list[int] = []

    def fake_fill(self) -> OperationResult:
        reached.append(self.ctx.controller.phase_idx)
        return OperationResult(False, _FILL_STUB_STATUS)

    monkeypatch.setattr(TlAsTeamFillOp, 'execute', fake_fill)
    return reached


def _stub_screen_check(
    monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController, phases: list[dict],
) -> None:
    """认画面打桩(不跑真识别):按剧本当前帧的画面名返回,这个画面名不在传进来的列表里
    就返回 None(与框架认不出画面时一致)。"""

    def _fake_check_screen(self, screen=None, screen_name_list=None, crop_first=False):
        current = phases[ctrl.phase_idx]['frame'][0]
        if screen_name_list is not None and current in screen_name_list:
            return current
        return None

    monkeypatch.setattr(TlApocalypticShadowChallengeOp, 'check_and_update_current_screen',
                        _fake_check_screen)


def _stub_screen_check_sequence(monkeypatch: pytest.MonkeyPatch, answers: list) -> None:
    """认画面打桩:按调用顺序逐个返回 answers,用完以后一直返回最后一个。
    入口节点每轮调一次认画面,翻页节点每轮调两次(先认编队屏,再认首领信息页)。"""

    def _fake_check_screen(self, screen=None, screen_name_list=None, crop_first=False):
        return answers.pop(0) if len(answers) > 1 else answers[0]

    monkeypatch.setattr(TlApocalypticShadowChallengeOp, 'check_and_update_current_screen',
                        _fake_check_screen)


def test_node_graph_boss_info_status_edge(test_context: SrTestContext) -> None:
    """入口认出首领信息页返回的 BOSS_INFO:状态边唯一,流向「首领信息翻页」。
    缺边 = 入口以 BOSS_INFO 静默成功结束,翻页节点永远不执行。"""
    op = TlApocalypticShadowChallengeOp(test_context, _TEAM)
    _, _, edges = op._analyse_node_annotations()
    boss_edges = [e for e in edges
                  if e.node_from.cn == '进入编队屏' and e.success and e.status == 'BOSS_INFO']
    assert len(boss_edges) == 1, (
        f'入口的 BOSS_INFO 状态边应唯一:{[e.node_to.cn for e in boss_edges]}')
    assert boss_edges[0].node_to.cn == '首领信息翻页', (
        f'BOSS_INFO 应流向首领信息翻页:{boss_edges[0].node_to.cn}')


def test_node_graph_boss_info_turn_success_edge(test_context: SrTestContext) -> None:
    """「首领信息翻页」的成功边唯一,流向「编队选人」。
    缺边 = 翻到编队屏即 op 成功结束,跳过填人和装配。"""
    op = TlApocalypticShadowChallengeOp(test_context, _TEAM)
    _, _, edges = op._analyse_node_annotations()
    turn_edges = [e for e in edges
                  if e.node_from.cn == '首领信息翻页' and e.success]
    assert len(turn_edges) == 1, (
        f'首领信息翻页的成功边应唯一:{[e.node_to.cn for e in turn_edges]}')
    assert turn_edges[0].node_to.cn == '编队选人', (
        f'首领信息翻页应流向编队选人:{turn_edges[0].node_to.cn}')


def test_boss_info_pages_turn_to_team_screen(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """首领信息页全链:节点一帧起跑,入口返回 BOSS_INFO → 点「按钮-下一步」 →
    节点二帧点「按钮-前往编队」 → 编队屏帧,翻页节点才成功流向「编队选人」。
    点「下一步」只翻页,不能提前算节点成功:填人桩要到编队屏帧(第 3 帧)才被调用。
    认画面打桩;翻页按钮照存档帧真识别。"""
    _require_screens(test_context, [_BOSS_INFO_FRAME_1, _BOSS_INFO_FRAME_2, _AS_TEAM_FRAME])
    phases = [
        # 节点一页:点「下一步」 → 节点二页
        {'frame': _BOSS_INFO_FRAME_1,
         'exit': ('on_click_in', _BOSS_INFO_SCREEN, '按钮-下一步')},
        # 节点二页:点「前往编队」 → 编队屏
        {'frame': _BOSS_INFO_FRAME_2,
         'exit': ('on_click_in', _BOSS_INFO_SCREEN, '按钮-前往编队')},
        {'frame': _AS_TEAM_FRAME},
    ]
    fixture_controller.set_phases(phases)
    reached = _stub_fill_op(monkeypatch)
    _stub_screen_check(monkeypatch, fixture_controller, phases)
    op = _WatchedChallenge(test_context, _TEAM)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert reached == [2], (
        f'点「下一步」只翻页,不应提前算节点成功;翻页节点要到编队屏帧才成功流向编队选人:'
        f'reached={reached} status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    # 两个按钮的区域是同一个矩形,click_hit_area 分不出点的是哪一个。剧本前两帧都以
    # 「点在这个矩形里」为推进条件:恰好两次点击、推得到编队屏帧 = 两次都落在区域里
    assert len(fixture_controller.recorded_clicks) == 2, (
        f'应恰好点两次翻页按钮:{fixture_controller.recorded_clicks}')
    assert fixture_controller.click_hit_area(_BOSS_INFO_SCREEN, '按钮-下一步'), (
        f'翻页点击缺失:{fixture_controller.recorded_clicks}')


@pytest.mark.parametrize(
    ('frame', 'area_name'),
    [
        (_BOSS_INFO_FRAME_1, '按钮-下一步'),
        (_BOSS_INFO_FRAME_2, '按钮-前往编队'),
    ],
    ids=['下一步', '前往编队'],
)
def test_boss_info_click_capped_when_page_stays(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    frame: tuple[str, str],
    area_name: str,
) -> None:
    """点了翻页按钮页面不动(「下一步」停在带下一步的页;「前往编队」编队屏没出现):
    点满 6 次就失败,不再点第 7 次,也不进「编队选人」;失败消息写明点了什么、等的是什么。
    本用例的认画面和找按钮都不打桩。首领信息页和编队屏左上都有「末日幻影」标题行,
    到达证据靠「标题-编队行」区分;首领信息页若被当成编队屏,零点击就算到达,这里会红。"""
    _require_screens(test_context, [frame])
    fixture_controller.set_phases([{'frame': frame}])
    reached = _stub_fill_op(monkeypatch)
    op = _WatchedChallenge(test_context, _TEAM)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    limit = _CLICK_LIMIT
    assert not result.success, (
        f'{area_name}: 页面不动应转失败,实际 success=True status={result.status!r}')
    assert f'{limit} 次 {area_name}' in (result.status or ''), (
        f'{area_name}: 失败消息应写明点了几次哪个按钮:{result.status!r}')
    assert '标题-编队行' in (result.status or ''), (
        f'{area_name}: 失败消息应写明等的是哪条到达证据:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller, _BOSS_INFO_SCREEN, area_name) == limit, (
        f'{area_name}: 应点满 {limit} 次即停,不再点第 {limit + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    assert len(fixture_controller.recorded_clicks) == limit, (
        f'{area_name}: 不应点别处:{fixture_controller.recorded_clicks}')
    assert reached == [], f'{area_name}: 没到编队屏不应进编队选人:reached={reached}'


def test_boss_info_sixth_to_team_click_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第 6 次点完「按钮-前往编队」编队屏才出现:翻页节点算成功、流向「编队选人」,
    不再点第 7 次(上限判断若写在到达验证之前,第 6 次的结果就验不到)。"""
    _require_screens(test_context, [_BOSS_INFO_FRAME_2, _AS_TEAM_FRAME])
    limit = _CLICK_LIMIT
    fixture_controller.set_phases(
        [{'frame': _BOSS_INFO_FRAME_2,
          'exit': ('on_click_in', _BOSS_INFO_SCREEN, '按钮-前往编队')}] * limit
        + [{'frame': _AS_TEAM_FRAME}])
    reached = _stub_fill_op(monkeypatch)
    op = _WatchedChallenge(test_context, _TEAM)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert reached == [limit], (
        f'第 {limit} 次点完到编队屏,翻页节点应算成功并流向编队选人:reached={reached} '
        f'status={result.status!r} phase_idx={fixture_controller.phase_idx}')
    assert len(fixture_controller.recorded_clicks) == limit, (
        f'第 {limit} 次点完后不应再点第 {limit + 1} 次:{fixture_controller.recorded_clicks}')


@pytest.mark.parametrize('unrecognized', [None, '末日幻影-选关'], ids=['认不出', '别的画面'])
def test_boss_info_no_click_when_page_not_recognized(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    unrecognized: str | None,
) -> None:
    """翻页节点认不出「末日幻影-首领信息」(认画面返回 None 或别的画面)时一下都不点:
    重试到上限转失败,停在翻页节点,不进「编队选人」。
    锁的是「找按钮以前先认出首领信息页」:编队屏右下的「前往挑战」落在「按钮-前往编队」
    同一个矩形里,不先认画面会误当成「前往编队」点下去,点了就是发起挑战。
    剧本停在节点一帧:入口那一次认出首领信息页(进得了翻页节点),之后认画面一直认不出。
    这一帧上「按钮-下一步」照存档帧真识别是找得到的,所以没有这一步认画面就会去点。"""
    _require_screens(test_context, [_BOSS_INFO_FRAME_1])
    fixture_controller.set_phases([{'frame': _BOSS_INFO_FRAME_1}])
    reached = _stub_fill_op(monkeypatch)
    _stub_screen_check_sequence(monkeypatch, ['末日幻影-首领信息', unrecognized])
    op = _WatchedChallenge(test_context, _TEAM)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert op._current_node.cn == '首领信息翻页', (
        f'应停在翻页节点(入口已认出首领信息页):{op._current_node.cn}')
    assert not fixture_controller.recorded_clicks, (
        f'认不出首领信息页不应点击:{fixture_controller.recorded_clicks}')
    assert not result.success and reached == [], (
        f'认不出首领信息页应重试到上限转失败、不进编队选人:'
        f'status={result.status!r} reached={reached}')


# --------------------------------------------------------------------------
# 限时通关勋章页(出处 = challenge.py「返回选关」节点,
# docs/game/screens/末日幻影-限时通关勋章.md):星启模式首次通关后,战斗推进
# 点「返回末日幻影」时游戏先弹这一页盖在最终结算页上;返回选关节点先认出它、
# 点面板外空白关掉(三步统一写法,连点上限写死于用例),再走等返回按钮的原逻辑。
# --------------------------------------------------------------------------

_MEDAL_SCREEN = '末日幻影-限时通关勋章'
_RESULT_SCREEN = '末日幻影-节点结算'
_MEDAL_FRAME = ('末日幻影-限时通关勋章', '默认')
_AS_RESULT_FRAME = ('末日幻影-节点结算', '最终结算')
_AS_SELECT_FRAME = ('末日幻影-选关', '默认')
_MEDAL_CLOSE_LIMIT = 6  #: 设计定的连点上限。故意写死、不从被测代码的常量取:常量被改时上限用例要变红


def _refresh_frame(op: TlApocalypticShadowChallengeOp) -> None:
    """手动驱动节点前刷新 last_screenshot(框架 execute 循环每轮开头做的事)。"""
    op.last_screenshot_time, op.last_screenshot = op.ctx.controller.screenshot()


def _drive_click_back(
    op: TlApocalypticShadowChallengeOp, max_rounds: int,
) -> list[OperationRoundResult]:
    """手动驱动「返回选关」节点:模拟框架节点循环,每轮从函数第一行重入,
    直到 SUCCESS/FAIL 或轮数上限。"""
    results = []
    for _ in range(max_rounds):
        _refresh_frame(op)
        r = op._click_back()
        results.append(r)
        if r.result in (OperationRoundResultEnum.SUCCESS, OperationRoundResultEnum.FAIL):
            break
    return results


def test_medal_page_closed_before_back_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """最终结算页上叠着勋章页 → 先点面板外空白关掉勋章页 → 勋章页消失后才点
    「按钮-返回末日幻影」 → 到选关屏算成功。
    剧本:勋章页帧(点进空白区推进) → 最终结算页帧(点进返回按钮推进) → 选关屏帧。
    找区域和点击后识别照存档帧真跑,不打桩。"""
    _require_screens(test_context, [_MEDAL_FRAME, _AS_RESULT_FRAME, _AS_SELECT_FRAME])
    fixture_controller.set_phases([
        {'frame': _MEDAL_FRAME,
         'exit': ('on_click_in', _MEDAL_SCREEN, '区域-面板外空白点击')},
        {'frame': _AS_RESULT_FRAME,
         'exit': ('on_click_in', _RESULT_SCREEN, '按钮-返回末日幻影')},
        {'frame': _AS_SELECT_FRAME},
    ])
    op = _WatchedChallenge(test_context, _TEAM)
    with fast_sleep(op):
        results = _drive_click_back(op, max_rounds=10)

    medal_rect = test_context.screen_loader.get_area(
        _MEDAL_SCREEN, '区域-面板外空白点击').rect
    back_rect = test_context.screen_loader.get_area(
        _RESULT_SCREEN, '按钮-返回末日幻影').rect
    clicks = fixture_controller.recorded_clicks

    last = results[-1]
    assert last.result == OperationRoundResultEnum.SUCCESS, (
        f'关掉勋章页、点返回按钮后应到选关屏成功:'
        f'results={[(str(r.result), r.status) for r in results]}')
    assert last.status == TlApocalypticShadowChallengeOp.STATUS_SUCCESS, (
        f'成功状态应为挑战成功:{last.status!r}')
    assert len(clicks) == 2, (
        f'应恰好两次点击(先关勋章页、再点返回按钮):{clicks}')
    assert medal_rect.x1 <= clicks[0].x <= medal_rect.x2 and (
        medal_rect.y1 <= clicks[0].y <= medal_rect.y2), (
        f'第 1 次点击应落在勋章页面板外空白区:{clicks}')
    assert back_rect.x1 <= clicks[1].x <= back_rect.x2 and (
        back_rect.y1 <= clicks[1].y <= back_rect.y2), (
        f'第 2 次点击才应落在「按钮-返回末日幻影」:{clicks}')


def test_medal_page_close_capped_when_page_stays(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """勋章页一直在(点空白没关掉):点满 6 次就失败,不再点第 7 次;
    失败消息写明点了什么、等的是什么证据(勋章页的识别标志消失)。"""
    _require_screens(test_context, [_MEDAL_FRAME])
    fixture_controller.set_phases([{'frame': _MEDAL_FRAME}])
    op = _WatchedChallenge(test_context, _TEAM)
    with fast_sleep(op):
        results = _drive_click_back(op, max_rounds=12)

    limit = _MEDAL_CLOSE_LIMIT
    last = results[-1]
    assert last.result == OperationRoundResultEnum.FAIL, (
        f'页面不动点满 {limit} 次应转失败:'
        f'results={[(str(r.result), r.status) for r in results]}')
    assert f'{limit} 次 区域-面板外空白点击' in (last.status or ''), (
        f'失败消息应写明点了 {limit} 次什么:{last.status!r}')
    assert '文本-获得限时通关勋章' in (last.status or ''), (
        f'失败消息应写明等的是哪条到达证据:{last.status!r}')
    assert _clicks_in(test_context, fixture_controller,
                      _MEDAL_SCREEN, '区域-面板外空白点击') == limit, (
        f'应点满 {limit} 次即停,不再点第 {limit + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    assert len(fixture_controller.recorded_clicks) == limit, (
        f'不应点别处:{fixture_controller.recorded_clicks}')
