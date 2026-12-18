"""CwActionWearEquipOp 坐标参数化执行体测试(harness 剧本 + 真建档派生)。

锁的设计约定(穿装参数面迁移形态;被测单一源 = cw_wear_equip_action):
- 参数不合法三形(row 非法 / back_slot_count 域外 / slot 越界)= 构造 op 时
  抛 ValueError 带原因,零拖拽(禁兜底坐标);
- 拖点静态解析:实机形态 drag 起点 = 显式 src_cx/src_cy,终点 =
  screen_info 真档案 rect 中心 x + y1+21(D-36 校准权威派生式,期望值
  从同源 yml 现算非手抄);后排 slot > 6 新行为 = 按档位 area 表解析
  (旧守卫表长只匹配基线 6 的潜在 bug 已消灭);
- round detail 组装形态:记账拒单帧 detail 带「记账拒单:<码>(拖拽已
  发生,账未落;重新读屏后再动作)」段,正常记账帧不带;
- sim 形态(port 关闭)机械零调用,自上报照走;
- 目标格是未知件(有东西但认不出)→ 构造 op 时抛 ValueError、零拖拽;带 ``force_unknown=True``
  构造 op 不抛错(出处:flow/action-op.md「带强制参数的拒绝」)。

回执形态与没有对局上下文时的入口失败由注册表参数化测试统一锁
(operations/cw_op/test_action_registry.py),本文件只给需要的用例挂容器。
"""

import types

import pytest
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    game_state_of,
    unknown_unit,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionWearEquipParam,
)
from sr_od.application.currency_war.operations.cw_op.cw_wear_equip_action import (
    CwActionWearEquipOp,
)
from sr_od.application.currency_war.sim import cw_sim_ports

_PREP_SCREEN = '货币战争-备战'
_OBS = ChannelSig(family='obs', actor='test')


class _WearTestController(FixtureController):
    """补穿装 op 触达面的记录 stub:mouse_move 记录 + drag_to 双端记录。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.recorded_mouse_moves: list[tuple[int, int]] = []
        self.recorded_drags: list[tuple[tuple[int, int] | None,
                                        tuple[int, int]]] = []

    def mouse_move(self, pos) -> None:
        self.recorded_mouse_moves.append((int(pos.x), int(pos.y)))

    def drag_to(self, end, start=None, duration: float = 0.5,
                *, timing=None) -> None:
        start_pt = ((int(start.x), int(start.y)) if start is not None
                    else None)
        self.recorded_drags.append((start_pt, (int(end.x), int(end.y))))


def _expected_drag_point(ctx, area_name: str) -> tuple[int, int]:
    """期望拖点从同源 screen_info 档案现算(rect 中心 x + y1+21)。"""
    area = ctx.screen_loader.get_area(_PREP_SCREEN, area_name)
    assert area is not None and area.pc_rect is not None, \
        f'真建档缺 area: {_PREP_SCREEN}/{area_name}'
    rect = area.pc_rect
    return ((rect.x1 + rect.x2) // 2, rect.y1 + 21)


@pytest.fixture
def wear_ctx(test_context, monkeypatch):
    """共享 ctx 的穿装测试夹具:controller 换装记录型 stub(monkeypatch
    自动还原,防污染 session 级共享 ctx);默认剧本 = 干净备战帧(个别
    用例要读屏时用;拖拽本身不读屏)。"""
    controller = _WearTestController(test_context)
    controller.set_phases([{'frame': (_PREP_SCREEN, 'deployed_2star')}])
    monkeypatch.setattr(test_context, 'controller', controller)
    return test_context


def _make_op(wear_ctx, param: CwActionWearEquipParam,
             ) -> tuple[CwActionWearEquipOp, _WearTestController]:
    controller = wear_ctx.controller
    assert isinstance(controller, _WearTestController)
    return CwActionWearEquipOp(wear_ctx, param), controller


def _attach_match_gs(wear_ctx, monkeypatch, xy: dict | None) -> GameState:
    """挂假局(懒建 gs)并种子伴随域/名单/上阵视图,供自上报反查走通
    (与观察链同写入口 gs.observe;cw_match 经 monkeypatch 还原。
    session 用 SimpleNamespace = 可弱引用可挂属性,game_state_of 惰建
    单例跨调用稳定)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(wear_ctx, 'cw_match', match)
    gs = game_state_of(match.session)
    if xy is not None:
        gs.observe(gs.owned_equip_xy, xy, sig=_OBS)
    gs.observe(gs.equips, ['量产型装甲'], sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=[None,
                                         Unit(char_id='银狼', star=2,
                                              equips=[]),
                                         None, None],
                            back_slots=[None] * 6),
               sig=_OBS)
    return gs


def _attach_match(wear_ctx, monkeypatch) -> None:
    """只挂假局、不种装备域(用例只断言守卫或机械落点时用;入口检查要求有对局
    上下文,记账内容不在这些用例的断言面)。"""
    monkeypatch.setattr(wear_ctx, 'cw_match',
                        types.SimpleNamespace(session=types.SimpleNamespace()))


def test_guard_assertions(wear_ctx, monkeypatch) -> None:
    """参数不合法三形:row 非法 / back_slot_count 域外 / slot 越界 → 构造 op 时抛
    ValueError 带原因,零拖拽。"""
    _attach_match(wear_ctx, monkeypatch)
    controller = wear_ctx.controller
    cases = [
        (CwActionWearEquipParam(src_cx=1, src_cy=2, row='middle', slot=1), '非法'),
        (CwActionWearEquipParam(src_cx=1, src_cy=2, row='back', slot=1,
                                back_slot_count=5), '域外'),
        (CwActionWearEquipParam(src_cx=1, src_cy=2, row='front', slot=9), '越界'),
    ]
    for param, word in cases:
        with pytest.raises(ValueError, match=word):
            CwActionWearEquipOp(wear_ctx, param)
        assert controller.recorded_drags == []


def test_live_drag_start_and_end(wear_ctx, monkeypatch) -> None:
    """实机形态:拖拽起点 = 显式坐标,终点 = 前排-N 档案派生拖点;正常记账帧
    detail 不带拒单段。"""
    param = CwActionWearEquipParam(src_cx=1740, src_cy=210, row='front',
                                   slot=2, item_name='量产型装甲',
                                   char_name='银狼')
    _attach_match_gs(wear_ctx, monkeypatch,
                     xy={'量产型装甲': [(1740, 210)]})
    op, controller = _make_op(wear_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(wear_ctx, '前排-2')
    assert controller.recorded_mouse_moves == [(1740, 210)]
    assert controller.recorded_drags == [((1740, 210), expected)]
    assert result.is_success
    assert '记账拒单' not in (result.status or '')


def test_back_slot_beyond_six_resolves_archive(wear_ctx, monkeypatch) -> None:
    """后排 slot > 6 新行为:7 槽档 area 表解析(行为修复锁测)。"""
    _attach_match(wear_ctx, monkeypatch)
    param = CwActionWearEquipParam(src_cx=100, src_cy=200, row='back',
                                   slot=7, back_slot_count=7,
                                   item_name='量产型装甲', char_name='刃')
    op, controller = _make_op(wear_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(wear_ctx, '后排7槽-7')
    assert controller.recorded_drags == [((100, 200), expected)]
    assert result.is_success


def test_back_slot_count_defaults_to_observed_layout(wear_ctx, monkeypatch) -> None:
    """后排格数可不传:取对局状态里后排格数的观察值(观察到 7 格 → 按后排 7 槽档
    解析拖点)。"""
    _attach_match(wear_ctx, monkeypatch)
    gs = game_state_of(wear_ctx.cw_match.session)
    gs.observe(gs.back_layout, 7, sig=_OBS)
    param = CwActionWearEquipParam(src_cx=100, src_cy=200, row='back', slot=7,
                                   item_name='量产型装甲', char_name='刃')
    op, controller = _make_op(wear_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(wear_ctx, '后排7槽-7')
    assert controller.recorded_drags == [((100, 200), expected)]
    assert result.is_success


def test_back_slot_count_missing_without_observation_fails(wear_ctx, monkeypatch) -> None:
    """后排格数没传、对局状态里也没有它的观察值(值是空,或仍是开局预填):带原因
    失败,零拖拽、零回执;穿到前排不受影响。"""
    _attach_match(wear_ctx, monkeypatch)
    gs = game_state_of(wear_ctx.cw_match.session)
    param = CwActionWearEquipParam(src_cx=100, src_cy=200, row='back', slot=2,
                                   item_name='量产型装甲', char_name='刃')
    op, controller = _make_op(wear_ctx, param)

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

    # 穿到前排:没有观察值也照常拖
    front_param = CwActionWearEquipParam(src_cx=100, src_cy=200, row='front',
                                         slot=1, item_name='量产型装甲',
                                         char_name='刃')
    op_front, controller_front = _make_op(wear_ctx, front_param)
    with fast_sleep(op_front):
        result_front = op_front.run()
    assert result_front.is_success
    assert len(controller_front.recorded_drags) == 1


def test_round_detail_carries_reject_code(wear_ctx, monkeypatch) -> None:
    """拒单帧 round detail:坐标不在伴随域 → success + 拒单码段。"""
    param = CwActionWearEquipParam(src_cx=1740, src_cy=210, row='front',
                                   slot=2, item_name='量产型装甲',
                                   char_name='银狼')
    gs = _attach_match_gs(wear_ctx, monkeypatch,
                          xy={'量产型装甲': [(1, 1)]})
    op, controller = _make_op(wear_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单:wear_item_xy_unresolved' in (result.status or '')
    assert '拖拽已发生,账未落' in (result.status or '')
    assert '重新读屏后再动作' in (result.status or '')
    assert len(controller.recorded_drags) == 1   # 拖拽照发(机械成功语义不变)
    assert gs.equips.value == ['量产型装甲']   # 拒单零写


def test_round_detail_reject_on_inventory_missing(wear_ctx, monkeypatch) -> None:
    """记账拒单(名单缺条目):源坐标反查得到、名单里已没有它 → success +
    状态文案带「记账拒单:wear_not_in_inventory(拖拽已发生,账未落;
    重新读屏后再动作)」段,控制器只收到一次拖拽(拒单回执代替异常重跑)。"""
    param = CwActionWearEquipParam(src_cx=1740, src_cy=210, row='front',
                                   slot=2, item_name='折叠小刀',
                                   char_name='银狼')
    gs = _attach_match_gs(wear_ctx, monkeypatch,
                          xy={'折叠小刀': [(1740, 210)]})
    op, controller = _make_op(wear_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单:wear_not_in_inventory' in (result.status or '')
    assert '重新读屏后再动作' in (result.status or '')
    assert len(controller.recorded_drags) == 1   # 只拖一次,不异常重跑
    assert gs.equips.value == ['量产型装甲']   # 拒单零写
    assert gs.deployed.value.front_slots[1].equips == []   # 没穿上


def test_round_detail_clean_on_accounted_frame(wear_ctx, monkeypatch) -> None:
    """正常记账帧 detail 不含拒单段(锁 detail 组装形态)。"""
    param = CwActionWearEquipParam(src_cx=1740, src_cy=210, row='front',
                                   slot=2, item_name='量产型装甲',
                                   char_name='银狼')
    gs = _attach_match_gs(wear_ctx, monkeypatch,
                          xy={'量产型装甲': [(1740, 210)]})
    op, _ = _make_op(wear_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单' not in (result.status or '')
    assert gs.equips.value == []   # 记账落账(owned 摘件)


def test_sim_shape_mechanical_silent_report_walks(wear_ctx, monkeypatch
                                                  ) -> None:
    """sim 形态:port 关闭 → 机械零调用,自上报照走(占位反查记账)。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed',
                        lambda: False)
    param = CwActionWearEquipParam(src_cx=-1001, src_cy=-1000, row='front',
                                   slot=2, item_name='量产型装甲',
                                   char_name='银狼')
    gs = _attach_match_gs(wear_ctx, monkeypatch,
                          xy={'量产型装甲': [(-1001, -1000)]})
    op, controller = _make_op(wear_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert controller.recorded_drags == []
    assert controller.recorded_mouse_moves == []
    assert gs.equips.value == []   # 反查命中占位,记账照走


def _attach_unknown_front_slot(wear_ctx, monkeypatch) -> None:
    """挂假局,上阵视图里前排第 2 格是未知件(有东西但认不出)。"""
    _attach_match(wear_ctx, monkeypatch)
    gs = game_state_of(wear_ctx.cw_match.session)
    gs.observe(gs.deployed, DeployedView(front_slots=[None, unknown_unit(), None, None],
                                         back_slots=[None] * 6), sig=_OBS)


def test_unknown_slot_rejected_at_construction(wear_ctx, monkeypatch) -> None:
    """目标格是未知件(有东西但认不出):构造 op 时抛 ValueError,文案含「是未知格」和
    「force_unknown=True」,零拖拽(出处:flow/action-op.md「带强制参数的拒绝」)。"""
    _attach_unknown_front_slot(wear_ctx, monkeypatch)
    controller = wear_ctx.controller

    with pytest.raises(ValueError) as exc_info:
        CwActionWearEquipOp(wear_ctx, CwActionWearEquipParam(
            src_cx=1740, src_cy=210, row='front', slot=2))

    message = str(exc_info.value)
    assert '前排第 2 格是未知格' in message and 'force_unknown=True' in message
    assert controller.recorded_drags == [] and controller.recorded_mouse_moves == []


def test_unknown_slot_forced_constructs(wear_ctx, monkeypatch) -> None:
    """同样的参数加 force_unknown=True:构造 op 不抛错,构造期不发拖拽。"""
    _attach_unknown_front_slot(wear_ctx, monkeypatch)

    _make_op(wear_ctx, CwActionWearEquipParam(src_cx=1740, src_cy=210, row='front', slot=2,
                                              force_unknown=True))

    controller = wear_ctx.controller
    assert controller.recorded_drags == [] and controller.recorded_mouse_moves == []

