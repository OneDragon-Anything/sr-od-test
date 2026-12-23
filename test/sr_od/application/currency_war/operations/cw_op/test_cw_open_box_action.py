"""CwActionOpenBoxOp 参数面迁移执行体测试(harness 剧本 + 真建档派生)。

锁的设计约定(开简易武装箱参数面迁移形态;被测单一源 = cw_open_box_action):
- slot 必填(审计 bug 修复锁,开件族第三例收官):slot=None →
  构造 op 时抛 ValueError(文案含「必填」与 kind='supply_box' 双口径指引关键词)
  且零点击——迁移前该形态走 op 内 gs 现算分支(机械路径消费 game state
  + 双出口 AssertionError),迁移后响亮拒绝;
- 槽位越界:slot=0 / 负值 / 越界(≥10)→ 构造 op 时抛 ValueError 零点击(负下标
  回环防锁,下界显式闭合);
- 机械面全自持:点击 = 武装箱开启位-N 建档直查同名 area 中心(裸中心
  同源锁测,期望值从同源 yml 现算非手抄——派生域与 tome/bookcard 不同:
  点击目标是「武装箱开启位-N」开启按钮区,非「备战栏-N」槽位本体);
  mouse_move 先于 click(防吞点击口径顺序锁测);
- 零写锁测(占席件「开件零写 + 选卡清槽」两拍契约的开件拍,与 tome 同构):
  正常帧 round_success 且 gs bench 槽位表零变化(箱留席)+ box_card 登记在场
  且携被点开槽(overlay 登记锁测)+ round data 携 WorldDecl(next_screen =
  底层屏推导值、trigger='open_box'、slots=(slot,)——有声明携槽形态锁测)
  + detail 无拒单段(零写族恒 applied=True);
- 没有对局上下文(无局):入口失败零点击零上报零声明(不截图、不读、不点;
  状态文案指路先调开局原语);
- sim 形态(port 关闭)机械零调用,自上报照走(登记与声明照写);
  env=None 全链跑通;
- 目标格是未知格(有东西但认不出)→ 构造 op 时抛 ValueError、零点击;带 ``force_unknown=True``
  构造 op 不抛错(出处:flow/action-op.md「带强制参数的拒绝」)。
"""

import types

import pytest
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionOpenBoxParam,
)
from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl
from sr_od.application.currency_war.operations.cw_op.cw_open_box_action import (
    CwActionOpenBoxOp,
)
from sr_od.application.currency_war.sim import cw_sim_ports

_PREP_SCREEN = '货币战争-备战'
_OBS = ChannelSig(family='obs', actor='test')


class _OpenBoxTestController(FixtureController):
    """补开简易武装箱 op 触达面的记录 stub:mouse_move 记录 +
    mouse_move/click 相对顺序记录(防吞点击口径顺序锁测用)。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.recorded_mouse_moves: list[tuple[int, int]] = []
        self.recorded_events: list[tuple[str, tuple[int, int]]] = []

    def mouse_move(self, pos) -> None:
        pt = (int(pos.x), int(pos.y))
        self.recorded_mouse_moves.append(pt)
        self.recorded_events.append(('mouse_move', pt))

    def click(self, pos=None, press_time: float = 0, pc_alt: bool = False,
              gamepad_key: str | None = None) -> bool:
        if pos is not None:
            self.recorded_events.append(('click', (int(pos.x), int(pos.y))))
        return FixtureController.click(self, pos, press_time=press_time,
                                       pc_alt=pc_alt,
                                       gamepad_key=gamepad_key)


def _expected_center(ctx, area_name: str) -> tuple[int, int]:
    """期望点击点从同源 screen_info 档案现算(rect 中心;裸中心同源派生
    非手抄)。派生域 = 武装箱开启位-N area 族(开启按钮区)。"""
    area = ctx.screen_loader.get_area(_PREP_SCREEN, area_name)
    assert area is not None and area.pc_rect is not None, \
        f'真建档缺 area: {_PREP_SCREEN}/{area_name}'
    rect = area.pc_rect
    return ((rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2)


@pytest.fixture
def open_box_ctx(test_context, monkeypatch):
    """共享 ctx 的开简易武装箱测试夹具:controller 换装记录型 stub
    (monkeypatch 自动还原,防污染 session 级共享 ctx)。"""
    controller = _OpenBoxTestController(test_context)
    monkeypatch.setattr(test_context, 'controller', controller)
    return test_context


def _make_op(open_box_ctx, param: CwActionOpenBoxParam,
             ) -> tuple[CwActionOpenBoxOp, _OpenBoxTestController]:
    """构造 op(env 缺省 None = 缺省备战档形态,全链跑通锁测形态)。"""
    controller = open_box_ctx.controller
    assert isinstance(controller, _OpenBoxTestController)
    return CwActionOpenBoxOp(open_box_ctx, param), controller


def _attach_match_gs(open_box_ctx, monkeypatch,
                     bench_slots: list | None = None):
    """挂假局(懒建 gs)并种子 bench 视图,供自上报走通(与观察链同写入口
    gs.observe;cw_match 经 monkeypatch 还原。session 用 SimpleNamespace =
    可弱引用可挂属性,game_state_of 惰建单例跨调用稳定)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(open_box_ctx, 'cw_match', match)
    gs = game_state_of(match.session)
    gs.observe(gs.bench,
               BenchView(slots=bench_slots if bench_slots is not None
                         else [BenchSlot()] * 9),
               sig=_OBS)
    return gs


def _attach_match(open_box_ctx, monkeypatch) -> None:
    """只挂假局、不种 bench 视图(用例只断言守卫时用;入口检查要求有对局上下文,
    视图内容不在这些用例的断言面)。"""
    monkeypatch.setattr(open_box_ctx, 'cw_match',
                        types.SimpleNamespace(session=types.SimpleNamespace()))


def test_none_slot_guard_rejects(open_box_ctx, monkeypatch) -> None:
    """slot 必填(审计 bug 修复锁,第三例收官):slot=None →
    构造 op 时抛 ValueError(文案含「必填」与 kind='supply_box' 双口径指引关键词)
    且零点击——迁移前该形态走 op 内 gs 现算分支,迁移后响亮拒绝(报错点
    前移至参数面)。"""
    _attach_match(open_box_ctx, monkeypatch)
    controller = open_box_ctx.controller
    with pytest.raises(ValueError) as exc_info:
        CwActionOpenBoxOp(open_box_ctx, CwActionOpenBoxParam(slot=None))
    assert '必填' in str(exc_info.value)
    assert 'supply_box' in str(exc_info.value)      # 口径①指引关键词
    assert 'armory_boxes' in str(exc_info.value)    # 口径②指引关键词
    assert controller.recorded_events == []
    assert controller.recorded_clicks == []


def test_guard_assertions(open_box_ctx, monkeypatch) -> None:
    """槽位越界:slot=0 / 负值 / 越界(≥10)→ 构造 op 时抛 ValueError 且零点击
    (负下标回环防锁测——下界 1 显式闭合;备战栏建档 9 槽,10/99 越上界)。"""
    _attach_match(open_box_ctx, monkeypatch)
    controller = open_box_ctx.controller
    cases = [
        CwActionOpenBoxParam(slot=0),
        CwActionOpenBoxParam(slot=-1),
        CwActionOpenBoxParam(slot=-9),
        CwActionOpenBoxParam(slot=10),
        CwActionOpenBoxParam(slot=99),
    ]
    for param in cases:
        with pytest.raises(ValueError, match='越界'):
            CwActionOpenBoxOp(open_box_ctx, param)
        assert controller.recorded_events == []
        assert controller.recorded_clicks == []


def test_click_uses_armory_button_center_and_order(open_box_ctx,
                                                   monkeypatch) -> None:
    """实机形态(env=None 全链):mouse_move 先于 click 且两点 = 武装箱
    开启位-N 建档直查同名 area 中心(裸中心同源锁测;期望值派生源 = 武装
    箱开启位 area,非备战栏-N——本件与 tome/bookcard 同源锁测的派生域
    差异锚);零写锁测四合一:bench 槽位表零变化(箱留席)+ box_card 登记在场
    且携被点开槽 + round data 携 WorldDecl(trigger='open_box',next_screen =
    底层屏推导值,slots=(slot,))+ detail 无拒单段。"""
    gs = _attach_match_gs(
        open_box_ctx, monkeypatch,
        [BenchSlot()] * 4 + [BenchSlot(kind='supply_box')] + [BenchSlot()] * 4)
    op, controller = _make_op(open_box_ctx, CwActionOpenBoxParam(slot=5))
    with fast_sleep(op):
        result = op.run()
    expected = _expected_center(open_box_ctx, '武装箱开启位-5')
    assert controller.recorded_events == [('mouse_move', expected),
                                          ('click', expected)]
    assert result.is_success
    # 零写锁测:supply_box 槽零变化(开件拍零写,箱留席——离席归 pick_box_card
    # 上报清槽,不在开件时点写 bench 槽位表)
    assert gs.bench.value.slots[4].kind == 'supply_box'
    # overlay 登记锁测:武装箱四选一选卡画面在场(开件直登族)携被点开槽
    assert [(p.kind, p.slot) for p in gs.screen_changes.pending] == [('box_card', 5)]
    # detail 无拒单段锁测(零写族恒 applied=True,无拒单出口)
    assert '记账拒单' not in (result.status or '')
    assert '发出即上报' in (result.status or '')
    # 有声明形态锁测:round data 携 WorldDecl(无局种子 → 节点屏回退
    # 备战档 = 底层屏;trigger 挂 backend 开箱采样分派;slots 携被点开槽)
    assert isinstance(result.data, WorldDecl)
    assert result.data.next_screen == _PREP_SCREEN
    assert result.data.trigger == 'open_box'
    assert result.data.slots == (5,)


def test_no_match_context_fails_before_clicking(open_box_ctx,
                                                monkeypatch) -> None:
    """没有对局上下文(无局):入口检查先于点击与上报失败,零点击零声明。"""
    declared: list = []
    monkeypatch.setattr(cw_sim_ports, 'declare_world', declared.append)
    op, controller = _make_op(open_box_ctx, CwActionOpenBoxParam(slot=3))
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert controller.recorded_events == []
    assert controller.recorded_clicks == []
    assert declared == []
    assert result.data is None


def test_sim_shape_mechanical_silent_report_walks(open_box_ctx,
                                                  monkeypatch) -> None:
    """sim 形态:port 关闭 → 机械零调用(mouse_move/click 零执行,点击 +
    动画等待同 gate 静默跳过),自上报照走(两执行面同源;登记与声明照写)。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed',
                        lambda: False)
    gs = _attach_match_gs(
        open_box_ctx, monkeypatch,
        [BenchSlot(kind='supply_box')] + [BenchSlot()] * 8)
    op, controller = _make_op(open_box_ctx, CwActionOpenBoxParam(slot=1))
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert controller.recorded_mouse_moves == []
    assert controller.recorded_clicks == []
    assert controller.recorded_events == []
    assert gs.bench.value.slots[0].kind == 'supply_box'   # 零写族照零
    assert [(p.kind, p.slot) for p in gs.screen_changes.pending] == [('box_card', 1)]
    assert isinstance(result.data, WorldDecl)
    assert result.data.trigger == 'open_box'
    assert result.data.slots == (1,)


_UNKNOWN_BENCH = [BenchSlot(kind='unknown')] + [BenchSlot()] * 8


def test_unknown_slot_rejected_at_construction(open_box_ctx, monkeypatch) -> None:
    """目标格是未知格(有东西但认不出):构造 op 时抛 ValueError,文案含「是未知格」和
    「force_unknown=True」,零点击(出处:flow/action-op.md「带强制参数的拒绝」)。"""
    _attach_match_gs(open_box_ctx, monkeypatch, _UNKNOWN_BENCH)
    controller = open_box_ctx.controller

    with pytest.raises(ValueError) as exc_info:
        CwActionOpenBoxOp(open_box_ctx, CwActionOpenBoxParam(slot=1))

    message = str(exc_info.value)
    assert '备战席第 1 格是未知格' in message and 'force_unknown=True' in message
    assert controller.recorded_events == [] and controller.recorded_clicks == []


def test_unknown_slot_forced_constructs(open_box_ctx, monkeypatch) -> None:
    """同样的参数加 force_unknown=True:构造 op 不抛错,构造期不点击。"""
    _attach_match_gs(open_box_ctx, monkeypatch, _UNKNOWN_BENCH)

    _make_op(open_box_ctx, CwActionOpenBoxParam(slot=1, force_unknown=True))

    controller = open_box_ctx.controller
    assert controller.recorded_events == [] and controller.recorded_clicks == []
