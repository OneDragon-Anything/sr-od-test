"""逐光捡金编队屏左栏角色列表「回到列表顶部」的判定测试(剧本,不连真游戏)。

被测实现 = operations/team_list_scroll.py 的 return_to_top。忘却之庭(TlFhTeamFillOp)和
末日幻影(TlAsTeamFillOp)两个配队操作单元共用它,各自包一层 _return_to_top;两种玩法参数化各跑一遍。

锁的约定:
- 先看后拖:进函数先读一帧(不拖),之后每回探拖(连拖几下)之后读一帧;
- 连续 2 回探拖之后读到的名字都在之前见过的集合里 = 到顶;
- 顶缘回弹把下面几行推出识别区造成的少读(名字变少、再变多)不算「还在动」,不能因此判失败;
- 每回探拖都带进新名字 = 没到顶:到探拖上限报失败、不清除回顶标记,不静默当成到顶;
- 整帧读不到卡(空读)不算到顶的证据。
"""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

import pytest
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.operation.operation_round_result import OperationRoundResultEnum
from sr_od.application.treasures_lightward.operations import team_list_scroll
from sr_od.application.treasures_lightward.operations.apocalyptic_shadow.team_fill import (
    TlAsTeamFillOp,
)
from sr_od.application.treasures_lightward.operations.forgotten_hall.team_fill import (
    TlFhTeamFillOp,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext

    from sr_od.operations.sr_operation import SrOperation


def _page(first: int, count: int) -> str:
    """一页的页签名:从 first 起 count 个互不重复的角色名。"""
    return '|'.join(f'角色{i:03d}' for i in range(first, first + count))


# 列表顶部那一页读全时的 20 个名字,和顶缘回弹把下面几行推出识别区以后的少读(只剩前 12 个、前 16 个)
_TOP_FULL: str = _page(1, 20)
_TOP_SHORT: str = _page(1, 12)
_TOP_MID: str = _page(1, 16)


def _fh_op(ctx: SrTestContext) -> TlFhTeamFillOp:
    return TlFhTeamFillOp(ctx, [c.cn for c in ctx.character_service.characters[:8]])


def _as_op(ctx: SrTestContext) -> TlAsTeamFillOp:
    return TlAsTeamFillOp(ctx, [c.cn for c in ctx.character_service.characters[:8]])


_BOTH_OPS: list[pytest.ParameterSet] = [
    pytest.param(_fh_op, id='forgotten_hall'),
    pytest.param(_as_op, id='apocalyptic_shadow'),
]


def _run_return_to_top(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    make_op: Callable[[SrTestContext], SrOperation],
    reads: list[str],
) -> tuple[object, SrOperation, int, list[str]]:
    """按剧本给每一帧的页签名,跑一次 _return_to_top。

    Returns:
        (节点返回结果, 操作单元实例, 拖拽次数, 剧本里没读到的页签名)。
    """
    op = make_op(test_context)
    op._need_top = True  # noqa: SLF001 - 被测的回顶标记就是私有属性
    drags: list[object] = []
    script = list(reads)

    def fake_scan(ctx, image) -> str:
        assert script, '剧本的页签名不够读:实现读帧的次数比剧本多'
        return script.pop(0)

    monkeypatch.setattr(op.ctx.controller, 'drag_to',
                        lambda end, start=None, duration=0.5: drags.append(start))
    monkeypatch.setattr(op.ctx.controller, 'screenshot', lambda *args, **kwargs: (0.0, None))
    monkeypatch.setattr(team_list_scroll, 'scan_page_sig', fake_scan)
    with fast_sleep(op):
        result = op._return_to_top()  # noqa: SLF001 - 直接测节点方法,不走整条流程
    return result, op, len(drags), script


@pytest.mark.parametrize('make_op', _BOTH_OPS)
@pytest.mark.parametrize(
    ('reads', 'probes'),
    [
        # 进来时在顶页读全;两回探拖之后读到的都是被回弹推出识别区的少读(前 12 个、前 16 个)
        pytest.param([_TOP_FULL, _TOP_SHORT, _TOP_MID, _TOP_FULL, _TOP_SHORT, _TOP_FULL],
                     team_list_scroll.TOP_QUIET_PROBES, id='full_then_under_read'),
        # 进来时列表已被上一次回顶弹开(只读得到前 12 个),第一回探拖后读全(多出 8 个之前没见过的名字),
        # 之后 12 个和 20 个交替;按「相邻两帧页签相同」判会一直不相等
        pytest.param([_TOP_SHORT, _TOP_FULL, _TOP_SHORT, _TOP_FULL, _TOP_SHORT, _TOP_FULL],
                     team_list_scroll.TOP_QUIET_PROBES + 1, id='enter_short'),
    ],
)
def test_top_edge_bounce_under_read_still_passes(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    make_op: Callable[[SrTestContext], SrOperation],
    reads: list[str],
    probes: int,
) -> None:
    """到顶以后回弹造成的少读(名字变少再变多)不应导致失败:名字都是顶部那一页见过的,就判到顶。"""
    result, op, drag_count, unread = _run_return_to_top(test_context, monkeypatch, make_op, reads)

    assert result.result == OperationRoundResultEnum.WAIT, (
        f'已在顶部、只是回弹少读,应判到顶:{result.status!r}')
    assert op._need_top is False, '判到顶后应清除回顶标记'
    assert drag_count == probes * team_list_scroll.TOP_DRAG_COUNT, (
        f'确认到顶应恰好探拖 {probes} 回:{drag_count} 次拖拽')
    # 先看后拖:首读不拖,之后每回探拖只读一帧
    assert len(unread) == len(reads) - probes - 1, (
        f'读帧次数应是 首读 1 帧 + 每回探拖 1 帧;剧本剩 {len(unread)} 项')


@pytest.mark.parametrize('make_op', _BOTH_OPS)
def test_one_ineffective_probe_is_not_proof_of_top(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    make_op: Callable[[SrTestContext], SrOperation],
) -> None:
    """一回探拖没滚动(读到的和进来时一模一样)不能判到顶:列表可能卡在中部、拖拽没被受理。

    剧本:进来时停在列表中部,第一回探拖后读到的还是那一页;第二回探拖才滚到顶,带进整页新名字;
    之后在顶缘少读一帧、再读全。应到连续第 2 回没带进新名字才判到顶。"""
    mid_page = _page(31, 20)
    reads = [mid_page, mid_page, _TOP_FULL, _TOP_SHORT, _TOP_FULL]
    probes = team_list_scroll.TOP_QUIET_PROBES + 2
    result, op, drag_count, _unread = _run_return_to_top(test_context, monkeypatch, make_op, reads)

    assert result.result == OperationRoundResultEnum.WAIT, (
        f'最后确实到了顶,应判到顶:{result.status!r}')
    assert op._need_top is False
    assert drag_count == probes * team_list_scroll.TOP_DRAG_COUNT, (
        f'第一回探拖没滚动不算数,应探拖 {probes} 回才判到顶:{drag_count} 次拖拽')


@pytest.mark.parametrize('make_op', _BOTH_OPS)
@pytest.mark.parametrize(
    'reads',
    [
        # 每回探拖都从上面带进一整页新名字:一直在往上走,没到顶
        pytest.param([_page(1 + 30 * i, 20) for i in range(team_list_scroll.TOP_MAX_ROUNDS + 1)],
                     id='new_names_every_probe'),
        # 整帧读不到卡(列表没收起或没展开):什么也证明不了
        pytest.param([''] * (team_list_scroll.TOP_MAX_ROUNDS + 1), id='empty_reads'),
    ],
)
def test_not_at_top_fails_at_probe_limit(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    make_op: Callable[[SrTestContext], SrOperation],
    reads: list[str],
) -> None:
    """没到顶(每回探拖都带进新名字)到探拖上限必须报失败:不静默当成到顶,不清除回顶标记。

    整帧读不到卡(列表没收起或没展开)同样什么也证明不了,一样到上限报失败。"""
    limit = team_list_scroll.TOP_MAX_ROUNDS
    result, op, drag_count, _unread = _run_return_to_top(test_context, monkeypatch, make_op, reads)

    assert result.result == OperationRoundResultEnum.FAIL, (
        f'到探拖上限仍没确认到顶应失败:{result.status!r}')
    assert '未验证到位' in (result.status or ''), f'失败消息应写明没验证到顶:{result.status!r}'
    assert op._need_top is True, '没确认到顶不得清除回顶标记'
    assert drag_count == limit * team_list_scroll.TOP_DRAG_COUNT, (
        f'到上限就停,不应再拖:{drag_count} 次拖拽')
