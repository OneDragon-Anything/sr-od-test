"""TlAaEquipQuadrant 的构造校验、节点图与流程测试(任务 6.6)。

锁设计约定(details/anomaly-arbitration.md §5.3、details/three-modes-blockers.md §9 第 18 到 20 行):
- 构造校验:buff_slot 非 1 到 3 抛 ValueError;
- 节点图:3 节点 4 条精确边,无死边,起始节点 = 打开裁决象限;
- 正常全链:王棋编队默认帧点加号 → 裁决象限三选一帧点卡片 → 点装配效果 →
  回王棋编队帧成功,三次点击各落入建档区域;
- 未点确认绝不假成功:点完卡片弹窗异常消失回王棋编队,确认节点因
  _confirm_clicks == 0 退回打开节点重开重选,确认点击后才成功;
- 确认观察冷却:点完装配效果下一轮弹窗未关时只观察不点击,
  再下一轮回到王棋编队即成功,装配效果总点击数为 1;
- 三个节点各自的 6 次连点上限:画面不动点满 6 次转失败、不再点第 7 次;
  第 6 次点完到达算成功;找不到按钮的重试轮不计入确认点击计数。

认画面打桩(不跑真识别):桩按剧本当前帧的画面名应答,画面名不在候选列表
里就返回 None;找按钮照存档帧真识别。帧缺失时整条用例跳过。
"""

from __future__ import annotations

from collections.abc import Callable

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
from sr_od.application.treasures_lightward.operations.anomaly_arbitration.quadrant_equip import (
    TlAaEquipQuadrant,
)

_KING_SCREEN = '异相仲裁-王棋编队'
_QUAD_SCREEN = '异相仲裁-裁决象限'
_KING_FRAME = (_KING_SCREEN, '默认')
_QUAD_FRAME = (_QUAD_SCREEN, '三选一')
_SELECT_FRAME = ('异相仲裁-选关', '默认')
_CLICK_LIMIT = 6  #: 设计定的连点上限。故意写死、不从被测代码的常量取:常量被改时上限用例要变红


class _WatchedEquip(WatchdogOperationMixin, TlAaEquipQuadrant):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx, buff_slot: int = 1) -> None:
        TlAaEquipQuadrant.__init__(self, ctx, buff_slot=buff_slot)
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


def _stub_screen_check(
    monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController, phases: list[dict],
    lie_frames: dict[tuple[str, str], str] | None = None,
) -> None:
    """认画面打桩(不跑真识别):按剧本当前帧的画面名应答,画面名不在候选列表里
    返回 None(与框架认不出画面一致)。lie_frames 里的帧谎报成映射的画面名
    (制造「桩认出弹窗、但截图上找不到按钮」的画面异常)。"""
    def _fake_check_screen(self, screen=None, screen_name_list=None, crop_first=False):
        current = phases[ctrl.phase_idx]['frame'][0]
        if lie_frames and phases[ctrl.phase_idx]['frame'] in lie_frames:
            current = lie_frames[phases[ctrl.phase_idx]['frame']]
        if screen_name_list is not None and current in screen_name_list:
            return current
        return None

    monkeypatch.setattr(TlAaEquipQuadrant, 'check_and_update_current_screen',
                        _fake_check_screen)


def _click_trace(
    ctrl: FixtureController, monkeypatch: pytest.MonkeyPatch,
    current_node: Callable[[], str],
) -> list[tuple[str, Point]]:
    """记下每次点击:当时在哪个节点、点在哪(区域互斥时按落点即知点的哪个区域)。"""
    trace: list[tuple[str, Point]] = []
    orig_click = ctrl.click

    def _click(pos=None, press_time=0, pc_alt=False, gamepad_key=None) -> bool:
        if pos is not None:
            trace.append((current_node(), Point(int(pos.x), int(pos.y))))
        return orig_click(pos, press_time=press_time, pc_alt=pc_alt, gamepad_key=gamepad_key)

    monkeypatch.setattr(ctrl, 'click', _click)
    return trace


def test_validate_buff_slot(test_context: SrTestContext) -> None:
    """buff_slot 非 1 到 3 抛 ValueError,合法值构造不抛。"""
    with pytest.raises(ValueError, match='1-3'):
        TlAaEquipQuadrant(test_context, buff_slot=0)
    with pytest.raises(ValueError, match='1-3'):
        TlAaEquipQuadrant(test_context, buff_slot=4)
    for slot in (1, 2, 3):
        assert TlAaEquipQuadrant(test_context, buff_slot=slot)._buff_slot == slot


def test_node_graph_three_nodes_four_edges(test_context: SrTestContext) -> None:
    """3 节点 4 条精确边:每条 (起点, 状态) 唯一、无死边、起始节点为打开裁决象限;
    「装配完成」无出边(整个 op 成功结束),三个节点各挂到正确的前驱。"""
    op = TlAaEquipQuadrant(test_context, buff_slot=1)
    start, nodes, edges = op._analyse_node_annotations()
    node_names = {n.cn for n in nodes}
    assert start is not None and start.cn == '打开裁决象限', f'起始节点应为打开裁决象限:{start}'
    assert node_names == {'打开裁决象限', '选择增益卡片', '确认装配效果'}, f'节点集不对:{node_names}'
    expected_edges = [
        ('打开裁决象限', '选择增益卡片', 'POPUP_OPEN'),
        ('选择增益卡片', '确认装配效果', 'CARD_SELECTED'),
        ('选择增益卡片', '打开裁决象限', 'POPUP_CLOSED'),
        ('确认装配效果', '打开裁决象限', 'POPUP_CLOSED'),
    ]
    keyed = [(e.node_from.cn, e.node_to.cn, e.status) for e in edges]
    assert len(edges) == 4, f'应恰 4 条边:{keyed}'
    for from_cn, to_cn, status in expected_edges:
        matched = [e for e in edges
                   if e.node_from.cn == from_cn and e.node_to.cn == to_cn and e.status == status]
        assert len(matched) == 1, f'边 {from_cn} --{status}--> {to_cn} 应唯一:{keyed}'


def test_full_chain_clicks_landed_areas(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """正常全链:王棋编队默认帧点加号 → 三选一帧点卡片-增益1 → 点装配效果 →
    回王棋编队帧成功;三次点击各落入建档区域。"""
    _require_screens(test_context, [_KING_FRAME, _QUAD_FRAME])
    phases = [
        {'frame': _KING_FRAME,
         'exit': ('on_click_in', _KING_SCREEN, '按钮-裁决象限加号')},
        {'frame': _QUAD_FRAME,
         'exit': ('on_click_in', _QUAD_SCREEN, '卡片-增益1')},
        {'frame': _QUAD_FRAME,
         'exit': ('on_click_in', _QUAD_SCREEN, '按钮-装配效果')},
        {'frame': _KING_FRAME},
    ]
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, fixture_controller, phases)
    op = _WatchedEquip(test_context, buff_slot=1)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, f'正常全链应成功:{result.status!r}'
    assert result.status == '装配完成', f'应以装配完成收场:{result.status!r}'
    assert _clicks_in(test_context, fixture_controller,
                      _KING_SCREEN, '按钮-裁决象限加号') == 1, (
        f'开弹窗应恰点 1 次加号:{fixture_controller.recorded_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _QUAD_SCREEN, '卡片-增益1') == 1, (
        f'应恰点 1 次增益1卡:{fixture_controller.recorded_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _QUAD_SCREEN, '按钮-装配效果') == 1, (
        f'应恰点 1 次装配效果:{fixture_controller.recorded_clicks}')
    assert op._open_clicks == 1 and op._select_clicks == 1 and op._confirm_clicks == 1


def test_no_confirm_no_fake_success(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """未点确认弹窗异常消失绝不假成功:点完卡片回王棋编队,确认节点因
    _confirm_clicks == 0 退回打开节点重开重选,重新确认后才成功。
    全程装配效果只在重选后点过 1 次。"""
    _require_screens(test_context, [_KING_FRAME, _QUAD_FRAME])
    phases = [
        {'frame': _KING_FRAME,
         'exit': ('on_click_in', _KING_SCREEN, '按钮-裁决象限加号')},
        {'frame': _QUAD_FRAME,
         'exit': ('on_click_in', _QUAD_SCREEN, '卡片-增益1')},
        {'frame': _KING_FRAME,
         'exit': ('on_click_in', _KING_SCREEN, '按钮-裁决象限加号')},
        {'frame': _QUAD_FRAME,
         'exit': ('on_click_in', _QUAD_SCREEN, '卡片-增益1')},
        {'frame': _QUAD_FRAME,
         'exit': ('on_click_in', _QUAD_SCREEN, '按钮-装配效果')},
        {'frame': _KING_FRAME},
    ]
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, fixture_controller, phases)
    op = _WatchedEquip(test_context, buff_slot=1)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == '装配完成', (
        f'重开重选后应装配完成:{result.status!r}')
    assert op._confirm_clicks == 1, (
        f'不会零确认点击就成功,确认计数应为 1:{op._confirm_clicks}')
    assert op._open_clicks == 2 and op._select_clicks == 2, (
        f'弹窗消失应重开重选各一轮(跨节点回环计数保留):'
        f'open={op._open_clicks} select={op._select_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _KING_SCREEN, '按钮-裁决象限加号') == 2, (
        f'应重开 1 次弹窗(共 2 次加号):{fixture_controller.recorded_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _QUAD_SCREEN, '按钮-装配效果') == 1, (
        f'装配效果只在重选后点 1 次:{fixture_controller.recorded_clicks}')


def test_confirm_cooldown_observes_once(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """确认观察冷却:点完第 1 次装配效果后下一轮画面仍停在裁决象限帧,该轮
    只观察不点击(冷却置假),再下一轮切到王棋编队帧即成功,装配效果总点击为 1。
    观察轮用 on_polls 2:推进发生在截图之后、节点执行之前,2 次截图才让节点
    真正看到一轮裁决象限帧(on_polls 1 会在节点看到本帧前就切帧,冷却轮走不到)。"""
    _require_screens(test_context, [_KING_FRAME, _QUAD_FRAME])
    phases = [
        {'frame': _KING_FRAME,
         'exit': ('on_click_in', _KING_SCREEN, '按钮-裁决象限加号')},
        {'frame': _QUAD_FRAME,
         'exit': ('on_click_in', _QUAD_SCREEN, '卡片-增益1')},
        {'frame': _QUAD_FRAME,
         'exit': ('on_click_in', _QUAD_SCREEN, '按钮-装配效果')},
        {'frame': _QUAD_FRAME, 'exit': ('on_polls', 2)},
        {'frame': _KING_FRAME},
    ]
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, fixture_controller, phases)
    op = _WatchedEquip(test_context, buff_slot=1)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == '装配完成', (
        f'冷却观察后回到王棋编队应成功:{result.status!r}')
    assert op._confirm_clicks == 1, (
        f'冷却轮不加计数,确认点击应为 1:{op._confirm_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _QUAD_SCREEN, '按钮-装配效果') == 1, (
        f'装配效果总点击应为 1(冷却轮没有再点):{fixture_controller.recorded_clicks}')


def test_sixth_confirm_then_king_team_succeeds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第 6 次边界:前 5 次确认后弹窗一直未关(每次隔 1 轮冷却),第 6 次点完
    下一轮回到王棋编队算成功——上限判断在到达验证之后,第 6 次的结果验得到。"""
    _require_screens(test_context, [_KING_FRAME, _QUAD_FRAME])
    phases: list[dict] = []
    for _ in range(_CLICK_LIMIT - 1):
        phases.append({'frame': _QUAD_FRAME,
                       'exit': ('on_click_in', _QUAD_SCREEN, '按钮-装配效果')})
        phases.append({'frame': _QUAD_FRAME, 'exit': ('on_polls', 2)})
    phases.append({'frame': _QUAD_FRAME,
                   'exit': ('on_click_in', _QUAD_SCREEN, '按钮-装配效果')})
    phases.append({'frame': _KING_FRAME})
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, fixture_controller, phases)
    op = _WatchedEquip(test_context, buff_slot=1)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == '装配完成', (
        f'第 {_CLICK_LIMIT} 次点完回到王棋编队应算成功:{result.status!r}')
    assert op._confirm_clicks == _CLICK_LIMIT, (
        f'确认计数应恰 {_CLICK_LIMIT}:{op._confirm_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _QUAD_SCREEN, '按钮-装配效果') == _CLICK_LIMIT, (
        f'不应点第 {_CLICK_LIMIT + 1} 次:{fixture_controller.recorded_clicks}')


@pytest.mark.parametrize('case', ['open', 'select', 'confirm'])
def test_click_limit_per_node(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """三个节点的 6 次连点上限,参数化:
    - open:画面一直停在王棋编队,加号点满 6 次转失败、不再点第 7 次;
    - select:弹窗已开起跑(不耗打开计数),每轮选卡后弹窗消失回王棋编队、
      点加号再开弹窗,如此往复 6 次后第 7 次进选卡节点因计数=6 转失败,
      不再点第 7 次卡片且装配效果零点击;
    - confirm:画面一直停在裁决象限,装配效果每次点击后各隔 1 轮观察冷却,
      点满 6 次走完第 6 次的冷却后转失败、不再点第 7 次。"""
    _require_screens(test_context, [_KING_FRAME, _QUAD_FRAME])
    if case == 'open':
        phases = [{'frame': _KING_FRAME}]
        expect_area = (_KING_SCREEN, '按钮-裁决象限加号')
        expect_msg = f'{_CLICK_LIMIT} 次「按钮-裁决象限加号」'
    elif case == 'select':
        phases = [{'frame': _QUAD_FRAME,
                   'exit': ('on_click_in', _QUAD_SCREEN, '卡片-增益1')}]
        for _ in range(_CLICK_LIMIT):
            phases.append({'frame': _KING_FRAME,
                           'exit': ('on_click_in', _KING_SCREEN, '按钮-裁决象限加号')})
            phases.append({'frame': _QUAD_FRAME,
                           'exit': ('on_click_in', _QUAD_SCREEN, '卡片-增益1')})
        expect_area = (_QUAD_SCREEN, '卡片-增益1')
        expect_msg = f'已选增益卡片 {_CLICK_LIMIT} 次'
    else:
        phases = []
        for _ in range(_CLICK_LIMIT):
            phases.append({'frame': _QUAD_FRAME,
                           'exit': ('on_click_in', _QUAD_SCREEN, '按钮-装配效果')})
            phases.append({'frame': _QUAD_FRAME, 'exit': ('on_polls', 2)})
        expect_area = (_QUAD_SCREEN, '按钮-装配效果')
        expect_msg = f'{_CLICK_LIMIT} 次「按钮-装配效果」'

    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, fixture_controller, phases)
    op = _WatchedEquip(test_context, buff_slot=1)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, (
        f'[{case}] 画面不动应转失败:{result.status!r}')
    assert expect_msg in (result.status or ''), (
        f'[{case}] 失败消息应写明点了 {_CLICK_LIMIT} 次哪个按钮:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller, *expect_area) == _CLICK_LIMIT, (
        f'[{case}] 应点满 {_CLICK_LIMIT} 次即停,不再点第 {_CLICK_LIMIT + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _QUAD_SCREEN, '按钮-装配效果') == (
        _CLICK_LIMIT if case == 'confirm' else 0), (
        f'[{case}] 装配效果点击数不对:{fixture_controller.recorded_clicks}')


def test_retry_without_button_not_counted(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """找不到「按钮-装配效果」的重试轮不计入确认点击计数:流程走到确认节点后
    桩谎报裁决象限、截图是选关帧(没有装配效果按钮),节点重试耗尽转失败,
    确认计数保持 0、装配效果零点击。"""
    _require_screens(test_context, [_KING_FRAME, _QUAD_FRAME, _SELECT_FRAME])
    phases = [
        {'frame': _KING_FRAME,
         'exit': ('on_click_in', _KING_SCREEN, '按钮-裁决象限加号')},
        {'frame': _QUAD_FRAME,
         'exit': ('on_click_in', _QUAD_SCREEN, '卡片-增益1')},
        {'frame': _SELECT_FRAME},
    ]
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, fixture_controller, phases,
                       lie_frames={_SELECT_FRAME: _QUAD_SCREEN})
    op = _WatchedEquip(test_context, buff_slot=1)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, f'按钮一直找不到应转失败:{result.status!r}'
    assert op._confirm_clicks == 0, (
        f'找不到按钮的重试轮不计入确认点击计数:{op._confirm_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _KING_SCREEN, '按钮-裁决象限加号') == 1, (
        f'开弹窗应点过 1 次加号:{fixture_controller.recorded_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _QUAD_SCREEN, '按钮-装配效果') == 0, (
        f'选关帧上没有装配效果按钮,不应有点击:{fixture_controller.recorded_clicks}')
