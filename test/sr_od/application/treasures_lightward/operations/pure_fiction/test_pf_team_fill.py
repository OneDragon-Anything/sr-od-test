"""TlPfTeamFillOp 填人搜索的回顶验证与原页重读刻画测试(任务 5.13)。

实机两次误报「列表到底未找到」各锁一条(锁设计约定
`docs/develop/sr_od/application/treasures_lightward/design.md` §9.3、§9.4):
- 回顶 = 固定快拖 3 次不验证:放好靠下角色往回翻只到第 3 行,第 1 行的目标往下找不到
  → 现在共用 team_list_scroll.return_to_top,连续两回探拖没带进新名字才算到顶,
  没到顶继续探拖,到回数上限显式失败、不静默清除回顶标记;
- 每页只读一帧:贴画面上缘的卡单帧读不出(同帧同行其余卡读出来了)就往下翻,
  目标页落在身后 → 现在首见页先原页换帧重读,两帧都读不到才翻页;
  空识别帧重读不翻页、连续多帧为空显式失败,都不空转。
存档帧 screens/虚构叙事-编队/角色列表展开.webp 提供真实列表读数(顶部 5 行 20 卡),
缺失跳过;换帧重读用该帧的真实读数构造:第一帧去掉目标卡、第二帧补上。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.geometry.point import Point
from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.operation.operation_round_result import (
    OperationRoundResultEnum,
)
from sr_od.application.treasures_lightward.obs.tl_team_common import (
    AnchorCell,
    MemberGuess,
)
from sr_od.application.treasures_lightward.operations import (
    team_list_scroll,
)
from sr_od.application.treasures_lightward.operations.pure_fiction import (
    team_fill as pf_team_fill,
)
from sr_od.application.treasures_lightward.operations.pure_fiction.team_fill import (
    TlPfTeamFillOp,
)

_LIST_FRAME = ('虚构叙事-编队', '角色列表展开')


def _mk_cell(x: int, y: int, guess: MemberGuess) -> AnchorCell:
    """测试格:头像区 90x95(真实验标几何),中心即点击中心。"""
    return AnchorCell(
        center=Point(x, y), guess=guess,
        rect=Rect(x - 45, y - 47, x + 45, y + 48))


def _mk_op(test_context: SrTestContext) -> TlPfTeamFillOp:
    """用账号前 8 个角色构造 op(名单只要求真实存在,不依赖具体是谁)。"""
    names = [c.cn for c in test_context.character_service.characters[:8]]
    return TlPfTeamFillOp(test_context, names)


def _require_frame(test_context: SrTestContext) -> None:
    if not test_context.has_screen(*_LIST_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_LIST_FRAME[0]}/{_LIST_FRAME[1]}.webp')


def test_return_to_top_verified_probes(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """回顶验证到位:探拖到连续两回没带进新名字才停,停后清除回顶标记。"""
    _require_frame(test_context)
    img = test_context.load_screen(*_LIST_FRAME)
    op = _mk_op(test_context)
    op._need_top = True
    drags: list[tuple[Point, Point]] = []
    monkeypatch.setattr(op.ctx.controller, 'drag_to',
                        lambda end, start, duration=0.2: drags.append((start, end)))
    monkeypatch.setattr(op.ctx.controller, 'screenshot', lambda: (0.0, img))
    with fast_sleep(op):
        result = op._return_to_top()

    assert result.result == OperationRoundResultEnum.WAIT, f'应回顶成功:{result}'
    assert len(drags) == team_list_scroll.TOP_DRAG_COUNT * 2, (
        f'存档帧本就在顶部:首轮记录 + 次轮钳住,应恰好拖 '
        f'{team_list_scroll.TOP_DRAG_COUNT * 2} 次:{len(drags)}')
    assert all(s.y < e.y for s, e in drags), (
        f'回顶拖动方向错:手指应自上而下:{drags}')
    assert op._need_top is False, '回顶验证到位后应清除回顶标记'


def test_return_to_top_capped_fails(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """到探拖回数上限仍未验证到顶:显式失败,不静默成功,回顶标记保留。"""
    _require_frame(test_context)
    img = test_context.load_screen(*_LIST_FRAME)
    op = _mk_op(test_context)
    op._need_top = True
    drags: list[tuple[Point, Point]] = []
    seq = iter(f'页签{i}' for i in range(team_list_scroll.TOP_MAX_ROUNDS + 2))
    monkeypatch.setattr(op.ctx.controller, 'drag_to',
                        lambda end, start, duration=0.2: drags.append((start, end)))
    monkeypatch.setattr(op.ctx.controller, 'screenshot', lambda: (0.0, img))
    monkeypatch.setattr(team_list_scroll, 'scan_page_sig', lambda ctx, image: next(seq))
    with fast_sleep(op):
        result = op._return_to_top()

    assert result.result == OperationRoundResultEnum.FAIL, (
        f'到回数上限仍未到顶应失败而非静默继续:{result}')
    assert '回列表顶部未验证到位' in (result.status or ''), (
        f'失败消息应写明回顶没验证到位:{result.status!r}')
    assert len(drags) == (team_list_scroll.TOP_DRAG_COUNT
                          * team_list_scroll.TOP_MAX_ROUNDS), (
        f'应拖满上限回数即停:{len(drags)}')
    assert op._need_top is True, '回顶失败不得清除回顶标记'


def _patch_read(monkeypatch: pytest.MonkeyPatch, op: TlPfTeamFillOp,
                frames_cells: list[list[AnchorCell]]) -> list[int]:
    """把列表读卡换成按次序出场的剧本,返回每次出场时已读次数的记录。"""
    reads: list[int] = []

    def fake_read(ctx, image) -> list[AnchorCell]:
        reads.append(len(reads) + 1)
        return frames_cells[min(len(reads) - 1, len(frames_cells) - 1)]

    monkeypatch.setattr(pf_team_fill, 'read_character_cells_by_level', fake_read)
    return reads


def _prime_search_state(op: TlPfTeamFillOp) -> None:
    """跳过行选中与回顶守卫,直接进「逐页找目标」段(行成员恒空 = 未落位)。"""
    op._need_top = False
    op._need_row_select = False
    op._row_idx = 0
    op._char_idx = 0


def test_edge_card_found_on_second_frame(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """锁「边缘的卡第一帧没读出 → 换帧重读后读出」:第一帧缺目标卡时先原页重读,
    不翻页;第二帧读出后直接点中。变异检查:去掉重读(单帧判定直接翻页)本用例变红。"""
    op = _mk_op(test_context)
    target = op.teams[0][0]
    other_name = op.teams[0][1]
    hit = _mk_cell(101, 246, MemberGuess(target, True, [(target, 0.9)]))
    other = _mk_cell(503, 246, MemberGuess(other_name, True, [(other_name, 0.9)]))
    monkeypatch.setattr(pf_team_fill, 'read_team_nodes',
                        lambda ctx, image, screen_name=None: [])
    reads = _patch_read(monkeypatch, op, [[other], [other, hit]])
    clicks: list[Point] = []
    drags: list[tuple[Point, Point]] = []
    monkeypatch.setattr(op.ctx.controller, 'click',
                        lambda point, press_time=0.1: clicks.append(point))
    monkeypatch.setattr(op.ctx.controller, 'drag_to',
                        lambda end, start, duration=0.2: drags.append((start, end)))
    _prime_search_state(op)

    with fast_sleep(op):
        first = op._fill_loop()
        result = op._fill_loop()

    assert '本页重读' in (first.status or ''), f'首帧无目标应先原页重读:{first.status!r}'
    assert result.result == OperationRoundResultEnum.WAIT, f'应推进到点卡:{result}'
    assert f'点击 {target}' in (result.status or ''), f'第二帧应点中目标:{result.status!r}'
    assert clicks == [hit.center], f'应恰好点一次目标卡:{clicks}'
    assert drags == [], f'第一帧没读出的卡应换帧重读,不该先翻页:{drags}'
    assert reads == [1, 2], f'应恰好读两帧(首帧 + 重读帧):{reads}'


def test_page_down_only_after_two_frames_miss(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """锁「两次都读不到才算这一页没有」:连续两帧都没目标才翻页,翻页前恰好读两帧。
    变异检查:去掉重读(单帧判定就翻页)本用例变红。"""
    op = _mk_op(test_context)
    other_name = op.teams[0][1]
    other = _mk_cell(503, 246, MemberGuess(other_name, True, [(other_name, 0.9)]))
    monkeypatch.setattr(pf_team_fill, 'read_team_nodes',
                        lambda ctx, image, screen_name=None: [])
    reads = _patch_read(monkeypatch, op, [[other]])
    clicks: list[Point] = []
    drags: list[tuple[Point, Point]] = []
    monkeypatch.setattr(op.ctx.controller, 'click',
                        lambda point, press_time=0.1: clicks.append(point))
    monkeypatch.setattr(op.ctx.controller, 'drag_to',
                        lambda end, start, duration=0.2: drags.append((start, end)))
    _prime_search_state(op)

    with fast_sleep(op):
        first = op._fill_loop()
        second = op._fill_loop()

    assert '本页重读' in (first.status or ''), f'首帧无目标应先原页重读:{first.status!r}'
    assert '向下翻页' in (second.status or ''), f'重读帧仍无目标才翻页:{second.status!r}'
    assert clicks == [], f'两帧都没读出不应点击:{clicks}'
    assert len(drags) == 1, f'两帧都没读出才翻一次页:{drags}'
    assert len(reads) == 2, f'翻页前应恰好读两帧:{reads}'


def test_empty_reads_fail_after_cap(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """连续多帧空识别(展开态异常)显式失败,不无限重读空转、也不翻页。"""
    op = _mk_op(test_context)
    monkeypatch.setattr(pf_team_fill, 'read_team_nodes',
                        lambda ctx, image, screen_name=None: [])
    reads = _patch_read(monkeypatch, op, [[]])
    drags: list[tuple[Point, Point]] = []
    monkeypatch.setattr(op.ctx.controller, 'drag_to',
                        lambda end, start, duration=0.2: drags.append((start, end)))
    _prime_search_state(op)

    with fast_sleep(op):
        result = None
        for _ in range(4):
            result = op._fill_loop()

    assert result.result == OperationRoundResultEnum.FAIL, (
        f'连续空识别应显式失败而非一直重读:{result}')
    assert '列表连续多帧识别为空' in (result.status or ''), (
        f'失败消息应写明空识别:{result.status!r}')
    assert drags == [], f'空识别帧不应翻页:{drags}'
    assert len(reads) == 4, f'重读到上限即停:{reads}'


def test_empty_reads_reset_on_progress(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """空识别计数是「连续」口径:先空 3 帧,恢复一帧(点卡命中),再空 1 帧,
    不得触发「列表连续多帧识别为空」(点卡命中/落位回验的
    轮次没清零会把计数变成累计)。变异检查:还原成累计口径时本用例变红。"""
    op = _mk_op(test_context)
    target = op.teams[0][0]
    hit = _mk_cell(101, 246, MemberGuess(target, True, [(target, 0.9)]))
    monkeypatch.setattr(pf_team_fill, 'read_team_nodes',
                        lambda ctx, image, screen_name=None: [])
    reads = _patch_read(monkeypatch, op, [[], [], [], [hit], []])
    clicks: list[Point] = []
    drags: list[tuple[Point, Point]] = []
    monkeypatch.setattr(op.ctx.controller, 'click',
                        lambda point, press_time=0.1: clicks.append(point))
    monkeypatch.setattr(op.ctx.controller, 'drag_to',
                        lambda end, start, duration=0.2: drags.append((start, end)))
    _prime_search_state(op)

    statuses: list[str] = []
    with fast_sleep(op):
        result = None
        for _ in range(5):
            result = op._fill_loop()
            statuses.append(f'{result.result.name}:{result.status!r}')

    assert result.result == OperationRoundResultEnum.WAIT, (
        f'恢复后再遇单帧空识别应重读而非失败:{statuses}')
    assert '列表连续多帧识别为空' not in ''.join(statuses), (
        f'恢复帧应清零连续计数,不该累计触发失败:{statuses}')
    assert '点击' in statuses[3], f'第 4 轮应点中目标(恢复帧):{statuses}'
    assert clicks == [hit.center], f'恢复帧应恰好点一次目标卡:{clicks}'
    assert drags == [], f'恢复帧不该触发翻页:{drags}'
    assert len(reads) == 5, f'五轮应恰好读五帧(3 空 + 恢复 + 1 空):{reads}'
    assert op._empty_reads == 1, (
        f'恢复后再遇 1 帧空识别,连续计数应为 1:{op._empty_reads}')
