"""行槽位填人公共件(RowSlotFillMixin)的刻画测试与连点上限锁(任务 6.4)。

五条锁星启填人做法的测试从 apocalyptic_shadow/test_challenge.py 搬来,断言不改,
宿主仍为 TlAsTeamFillOp——它们是公共件抽取的回归闸(算法现住 operations/row_slot_fill.py)。
另锁公共件「选中目标行」「展开选人列表」两处 6 次连点上限与切行清零
(锁设计约定 `docs/develop/sr_od/application/treasures_lightward/design.md` §9.3)。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    fast_sleep,
)

from one_dragon.base.geometry.point import Point
from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.operation.operation_round_result import (
    OperationRoundResult,
    OperationRoundResultEnum,
)
from sr_od.application.treasures_lightward.obs.tl_team_obs import (
    AnchorCell,
    MemberGuess,
)
from sr_od.application.treasures_lightward.operations.apocalyptic_shadow.team_fill import (
    TlAsTeamFillOp,
)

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
# 公共件「清空防线展开」「选中目标行」「展开选人列表」三处的 6 次连点上限
# 与切行清零(`docs/develop/sr_od/application/treasures_lightward/design.md` §9.3,
# 清空防线排在选行以前):点击后返回的等待不计节点重试预算,列表一直展开不了时
# 点满 6 次转失败、不再点第 7 次;选行/展开恒点第一个空槽。
# --------------------------------------------------------------------------

_AS_ARC_EMPTY_FRAME = ('末日幻影-编队', '编队屏-星启空编')
_AS_ROW_SLOT_AREA = '04-行1槽位1'
_CLICK_LIMIT = 6  #: 设计定的连点上限。故意写死、不从被测代码的常量取:常量被改时上限用例要变红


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


def _refresh_frame(op: TlAsTeamFillOp) -> None:
    """手动驱动节点前刷新 last_screenshot(框架 execute 循环每轮开头做的事)。"""
    op.last_screenshot_time, op.last_screenshot = op.ctx.controller.screenshot()


def _drive_fill_round(op: TlAsTeamFillOp, max_rounds: int) -> list[OperationRoundResult]:
    """手动驱动公共件填充循环:模拟框架节点循环,每轮从函数第一行重入,
    直到 SUCCESS/FAIL 或轮数上限。"""
    results = []
    for _ in range(max_rounds):
        _refresh_frame(op)
        r = op.fill_row_slot_round()
        results.append(r)
        if r.result in (OperationRoundResultEnum.SUCCESS, OperationRoundResultEnum.FAIL):
            break
    return results


@pytest.mark.parametrize(
    ('preset', 'cleared', 'row_selected'),
    [
        ('expand_for_clear', False, False),
        ('select_row', True, False),
        ('expand_list', True, True),
    ],
    ids=['清空防线展开', '选中目标行', '展开选人列表'],
)
def test_row_slot_click_capped_when_list_never_opens(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    preset: str,
    cleared: bool,
    row_selected: bool,
) -> None:
    """列表一直展开不了(帧停在列表收起态):三处点击各点满 6 次转失败、
    不再点第 7 次,失败消息写明点了什么、等的是什么证据。
    「清空防线展开」未清空验证时先点空槽展开列表才能数标记;
    「选中目标行」预置清空已验证后首轮必点一次 + 重试 5 次 = 6 次;
    「展开选人列表」预置行已选中后逐轮点满 6 次。星启空编帧三行全空,
    第一个空槽 = 槽位 1,三处点击都落在「04-行1槽位1」。"""
    _require_screens(test_context, [_AS_ARC_EMPTY_FRAME])
    fixture_controller.set_phases([{'frame': _AS_ARC_EMPTY_FRAME}])
    op = TlAsTeamFillOp(test_context, _ARC_TEAM)
    op._slot_cleared = cleared  # 白盒预置:跳过/进入清空防线,锁定各自的点击处
    if row_selected:
        op._row_selected = True  # 预置行已选中,直接走「展开选人列表」守卫
    with fast_sleep(op):
        results = _drive_fill_round(op, max_rounds=12)

    limit = _CLICK_LIMIT
    last = results[-1]
    assert last.result == OperationRoundResultEnum.FAIL, (
        f'{preset}: 列表展开不了点满 {limit} 次应转失败:'
        f'results={[(str(r.result), r.status) for r in results]}')
    assert f'{limit} 次 行1槽位' in (last.status or ''), (
        f'{preset}: 失败消息应写明点了 {limit} 次什么:{last.status!r}')
    assert '列表-角色列表页签' in (last.status or ''), (
        f'{preset}: 失败消息应写明等的是哪条到达证据:{last.status!r}')
    assert _clicks_in(test_context, fixture_controller,
                      '末日幻影-编队', _AS_ROW_SLOT_AREA) == limit, (
        f'{preset}: 应点满 {limit} 次即停,不再点第 {limit + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    assert len(fixture_controller.recorded_clicks) == limit, (
        f'{preset}: 不应点别处:{fixture_controller.recorded_clicks}')


def test_advance_row_resets_both_click_counts(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """切行清零:_advance_row 切到下一行时,「选中目标行」「展开选人列表」
    两处连点计数都清零(新行各获新一轮 6 次预算)。"""
    op = TlAsTeamFillOp(test_context, _ARC_TEAM)
    op._select_row_clicks = 3
    op._expand_clicks = 5
    monkeypatch.setattr(op, '_click_area_center', lambda screen_name, area_name: None)
    with fast_sleep(op):
        op._advance_row(1)
    assert op._select_row_clicks == 0, '切行应清零「选中目标行」计数'
    assert op._expand_clicks == 0, '切行应清零「展开选人列表」计数'
    assert op._row_idx == 1 and not op._row_selected, '切行后游标进下一行、行选中复位'


def test_fill_round_no_click_when_row_full(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """目标行四槽全有人(与已验证清空矛盾 = 标记漏读态):不点任何槽
    (点有人的槽 = 移出队伍,实机证实),转重读,受节点重试上限封顶。
    预置清空已验证,锁的是空槽判定这一段;锚行数据打桩给一行四人。"""
    from one_dragon.base.operation.operation_round_result import (
        OperationRoundResultEnum,
    )
    from sr_od.application.treasures_lightward.obs.tl_team_common import NodeInfo
    from sr_od.application.treasures_lightward.operations import row_slot_fill

    fixture_controller.set_phases([{'frame': _AS_ARC_EMPTY_FRAME}])
    op = TlAsTeamFillOp(test_context, _ARC_TEAM)
    op._slot_cleared = True
    full = MemberGuess('花火', True, [('花火', 0.9)])
    monkeypatch.setattr(
        row_slot_fill, 'read_team_nodes',
        lambda ctx, image, screen_name=None: [
            NodeInfo(node_idx=i, weaknesses=[], members=[full] * 4)
            for i in (1, 2, 3)])
    with fast_sleep(op):
        results = _drive_fill_round(op, max_rounds=4)

    assert fixture_controller.recorded_clicks == [], (
        f'四槽全有人不应点击(移除风险):{fixture_controller.recorded_clicks}')
    assert all(r.result == OperationRoundResultEnum.RETRY for r in results), (
        f'四槽全有人应逐轮重读不转成功/失败:{[(str(r.result), r.status) for r in results]}')


_AS_ARC_FULL_FRAME = ('末日幻影-编队', '编队屏-星启满编')
_AS_TRASH_AREA = '04-垃圾桶'


def test_clear_guard_precedes_row_select(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """清空防线前置锁:未清空验证、列表展开、画面有「队伍N」标记时,这一轮
    只重按垃圾桶,没有任何点击落在槽位区域上(点有人的槽 = 移出队伍,实机
    证实)——防线若挪回行选中之后,这一轮会先点槽位,本用例红。
    星启满编帧真识别:列表展开、12 个队伍标记、行1四槽全有人。"""
    _require_screens(test_context, [_AS_ARC_FULL_FRAME])
    fixture_controller.set_phases([{'frame': _AS_ARC_FULL_FRAME}])
    op = TlAsTeamFillOp(test_context, _ARC_TEAM)
    with fast_sleep(op):
        results = _drive_fill_round(op, max_rounds=1)

    trash_rect = test_context.screen_loader.get_area(
        '末日幻影-编队', _AS_TRASH_AREA).rect
    slot_rect = test_context.screen_loader.get_area(
        '末日幻影-编队', _AS_ROW_SLOT_AREA).rect
    clicks = fixture_controller.recorded_clicks
    assert len(results) == 1 and results[0].result == OperationRoundResultEnum.RETRY, (
        f'未清空应重按垃圾桶返回重试:{[(str(r.result), r.status) for r in results]}')
    assert '编队未清空' in (results[0].status or ''), (
        f'重试消息应写明编队未清空:{results[0].status!r}')
    assert len(clicks) == 1, f'这一轮应只点一次垃圾桶:{clicks}'
    assert trash_rect.x1 <= clicks[0].x <= trash_rect.x2 and (
        trash_rect.y1 <= clicks[0].y <= trash_rect.y2), (
        f'这一轮的点击应落在垃圾桶:{clicks}')
    assert not any(
        slot_rect.x1 <= p.x <= slot_rect.x2 and slot_rect.y1 <= p.y <= slot_rect.y2
        for p in clicks), f'清空验证前不得点槽位:{clicks}'
