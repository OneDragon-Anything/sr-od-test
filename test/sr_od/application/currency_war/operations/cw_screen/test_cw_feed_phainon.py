"""拖角色给白厄 op 测试(假控制器 + 入口认画面打桩,不用真帧识别)。

锁的设计约定(``CwFeedPhainon``):
- 拖拽 = 被拖角色的卡片中心 → 白厄的卡片中心(画面档裸中心,与角色拖动同一条派生式);
  按下即移,到位后定住 ``hover_seconds`` 再松手;
- 入口不是备战画面 → 带原因失败、零拖拽;
- 参数不合法(来源域非法、白厄所在的排不是 front/back、定住时长不在 (0, 30] 内、后排格数域外、
  槽位越界或不是整数)→ 构造 op 时抛 ValueError 带原因,op 不执行、零拖拽
  (出处:skills/sr-od-dev-currency-war/references/flow/action-op.md §1「校验落点契约」);
- 后排格数没传、对局状态里也没有读数 → 构造 op 不报,run 带原因失败、零拖拽;
- 起点或终点是未知格(有东西但认不出)→ 构造 op 时抛 ValueError、零拖拽;强制参数直接写在构造参数里
  (没有 ``param`` 这一层),带 ``force_unknown=True`` 照常执行,状态文案以「强制执行(目标是未知格);」
  开头、后面是它原来的状态文案(本 op 不记账;出处:flow/action-op.md「带强制参数的拒绝」)。
"""
from __future__ import annotations

import re
import time
import types

import numpy as np
import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.controller.drag_timing import DragTiming
from one_dragon.base.controller.pc_controller_base import PcControllerBase
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    Unit,
    game_state_of,
    unknown_unit,
)
from sr_od.application.currency_war.obs.cw_back_layout import _layout_prefixes
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.operations.cw_screen.cw_feed_phainon import (
    CwFeedPhainon,
)
from sr_od.application.currency_war.prep_actions import row_area_centers

_BLANK = np.zeros((1080, 1920, 3), dtype=np.uint8)
_OBS = ChannelSig(family='obs', actor='test')
_E = BenchSlot(kind='empty')
_U = BenchSlot(kind='unknown')


class _RecordingController(FixtureController):
    """只记录拖拽的假控制器:截图给一张黑图(op 不识别它,入口认画面另有打桩)。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.drags: list[tuple[tuple[int, int], tuple[int, int], DragTiming | None]] = []

    def screenshot(self, independent: bool = False) -> tuple[float, np.ndarray]:
        return time.time(), _BLANK

    def mouse_move(self, pos) -> None:
        pass

    def drag_to(self, end, start=None, duration: float = 0.5,
                *, timing=None) -> None:
        self.drags.append(((int(start.x), int(start.y)), (int(end.x), int(end.y)), timing))


@pytest.fixture
def feed_env(test_context: SrTestContext,
             monkeypatch: pytest.MonkeyPatch) -> tuple[SrTestContext, _RecordingController]:
    controller = _RecordingController(test_context)
    monkeypatch.setattr(test_context, 'controller', controller)
    return test_context, controller


def _stub_screen(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """把入口认画面换成固定答案 ``name``(画面识别本身另有测试,这里不跑真帧)。"""
    monkeypatch.setattr(CwOperation, 'check_and_update_current_screen',
                        lambda self, screen=None, screen_name_list=None, crop_first=False: name)


def _run(ctx: SrTestContext, op: CwFeedPhainon):
    enter_running_state(ctx)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(ctx, op)


def _center(ctx: SrTestContext, prefix: str, slot: int) -> tuple[int, int]:
    pt = row_area_centers(ctx, prefix)[slot - 1]
    return (pt.x, pt.y)


def test_drag_reaches_phainon_card_and_holds(feed_env, monkeypatch: pytest.MonkeyPatch) -> None:
    """备战席第 3 格拖到后排第 4 格(6 格布局)的白厄身上:起点、终点都是卡片中心;
    按下即移、移动时长与普通角色拖拽相同,到位后定住 hover_seconds 再松手。"""
    ctx, controller = feed_env
    _stub_screen(monkeypatch, '货币战争-备战')

    result = _run(ctx, CwFeedPhainon(ctx, 'bench', 3, 'back', 4, back_slot_count=6))

    assert result.success, result.status
    move = 1.0 - PcControllerBase.SLEEP_BEFORE_DRAG_END
    assert controller.drags == [(
        _center(ctx, '备战栏', 3), _center(ctx, _layout_prefixes()[6], 4),
        DragTiming(press_wait=0.0, move_duration=move, release_wait=5.0))]
    assert result.data == {'start': _center(ctx, '备战栏', 3),
                           'end': _center(ctx, _layout_prefixes()[6], 4),
                           'hover_seconds': 5.0}

    controller.drags.clear()
    result = _run(ctx, CwFeedPhainon(ctx, 'front', 2, 'back', 1, hover_seconds=4.2,
                                    back_slot_count=6))
    assert result.success, result.status
    assert controller.drags[0][2].release_wait == 4.2
    with pytest.raises(ValueError, match='不超过'):
        CwFeedPhainon(ctx, 'bench', 1, 'front', 1, hover_seconds=0)
    with pytest.raises(ValueError, match='不超过'):
        CwFeedPhainon(ctx, 'bench', 1, 'front', 1, hover_seconds=31)


def test_not_on_prep_screen_fails_without_drag(feed_env, monkeypatch: pytest.MonkeyPatch) -> None:
    """入口不是备战画面:带原因失败,不发拖拽。"""
    ctx, controller = feed_env
    _stub_screen(monkeypatch, '货币战争-大厅')

    result = _run(ctx, CwFeedPhainon(ctx, 'bench', 1, 'front', 1))

    assert not result.success and '不在备战画面' in result.status
    assert controller.drags == []


@pytest.mark.parametrize(('src_domain', 'dst_domain'), [('bench', 'back'), ('back', 'front')])
def test_back_slot_count_unread_fails_without_drag(feed_env, monkeypatch: pytest.MonkeyPatch,
                                                   src_domain: str, dst_domain: str) -> None:
    """起点或终点在后排、没传后排格数、对局状态里也没有读数:构造 op 不报(留给 run),
    run 带原因失败,不发拖拽。"""
    ctx, controller = feed_env
    _stub_screen(monkeypatch, '货币战争-备战')
    monkeypatch.setattr(ctx, 'cw_match', None)

    op = CwFeedPhainon(ctx, src_domain, 1, dst_domain, 1)   # 构造 op 不报:后排格数取不到留给 run 入口
    result = _run(ctx, op)

    assert not result.success and '没传后排格数' in result.status
    assert controller.drags == []


@pytest.mark.parametrize('bad_slot', ['2', 2.0])
def test_non_integer_slot_rejected_at_construction(feed_env, bad_slot) -> None:
    """槽位号不是整数('2'、2.0):构造 op 时抛 ValueError、零拖拽(JSON 通道不查字段的类型,
    到构造期检查才拦)。"""
    ctx, controller = feed_env

    with pytest.raises(ValueError, match='槽位号必须是整数'):
        CwFeedPhainon(ctx, 'bench', bad_slot, 'front', 1)

    assert controller.drags == []


@pytest.mark.parametrize(('src_domain', 'src_slot', 'dst_domain', 'dst_slot', 'back_slot_count', 'word'), [
    ('bench', 1, 'bench', 1, None, "dst_domain='bench' 非法(front/back):白厄要站在上阵的前排或后排"),
    ('mid', 1, 'front', 1, None, "src_domain='mid' 非法(front/back/bench)"),   # 来源域非法
    ('bench', 0, 'front', 1, None, 'src_slot=0 越界'),         # 槽位 0
    ('bench', 10, 'front', 1, None, 'src_slot=10 越界'),       # 备战席越界
    ('bench', 1, 'front', 5, None, 'dst_slot=5 越界'),         # 前排越界
    ('bench', 1, 'back', 7, 6, 'dst_slot=7 越界'),             # 6 格布局里没有第 7 格
    ('bench', 1, 'back', 1, 5, 'back_slot_count=5 域外'),      # 后排格数域外
])
def test_invalid_params_rejected_at_construction(feed_env, monkeypatch: pytest.MonkeyPatch,
                                                 src_domain: str, src_slot: int, dst_domain: str,
                                          dst_slot: int, back_slot_count: int | None,
                                          word: str) -> None:
    """参数违法:构造 op 时抛 ValueError 并带原因,op 不执行,不发拖拽。"""
    ctx, controller = feed_env
    _stub_screen(monkeypatch, '货币战争-备战')

    with pytest.raises(ValueError, match=re.escape(word)):
        CwFeedPhainon(ctx, src_domain, src_slot, dst_domain, dst_slot,
                      back_slot_count=back_slot_count)

    assert controller.drags == []


def _attach_match_gs(ctx: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                     bench_slots: list, front_slots: list) -> None:
    """挂假局并写进备战席、上阵两张视图(与观察链同写入口 gs.observe)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(ctx, 'cw_match', match)
    gs = game_state_of(match.session)
    gs.observe(gs.bench, BenchView(slots=bench_slots), sig=_OBS)
    gs.observe(gs.deployed, DeployedView(front_slots=front_slots, back_slots=[None] * 6),
               sig=_OBS)


def test_unknown_slot_rejected_at_construction(feed_env, monkeypatch: pytest.MonkeyPatch) -> None:
    """起点或终点是未知格(有东西但认不出;起点、终点各验一次):构造 op 时抛 ValueError,文案含
    「是未知格」和「force_unknown=True」,零拖拽(出处:flow/action-op.md「带强制参数的拒绝」)。"""
    ctx, controller = feed_env

    # 起点是未知格:被拖的角色认不出
    _attach_match_gs(ctx, monkeypatch, [_U] + [_E] * 8,
                     [Unit(char_id='白厄', star=1), None, None, None])
    with pytest.raises(ValueError) as exc_info:
        CwFeedPhainon(ctx, 'bench', 1, 'front', 1)
    message = str(exc_info.value)
    assert '备战席第 1 格是未知格' in message and 'force_unknown=True' in message

    # 终点是未知格:那一格认不出是白厄
    _attach_match_gs(ctx, monkeypatch,
                     [BenchSlot(kind='unit', unit=Unit(char_id='刃', star=1))] + [_E] * 8,
                     [None, unknown_unit(), None, None])
    with pytest.raises(ValueError) as exc_info:
        CwFeedPhainon(ctx, 'bench', 1, 'front', 2)
    assert '前排第 2 格是未知格' in str(exc_info.value)
    assert controller.drags == []


def test_unknown_slot_forced_runs(feed_env, monkeypatch: pytest.MonkeyPatch) -> None:
    """终点是未知格、带 force_unknown=True(强制参数直接写在构造参数里):构造 op 不抛错;跑完的状态
    文案以「强制执行(目标是未知格);」开头、后面是它原来的状态文案(本 op 不记账,没有没记的账)。"""
    ctx, controller = feed_env
    _stub_screen(monkeypatch, '货币战争-备战')
    _attach_match_gs(ctx, monkeypatch,
                     [BenchSlot(kind='unit', unit=Unit(char_id='刃', star=1))] + [_E] * 8,
                     [None, unknown_unit(), None, None])

    result = _run(ctx, CwFeedPhainon(ctx, 'bench', 1, 'front', 2, force_unknown=True))

    assert result.success, result.status
    assert result.status.startswith('强制执行(目标是未知格);已把 bench-1 拖到白厄(front-2)身上')
    assert len(controller.drags) == 1
