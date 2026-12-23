"""CwActionToolUseOp 槽位参数化执行体测试(harness 剧本 + 真建档派生)。

锁的设计约定(工具原子契约切换后的参数面形态;被测单一源 = cw_tool_use_action):
- 源入参 = 装备栏 1 基槽位号 src_slot(七类通用,必填):非整数/越界(0 或上限外,
  上限只在实机判)= 构造 op 抛 ValueError 带原因,零拖拽;
- equip 目标入参 = 装备栏 1 基槽位号 slot(1..15,0 = 未传哨兵):缺传/非整数/越界
  (上限只在实机判)/带了 row = 构造 op 抛 ValueError 带原因,零拖拽;
- 实机落点守卫:equip 目标槽位在左列(slot 10..15)与顶部材料带(slot 1..3)构造 op
  即拒,零拖拽(左列 = 机器拖拽放到左列格会被游戏认成同一行右列的装备,原因在查;
  材料带只放消耗品,拖过去没有实机样本);左列的工具当拖拽源不受限;两条只在实机
  判,sim 不判;
- 同格判只在实机:src_slot == slot 构造 op 拒;sim 占位槽位号相邻不判才发得出
  工具原子;
- 拖点解析:源与 equip 目标 = 对局状态逐格读数 owned_equip_cells 那一格的名义格心
  (带「装备追踪中」下移量的格心原样当终点);char 模式终点 = screen_info 真档案
  rect 中心 x + y1+21(D-36 校准权威派生式,期望值从同源 yml 现算非手抄);
- 对局状态没就绪的运行时出口:装备栏读数没进对局状态 / 源或目标那一格没有元素 =
  带原因失败、零拖拽(构造期读数没就绪不判,留给 run);
- env 缺省 None 全链(机械半自持,零 env 消费);
- round detail 组装形态:记账拒单帧 detail 带「记账拒单:<码>(拖拽已发生,账未
  落;重新读屏后再动作)」段,正常记账帧不带;状态文案里的名字 op 从对局状态自读
  (参数面无名字字段),认不出写 unknown;
- sim 形态(port 关闭)机械零调用,自上报照走;产参(tool_use_params_of)→ 构造
  → 记账走到底的全程锁(占位格子相邻序号,构造不抛、零拖拽、落账);
- 拖到角色上时目标格是未知件(有东西但认不出)→ 构造 op 时抛 ValueError、零拖拽;带
  ``force_unknown=True`` 构造 op 不抛错(出处:flow/action-op.md「带强制参数的拒绝」);
- 源格或目标装备格是未知格(读数 name = unknown):构造 op 默认拒;带 force_unknown
  照常执行,源格未知 = 整笔不记(原因 forced_unknown:consume_skipped)、目标装备格
  未知 = 整笔不记(mutate_skipped),状态文案以「强制执行(目标是未知格);」开头,
  没记的账写明。

回执形态与没有对局上下文时的入口失败由注册表参数化测试统一锁
(operations/cw_op/test_action_registry.py),本文件只给需要的用例挂容器。
"""

import types
from collections.abc import Callable

import pytest
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_equip_env import (
    tool_use_params_of,
)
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
    """补工具 op 触达面的记录 stub:mouse_move 记录 + drag_to 双端记录;
    ``on_drag`` = 拖后钩子(模拟机械拖拽后观察线程刷新读数的窗口),默认 None。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.recorded_mouse_moves: list[tuple[int, int]] = []
        self.recorded_drags: list[tuple[tuple[int, int] | None,
                                        tuple[int, int]]] = []
        self.on_drag: Callable[[], None] | None = None

    def mouse_move(self, pos) -> None:
        self.recorded_mouse_moves.append((int(pos.x), int(pos.y)))

    def drag_to(self, end, start=None, duration: float = 0.5,
                *, timing=None) -> None:
        start_pt = ((int(start.x), int(start.y)) if start is not None
                    else None)
        self.recorded_drags.append((start_pt, (int(end.x), int(end.y))))
        if self.on_drag is not None:
            self.on_drag()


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


def _cell(slot: int, name: str, cx: int, cy: int) -> dict:
    """对局状态逐格读数元素(名字空串 = 认不出的格)。"""
    return {'slot': slot, 'name': name, 'cx': cx, 'cy': cy}


def _attach_match_gs(tool_ctx, monkeypatch, owned: list[str],
                     cells: list[dict] | None = None) -> GameState:
    """挂假局(懒建 gs)并种子逐格读数/名单/上阵视图,供自上报取格走通
    (与观察链同写入口 gs.observe;cw_match 经 monkeypatch 还原)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(tool_ctx, 'cw_match', match)
    gs = game_state_of(match.session)
    if cells is not None:
        gs.observe(gs.owned_equip_cells, list(cells), sig=_OBS)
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
    """参数不合法清单:target_kind 非法 / equip 缺目标槽位 / 槽位号非整数 /
    槽位越界 / equip 带 row / src_slot 非整数或越界(0 与上限外)/
    char row 非法 / char slot 越界 / back_slot_count 域外 → 构造 op 时抛
    ValueError 带原因,零拖拽。"""
    _attach_match(tool_ctx, monkeypatch)
    controller = tool_ctx.controller
    cases = [
        (CwActionFurnaceUseParam(target_kind='both', src_slot=1,
                                 slot=4), '非法'),
        (CwActionFurnaceUseParam(target_kind='equip', src_slot=1),
         '缺目标槽位'),
        (CwActionFurnaceUseParam(target_kind='equip', src_slot=1,
                                 slot=2.5), '整数'),
        (CwActionFurnaceUseParam(target_kind='equip', src_slot=1,
                                 slot=16), '越界'),
        (CwActionFurnaceUseParam(target_kind='equip', src_slot=1,
                                 slot=4, row='front'), 'row'),
        (CwActionFurnaceUseParam(target_kind='equip', src_slot=2.5,
                                 slot=4), '整数'),
        (CwActionFurnaceUseParam(target_kind='equip', src_slot=0,
                                 slot=4), '越界'),
        (CwActionFurnaceUseParam(target_kind='equip', src_slot=16,
                                 slot=4), '越界'),
        (CwActionWrenchUseParam(src_slot=1, row='middle', slot=1), '非法'),
        (CwActionWrenchUseParam(src_slot=1, row='front', slot=9), '越界'),
        (CwActionWrenchUseParam(src_slot=1, row='back', slot=1,
                                back_slot_count=5), '域外'),
    ]
    for param, word in cases:
        with pytest.raises(ValueError, match=word):
            CwActionToolUseOp(tool_ctx, param)
        assert controller.recorded_drags == []


def test_equip_tgt_left_column_rejected_at_construction(
        tool_ctx, monkeypatch) -> None:
    """实机落点守卫:equip 目标槽位在装备栏左列(slot=10..15)构造 op 抛
    ValueError 带纠正文案,零拖拽(机器拖拽放到左列格会被游戏认成同行右列的
    装备,原因在查);顶部材料带(slot=1..3)同样拒(那一行只放消耗品,
    拖过去没有实机样本)。"""
    _attach_match(tool_ctx, monkeypatch)
    controller = tool_ctx.controller
    with pytest.raises(ValueError) as exc_info:
        CwActionToolUseOp(tool_ctx, CwActionFurnaceUseParam(
            target_kind='equip', src_slot=4, slot=10))
    assert '左列' in str(exc_info.value)
    with pytest.raises(ValueError) as exc_info:
        CwActionToolUseOp(tool_ctx, CwActionFurnaceUseParam(
            target_kind='equip', src_slot=4, slot=1))
    assert '材料带' in str(exc_info.value)
    assert controller.recorded_drags == [] \
        and controller.recorded_mouse_moves == []


def test_left_column_source_with_same_row_right_target_passes(
        tool_ctx, monkeypatch) -> None:
    """方向规则正面形态:左列件当拖拽源不受守卫限制(拾取无限制),目标传右列
    槽位号(slot=4)→ 构造放行,拖拽起点与终点都 = 对局状态里那一格的名义格心。"""
    param = CwActionFurnaceUseParam(
        target_kind='equip', src_slot=12, slot=4)
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['冶金炉', '量产型装甲'],
                          cells=[_cell(4, '量产型装甲', 1843, 247),
                                 _cell(12, '冶金炉', 1768, 397)])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert controller.recorded_drags == [((1768, 397), (1843, 247))]
    assert result.is_success
    assert '量产型装甲' not in (gs.equips.value or [])   # 记账落账(变异同笔)


def test_char_mode_material_strip_source_unaffected(
        tool_ctx, monkeypatch) -> None:
    """守卫只看 equip 模式落点:char 模式源槽位在材料带段(src_slot=1)照常
    构造并按档案拖点拖拽,不受波及。"""
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['拆装扳手'],
                     cells=[_cell(1, '拆装扳手', 1768, 160)])
    param = CwActionWrenchUseParam(src_slot=1, row='front', slot=1)
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(tool_ctx, '前排-1')
    assert controller.recorded_drags == [((1768, 160), expected)]
    assert result.is_success


def test_live_equip_drag_targets_state_cell_center(tool_ctx, monkeypatch
                                                   ) -> None:
    """实机形态(equip 模式):起点与终点 = 对局状态逐格读数里源格与目标格的
    名义格心,env=None 全链;正常记账帧 detail 不带拒单段,状态文案里的名字
    取自对局状态(源 = 源格名字,目标 = 目标格名字;参数面无名字字段)。"""
    param = CwActionFurnaceUseParam(
        target_kind='equip', src_slot=4, slot=7)
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['冶金炉', '量产型装甲'],
                          cells=[_cell(4, '冶金炉', 1660, 120),
                                 _cell(7, '量产型装甲', 1843, 472)])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert controller.recorded_mouse_moves == [(1660, 120)]
    assert controller.recorded_drags == [((1660, 120), (1843, 472))]
    assert result.is_success
    assert '冶金炉(冶金炉) → 装备栏第7格(量产型装甲) 拖曳已发' in (result.status or '')
    assert '记账拒单' not in (result.status or '')
    assert '冶金炉' not in (gs.equips.value or [])   # 记账落账


def test_equip_drag_uses_tracking_offset_cell_center(tool_ctx, monkeypatch
                                                     ) -> None:
    """带「装备追踪中」下移量(+24)的格心原样当终点:对局状态里的名义格心已含
    下移量,op 不换算。"""
    param = CwActionFurnaceUseParam(
        target_kind='equip', src_slot=4, slot=7)
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['冶金炉', '量产型装甲'],
                     cells=[_cell(4, '冶金炉', 1660, 120),
                            _cell(7, '量产型装甲', 1843, 496)])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert controller.recorded_drags == [((1660, 120), (1843, 496))]
    assert result.is_success


def test_equip_empty_cell_rejected_at_construction(tool_ctx, monkeypatch
                                                   ) -> None:
    """目标是装备而读数读到了、那一格是空格(没有元素):构造 op 抛 ValueError
    带纠正文案(换最近一次读屏里有元素的槽位号),零拖拽。"""
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['冶金炉'],
                     cells=[_cell(4, '冶金炉', 1660, 120),
                            _cell(5, '折叠小刀', 1843, 247)])
    controller = tool_ctx.controller
    with pytest.raises(ValueError) as exc_info:
        CwActionToolUseOp(tool_ctx, CwActionFurnaceUseParam(
            target_kind='equip', src_slot=4, slot=7))
    message = str(exc_info.value)
    assert '目标那一格是空格' in message and '第 7 格' in message
    assert controller.recorded_drags == []


def test_src_empty_cell_rejected_at_construction(tool_ctx, monkeypatch) -> None:
    """源槽位那一格是空格(没有元素):构造 op 抛 ValueError 带纠正文案
    (换最近一次读屏里有元素的槽位号),零拖拽(源键先于目标键)。"""
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['冶金炉'],
                     cells=[_cell(5, '折叠小刀', 1843, 247)])
    controller = tool_ctx.controller
    with pytest.raises(ValueError) as exc_info:
        CwActionToolUseOp(tool_ctx, CwActionFurnaceUseParam(
            target_kind='equip', src_slot=4, slot=5))
    message = str(exc_info.value)
    assert '源那一格是空格' in message and '第 4 格' in message
    assert controller.recorded_drags == []


def test_equip_reading_unready_fails_at_run(tool_ctx, monkeypatch) -> None:
    """装备栏逐格读数没进对局状态(没读屏或模板未加载):构造期不判,运行时
    带原因失败、零拖拽。"""
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['冶金炉'])
    param = CwActionFurnaceUseParam(
        target_kind='equip', src_slot=4, slot=7)
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没有装备栏读数' in (result.status or '')
    assert '先调一次 analyze_screen 再动作' in (result.status or '')
    assert controller.recorded_drags == [] \
        and controller.recorded_mouse_moves == []


def test_equip_cell_missing_at_run_fails_zero_drag(tool_ctx, monkeypatch
                                                   ) -> None:
    """构造时读数没就绪(不判),运行前读数进来了但目标那一格没有元素(读数旧了):
    运行时带原因失败、零拖拽。"""
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['冶金炉'])
    param = CwActionFurnaceUseParam(
        target_kind='equip', src_slot=4, slot=7)
    op, controller = _make_op(tool_ctx, param)   # 构造期读数未就绪,不判
    gs.observe(gs.owned_equip_cells,
               [_cell(4, '冶金炉', 1660, 120),
                _cell(5, '折叠小刀', 1843, 247)], sig=_OBS)   # 运行前读数进来,没有第 7 格
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '装备栏读数里没有第 7 格' in (result.status or '')
    assert controller.recorded_drags == []


def test_equip_unknown_cell_default_reject_and_forced_skips_account(
        tool_ctx, monkeypatch) -> None:
    """目标装备格是未知格(读数 name = unknown,对局状态里名字是空串):
    默认构造 op 抛 ValueError 带纠正文案、零拖拽;带 force_unknown=True 照常
    执行——拖拽发出、整笔不记(工具消耗也不记),状态文案以
    「强制执行(目标是未知格);」开头并写明没记的账(出处
    flow/action-op.md「带强制参数的拒绝」;消耗与效果同笔禁拆两笔)。"""
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['冶金炉', '量产型装甲'],
                          cells=[_cell(4, '冶金炉', 1660, 120),
                                 _cell(7, '', 1843, 472)])   # 名字空串 = 认不出
    controller = tool_ctx.controller
    with pytest.raises(ValueError) as exc_info:
        CwActionToolUseOp(tool_ctx, CwActionFurnaceUseParam(
            target_kind='equip', src_slot=4, slot=7))
    assert '是未知格' in str(exc_info.value)
    assert controller.recorded_drags == []

    op, controller = _make_op(tool_ctx, CwActionFurnaceUseParam(
        target_kind='equip', src_slot=4, slot=7,
        force_unknown=True))
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert len(controller.recorded_drags) == 1
    assert '强制执行(目标是未知格);' in (result.status or '')
    assert 'forced_unknown:mutate_skipped' in (result.status or '')
    assert list(gs.equips.value or []) == ['冶金炉', '量产型装甲']   # 整笔不记


def test_unknown_src_cell_default_reject_and_forced_skips_account(
        tool_ctx, monkeypatch) -> None:
    """源格是未知格(有东西但认不出):默认构造 op 抛 ValueError、零拖拽;
    带 force_unknown=True 照常执行——拖拽发出、消耗笔算不出(工具名未知,
    严格摘除没法做),整笔不记(原因 forced_unknown:consume_skipped)。"""
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['冶金炉', '量产型装甲'],
                          cells=[_cell(4, '', 1660, 120),   # 源格认不出
                                 _cell(7, '量产型装甲', 1843, 472)])
    controller = tool_ctx.controller
    with pytest.raises(ValueError) as exc_info:
        CwActionToolUseOp(tool_ctx, CwActionFurnaceUseParam(
            target_kind='equip', src_slot=4, slot=7))
    assert '是未知格' in str(exc_info.value)
    assert controller.recorded_drags == []

    op, controller = _make_op(tool_ctx, CwActionFurnaceUseParam(
        target_kind='equip', src_slot=4, slot=7,
        force_unknown=True))
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert len(controller.recorded_drags) == 1
    assert '强制执行(目标是未知格);' in (result.status or '')
    assert 'forced_unknown:consume_skipped' in (result.status or '')
    assert list(gs.equips.value or []) == ['冶金炉', '量产型装甲']   # 整笔不记


def test_same_cell_rejected_live_only(tool_ctx, monkeypatch) -> None:
    """实机同格判:src_slot == slot 构造 op 拒(同格自拖非法);sim 形态
    (机械 IO 不可达)占位槽位号没有几何意义,不判。"""
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['冶金炉'],
                     cells=[_cell(4, '冶金炉', 1660, 120)])
    controller = tool_ctx.controller
    with pytest.raises(ValueError, match='同格'):
        CwActionToolUseOp(tool_ctx, CwActionFurnaceUseParam(
            target_kind='equip', src_slot=4, slot=4))
    assert controller.recorded_drags == []

    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed',
                        lambda: False)
    op, controller = _make_op(tool_ctx, CwActionFurnaceUseParam(
        target_kind='equip', src_slot=4, slot=4))
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert controller.recorded_drags == []   # sim 机械零调用


def test_live_char_drag_resolves_archive_point(tool_ctx, monkeypatch) -> None:
    """实机形态(char 模式):起点 = 源格名义格心,终点 = 前排-N 档案派生拖点
    (中心 x + y1+21);状态文案目标名 = 上阵视图那一位的 char_id(从对局状态自读)。"""
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['拆装扳手'],
                     cells=[_cell(4, '拆装扳手', 1620, 120)])
    param = CwActionWrenchUseParam(src_slot=4, row='front',
                                   slot=2, back_slot_count=6)
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(tool_ctx, '前排-2')
    assert controller.recorded_mouse_moves == [(1620, 120)]
    assert controller.recorded_drags == [((1620, 120), expected)]
    assert result.is_success
    assert '拆装扳手(拆装扳手) → front-2(罗刹) 拖曳已发' in (result.status or '')


@pytest.mark.parametrize('back_slot_count,slot,area_name', [
    (7, 7, '后排7槽-7'),
    (8, 8, '后排8槽-8'),
    (9, 9, '后排9槽-9'),
])
def test_back_slot_beyond_six_resolves_archive(
        tool_ctx, monkeypatch, back_slot_count: int, slot: int, area_name: str) -> None:
    """后排 slot > 6 新行为:7/8/9 槽档 area 表解析(行为修复锁测)。"""
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['拆装扳手'],
                     cells=[_cell(4, '拆装扳手', 1620, 120)])
    param = CwActionWrenchUseParam(src_slot=4, row='back',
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
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['拆装扳手'],
                     cells=[_cell(4, '拆装扳手', 1620, 120)])
    gs = game_state_of(tool_ctx.cw_match.session)
    gs.observe(gs.back_layout, 7, sig=_OBS)
    param = CwActionWrenchUseParam(src_slot=4, row='back', slot=7)
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    expected = _expected_drag_point(tool_ctx, '后排7槽-7')
    assert controller.recorded_drags == [((1620, 120), expected)]
    assert result.is_success


def test_back_slot_count_missing_without_observation_fails(tool_ctx, monkeypatch) -> None:
    """后排格数没传、对局状态里也没有它的观察值(值是空,或仍是开局预填):带原因
    失败,零拖拽、零回执;用在装备上、穿到前排不受影响。"""
    _attach_match_gs(tool_ctx, monkeypatch,
                     owned=['拆装扳手'],
                     cells=[_cell(4, '拆装扳手', 1620, 120)])
    gs = game_state_of(tool_ctx.cw_match.session)
    param = CwActionWrenchUseParam(src_slot=4, row='back', slot=2)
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
    front_param = CwActionWrenchUseParam(src_slot=4, row='front', slot=1)
    op_front, controller_front = _make_op(tool_ctx, front_param)
    with fast_sleep(op_front):
        result_front = op_front.run()
    assert result_front.is_success
    assert len(controller_front.recorded_drags) == 1


def test_round_detail_carries_reject_code(tool_ctx, monkeypatch) -> None:
    """拒单帧 round detail:拖后观察线程刷新读数、源槽位那格不在新读数里
    (连用两件不重读屏的形态)→ success + 拒单码段(特权卡双槽取格拒单)。"""
    param = CwActionPrivilegeCardUseParam(
        target_kind='equip', src_slot=4, slot=7)
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['特权赋予卡', '武器大师'],
                          cells=[_cell(4, '特权赋予卡', 1660, 120),
                                 _cell(7, '武器大师', 1843, 472)])
    op, controller = _make_op(tool_ctx, param)
    controller.on_drag = (
        lambda: gs.observe(gs.owned_equip_cells,
                           [_cell(7, '武器大师', 1843, 472)], sig=_OBS))
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单:tool_src_slot_unresolved' in (result.status or '')
    assert '拖拽已发生,账未落' in (result.status or '')
    assert len(controller.recorded_drags) == 1   # 拖拽照发(机械成功语义不变)
    assert gs.equips.value == ['特权赋予卡', '武器大师']   # 拒单零写


def test_round_detail_reject_on_inventory_missing(tool_ctx, monkeypatch) -> None:
    """记账拒单(名单缺条目):源槽位取格得到、名单里已没有它(特权赋予卡)
    → success + 状态文案带「记账拒单:tool_not_in_inventory(拖拽已发生,
    账未落;重新读屏后再动作)」段,控制器只收到一次拖拽(拒单回执代替
    异常重跑)。"""
    param = CwActionPrivilegeCardUseParam(
        target_kind='equip', src_slot=4, slot=7)
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['武器大师'],
                          cells=[_cell(4, '特权赋予卡', 1660, 120),
                                 _cell(7, '武器大师', 1843, 472)])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单:tool_not_in_inventory' in (result.status or '')
    assert '重新读屏后再动作' in (result.status or '')
    assert len(controller.recorded_drags) == 1   # 只拖一次,不异常重跑
    assert gs.equips.value == ['武器大师']   # 拒单零写


def test_round_detail_reject_on_target_missing(tool_ctx, monkeypatch) -> None:
    """记账拒单(目标键):目标格元素有名字、库存名单缺它(连用两件不重读屏
    的形态)→ success + 「记账拒单:tool_target_slot_unresolved」段,零写。"""
    param = CwActionPrivilegeCardUseParam(
        target_kind='equip', src_slot=4, slot=7)
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['特权赋予卡'],
                          cells=[_cell(4, '特权赋予卡', 1660, 120),
                                 _cell(7, '武器大师', 1843, 472)])
    op, controller = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单:tool_target_slot_unresolved' in (result.status or '')
    assert len(controller.recorded_drags) == 1
    assert gs.equips.value == ['特权赋予卡']   # 拒单零写


def test_round_detail_clean_on_accounted_frame(tool_ctx, monkeypatch) -> None:
    """正常记账帧 detail 不含拒单段(锁 detail 组装形态)。"""
    param = CwActionPrivilegeCardUseParam(
        target_kind='equip', src_slot=4, slot=7)
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['特权赋予卡', '武器大师'],
                          cells=[_cell(4, '特权赋予卡', 1660, 120),
                                 _cell(7, '武器大师', 1843, 472)])
    op, _ = _make_op(tool_ctx, param)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert '记账拒单' not in (result.status or '')
    assert gs.equips.value == ['武器大师·特权']   # 取格记账落账(变换同笔)


def test_sim_shape_tool_atom_walks_end_to_end(tool_ctx, monkeypatch) -> None:
    """sim 形态全程锁(批次出口判据的测试半):模拟局形态下参数由
    ``tool_use_params_of`` 产出(占位格子序号相邻)→ 构造 op 不被同格/
    左列/材料带/越界拒掉(三条只在实机判)→ 机械零调用 → 自上报记账落账
    (对局状态里工具少一件、目标件变了)。只跑通产参不算过。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed',
                        lambda: False)
    gs = _attach_match_gs(tool_ctx, monkeypatch,
                          owned=['特权赋予卡', '武器大师'],
                          cells=[_cell(1, '特权赋予卡', -1001, -1000),
                                 _cell(2, '武器大师', -1002, -1000)])
    params, skipped = tool_use_params_of(
        gs, [('特权赋予卡', 'privilege_upgrade', '武器大师')])
    assert skipped == 0 and len(params) == 1
    param = params[0]
    assert isinstance(param, CwActionPrivilegeCardUseParam)
    assert param.src_slot == 1   # 源槽位号 = 占位格子序号(与坐标同一个序号)
    assert param.slot == 2   # 目标槽位号 = 占位格子序号(与坐标同一个序号)
    op, controller = _make_op(tool_ctx, param)   # 构造不抛(sim 不判几何守卫)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert controller.recorded_drags == []
    assert controller.recorded_mouse_moves == []
    assert gs.equips.value == ['武器大师·特权']   # 记账落账(工具 −1、目标变换)


def _attach_unknown_front_slot(tool_ctx, monkeypatch) -> None:
    """挂假局,上阵视图里前排第 2 格是未知件(有东西但认不出),源格正常。"""
    _attach_match(tool_ctx, monkeypatch)
    gs = game_state_of(tool_ctx.cw_match.session)
    gs.observe(gs.owned_equip_cells,
               [_cell(4, '拆装扳手', 1620, 120)], sig=_OBS)
    gs.observe(gs.deployed, DeployedView(front_slots=[None, unknown_unit(), None, None],
                                         back_slots=[None] * 6), sig=_OBS)


def test_unknown_slot_rejected_at_construction(tool_ctx, monkeypatch) -> None:
    """拖到角色上的工具(取拆装扳手),目标格是未知件(有东西但认不出):构造 op 时抛 ValueError,
    文案含「是未知格」和「force_unknown=True」,零拖拽(出处:flow/action-op.md「带强制参数的拒绝」)。"""
    _attach_unknown_front_slot(tool_ctx, monkeypatch)
    controller = tool_ctx.controller

    with pytest.raises(ValueError) as exc_info:
        CwActionToolUseOp(tool_ctx, CwActionWrenchUseParam(
            src_slot=4, row='front', slot=2))

    message = str(exc_info.value)
    assert '前排第 2 格是未知格' in message and 'force_unknown=True' in message
    assert controller.recorded_drags == [] and controller.recorded_mouse_moves == []


def test_unknown_slot_forced_constructs(tool_ctx, monkeypatch) -> None:
    """同样的参数加 force_unknown=True:构造 op 不抛错,构造期不发拖拽。"""
    _attach_unknown_front_slot(tool_ctx, monkeypatch)

    _make_op(tool_ctx, CwActionWrenchUseParam(src_slot=4, row='front', slot=2,
                                              force_unknown=True))

    controller = tool_ctx.controller
    assert controller.recorded_drags == [] and controller.recorded_mouse_moves == []
