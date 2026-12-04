"""出战发出链与备战执行器回归集(prep_actions;harness 剧本直调)。

锁设计约定(armed/resume 两调用面、出战前守卫、分派出战前画面形态判定、回执归属):

- armed 面发出序与回执归属:部署原子序依序发出、先于出战点击,出战点击收尾
  返回 (True, detail);每次分派由动作 op 自己写恰一条回执(执行器不再尾写,
  渠道来源名 actor = 动作 op 类名);
- resume 面发出即写证据位:首调执行同步步部署原子序并置 Match 宿主的
  ``locked_sync_done``;二调跳过同步步(部署计划零再执行)、出战点击仍发;
- 出战前置席满守卫 / 团队规模超限守卫(受阻回执行 actor = PrepActionExecutor);
- 分派出战前画面形态判定(``_claim_start_battle_form``):
  - 茶歇预告帧 → 不分派、零点击、恰一条受阻回执「未执行:下一节点是幕后茶歇」、
    ``last_launch_ok=False``;
  - 补给已选过的补给锁定帧 → 照常发出、零断言;
  - 奇遇介绍浮层帧 / 认不出备战形态 → 抛 ``AssertionError``、零点击、零回执;
  - 装了模拟后端时按端口可见性两问(``not visible('按钮-出战') and visible('按钮-跳过')``):
    战斗节点且免战牌在场 → 回执带 ``skip_substate=True``、免战次数递减;
    非战斗节点即使免战牌在场也不误判跳过;
- 角色拖拽原语(模块级 ``drag_char`` 与守卫宿主 ``drag_char_guarded``):原语本体按给定
  坐标直拖、零守卫零 sim 分支;宿主在窗口失焦时先激活再拖、装了模拟后端整段静默。

驱动形态:发出链函数与执行器直调(不经 op 节点循环),宿主 op 只承载识别原语;
动作 op 的模块级裸 ``time.sleep`` 经替身桩掉(harness ``fast_sleep`` 只
覆盖宿主 MRO 内模块,不在其内的动作 op 模块单独桩——真机等待语义由
生产路径保留,测试画面为 mock 无需等待)。
"""

import types

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController

from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionMoveUnitParam,
)
from sr_od.application.currency_war.operations.cw_operation_base import (
    CwOperation,
)
from sr_od.application.currency_war.prep_actions import (
    launch_battle_unified,
    locked_resume_sync_and_battle,
)

#: 备战帧存档(备战两识别标志命中;发出链正常推进形态)。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_2star')


class _LaunchHostOp(CwOperation):
    """发出链宿主 op(零节点;仅承载 screenshot/round_by_* 识别原语——
    发出链函数以函数形态直调,宿主不跑 execute)。"""

    def __init__(self, ctx: SrTestContext) -> None:
        CwOperation.__init__(self, ctx, op_name='发出链测试宿主',
                             need_check_game_win=False)


class _LaunchTestController(FixtureController):
    """补发出链触达面的记录 stub:mouse_move 记录 + drag_to 双端记录
    (drag settle 先 mouse_move 后 drag_to,出战点击先 mouse_move 后
    click——mouse_move 序即机械动作时序证据)。"""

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


class _NoSleepTime:
    """模块级 ``time`` 替身:sleep 记录 no-op、其余属性透传真模块
    (harness _NoSleepTimeProxy 同款;覆盖不在宿主 MRO 内的动作 op 模块)。"""

    def __init__(self, real_module: types.ModuleType) -> None:
        self._real = real_module
        self.skipped: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.skipped.append(seconds)

    def __getattr__(self, name: str):
        return getattr(self._real, name)


#: 发出链机械段会裸睡的模块(统一拖动拖后等待 / 出战弹窗渲染等待 /
#: 统一拖拽原语 settle / 失焦守卫激活等待 / 席满守卫卖出动画等待)。
_NOSLEEP_MODULES: tuple[str, ...] = (
    'sr_od.application.currency_war.operations.cw_op.cw_move_unit_action',
    'sr_od.application.currency_war.operations.cw_op.cw_start_battle_action',
    'sr_od.application.currency_war.operations.cw_op.cw_prep_sell_bench_action',
    'sr_od.application.currency_war.prep_actions',
)


@pytest.fixture
def launch_env(test_context: SrTestContext,
               monkeypatch: pytest.MonkeyPatch,
               ) -> tuple[SrTestContext, _LaunchHostOp, _LaunchTestController]:
    """发出链测试夹具:假控制器换装(monkeypatch 自动还原)+ 动作 op
    模块裸睡桩(模块当前无裸 time 引用则跳过——名单是超集)+ 宿主 op。"""
    ctrl = _LaunchTestController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    for mod_name in _NOSLEEP_MODULES:
        import importlib
        mod = importlib.import_module(mod_name)
        if hasattr(mod, 'time'):
            monkeypatch.setattr(mod, 'time', _NoSleepTime(mod.time))
    return test_context, _LaunchHostOp(test_context), ctrl


def _require_frame(test_context: SrTestContext) -> None:
    """存档缺失 skip(采到后自动恢复),不 error。"""
    screen_name, state = _PREP_FRAME
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _set_frame(ctrl: _LaunchTestController,
               frame: tuple[str, str]) -> None:
    ctrl.set_phases([{'frame': frame}])


def _attach_counters_ctx(test_context: SrTestContext,
                         monkeypatch: pytest.MonkeyPatch) -> dict:
    """挂假局与策略状态计数表(monkeypatch 还原 cw_match;counters =
    发出链分键计数的读面,strategy_state_of 经 session.strategy_state 取)。"""
    counters: dict = {}
    match = types.SimpleNamespace(session=types.SimpleNamespace(
        strategy_state=types.SimpleNamespace(cw4_counters=counters)))
    monkeypatch.setattr(test_context, 'cw_match', match)
    return counters


def _patch_deploy_plan(monkeypatch: pytest.MonkeyPatch,
                       moves: list[CwActionMoveUnitParam],
                       ) -> list[int]:
    """部署计划单一源打桩(计划函数 = _battle_chain_deploy_moves 函数级
    import 的源符号;返回调用计数容器供断言「跳过同步步」)。"""
    calls: list[int] = []

    def _fake(session) -> list:
        calls.append(1)
        return list(moves)

    from sr_od.application.currency_war.strategies.impl.mandate_v1 import (
        deploy_plan,
    )
    monkeypatch.setattr(deploy_plan, 'battle_chain_deploy_params', _fake)
    return calls


def _expected_center(ctx: SrTestContext, area_name: str
                     ) -> tuple[int, int]:
    """期望拖点/点击从同源 screen_info 档案现算(rect 中心;角色拖动族
    裸中心权威派生式,非手抄坐标)。"""
    area = ctx.screen_loader.get_area('货币战争-备战', area_name)
    assert area is not None and area.pc_rect is not None, \
        f'真建档缺 area: 货币战争-备战/{area_name}'
    rect = area.pc_rect
    return ((rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2)


def test_armed_deploys_then_battle_click(launch_env,
                                         monkeypatch) -> None:
    """armed 面发出序 + 分派后恰一条回执:部署原子序依序发出(拖拽双端 =
    screen_info 裸中心现算)、先于出战点击,出战点击命中「按钮-出战」返回
    (True, detail);3 次分派共写恰 3 条回执且来源名均为各自动作 op 类名
    (执行器不再代写)。"""
    from sr_od.application.currency_war.kernel import cw_game_state
    from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
    from sr_od.application.currency_war.telemetry.journal_query import row_sig
    test_context, host, ctrl = launch_env
    _require_frame(test_context)
    _set_frame(ctrl, _PREP_FRAME)
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER',
                        lambda: 'run_test_armed_receipt')
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    moves = [
        CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                              dst_domain='front', dst_slot=1),
        CwActionMoveUnitParam(src_domain='bench', src_slot=2,
                              dst_domain='front', dst_slot=2),
    ]
    _patch_deploy_plan(monkeypatch, moves)

    ok, detail = launch_battle_unified(host, test_context, face='armed')

    assert ok, f'armed 面应发出成功,实际 detail={detail!r}'
    exp_b0 = _expected_center(test_context, '备战栏-1')
    exp_f1 = _expected_center(test_context, '前排-1')
    exp_b1 = _expected_center(test_context, '备战栏-2')
    exp_f2 = _expected_center(test_context, '前排-2')
    exp_btn = _expected_center(test_context, '按钮-出战')
    assert ctrl.recorded_drags == [(exp_b0, exp_f1), (exp_b1, exp_f2)], \
        f'部署原子序应按计划序发出,实际 {ctrl.recorded_drags}'
    assert ctrl.recorded_mouse_moves == [exp_b0, exp_b1, exp_btn], \
        (f'机械时序应为 拖拽settle×2 → 出战按钮(mouse_move 序),'
         f'实际 {ctrl.recorded_mouse_moves}')
    assert ctrl.click_hit_area('货币战争-备战', '按钮-出战'), \
        f'出战点击应命中按钮-出战 area,实际 {ctrl.recorded_clicks}'
    # 分派后恰一条回执(执行器不再代写):2 次拖角色 + 1 次出战 = 恰 3 条回执
    receipts = list(game_state_of(match.session).receipts.value or [])
    assert [r['op'] for r in receipts] == [
        'CwActionMoveUnitParam',
        'CwActionMoveUnitParam',
        'CwActionStartBattleParam',
    ], f'3 次分派应写恰 3 条回执,实际 {receipts}'
    receipt_rows = [r for r in journal if r.get('field') == 'receipts']
    assert [row_sig(r)['actor'] for r in receipt_rows] == [
        'CwActionMoveUnitOp',
        'CwActionMoveUnitOp',
        'CwActionStartBattleOp',
    ], f'回执渠道来源名应为动作 op 类名而非执行器,实际 {[row_sig(r) for r in receipt_rows]}'


def test_resume_sync_once_writes_evidence(launch_env,
                                          monkeypatch) -> None:
    """resume 面发出即写证据位:首调执行同步步部署原子序并置 Match 宿主
    ``locked_sync_done``;二调跳过同步步(部署计划零再执行零拖拽)、
    出战点击仍发。"""
    test_context, host, ctrl = launch_env
    _require_frame(test_context)
    _set_frame(ctrl, _PREP_FRAME)
    # 证据位宿主 = Match.locked_sync_done;初值 False = 生产前置(锁定确认
    # 同帧配对写 False 后才进首战)。
    match = types.SimpleNamespace(session=types.SimpleNamespace(),
                                  locked_sync_done=False)
    monkeypatch.setattr(test_context, 'cw_match', match)
    moves = [
        CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                              dst_domain='front', dst_slot=1),
    ]
    plan_calls = _patch_deploy_plan(monkeypatch, moves)

    ok1, detail1 = locked_resume_sync_and_battle(host, test_context)
    assert ok1, f'首调应发出成功,实际 detail={detail1!r}'
    assert test_context.cw_match.locked_sync_done is True, \
        '首调发出后应置证据位 locked_sync_done(Match 宿主)'
    assert plan_calls == [1], f'首调应执行一次部署计划,实际 {plan_calls}'
    assert len(ctrl.recorded_drags) == 1, \
        f'首调应发出同步步拖拽×1,实际 {ctrl.recorded_drags}'
    assert ctrl.click_hit_area('货币战争-备战', '按钮-出战')

    ok2, detail2 = locked_resume_sync_and_battle(host, test_context)
    assert ok2, f'二调应仍发出出战,实际 detail={detail2!r}'
    assert plan_calls == [1], \
        f'二调应跳过同步步(部署计划零再执行),实际 {plan_calls}'
    assert len(ctrl.recorded_drags) == 1, \
        f'二调不应再发拖拽,实际 {ctrl.recorded_drags}'
    assert ctrl.click_hit_area('货币战争-备战', '按钮-出战'), \
        '二调出战点击仍应发出'


# ============================================================ 出战前置席满守卫(执行前输入契约守卫)
#
# 锁设计约定(守卫 = prep_actions.guard_bench_overflow_for_battle,
# 安装点 = launch_prepared_battle 部署原子序后、出战单击前):
# - 席满态(「备战席已满」告警横幅在场,实机实证:此态出战被游戏静默
#   忽略)→ 先卖一个备战席角色腾位(选槽 = 槽位表第一 unit 槽确定性
#   规则,零策略语义)→ 复查告警消失 → 放行出战(先卖后战时序);
# - 告警不在场 → 零行为变化(现役发出序断言由上方 armed 面测试承载,
#   干净帧上守卫零新增动作);
# - 告警在场但无角色可卖 → 出战未发出 (False, detail),交回外循环;
# - 卖出后复查告警仍在场(机械落空形态)→ 出战未发出 (False, detail)。

#: 席满帧存档(「备战席已满」告警横幅在场;告警 area OCR 命中实证帧)。
_OVERFLOW_FRAME: tuple[str, str] = ('货币战争-备战', 'rail_badge_prep_r4')


def _require_overflow_frame(test_context: SrTestContext) -> None:
    """席满帧存档缺失 skip(采到后自动恢复),不 error。"""
    if not test_context.has_screen(*_OVERFLOW_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_OVERFLOW_FRAME[0]}/'
                    f'{_OVERFLOW_FRAME[1]}.webp')


def _seed_overflow_gs(test_context: SrTestContext,
                      monkeypatch: pytest.MonkeyPatch,
                      *, bench_units: bool) -> None:
    """挂假局并种 game state(告警在场的状态容器镜像):
    bench 9 槽(bench_units=True 全 unit / False 全 empty)+
    overflow_warning=True + overflow_card + gold(卖出回金消费面)。"""
    from sr_od.application.currency_war.kernel.cw_game_state import (
        BenchSlot,
        BenchView,
        ChannelSig,
        Unit,
        game_state_of,
    )
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    gs = game_state_of(match.session)
    sig = ChannelSig(family='obs', actor='test')
    slot = (BenchSlot(kind='unit', unit=Unit(char_id='银狼', star=2,
                                             equips=[]))
            if bench_units else BenchSlot(kind='empty'))
    gs.observe(gs.bench, BenchView(slots=[slot] * 9, capacity=9), sig=sig)
    if bench_units:
        gs.observe(gs.overflow_warning, True, sig=sig)
        gs.observe(gs.overflow_card, '刃心', sig=sig)
        gs.observe(gs.gold, 100, sig=sig)


def test_overflow_guard_sells_then_battle(launch_env,
                                          monkeypatch) -> None:
    """席满态出战 → 先卖后战:告警在场 → 守卫卖备战栏-1 腾位(拖拽双端
    = 裸中心 → 出售区单一源)→ 复查告警消失(干净帧)→ 出战点击命中
    「按钮-出战」;机械时序 = 卖出 settle 在前(mouse_move 序)。"""
    test_context, host, ctrl = launch_env
    _require_overflow_frame(test_context)
    _seed_overflow_gs(test_context, monkeypatch, bench_units=True)
    _patch_deploy_plan(monkeypatch, [])
    # 截图序:守卫第一查(席满帧)→ 守卫复查(干净帧,告警消失)→ 规模守卫(干净帧);
    # 卖出与出战 op 均不截图(动作 op 零读屏)。
    ctrl.set_phases([{'frame': _OVERFLOW_FRAME, 'exit': ('on_polls', 1)},
                     {'frame': _PREP_FRAME}])

    ok, detail = launch_battle_unified(host, test_context, face='armed')

    assert ok, f'席满腾位后应发出出战,实际 detail={detail!r}'
    exp_b1 = _expected_center(test_context, '备战栏-1')
    exp_sell = _expected_center(test_context, '区域-出售区')
    exp_btn = _expected_center(test_context, '按钮-出战')
    assert ctrl.recorded_drags == [(exp_b1, exp_sell)], \
        (f'席满守卫应先卖备战栏-1(拖至出售区),'
         f'实际 {ctrl.recorded_drags}')
    assert ctrl.recorded_mouse_moves == [exp_b1, exp_btn], \
        (f'机械时序应为 卖出settle(mouse_move 备战栏-1) → 出战按钮,'
         f'实际 {ctrl.recorded_mouse_moves}')
    assert ctrl.click_hit_area('货币战争-备战', '按钮-出战'), \
        f'腾位后应发出出战点击,实际 {ctrl.recorded_clicks}'


def test_overflow_guard_fail_no_unit(launch_env,
                                     monkeypatch) -> None:
    """告警在场但无角色可卖(bench 全 empty)→ 出战未发出:
    (False, detail),零卖出拖拽、零出战点击。"""
    test_context, host, ctrl = launch_env
    _require_overflow_frame(test_context)
    _seed_overflow_gs(test_context, monkeypatch, bench_units=False)
    _patch_deploy_plan(monkeypatch, [])
    ctrl.set_phases([{'frame': _OVERFLOW_FRAME}])

    ok, detail = launch_battle_unified(host, test_context, face='armed')

    assert not ok, f'无角色可卖应判失败,实际 detail={detail!r}'
    assert '无角色可卖' in detail, f'失败 detail 应带原因,实际 {detail!r}'
    assert ctrl.recorded_drags == [], \
        f'不应发生卖出拖拽,实际 {ctrl.recorded_drags}'
    assert not ctrl.click_hit_area('货币战争-备战', '按钮-出战'), \
        f'出战不应发出,实际 {ctrl.recorded_clicks}'


def test_overflow_guard_fail_still_full_after_sell(launch_env,
                                                   monkeypatch) -> None:
    """卖出后告警仍在场(单帧剧本 = 复查仍席满,机械落空形态)→
    出战未发出:(False, detail),有卖出拖拽、零出战点击。"""
    test_context, host, ctrl = launch_env
    _require_overflow_frame(test_context)
    _seed_overflow_gs(test_context, monkeypatch, bench_units=True)
    _patch_deploy_plan(monkeypatch, [])
    ctrl.set_phases([{'frame': _OVERFLOW_FRAME}])

    ok, detail = launch_battle_unified(host, test_context, face='armed')

    assert not ok, f'卖出后仍席满应判失败,实际 detail={detail!r}'
    assert '卖出后告警仍在场' in detail, \
        f'失败 detail 应带原因,实际 {detail!r}'
    assert ctrl.recorded_drags, \
        f'应发生卖出拖拽(守卫先卖),实际 {ctrl.recorded_drags}'
    assert not ctrl.click_hit_area('货币战争-备战', '按钮-出战'), \
        f'腾位失败不应发出出战点击,实际 {ctrl.recorded_clicks}'


# ============================================================ 出战前团队规模超限守卫(执行前输入契约守卫)
#
# 锁设计约定(守卫 = prep_actions.guard_team_size_over_cap_for_battle,
# 安装点 = launch_prepared_battle 席满守卫后、出战单击前,两 face 共同生效):
# - 超限态(「X/Y」双帧确认 X > Y;实机实证:局 43 选主角光环「高傲巨人」后
#   红色 6/5,出战被游戏静默拒绝、按钮仍亮)→ 出战未发出 (False, detail 带
#   受阻码),零出战点击,回执域落一条受阻行(reason = 受阻码,extra 带规模
#   占用 / 上限)——修前此态照点出战,点完即写逻辑态「已出战」假前进;
# - 干净帧 → 零行为变化(现役发出序断言由上方 armed 面测试承载:deployed_2star
#   帧 4/4 放行);
# - sim 门(机械 IO 不可达)→ 守卫不读屏直接放行(sim 画面无「X/Y」计数,
#   读即假拦)。

#: 超限态帧存档(局 43 保留帧:红色 6/5,无「备战席已满」横幅)。
_OVER_CAP_FRAME: tuple[str, str] = ('货币战争-备战', '超限6比5-选光环后')


def _require_over_cap_frame(test_context: SrTestContext) -> None:
    """超限帧存档缺失 skip(采到后自动恢复),不 error。"""
    if not test_context.has_screen(*_OVER_CAP_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_OVER_CAP_FRAME[0]}/'
                    f'{_OVER_CAP_FRAME[1]}.webp')


def test_over_cap_guard_blocks_battle_click(launch_env,
                                            monkeypatch) -> None:
    """超限态出战 → 零点击 + (False, 受阻码) + 回执受阻行。"""
    from sr_od.application.currency_war.kernel import cw_observe
    from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
    test_context, host, ctrl = launch_env
    _require_over_cap_frame(test_context)
    # 确认门留证会经 cw_shot_unique 往项目 .debug/ 落真实截图(conftest 的落盘
    # 重定向只盖 save_debug_image,拦不到这条路)→ 同仓先例 no-op 桩,测试零副作用。
    monkeypatch.setattr(cw_observe, 'cw_shot_unique', lambda image, label: None)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    _patch_deploy_plan(monkeypatch, [])
    ctrl.set_phases([{'frame': _OVER_CAP_FRAME}])   # 守卫现读与确认门重读同一帧

    ok, detail = launch_battle_unified(host, test_context, face='armed')

    assert not ok, f'超限态不应发出出战,实际 detail={detail!r}'
    assert detail.startswith('未执行:团队规模超限'), \
        f'失败 detail 应带受阻码,实际 {detail!r}'
    assert ctrl.recorded_clicks == [], \
        f'超限态应零点击(席满守卫不触发 + 出战单击未发),实际 {ctrl.recorded_clicks}'
    receipts = list(game_state_of(match.session).receipts.value or [])
    assert len(receipts) == 1, f'应恰落一条出战受阻回执行,实际 {receipts}'
    row = receipts[0]
    assert row['op'] == 'CwActionStartBattleParam'
    assert row['reason'] == '未执行:团队规模超限(规模占用>上限)', \
        f'受阻码应命中登记行,实际 {row["reason"]!r}'
    assert (row['blocked'], row['team_size_used'], row['deploy_cap']) == \
        ('team_size_over_cap', 6, 5), f'披露行应带规模占用 / 上限,实际 {row}'


def test_over_cap_guard_skips_in_sim(launch_env, monkeypatch) -> None:
    """sim 门:机械 IO 不可达 → 守卫不读屏直接放行。"""
    from sr_od.application.currency_war.obs import cw_observation
    from sr_od.application.currency_war.prep_actions import (
        PrepActionExecutor,
        guard_team_size_over_cap_for_battle,
    )
    from sr_od.application.currency_war.sim import cw_sim_ports
    test_context, host, _ctrl = launch_env
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)

    def _must_not_read(*_a, **_k):
        raise AssertionError('sim 门内不应读「X/Y」计数')

    monkeypatch.setattr(cw_observation, 'read_paddle_pair_confirmed',
                        _must_not_read)
    assert guard_team_size_over_cap_for_battle(
        host, test_context, PrepActionExecutor(host, test_context)) == (True, '')


# ============================================================ 分派出战前画面形态判定
#
# 锁设计约定(PrepActionExecutor._claim_start_battle_form):
# - 茶歇预告帧 → 不分派、零点击、恰一条受阻回执「未执行:下一节点是幕后茶歇」、
#   last_launch_ok=False;
# - 补给已选过的补给锁定帧 → 照常发出、零断言;
# - 奇遇介绍浮层帧 / 认不出备战形态 → AssertionError 零点击零回执;
# - 装了模拟后端时按端口可见性两问判免战跳过子态:战斗节点且免战牌在场 →
#   skip_substate=True + 次数递减;非战斗节点不误判跳过。

_TEA_BREAK_FRAME: tuple[str, str] = ('货币战争-备战-茶歇预告', '茶歇预告态')
_SUPPLY_LOCK_FRAME: tuple[str, str] = ('货币战争-备战-补给锁定', '补给节点')
_INTRO_OVERLAY_FRAME: tuple[str, str] = ('货币战争-备战-奇遇介绍', '介绍浮层')
_NON_PREP_FRAME: tuple[str, str] = ('货币战争-投资环境', 'default')


def _require_any_frame(test_context: SrTestContext,
                       frame: tuple[str, str]) -> None:
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def test_start_battle_tea_break_preview_blocks_with_receipt(
        launch_env, monkeypatch) -> None:
    """宿主当轮帧是茶歇预告 → 分派出战零点击、恰一条受阻回执
    「未执行:下一节点是幕后茶歇」、last_launch_ok=False。"""
    from sr_od.application.currency_war.kernel import cw_game_state
    from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
    from sr_od.application.currency_war.kernel.cw_vocab import (
        CwActionStartBattleParam,
    )
    from sr_od.application.currency_war.prep_actions import PrepActionExecutor
    from sr_od.application.currency_war.telemetry.journal_query import row_sig

    test_context, host, ctrl = launch_env
    _require_any_frame(test_context, _TEA_BREAK_FRAME)
    _set_frame(ctrl, _TEA_BREAK_FRAME)
    host.last_screenshot = ctrl.current_frame
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER',
                        lambda: 'run_test_tea_break_block')
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    executor = PrepActionExecutor(host, test_context)

    executor.execute(CwActionStartBattleParam())

    assert executor.last_launch_ok is False
    assert executor.last_round_result is None
    assert ctrl.recorded_clicks == []
    assert ctrl.recorded_mouse_moves == []
    receipts = list(game_state_of(match.session).receipts.value or [])
    assert len(receipts) == 1, f'应恰一条受阻回执,实际 {receipts}'
    row = receipts[0]
    assert (row['op'], row['reason'], row['detail'], row['screen']) == (
        'CwActionStartBattleParam',
        '未执行:下一节点是幕后茶歇',
        '未执行:下一节点是幕后茶歇',
        '货币战争-备战',
    )
    receipt_rows = [r for r in journal if r.get('field') == 'receipts']
    assert len(receipt_rows) == 1
    assert row_sig(receipt_rows[0])['actor'] == 'PrepActionExecutor'


def test_start_battle_supply_lock_confirmed_dispatches_normally(
        launch_env, monkeypatch) -> None:
    """宿主当轮帧是「补给已选过的补给锁定」→ 照常分派出战、零断言、恰一条回执。"""
    from sr_od.application.currency_war.kernel.cw_game_state import (
        ChannelSig,
        game_state_of,
    )
    from sr_od.application.currency_war.kernel.cw_vocab import (
        CwActionStartBattleParam,
    )
    from sr_od.application.currency_war.prep_actions import PrepActionExecutor

    test_context, host, ctrl = launch_env
    _require_any_frame(test_context, _SUPPLY_LOCK_FRAME)
    _set_frame(ctrl, _SUPPLY_LOCK_FRAME)
    host.last_screenshot = ctrl.current_frame
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    gs = game_state_of(match.session)
    gs.observe(gs.chosen_supply, ('角色·测试', ('装备甲', '装备乙')),
               evidence='test_seed',
               sig=ChannelSig(family='obs', actor='test',
                              screen='货币战争-备战-补给锁定', mode='read'))
    executor = PrepActionExecutor(host, test_context)

    executor.execute(CwActionStartBattleParam())

    assert executor.last_launch_ok is True
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [
        _expected_center(test_context, '按钮-出战')]
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    assert receipts[0]['op'] == 'CwActionStartBattleParam'
    assert 'skip_substate' not in receipts[0]


@pytest.mark.parametrize(
    'frame',
    [_INTRO_OVERLAY_FRAME, _NON_PREP_FRAME],
    ids=['奇遇介绍浮层', '认不出形态'],
)
def test_start_battle_unregistered_form_raises_assertion_zero_clicks(
        launch_env, monkeypatch, frame: tuple[str, str]) -> None:
    """宿主当轮帧认出奇遇介绍浮层或认不出备战形态 → 抛 AssertionError、零点击零回执。"""
    from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
    from sr_od.application.currency_war.kernel.cw_vocab import (
        CwActionStartBattleParam,
    )
    from sr_od.application.currency_war.prep_actions import PrepActionExecutor

    test_context, host, ctrl = launch_env
    _require_any_frame(test_context, frame)
    _set_frame(ctrl, frame)
    host.last_screenshot = ctrl.current_frame
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    executor = PrepActionExecutor(host, test_context)

    with pytest.raises(AssertionError):
        executor.execute(CwActionStartBattleParam())

    assert ctrl.recorded_clicks == []
    assert ctrl.recorded_mouse_moves == []
    assert list(game_state_of(match.session).receipts.value or []) == []


def test_start_battle_sim_backend_skip_card_visibility_gate(
        launch_env, monkeypatch) -> None:
    """装了模拟后端时按端口可见性两问(not visible 出战 and visible 跳过):
    - 战斗节点 + 免战牌在场 → 回执带 skip_substate=True、免战次数递减、触发 battle_skip;
    - 非战斗节点(奖励节点 1-1)即使免战牌仍在场 → 不误判跳过、次数不递减、触发 battle_resolve。"""
    from sr_od.application.currency_war.kernel.cw_game_state import (
        bind_session_container,
    )
    from sr_od.application.currency_war.kernel.cw_investments import STRATEGY_EFFECTS
    from sr_od.application.currency_war.kernel.cw_vocab import (
        CwActionStartBattleParam,
    )
    from sr_od.application.currency_war.prep_actions import PrepActionExecutor
    from sr_od.application.currency_war.sim import cw_sim_backend, cw_sim_ports

    test_context, host, ctrl = launch_env
    backend = cw_sim_backend.SimBackend(
        seed=0,
        cfg=cw_sim_backend.RunConfig(selected_difficulty='A8',
                                     enemy_difficulty=108),
    )
    cw_sim_ports.install_sim_backend(backend)
    try:
        class _Session:
            pass

        session = _Session()
        bind_session_container(session, backend.gs)
        monkeypatch.setattr(test_context, 'cw_match',
                            types.SimpleNamespace(session=session))

        # 1) 战斗节点(1-4)收店回备战 + 免战牌在场 → 命中跳过子态
        from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl
        backend._enter_node_window((1, 4))
        backend.advance(WorldDecl(next_screen='货币战争-备战', trigger=''))
        assert backend.gs.node.value is not None
        assert backend.gs.node.value.kind == 'battle'
        entry = backend.gs.effects.register_strategy(STRATEGY_EFFECTS['免战牌'],
                                                     (1, 3))
        uses_before = entry.remaining_uses
        assert uses_before is not None and uses_before >= 2

        host.last_screenshot = None   # 模拟局不依赖实机截图
        executor = PrepActionExecutor(host, test_context)
        executor.execute(CwActionStartBattleParam())

        assert executor.last_launch_ok is True
        assert ctrl.recorded_clicks == []   # 模拟局零机械点击
        assert entry.remaining_uses == uses_before - 1
        assert executor.last_round_result is not None
        assert executor.last_round_result.data.trigger == 'battle_skip'
        r_battle = list(backend.gs.receipts.value or [])
        assert len(r_battle) == 1
        assert r_battle[0]['op'] == 'CwActionStartBattleParam'
        assert r_battle[0].get('skip_substate') is True

        # 2) 非战斗节点(1-1,kind='reward')仍持免战牌 → 不误判跳过、次数不变
        backend._enter_node_window((1, 1))
        assert backend.gs.node.value.kind == 'reward'
        uses_mid = entry.remaining_uses
        executor.execute(CwActionStartBattleParam())

        assert executor.last_launch_ok is True
        assert entry.remaining_uses == uses_mid
        assert executor.last_round_result.data.trigger == 'battle_resolve'
        r_all = list(backend.gs.receipts.value or [])
        assert len(r_all) == 2
        assert 'skip_substate' not in r_all[-1]
    finally:
        cw_sim_ports.uninstall_sim_backend()


# ---------------------------------------------------------------- 角色拖拽原语


class _FakeGameWinFocus:
    """game_win 焦点替身:is_win_active 可设,active() 记录调用。"""

    def __init__(self, is_win_active: bool) -> None:
        self.is_win_active: bool = is_win_active
        self.win_title: str = '<fixture-fake-game-window>'
        self.active_calls: int = 0

    def active(self) -> None:
        self.active_calls += 1


def test_drag_char_drags_given_points_without_guards(
        launch_env, monkeypatch) -> None:
    """统一拖拽原语 ``drag_char``:只管按给定坐标拖——先 mouse_move 到源再拖;模拟后端
    装着、窗口失焦时照样拖(守卫与 sim 静默都在 ``drag_char_guarded`` 那一层)。"""
    from one_dragon.base.geometry.point import Point
    from sr_od.application.currency_war import prep_actions
    from sr_od.application.currency_war.sim import cw_sim_ports
    test_context, host, ctrl = launch_env
    monkeypatch.setattr(cw_sim_ports, 'sim_backend_installed', lambda: True)
    game_win = _FakeGameWinFocus(is_win_active=False)
    ctrl.game_win = game_win

    prep_actions.drag_char(host, Point(100, 200), Point(300, 400))

    assert ctrl.recorded_mouse_moves[0] == (100, 200), '拖前应先把光标移到源'
    assert ctrl.recorded_drags == [((100, 200), (300, 400))]
    assert game_win.active_calls == 0


def test_drag_char_guarded_activates_window_on_blur(launch_env) -> None:
    """守卫宿主 ``drag_char_guarded``(拖角色、卖备战席、卖上阵角色三个动作 op 都经它拖):
    窗口失焦先激活再拖,焦点正常不激活;两种情况拖拽都发出。"""
    from one_dragon.base.geometry.point import Point
    from sr_od.application.currency_war import prep_actions
    test_context, host, ctrl = launch_env
    for is_win_active, expect_activate in ((False, 1), (True, 0)):
        game_win = _FakeGameWinFocus(is_win_active)
        ctrl.game_win = game_win
        ctrl.recorded_drags.clear()

        prep_actions.drag_char_guarded(host, test_context,
                                       Point(100, 200), Point(300, 400))

        assert ctrl.recorded_drags == [((100, 200), (300, 400))]
        assert game_win.active_calls == expect_activate


def test_drag_char_guarded_silent_in_sim(launch_env, monkeypatch) -> None:
    """装了模拟后端 → 守卫宿主整段静默:零 mouse_move 零拖拽(机械动作由模拟后端推进)。"""
    from one_dragon.base.geometry.point import Point
    from sr_od.application.currency_war import prep_actions
    from sr_od.application.currency_war.sim import cw_sim_ports
    test_context, host, ctrl = launch_env
    monkeypatch.setattr(cw_sim_ports, 'sim_backend_installed', lambda: True)

    prep_actions.drag_char_guarded(host, test_context,
                                   Point(100, 200), Point(300, 400))

    assert ctrl.recorded_drags == []
    assert ctrl.recorded_mouse_moves == []
