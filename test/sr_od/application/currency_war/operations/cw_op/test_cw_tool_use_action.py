"""CwActionToolUseOp 坐标参数化执行体测试(harness 剧本 + 真建档派生)。

锁的设计约定(工具原子参数面迁移形态;被测单一源 = cw_tool_use_action):
- 参数不合法清单(target_kind 非法 / equip 缺目标坐标 / 源目标同格 / row
  非法 / back_slot_count 域外 / slot 越界)= 构造 op 时抛 ValueError 带原因,
  零拖拽(禁兜底坐标);
- 拖点静态解析:equip 模式拖拽双端 = 显式坐标(tool_cx/tool_cy →
  tgt_cx/tgt_cy);char 模式终点 = screen_info 真档案 rect 中心 x +
  y1+21(D-36 校准权威派生式,期望值从同源 yml 现算非手抄);后排
  slot > 6 新行为 = 按档位 area 表解析(7/8/9 槽档,旧守卫表长只匹配
  基线 6 的潜在 bug 已消灭);
- env 缺省 None 全链(机械半自持,零 env 消费);
- round detail 组装形态:记账拒单帧 detail 带「记账拒单:<码>(拖拽已
  发生,账未落;重新读屏后再动作)」段,正常记账帧不带;
- sim 形态(port 关闭)机械零调用,自上报照走(占位坐标反查记账);
- 拖到角色上时目标格是未知件(有东西但认不出)→ 构造 op 时抛 ValueError、零拖拽;带
  ``force_unknown=True`` 构造 op 不抛错(出处:flow/action-op.md「带强制参数的拒绝」);
- equip 模式落点禁入装备栏左列(tgt_cx < 1800):构造 op 抛 ValueError 带纠正文案
  (游戏里拖到哪一格都行,是机器拖拽放到左列格会被游戏认成同一行右列的装备,原因在查);
  左列件当拖拽源不受限,char 模式与材料带源坐标不受守卫波及;sim 形态(机械 IO 不可达)
  占位坐标不判列。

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
    CwActionFurnaceUseParam,
    CwActionPrivilegeCardUseParam,
    CwActionWrenchUseParam,
)
from sr_od.application.currency_war.operations.cw_op.cw_tool_use_action import (
    CwActionToolUseOp,
)
from sr_od.application.currency_war.sim import cw_sim_ports

_PREP_SCREEN = '货币战争-备战'
_OBS = ChannelSig(family='obs', actor='test')


class _ToolTestController(FixtureController):
    """补工具 op 触达面的记录 stub:mouse_move 记录 + drag_to 双端记录。"""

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
def tool_ctx(test_context, monkeypatch):
    """共享 ctx 的工具测试夹具:controller 换装记录型 stub(monkeypatch
    自动还原,防污染 session 级共享 ctx);默认剧本 = 干净备战帧(个别
    用例要读屏时用;拖拽本身不读屏)。"""
    controller = _ToolTestController(test_context)
    controller.set_phases([{'frame': (_PREP_SCREEN, 'deployed_2star')}])
    monkeypatch.setattr(test_context, 'controller', controller)
    return test_context


def _make_op(tool_ctx, param) -> tuple[CwActionToolUseOp, _ToolTestController]:
    controller = tool_ctx.controller
    assert isinstance(controller, _ToolTestController)
    return CwActionToolUseOp(tool_ctx, param), controller   # env 缺省 None


def _attach_match_gs(tool_ctx, monkeypatch, xy: dict | None,
                     owned: list[str]) -> GameState:
    """挂假局(懒建 gs)并种子伴随域/名单/上阵视图,供自上报反查走通
    (与观察链同写入口 gs.observe;cw_match 经 monkeypatch 还原)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(tool_ctx, 'cw_match', match)
    gs = game_state_of(match.session)
    if xy is not None:
        gs.observe(gs.owned_equip_xy, xy, sig=_OBS)
    gs.observe(gs.equips, list(owned), sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=[None,
                                         Unit(char_id='罗刹', star=2,
                                              equips=[]),
                                         None, None],
                            back_slots=[None] * 6),
               sig=_OBS)
    return gs


def _attach_match(tool_ctx, monkeypatch) -> None:
    """只挂假局、不种装备域(用例只断言守卫或机械落点时用;入口检查要求有对局
    上下文,记账内容不在这些用例的断言面)。"""
    monkeypatch.setattr(tool_ctx, 'cw_match',
                        types.SimpleNamespace(session=types.SimpleNamespace()))


def test_guard_assertions(tool_ctx, monkeypatch) -> None:
    """参数不合法清单:target_kind 非法 / equip 缺目标坐标 / 源目标同格 /
    row 非法 / slot 越界 / back_slot_count 域外 → 构造 op 时抛 ValueError 带原因,零拖拽。"""
    _attach_match(tool_ctx, monkeypatch)
    controller = tool_ctx.controller
    cases = [
        (CwActionFurnaceUseParam(target_kind='both', tool_cx=1, tool_cy=2,
                                 tgt_cx=3, tgt_cy=4), '非法'),
        (CwActionFurnaceUseParam(target_kind='equip', tool_cx=1, tool_cy=2,
                                 tgt_cx=0, tgt_cy=0), '缺目标件坐标'),
        (CwActionFurnaceUseParam(target_kind='equip', tool_cx=5, tool_cy=6,
                                 tgt_cx=5, tgt_cy=6), '同格'),
        (CwActionWrenchUseParam(tool_cx=1, tool_cy=2, row='middle', slot=1), '非法'),
        (CwActionWrenchUseParam(tool_cx=1, tool_cy=2, row='front', slot=9), '越界'),
        (CwActionWrenchUseParam(tool_cx=1, tool_cy=2, row='back', slot=1,
                                back_slot_count=5), '域外'),
    ]
    for param, word in cases:
        with pytest.raises(ValueError, match=word):
            CwActionToolUseOp(tool_ctx, param)
        assert controller.recorded_drags == []


def test_equip_tgt_left_column_rejected_at_construction(
        tool_ctx, monkeypatch) -> None:
    """equip 模式落点在装备栏左列(tgt_cx=1768,槽 10..15 格心 x≈1768):
    构造 op 抛 ValueError 带纠正文案(引导改传同行右列槽),零拖拽
    (机器拖拽放到左列格会被游戏认成同行右列的装备,原因在查)。"""
    _attach_match(tool_ctx, monkeypatch)
    controller = tool_ctx.controller
    param = CwActionFurnaceUseParam(
        target_kind='equip', tool_cx=1842, tool_cy=151,
        tgt_cx=1768, tgt_cy=401, item_name='折叠小刀')
    with pytest.raises(ValueError) as exc_info:
        CwActionToolUseOp(tool_ctx, param)
    message = str(exc_info.value)
    assert '左列' in message and '右列' in message
    assert controller.recorded_drags == [] \
        and controller.recorded_mouse_moves == []


def test_left_column_source_with_same_row_right_target_passes(
        tool_ctx, monkeypatch) -> None:
    """方向规则正面形态:左列件当拖拽源不受守卫限制(拾取无限制),落点用
    同行右列槽 → 构造放行,拖拽双端按显式坐标透传。"""
    param = CwActionFurnaceUseParam(
        target_kind='equip', tool_cx=1768, tool_cy=401,
        tgt_cx=1843, tgt_cy=401, item_name='量产型装甲')
    _attach_match_gs(tool_ctx, monkeypatch,
                     xy={'冶金炉': [(1768, 401)], '量产型装甲': [(1843, 401)]},
                     owned=['冶金炉', '量产型装甲'])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert controller.recorded_drags == [((1768, 401), (1843, 401))]
    assert result.is_success


def test_char_mode_material_strip_source_unaffected(
        tool_ctx, monkeypatch) -> None:
    """守卫只看 equip 模式落点:char 模式源坐标在材料带左位(x<1800)照常
    构造并按档案拖点拖拽,不受波及。"""
    _attach_match(tool_ctx, monkeypatch)
    param = CwActionWrenchUseParam(tool_cx=1768, tool_cy=160, row='front',
                                   slot=1)
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(tool_ctx, '前排-1')
    assert controller.recorded_drags == [((1768, 160), expected)]
    assert result.is_success


def test_live_equip_drag_uses_explicit_coords(tool_ctx, monkeypatch) -> None:
    """实机形态(equip 模式):拖拽双端 = 显式坐标(落点取同行右列槽格心
    x≈1843),env=None 全链;正常记账帧 detail 不带拒单段。"""
    param = CwActionFurnaceUseParam(
        target_kind='equip', tool_cx=1660, tool_cy=120,
        tgt_cx=1843, tgt_cy=247, item_name='量产型装甲')
    _attach_match_gs(tool_ctx, monkeypatch,
                     xy={'冶金炉': [(1660, 120)], '量产型装甲': [(1843, 247)]},
                     owned=['冶金炉', '量产型装甲'])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert controller.recorded_mouse_moves == [(1660, 120)]
    assert controller.recorded_drags == [((1660, 120), (1843, 247))]
    assert result.is_success
    assert '记账拒单' not in (result.status or '')


def test_live_char_drag_resolves_archive_point(tool_ctx, monkeypatch) -> None:
    """实机形态(char 模式):终点 = 前排-N 档案派生拖点(中心 x + y1+21)。"""
    _attach_match(tool_ctx, monkeypatch)
    param = CwActionWrenchUseParam(tool_cx=1620, tool_cy=120, row='front',
                                   slot=2, back_slot_count=6,
                                   char_name='罗刹')
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(tool_ctx, '前排-2')
    assert controller.recorded_mouse_moves == [(1620, 120)]
    assert controller.recorded_drags == [((1620, 120), expected)]
    assert result.is_success


@pytest.mark.parametrize('back_slot_count,slot,area_name', [
    (7, 7, '后排7槽-7'),
    (8, 8, '后排8槽-8'),
    (9, 9, '后排9槽-9'),
])
def test_back_slot_beyond_six_resolves_archive(
        tool_ctx, monkeypatch, back_slot_count: int, slot: int, area_name: str) -> None:
    """后排 slot > 6 新行为:7/8/9 槽档 area 表解析(行为修复锁测)。"""
    _attach_match(tool_ctx, monkeypatch)
    param = CwActionWrenchUseParam(tool_cx=1620, tool_cy=120, row='back',
                                   slot=slot, back_slot_count=back_slot_count)
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(tool_ctx, area_name)
    assert controller.recorded_drags == [((1620, 120), expected)]
    assert result.is_success


def test_back_slot_count_defaults_to_observed_layout(tool_ctx, monkeypatch) -> None:
    """后排格数可不传:取对局状态里后排格数的观察值(观察到 7 格 → 按后排 7 槽档
    解析拖点)。"""
    _attach_match(tool_ctx, monkeypatch)
    gs = game_state_of(tool_ctx.cw_match.session)
    gs.observe(gs.back_layout, 7, sig=_OBS)
    param = CwActionWrenchUseParam(tool_cx=1620, tool_cy=120, row='back', slot=7)
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(tool_ctx, '后排7槽-7')
    assert controller.recorded_drags == [((1620, 120), expected)]
    assert result.is_success


def test_back_slot_count_missing_without_observation_fails(tool_ctx, monkeypatch) -> None:
    """后排格数没传、对局状态里也没有它的观察值(值是空,或仍是开局预填):带原因
    失败,零拖拽、零回执;用在装备上、穿到前排不受影响。"""
    _attach_match(tool_ctx, monkeypatch)
    gs = game_state_of(tool_ctx.cw_match.session)
    param = CwActionWrenchUseParam(tool_cx=1620, tool_cy=120, row='back', slot=2)
    op, controller = _make_op(tool_ctx, param)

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

    # 用在前排角色上:没有观察值也照常拖
    front_param = CwActionWrenchUseParam(tool_cx=1620, tool_cy=120, row='front',
                                          slot=1)
    op_front, controller_front = _make_op(tool_ctx, front_param)
    with fast_sleep(op_front):
        result_front = op_front.run()
    assert result_front.is_success
    assert len(controller_front.recorded_drags) == 1


def test_round_detail_carries_reject_code(tool_ctx, monkeypatch) -> None:
    """拒单帧 round detail:源坐标不在伴随域 → success + 拒单码段
    (特权卡双键反查拒单)。"""
    param = CwActionPrivilegeCardUseParam(
        target_kind='equip', tool_cx=1660, tool_cy=120,
        tgt_cx=1843, tgt_cy=247, item_name='武器大师')
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          xy={'特权赋予卡': [(1, 1)],
                              '武器大师': [(1843, 247)]},
                          owned=['特权赋予卡', '武器大师'])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单:tool_xy_unresolved' in (result.status or '')
    assert '拖拽已发生,账未落' in (result.status or '')
    assert len(controller.recorded_drags) == 1   # 拖拽照发(机械成功语义不变)
    assert gs.equips.value == ['特权赋予卡', '武器大师']   # 拒单零写


def test_round_detail_reject_on_inventory_missing(tool_ctx, monkeypatch) -> None:
    """记账拒单(名单缺条目):源坐标反查得到、名单里已没有它(特权赋予卡)
    → success + 状态文案带「记账拒单:tool_not_in_inventory(拖拽已发生,
    账未落;重新读屏后再动作)」段,控制器只收到一次拖拽(拒单回执代替
    异常重跑)。"""
    param = CwActionPrivilegeCardUseParam(
        target_kind='equip', tool_cx=1660, tool_cy=120,
        tgt_cx=1843, tgt_cy=247, item_name='武器大师')
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          xy={'特权赋予卡': [(1660, 120)],
                              '武器大师': [(1843, 247)]},
                          owned=['武器大师'])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单:tool_not_in_inventory' in (result.status or '')
    assert '重新读屏后再动作' in (result.status or '')
    assert len(controller.recorded_drags) == 1   # 只拖一次,不异常重跑
    assert gs.equips.value == ['武器大师']   # 拒单零写


def test_round_detail_clean_on_accounted_frame(tool_ctx, monkeypatch) -> None:
    """正常记账帧 detail 不含拒单段(锁 detail 组装形态)。"""
    param = CwActionPrivilegeCardUseParam(
        target_kind='equip', tool_cx=1660, tool_cy=120,
        tgt_cx=1843, tgt_cy=247, item_name='武器大师')
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          xy={'特权赋予卡': [(1660, 120)],
                              '武器大师': [(1843, 247)]},
                          owned=['特权赋予卡', '武器大师'])
    op, _ = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单' not in (result.status or '')
    assert gs.equips.value == ['武器大师·特权']   # 反查记账落账(变换同笔)


def test_sim_shape_mechanical_silent_report_walks(tool_ctx, monkeypatch
                                                  ) -> None:
    """sim 形态:port 关闭 → 机械零调用,自上报照走(占位反查记账)。
    占位 = 界外哨兵坐标(模拟 sim 占位同步形态),反查命中记账照落。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed',
                        lambda: False)
    param = CwActionPrivilegeCardUseParam(
        target_kind='equip', tool_cx=-1001, tool_cy=-1000,
        tgt_cx=-1002, tgt_cy=-1000, item_name='武器大师')
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          xy={'特权赋予卡': [(-1001, -1000)],
                              '武器大师': [(-1002, -1000)]},
                          owned=['特权赋予卡', '武器大师'])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert controller.recorded_drags == []
    assert controller.recorded_mouse_moves == []
    assert gs.equips.value == ['武器大师·特权']   # 反查命中占位,记账照走


def _attach_unknown_front_slot(tool_ctx, monkeypatch) -> None:
    """挂假局,上阵视图里前排第 2 格是未知件(有东西但认不出)。"""
    _attach_match(tool_ctx, monkeypatch)
    gs = game_state_of(tool_ctx.cw_match.session)
    gs.observe(gs.deployed, DeployedView(front_slots=[None, unknown_unit(), None, None],
                                         back_slots=[None] * 6), sig=_OBS)


def test_unknown_slot_rejected_at_construction(tool_ctx, monkeypatch) -> None:
    """拖到角色上的工具(取拆装扳手),目标格是未知件(有东西但认不出):构造 op 时抛 ValueError,
    文案含「是未知格」和「force_unknown=True」,零拖拽(出处:flow/action-op.md「带强制参数的拒绝」)。"""
    _attach_unknown_front_slot(tool_ctx, monkeypatch)
    controller = tool_ctx.controller

    with pytest.raises(ValueError) as exc_info:
        CwActionToolUseOp(tool_ctx, CwActionWrenchUseParam(
            tool_cx=1620, tool_cy=120, row='front', slot=2))

    message = str(exc_info.value)
    assert '前排第 2 格是未知格' in message and 'force_unknown=True' in message
    assert controller.recorded_drags == [] and controller.recorded_mouse_moves == []


def test_unknown_slot_forced_constructs(tool_ctx, monkeypatch) -> None:
    """同样的参数加 force_unknown=True:构造 op 不抛错,构造期不发拖拽。"""
    _attach_unknown_front_slot(tool_ctx, monkeypatch)

    _make_op(tool_ctx, CwActionWrenchUseParam(tool_cx=1620, tool_cy=120, row='front', slot=2,
                                              force_unknown=True))

    controller = tool_ctx.controller
    assert controller.recorded_drags == [] and controller.recorded_mouse_moves == []
