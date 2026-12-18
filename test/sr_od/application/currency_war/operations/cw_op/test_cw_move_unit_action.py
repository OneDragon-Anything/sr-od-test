"""CwActionMoveUnitOp 坐标参数面迁移执行体测试(harness 剧本 + 真建档派生)。

锁的设计约定(统一拖动参数面迁移形态;被测单一源 = cw_move_unit_action):
- 参数不合法(domain 非法 / slot 越界三域含负下标 / back_slot_count 域外)
  = 构造 op 时抛 ValueError 带原因,零拖拽(禁兜底坐标);
- 拖点静态解析:实机形态拖拽双端 = row_area_centers 裸中心(角色拖动族
  权威派生式,期望值从同源 yml 现算非手抄);后排扩格槽按 back_slot_count
  档位表解析(旧守卫表长只匹配基线 6 的潜在 bug 已消灭);
- round detail 组装形态:记账拒单帧 detail 带「记账拒单:<reason>(拖拽已
  发生,账未落)」段,正常记账帧不带;
- 站位闸门(force=False 且源 / 目标槽上的角色前后台站位与目标排不符)= 构造
  op 时抛 ValueError 零拖拽(参数契约:跨排拖动必须显式传 force=True);
- 上阵已满闸门(force=False 且对局状态里上阵占用数 ≥ 可上阵上限,两者都有观察
  读数;开局种子的猜测值不算读数):备战席角色拖到场上空格 = 游戏放不进去 →
  构造 op 时抛 ValueError 零拖拽(要换人拖到场上角色身上对调,force=True 跳过);
  起点在场上、终点有角色(对调)、读数没就绪 → 不拦;
- sim 形态(port 关闭)机械零调用,自上报照走;
- 起点或终点是未知格(有东西但认不出;从场上拖到场上、终点是未知格的也算)→ 构造 op 时抛
  ValueError、零拖拽;带 ``force_unknown=True`` 照常执行,状态文案以「强制执行(目标是未知格);」
  开头(出处:flow/action-op.md「带强制参数的拒绝」)。

没有对局上下文时本 op 在入口就失败——那条契约由注册表参数化测试统一锁
(operations/cw_op/test_action_registry.py),本文件只给需要的用例挂容器。
"""

import types

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    BENCH_CAPACITY_DEFAULT,
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    game_state_of,
    unknown_unit,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionMoveUnitParam,
)
from sr_od.application.currency_war.operations.cw_op.cw_move_unit_action import (
    CwActionMoveUnitOp,
)
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_CW = CurrencyWarService()

_PREP_SCREEN = '货币战争-备战'
_OBS = ChannelSig(family='obs', actor='test')


class _MoveTestController(FixtureController):
    """补统一拖动 op 触达面的记录 stub:mouse_move 记录 + drag_to 双端记录。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.recorded_mouse_moves: list[tuple[int, int]] = []
        self.recorded_drags: list[tuple[tuple[int, int],
                                        tuple[int, int]]] = []

    def mouse_move(self, pos) -> None:
        self.recorded_mouse_moves.append((int(pos.x), int(pos.y)))

    def drag_to(self, end, start=None, duration: float = 0.5,
                *, timing=None) -> None:
        start_pt = ((int(start.x), int(start.y)) if start is not None
                    else None)
        self.recorded_drags.append((start_pt, (int(end.x), int(end.y))))


def _expected_center(ctx, area_name: str) -> tuple[int, int]:
    """期望拖点从同源 screen_info 档案现算(rect 中心;角色拖动族裸中心
    权威派生式,非 +21)。"""
    area = ctx.screen_loader.get_area(_PREP_SCREEN, area_name)
    assert area is not None and area.pc_rect is not None, \
        f'真建档缺 area: {_PREP_SCREEN}/{area_name}'
    rect = area.pc_rect
    return ((rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2)


@pytest.fixture
def move_ctx(test_context, monkeypatch):
    """共享 ctx 的统一拖动测试夹具:controller 换装记录型 stub(monkeypatch
    自动还原,防污染 session 级共享 ctx);默认剧本 = 干净备战帧(个别
    用例要读屏时用;拖动本身不读屏)。"""
    controller = _MoveTestController(test_context)
    controller.set_phases([{'frame': (_PREP_SCREEN, 'deployed_2star')}])
    monkeypatch.setattr(test_context, 'controller', controller)
    return test_context


def _make_op(move_ctx, param: CwActionMoveUnitParam,
             ) -> tuple[CwActionMoveUnitOp, _MoveTestController]:
    controller = move_ctx.controller
    assert isinstance(controller, _MoveTestController)
    return CwActionMoveUnitOp(move_ctx, param), controller


def _unit(char_id: str, star: int = 2) -> Unit:
    return Unit(char_id=char_id, star=star, equips=[])


def _attach_match_gs(move_ctx, monkeypatch, bench_slots: list,
                     front_slots: list | None = None) -> GameState:
    """挂假局(懒建 gs)并种子 bench/deployed 视图,供自上报走通(与观察链
    同写入口 gs.observe;cw_match 经 monkeypatch 还原。session 用
    SimpleNamespace = 可弱引用可挂属性,game_state_of 惰建单例跨调用稳定)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(move_ctx, 'cw_match', match)
    gs = game_state_of(match.session)
    gs.observe(gs.bench, BenchView(slots=bench_slots,
                                   capacity=BENCH_CAPACITY_DEFAULT),
               sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=front_slots
                            if front_slots is not None else [None] * 4,
                            back_slots=[None] * 6),
               sig=_OBS)
    return gs


def _attach_match(move_ctx, monkeypatch) -> None:
    """只挂假局、不种任何视图(用例只断言守卫或机械落点时用;入口检查要求有对局
    上下文,视图内容不在这些用例的断言面)。"""
    monkeypatch.setattr(move_ctx, 'cw_match',
                        types.SimpleNamespace(session=types.SimpleNamespace()))


def test_guard_assertions(move_ctx, monkeypatch) -> None:
    """参数不合法:domain 非法 / slot 越界(三域 1 基含 0 与负下标)/ back_slot_count
    域外 → 构造 op 时抛 ValueError 带原因,零拖拽。"""
    _attach_match(move_ctx, monkeypatch)
    controller = move_ctx.controller
    cases = [
        (CwActionMoveUnitParam(src_domain='mid', src_slot=1,
                               dst_domain='front', dst_slot=1), '非法'),
        (CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                               dst_domain='stage', dst_slot=1), '非法'),
        (CwActionMoveUnitParam(src_domain='bench', src_slot=0,
                               dst_domain='front', dst_slot=1), '越界'),
        (CwActionMoveUnitParam(src_domain='bench', src_slot=10,
                               dst_domain='front', dst_slot=1), '越界'),
        (CwActionMoveUnitParam(src_domain='bench', src_slot=-1,
                               dst_domain='front', dst_slot=1), '越界'),
        (CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                               dst_domain='front', dst_slot=0), '越界'),
        (CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                               dst_domain='front', dst_slot=5), '越界'),
        (CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                               dst_domain='back', dst_slot=7,
                               back_slot_count=6), '越界'),
        (CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                               dst_domain='back', dst_slot=1,
                               back_slot_count=5), '域外'),
    ]
    for param, word in cases:
        with pytest.raises(ValueError, match=word):
            CwActionMoveUnitOp(move_ctx, param)
        assert controller.recorded_drags == []


def test_live_drag_bench_to_front(move_ctx, monkeypatch) -> None:
    """实机形态:拖拽双端 = 备战栏/前排 area 裸中心(角色拖动族权威式);正常
    记账帧 detail 不带拒单段(锁 detail 组装形态)。"""
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='front', dst_slot=2,
                                  reason='deploy_diff_place')
    _attach_match_gs(move_ctx, monkeypatch,
                     bench_slots=[BenchSlot(kind='unit', unit=_unit('银狼'))]
                     + [BenchSlot(kind='empty')] * 8)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected_start = _expected_center(move_ctx, '备战栏-1')
    expected_end = _expected_center(move_ctx, '前排-2')
    assert controller.recorded_mouse_moves[0] == expected_start
    assert controller.recorded_drags == [(expected_start, expected_end)]
    assert result.is_success
    assert '记账拒单' not in (result.status or '')


def test_back_expanded_slot_resolves_archive(move_ctx, monkeypatch) -> None:
    """后排扩格槽新行为:back_slot_count=7 → 后排7槽档 area 表解析
    (行为修复锁测——旧点表只匹配基线 6 槽形态下 slot 7 必拒)。"""
    _attach_match(move_ctx, monkeypatch)
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=2,
                                  dst_domain='back', dst_slot=7,
                                  back_slot_count=7)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected_start = _expected_center(move_ctx, '备战栏-2')
    expected_end = _expected_center(move_ctx, '后排7槽-7')
    assert controller.recorded_drags == [(expected_start, expected_end)]
    assert result.is_success


def test_back_slot_count_defaults_to_observed_layout(move_ctx, monkeypatch) -> None:
    """后排格数可不传:取对局状态里后排格数的观察值(观察到 7 格 → 按后排 7 槽档
    解析拖点)。"""
    _attach_match(move_ctx, monkeypatch)
    gs = game_state_of(move_ctx.cw_match.session)
    gs.observe(gs.back_layout, 7, sig=_OBS)
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=2,
                                  dst_domain='back', dst_slot=7)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected_start = _expected_center(move_ctx, '备战栏-2')
    expected_end = _expected_center(move_ctx, '后排7槽-7')
    assert controller.recorded_drags == [(expected_start, expected_end)]
    assert result.is_success


def test_back_slot_count_missing_without_observation_fails(move_ctx, monkeypatch) -> None:
    """后排格数没传、对局状态里也没有它的观察值(值是空,或仍是开局预填):带原因
    失败,零拖拽、零回执;不涉及后排的拖动不受影响。"""
    _attach_match(move_ctx, monkeypatch)
    gs = game_state_of(move_ctx.cw_match.session)
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='back', dst_slot=1)
    op, controller = _make_op(move_ctx, param)

    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没传后排格数' in (result.status or '')
    assert controller.recorded_drags == []
    assert list(gs.receipts.value or []) == []

    gs.write_logic_rand(gs.back_layout, 6, produced_by='test', evidence='test',
                        sig=ChannelSig(family='logic_action', actor='test',
                                       mode='compute'))
    with fast_sleep(op):
        result_prefill = op.run()
    assert not result_prefill.is_success
    assert '没传后排格数' in (result_prefill.status or '')
    assert controller.recorded_drags == []

    # 不涉及后排:没有观察值也照常拖
    front_param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                        dst_domain='front', dst_slot=1)
    op_front, controller_front = _make_op(move_ctx, front_param)
    with fast_sleep(op_front):
        result_front = op_front.run()
    assert result_front.is_success
    assert len(controller_front.recorded_drags) == 1


def test_round_detail_carries_reject_code(move_ctx, monkeypatch) -> None:
    """拒单帧 round detail:源槽空 → success + 拒单码段(机械成功语义
    不变,拖拽照发)。"""
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='front', dst_slot=1)
    gs = _attach_match_gs(
        move_ctx, monkeypatch,
        bench_slots=[BenchSlot(kind='empty')] * 9)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单:src_empty' in (result.status or '')
    assert '拖拽已发生,账未落' in (result.status or '')
    assert len(controller.recorded_drags) == 1
    # 拒单零写:bench 原值保持
    assert gs.bench.value.slots[0].kind == 'empty'


def test_round_detail_clean_on_accounted_frame(move_ctx, monkeypatch) -> None:
    """正常记账帧 detail 不含拒单段;推演矩阵直落分支落账(bench 摘件 +
    deployed 直落)。"""
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=3,
                                  dst_domain='front', dst_slot=1)
    gs = _attach_match_gs(
        move_ctx, monkeypatch,
        bench_slots=[BenchSlot(kind='empty'), BenchSlot(kind='empty'),
                     BenchSlot(kind='unit', unit=_unit('银狼'))]
        + [BenchSlot(kind='empty')] * 6)
    op, _ = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单' not in (result.status or '')
    assert gs.deployed.value.front_slots[0] is not None
    assert gs.deployed.value.front_slots[0].char_id == '银狼'
    assert gs.bench.value.slots[2].kind == 'empty'


def test_sim_shape_mechanical_silent_report_walks(move_ctx, monkeypatch
                                                  ) -> None:
    """sim 形态:port 关闭 → 机械零调用,自上报照走(两执行面同源)。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed',
                        lambda: False)
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='front', dst_slot=1)
    gs = _attach_match_gs(
        move_ctx, monkeypatch,
        bench_slots=[BenchSlot(kind='unit', unit=_unit('刃', star=3))]
        + [BenchSlot(kind='empty')] * 8)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert controller.recorded_drags == []
    assert controller.recorded_mouse_moves == []
    assert gs.deployed.value.front_slots[0] is not None
    assert gs.bench.value.slots[0].kind == 'empty'


def test_position_mismatch_blocked_unless_force(move_ctx, monkeypatch) -> None:
    """默认 force=False 时，仅前台角色拖到后台：构造 op 时抛 ValueError 且零拖拽；
    force=True 放行。"""
    front_only = next(c.name for c in _CW.characters if c.position == 'front')
    gs = _attach_match_gs(
        move_ctx, monkeypatch,
        bench_slots=[BenchSlot(kind='unit', unit=_unit(front_only))]
        + [BenchSlot(kind='empty')] * 8)

    # 默认拦截：构造 op 时拒绝、零拖拽、状态不变
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='back', dst_slot=1,
                                  back_slot_count=6)
    controller = move_ctx.controller
    with pytest.raises(ValueError, match='站位不匹配') as exc_info:
        CwActionMoveUnitOp(move_ctx, param)
    assert front_only in str(exc_info.value)
    assert controller.recorded_drags == []
    assert gs.bench.value.slots[0].kind == 'unit'
    assert gs.deployed.value.back_slots[0] is None

    # force=True 放行：正常拖拽并记账
    force_param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                        dst_domain='back', dst_slot=1,
                                        back_slot_count=6, force=True)
    op2, controller2 = _make_op(move_ctx, force_param)
    with fast_sleep(op2):
        result2 = op2.run()
    assert result2.is_success
    assert len(controller2.recorded_drags) == 1
    assert gs.deployed.value.back_slots[0] is not None
    assert gs.deployed.value.back_slots[0].char_id == front_only


def test_position_mismatch_bench_to_front_blocked(
        move_ctx: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """只能站后排的角色从备战席拖到前排(不涉及后排格数):照样在构造 op 时被拒,
    文案含「站位不匹配」和角色名;零拖拽,对局状态不变
    (出处:skills/sr-od-dev-currency-war/references/flow/action-op.md §1「校验落点契约」)。"""
    back_only = next(c.name for c in _CW.characters if c.position == 'back')
    gs = _attach_match_gs(
        move_ctx, monkeypatch,
        bench_slots=[BenchSlot(kind='unit', unit=_unit(back_only))]
        + [BenchSlot(kind='empty')] * 8)
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='front', dst_slot=2)
    controller = move_ctx.controller

    with pytest.raises(ValueError, match='站位不匹配') as exc_info:
        CwActionMoveUnitOp(move_ctx, param)

    assert back_only in str(exc_info.value)
    assert controller.recorded_drags == []
    assert gs.bench.value.slots[0].kind == 'unit'
    assert gs.deployed.value.front_slots[1] is None


def test_position_mismatch_on_swap_blocked(move_ctx, monkeypatch) -> None:
    """互换时同时检查被换到另一排的角色：前排↔后排互换任一方违例即拦截。"""
    front_only = next(c.name for c in _CW.characters if c.position == 'front')
    common_char = next(c.name for c in _CW.characters if c.position == 'common')
    gs = _attach_match_gs(
        move_ctx, monkeypatch,
        bench_slots=[BenchSlot(kind='empty')] * 9)
    gs.observe(
        gs.deployed,
        DeployedView(
            front_slots=[_unit(front_only), None, None, None],
            back_slots=[_unit(common_char), None, None, None, None, None],
        ),
        sig=_OBS,
    )

    # common 角色从后排拖到前排，但前排的仅前台角色会被换到后排 → 拦截
    param = CwActionMoveUnitParam(src_domain='back', src_slot=1,
                                  dst_domain='front', dst_slot=1,
                                  back_slot_count=6)
    controller = move_ctx.controller
    with pytest.raises(ValueError, match='站位不匹配') as exc_info:
        CwActionMoveUnitOp(move_ctx, param)
    assert front_only in str(exc_info.value)
    assert controller.recorded_drags == []
    assert gs.deployed.value.front_slots[0].char_id == front_only   # 断言零拖拽零记账


#: 起点或终点是未知格的三种形态:(起点, 终点, 备战席, 前排, 报错里指的那一格)。
_UNKNOWN_SLOT_CASES = [
    pytest.param(('bench', 1), ('front', 1),      # 从未知格拖走
                 [BenchSlot(kind='unknown')] + [BenchSlot(kind='empty')] * 8, [None] * 4,
                 '备战席第 1 格是未知格', id='unknown-source'),
    pytest.param(('bench', 1), ('front', 2),      # 从备战席拖到未知格上
                 [BenchSlot(kind='unit', unit=_unit('银狼'))]
                 + [BenchSlot(kind='empty')] * 8, [None, unknown_unit(), None, None],
                 '前排第 2 格是未知格', id='bench-to-unknown'),
    pytest.param(('front', 1), ('front', 2),      # 场上拖到场上、终点是未知格
                 [BenchSlot(kind='empty')] * 9,
                 [_unit('刃'), unknown_unit(), None, None],
                 '前排第 2 格是未知格', id='field-to-unknown'),
]


@pytest.mark.parametrize(('src', 'dst', 'bench_slots', 'front_slots', 'rejected'), _UNKNOWN_SLOT_CASES)
def test_unknown_slot_rejected_at_construction(move_ctx, monkeypatch, src, dst,
                                               bench_slots, front_slots, rejected: str) -> None:
    """起点或终点是未知格(有东西但认不出;场上拖到场上、终点是未知格的也算):构造 op 时抛
    ValueError,文案指明哪一排第几格、含「force_unknown=True」,零拖拽
    (出处:flow/action-op.md「带强制参数的拒绝」)。"""
    _attach_match_gs(move_ctx, monkeypatch, bench_slots=bench_slots, front_slots=front_slots)
    controller = move_ctx.controller

    with pytest.raises(ValueError) as exc_info:
        CwActionMoveUnitOp(move_ctx, CwActionMoveUnitParam(
            src_domain=src[0], src_slot=src[1], dst_domain=dst[0], dst_slot=dst[1]))

    assert rejected in str(exc_info.value)
    assert 'force_unknown=True' in str(exc_info.value)
    assert controller.recorded_drags == [] and controller.recorded_mouse_moves == []


@pytest.mark.parametrize(('src', 'dst', 'bench_slots', 'front_slots', 'rejected'), _UNKNOWN_SLOT_CASES)
def test_unknown_slot_forced_runs(move_ctx, monkeypatch, src, dst,
                                  bench_slots, front_slots, rejected: str) -> None:
    """同样的参数加 force_unknown=True:构造 op 不抛错;假控制器上跑完一遍——拖拽照发,
    状态文案以「强制执行(目标是未知格);」开头。"""
    _attach_match_gs(move_ctx, monkeypatch, bench_slots=bench_slots, front_slots=front_slots)
    op, controller = _make_op(move_ctx, CwActionMoveUnitParam(
        src_domain=src[0], src_slot=src[1], dst_domain=dst[0], dst_slot=dst[1],
        force_unknown=True))

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    assert (result.status or '').startswith('强制执行(目标是未知格);')
    assert len(controller.recorded_drags) == 1


# ============================================================ 上阵已满闸门


def _observe_full_board(move_ctx, monkeypatch) -> GameState:
    """上阵已满的对局状态:场上 3 人(前排 2 + 后排 1)= 观察到的上限 3,备战席 1 人,
    前排 3/4 格空;``deploy_cap`` 显式观察——开局种子(cap=3/level=3)来源是
    logic_rand 猜测值,不算读数。"""
    gs = _attach_match_gs(
        move_ctx, monkeypatch,
        bench_slots=[BenchSlot(kind='unit', unit=_unit('克拉拉'))]
        + [BenchSlot(kind='empty')] * 8)
    gs.observe(gs.deploy_cap, 3, sig=_OBS)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[_unit('刃'), _unit('克拉拉'), None, None],
        back_slots=[_unit('银狼')] + [None] * 5), sig=_OBS)
    return gs


def test_deploy_full_bench_to_empty_slot_rejected(move_ctx, monkeypatch) -> None:
    """上阵已满(占用数 ≥ 上限,两者都有观察读数)时,备战席角色拖到场上空格:
    构造 op 时抛 ValueError 零拖拽(游戏只允许和场上角色对调);文案写明原因、
    对调指引与 force=True 出口;前排空格与后排空格两个方向都拦。"""
    gs = _observe_full_board(move_ctx, monkeypatch)
    controller = move_ctx.controller
    for dst_domain, dst_slot in (('front', 3), ('back', 2)):
        param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                      dst_domain=dst_domain, dst_slot=dst_slot,
                                      back_slot_count=6)
        with pytest.raises(ValueError) as exc_info:
            CwActionMoveUnitOp(move_ctx, param)
        message = str(exc_info.value)
        assert '上阵已满' in message
        assert '对调' in message
        assert 'force=True' in message
        assert controller.recorded_drags == [] \
            and controller.recorded_mouse_moves == []
    assert gs.bench.value.slots[0].kind == 'unit'
    assert gs.deployed.value.front_slots[2] is None
    assert gs.deployed.value.back_slots[1] is None


def test_deploy_full_bench_to_empty_slot_forced_runs(move_ctx, monkeypatch) -> None:
    """同一拦置参数带 force=True:构造放行,拖拽照发并记账(读数异常时的逃生门)。"""
    _observe_full_board(move_ctx, monkeypatch)
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='front', dst_slot=3, force=True)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success, result.status
    assert len(controller.recorded_drags) == 1


def test_deploy_not_full_bench_to_empty_slot_passes(move_ctx, monkeypatch) -> None:
    """上阵未满(占用 2 < 上限 3,上限有观察读数):备战席拖到场上空格照常。"""
    gs = _attach_match_gs(
        move_ctx, monkeypatch,
        bench_slots=[BenchSlot(kind='unit', unit=_unit('克拉拉'))]
        + [BenchSlot(kind='empty')] * 8,
        front_slots=[_unit('刃'), _unit('银狼'), None, None])
    gs.observe(gs.deploy_cap, 3, sig=_OBS)
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='front', dst_slot=3)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success, result.status
    assert len(controller.recorded_drags) == 1


def test_deploy_full_field_to_field_empty_slot_passes(move_ctx, monkeypatch) -> None:
    """上阵已满但起点在场上(场上角色挪到场上空格,上阵人数不变):不拦,照常拖。"""
    _observe_full_board(move_ctx, monkeypatch)
    param = CwActionMoveUnitParam(src_domain='front', src_slot=1,
                                  dst_domain='front', dst_slot=3)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success, result.status
    assert len(controller.recorded_drags) == 1


def test_deploy_full_bench_to_occupied_slot_swap_passes(move_ctx, monkeypatch) -> None:
    """上阵已满但终点有角色(对调,上阵人数不变):不拦,照常拖。"""
    _observe_full_board(move_ctx, monkeypatch)
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='back', dst_slot=1,
                                  back_slot_count=6)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success, result.status
    assert len(controller.recorded_drags) == 1


def test_deploy_full_gate_skipped_when_cap_unread(move_ctx, monkeypatch) -> None:
    """上限读数没就绪(cap/level 只有开局种子、来源 logic_rand,不算读数):
    即使对局状态里上阵占用数已达种子上限,也不拦——留给运行那一步。"""
    gs = _attach_match_gs(
        move_ctx, monkeypatch,
        bench_slots=[BenchSlot(kind='unit', unit=_unit('克拉拉'))]
        + [BenchSlot(kind='empty')] * 8)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[_unit('刃'), _unit('克拉拉'), None, None],
        back_slots=[_unit('银狼')] + [None] * 5), sig=_OBS)
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='front', dst_slot=3)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success, result.status
    assert len(controller.recorded_drags) == 1


def test_deploy_full_gate_skipped_when_deployed_unread(move_ctx, monkeypatch) -> None:
    """上阵人数读数没就绪(对局状态里上阵视图是空值,未种子未观察):不拦。"""
    _attach_match(move_ctx, monkeypatch)
    from sr_od.application.currency_war.kernel import cw_game_state
    monkeypatch.setattr(
        cw_game_state, 'game_state_of',
        lambda session: cw_game_state.GameState(
            schema_version=cw_game_state.GAME_STATE_SCHEMA_VERSION))
    param = CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                                  dst_domain='front', dst_slot=3)
    op, controller = _make_op(move_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success, result.status
    assert len(controller.recorded_drags) == 1

