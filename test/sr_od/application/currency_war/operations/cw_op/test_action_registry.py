"""动作注册表完备性机械约束测试 + 动作 op 通用契约参数化测试(备战域 / 选择族)。

锁的设计约定(注册表单一源 = cw_action_registry,词表外类型 = AssertionError):
- 统一词表 ``CW_ACTION_TYPES`` 与事件线 pick 族 ``PICK_ACTION_TYPES`` 逐类
  断言类级解析可命中——漏登记 = 执行面拒「动作词表外类型」,动作从未真正
  执行(登记是入口门;CwActionOpenTomeParam 曾漏登记数百次拒绝被误读为
  执行失败的教训)。
- 备战域全部 14 个执行型动作 op(11 个可无 env 直调 + 3 个传 PrepExecEnv)
  共守三条契约:
  1) 没有对局上下文 → 入口第一句返回失败(文案带「没有对局上下文」),
     零点击零拖拽零回执;
  2) 有对局上下文 → 机械发出并上报后自己写恰一条回执(``op`` = 参数类名,
     ``reason`` = '', ``detail`` = round status(开店例外:不带 detail),
     ``screen`` = 备战,渠道来源名 ``actor`` = op 类名);
  3) 零截图零查找:把 ``screenshot`` 与 ``round_by_find_*`` 打成抛异常桩
     后执行不抛。
- 选择族 10 个动作 op(11 个参数类,投资两类同指一个 op;两参构造、自己当宿主)
  共守四条契约(details/action-ops.md §1.2「两类失败出口」、§3.5「点卡前读名单」):
  1) 没有对局上下文 → 入口第一句返回失败,零点击零回执;
  2) 名单缺席(对局状态没就绪)→ 首轮即返回失败且文案带原因,零点击零回执零上报;
  3) 槽位相对名单越界(参数不合法)→ 守卫断言;经引擎派发时每一遍重试都在点卡前
     断言,重试预算走满后返回失败,点击计数恒 0、零回执零上报;
  4) 名单就绪 → 零截图零查找,恰写一条回执:``op`` = 参数类名、``reason`` = ''、
     ``screen`` = 动作发出画面名、``detail`` 带名单里的名字,``actor`` = op 类名。
"""

import importlib
import types
from collections.abc import Callable

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_events import (
    ChimeraOption,
    DreamDanceOption,
    EncounterOption,
    MachinistModuleOption,
    PlannerOption,
    SupplyOption,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    EncounterPayload,
    ExpertInvitePayload,
    GameState,
    SupplyPayload,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CW_ACTION_TYPES,
    PICK_ACTION_TYPES,
    CwActionCollectOreParam,
    CwActionFurnaceUseParam,
    CwActionLevelUpParam,
    CwActionMoveUnitParam,
    CwActionOpenBookcardParam,
    CwActionOpenBoxParam,
    CwActionOpenShopParam,
    CwActionOpenTomeParam,
    CwActionPickBoxCardParam,
    CwActionPickChimeraParam,
    CwActionPickEncounterParam,
    CwActionPickExpertInviteParam,
    CwActionPickInvestEnvParam,
    CwActionPickInvestStrategyParam,
    CwActionPickModuleParam,
    CwActionPickPlannerParam,
    CwActionPickStarTomeParam,
    CwActionPickSupplyParam,
    CwActionRefreshInvestCardsParam,
    CwActionRefreshNodeOptionsParam,
    CwActionRefreshSupplyParam,
    CwActionSellBenchParam,
    CwActionSellDeployedParam,
    CwActionSetDancePartnersParam,
    CwActionStartBattleParam,
    CwActionSynthesisCancelParam,
    CwActionSynthesisConfirmParam,
    CwActionWearEquipParam,
)
from sr_od.application.currency_war.operations.cw_op.cw_action_registry import (
    action_op_class_for,
    action_op_class_for_type,
)
from sr_od.application.currency_war.operations.cw_op.cw_open_shop_action import (
    CwActionOpenShopOp,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.prep_actions import (
    PrepActionExecutor,
    PrepExecEnv,
)
from sr_od.application.currency_war.telemetry.journal_query import row_sig

#: 遭遇 / 补给 / 投资三屏的刷新建议不经注册表(分屏形态各异,刷新链由画面 op
#: 内置动作承载,action-op.md §2;词表在场但注册表解析不辖)。
_NOT_IN_REGISTRY: tuple[type, ...] = (
    CwActionRefreshNodeOptionsParam,
    CwActionRefreshSupplyParam,
    CwActionRefreshInvestCardsParam,
)

#: 回执不带 detail 的备战域动作 op(开店沿用原直调体的回执形态:渲染器动作节标题
#: 不带摘要,新旧档案的开店行写法一致)。
_NO_DETAIL_PREP_OPS: tuple[type, ...] = (CwActionOpenShopOp,)

_PREP_SCREEN = '货币战争-备战'
_OBS = ChannelSig(family='obs', actor='test')

#: 动作 op 执行期间可能裸睡的模块(fast_sleep 按 MRO 桩不到拖拽原语与外部模块)。
_NOSLEEP_MODULES: tuple[str, ...] = (
    'sr_od.application.currency_war.operations.actions.drag_cw_char',
    'sr_od.application.currency_war.operations.cw_op.cw_move_unit_action',
    'sr_od.application.currency_war.operations.cw_op.cw_prep_sell_bench_action',
    'sr_od.application.currency_war.operations.cw_op.cw_sell_deployed_action',
    'sr_od.application.currency_war.operations.cw_op.cw_wear_equip_action',
    'sr_od.application.currency_war.operations.cw_op.cw_tool_use_action',
    'sr_od.application.currency_war.operations.cw_op.cw_open_box_action',
    'sr_od.application.currency_war.operations.cw_op.cw_open_tome_action',
    'sr_od.application.currency_war.operations.cw_op.cw_open_bookcard_action',
    'sr_od.application.currency_war.operations.cw_op.cw_synthesis_confirm_action',
    'sr_od.application.currency_war.operations.cw_op.cw_synthesis_cancel_action',
    'sr_od.application.currency_war.operations.cw_op.cw_collect_ore_action',
    'sr_od.application.currency_war.prep_actions',
)


class _NoSleepTime:
    """模块级 ``time`` 替身:sleep 记 no-op,其余透传真模块。"""

    def __init__(self, real_module: types.ModuleType) -> None:
        self._real = real_module

    def sleep(self, seconds: float) -> None:
        pass

    def __getattr__(self, name: str):
        return getattr(self._real, name)


class _RecordingController(FixtureController):
    """记录备战域全部动作 op 的机械触达面(click / mouse_move / drag_to / park)。"""

    def __init__(self, ctx: SrTestContext) -> None:
        FixtureController.__init__(self, ctx)
        self.recorded_mouse_moves: list[tuple[int, int]] = []
        self.recorded_drags: list[tuple[tuple[int, int] | None,
                                        tuple[int, int]]] = []
        self.game_win = types.SimpleNamespace(is_win_active=True)

    def mouse_move(self, pos) -> None:
        self.recorded_mouse_moves.append((int(pos.x), int(pos.y)))

    def drag_to(self, end, start=None, duration: float = 0.5,
                *, timing=None) -> None:
        start_pt = ((int(start.x), int(start.y)) if start is not None
                    else None)
        self.recorded_drags.append((start_pt, (int(end.x), int(end.y))))

    def park_cursor(self, game_pos, before_wait: float = 0.0,
                    after_wait: float = 0.2) -> None:
        pass


class _StubHostOp(CwOperation):
    """传给 PrepExecEnv 的最小宿主 op(买经验、拾晶矿需经宿主调 park_cursor)。"""

    def __init__(self, ctx: SrTestContext) -> None:
        CwOperation.__init__(self, ctx, op_name='cw_registry_test_host',
                             need_check_game_win=False)

    def park_cursor(self, before_wait: float = 0.0,
                    after_wait: float = 0.2) -> None:
        pass


#: 备战域 14 个动作 op 的参数化样本:(用例名, 参数样本, bench 首槽种类, 是否还需传 env)。
#: 前 11 个可无 env 直调(env=None),后 3 个(买经验 / 拾晶矿 / 出战)由执行环境承载。
_PREP_OP_CASES: tuple[tuple[str, object, str, bool], ...] = (
    ('MoveUnit',
     CwActionMoveUnitParam(src_domain='bench', src_slot=1,
                           dst_domain='front', dst_slot=2),
     'unit', False),
    ('SellBench', CwActionSellBenchParam(slot=1), 'unit', False),
    ('SellDeployed', CwActionSellDeployedParam(row='front', slot=1), 'unit', False),
    ('WearEquip',
     CwActionWearEquipParam(src_cx=1740, src_cy=210, row='front', slot=1,
                            item_name='量产型装甲', char_name='银狼'),
     'unit', False),
    ('ToolUse',
     CwActionFurnaceUseParam(target_kind='equip', tool_cx=1660, tool_cy=120,
                             tgt_cx=1740, tgt_cy=210, item_name='量产型装甲'),
     'unit', False),
    ('OpenBox', CwActionOpenBoxParam(slot=1), 'supply_box', False),
    ('OpenTome', CwActionOpenTomeParam(slot=1), 'tome', False),
    ('OpenBookcard', CwActionOpenBookcardParam(slot=1), 'bookcard', False),
    ('OpenShop', CwActionOpenShopParam(), 'unit', False),
    ('SynthesisConfirm', CwActionSynthesisConfirmParam(cx=1821, cy=325),
     'unit', False),
    ('SynthesisCancel', CwActionSynthesisCancelParam(cx=1707, cy=325),
     'unit', False),
    ('LevelUp', CwActionLevelUpParam(cost=4, clicks=1), 'unit', True),
    # 拾晶矿的点击点必须落在备战画面档「区域-奖励」矩形内(样例点取矩形内)
    ('CollectOre', CwActionCollectOreParam(points=((1300, 400),)), 'unit', True),
    ('StartBattle', CwActionStartBattleParam(), 'unit', True),
)


@pytest.fixture
def prep_op_env(test_context: SrTestContext,
                monkeypatch: pytest.MonkeyPatch):
    """挂记录控制器、关模块裸睡、接流水外送口(monkeypatch 自动还原)。"""
    ctrl = _RecordingController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    for mod_name in _NOSLEEP_MODULES:
        mod = importlib.import_module(mod_name)
        if hasattr(mod, 'time'):
            monkeypatch.setattr(mod, 'time', _NoSleepTime(mod.time))
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER',
                        lambda: 'run_test_registry')
    return test_context, ctrl, journal


def _make_op(ctx: SrTestContext, param: object, needs_env: bool):
    op_cls = action_op_class_for(param)
    if needs_env:
        host = _StubHostOp(ctx)
        executor = PrepActionExecutor(host, ctx)
        env = PrepExecEnv(op=host, match=getattr(ctx, 'cw_match', None),
                          config=None, executor=executor)
        return op_cls, op_cls(ctx, param, env=env)
    return op_cls, op_cls(ctx, param)


def _seed_prep_gs(ctx: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                  bench_kind: str):
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(ctx, 'cw_match', match)
    gs = game_state_of(match.session)
    if bench_kind == 'unit':
        slot1 = BenchSlot(kind='unit', unit=Unit(char_id='刃', star=1, equips=[]))
    else:
        slot1 = BenchSlot(kind=bench_kind)
    gs.observe(gs.bench, BenchView(slots=[slot1] + [BenchSlot()] * 8), sig=_OBS)
    gs.observe(gs.deployed,
               DeployedView(front_slots=[Unit(char_id='银狼', star=2, equips=[]),
                                         None, None, None],
                            back_slots=[None] * 6),
               sig=_OBS)
    gs.observe(gs.equips, ['冶金炉', '量产型装甲'], sig=_OBS)
    gs.observe(gs.owned_equip_xy,
               {'冶金炉': [(1660, 120)], '量产型装甲': [(1740, 210)]},
               sig=_OBS)
    gs.observe(gs.gold, 50, sig=_OBS)
    gs.observe(gs.level, 4, sig=_OBS)
    gs.observe(gs.xp, (0, 8), sig=_OBS)
    return gs


def test_registry_resolves_all_vocab_types() -> None:
    """统一词表全量可解析(遭遇 / 补给 / 投资三屏的刷新建议豁免;行序 isinstance
    首中语义的类级同构)。"""
    for action_type in CW_ACTION_TYPES:
        if action_type in _NOT_IN_REGISTRY:
            continue
        op_cls = action_op_class_for_type(action_type)
        assert op_cls is not None and callable(op_cls)


def test_registry_resolves_all_pick_types() -> None:
    """事件线 pick 族全量可解析。"""
    for action_type in PICK_ACTION_TYPES:
        op_cls = action_op_class_for_type(action_type)
        assert op_cls is not None and callable(op_cls)


@pytest.mark.parametrize(
    ('label', 'param', 'bench_kind', 'needs_env'),
    _PREP_OP_CASES,
    ids=[c[0] for c in _PREP_OP_CASES],
)
def test_prep_action_ops_fail_without_match_context(
        prep_op_env, monkeypatch: pytest.MonkeyPatch,
        label: str, param: object, bench_kind: str, needs_env: bool) -> None:
    """没有对局上下文:14 个备战域动作 op 入口第一句返回失败,零点击零拖拽零回执。"""
    ctx, ctrl, journal = prep_op_env
    monkeypatch.setattr(ctx, 'cw_match', None, raising=False)
    _op_cls, op = _make_op(ctx, param, needs_env)
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success, f'{label} 无对局上下文应失败,实际 {result.status!r}'
    assert '没有对局上下文' in (result.status or ''), (
        f'{label} 失败文案应指路先开局,实际 {result.status!r}')
    assert ctrl.recorded_clicks == []
    assert ctrl.recorded_drags == []
    assert ctrl.recorded_mouse_moves == []
    assert [r for r in journal if r.get('field') == 'receipts'] == []


@pytest.mark.parametrize(
    ('label', 'param', 'bench_kind', 'needs_env'),
    _PREP_OP_CASES,
    ids=[c[0] for c in _PREP_OP_CASES],
)
def test_prep_action_ops_single_receipt_and_zero_screenshot_zero_find(
        prep_op_env, monkeypatch: pytest.MonkeyPatch,
        label: str, param: object, bench_kind: str, needs_env: bool) -> None:
    """有对局上下文:14 个备战域动作 op 零截图零查找、恰写一条备战回执且
    渠道来源名 actor = op 类名。"""
    ctx, _ctrl, journal = prep_op_env
    gs = _seed_prep_gs(ctx, monkeypatch, bench_kind)
    journal.clear()

    def _forbid(*_a, **_k):
        raise AssertionError(f'{label} 动作 op 不得截图或查找')

    # 桩打在 CwOperation 上:货币战争动作 op 的 screenshot 是它自己重写的,
    # 打在父类上拦不住。
    monkeypatch.setattr(CwOperation, 'screenshot', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid)

    op_cls, op = _make_op(ctx, param, needs_env)
    with fast_sleep(op):
        result = op.run()
    assert result.is_success, f'{label} 应成功,实际 {result.status!r}'

    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, f'{label} 应恰写一条回执,实际 {receipts}'
    row = receipts[0]
    assert row['op'] == type(param).__name__
    assert row['reason'] == ''
    assert row.get('detail', '') == (
        '' if op_cls in _NO_DETAIL_PREP_OPS else result.status)
    assert row['screen'] == _PREP_SCREEN

    receipt_rows = [r for r in journal if r.get('field') == 'receipts']
    assert len(receipt_rows) == 1, f'{label} 流水应恰一条回执行'
    assert row_sig(receipt_rows[0])['actor'] == op_cls.__name__


# ===== 选择族 10 个动作 op 通用契约(两参构造、自己当宿主、零读屏、自写回执)=====


def _pick_match(ctx: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> GameState:
    """挂一个带状态容器的对局对象,交回状态容器(选择族动作 op 入口经 ctx.cw_match 取它)。"""
    session = types.SimpleNamespace()
    monkeypatch.setattr(ctx, 'cw_match',
                        types.SimpleNamespace(session=session), raising=False)
    return game_state_of(session)


def _seed_encounter(gs: GameState) -> str:
    gs.observe(gs.encounter, EncounterPayload(options=[
        EncounterOption(slot=1, difficulty=2, rewards=['金币']),
        EncounterOption(slot=2, difficulty=5, rewards=['装备'])]), sig=_OBS)
    return 'slot=2 name=难度5'


def _seed_supply(gs: GameState) -> str:
    gs.observe(gs.supply, SupplyPayload(options=[
        SupplyOption(slot=1, char='青雀', equip=''),
        SupplyOption(slot=2, char='万敌', equip='蓄能帆')]), sig=_OBS)
    gs.observe(gs.supply_opts_xy, [(300, 500), (700, 500)], sig=_OBS)
    return 'slot=2 char=万敌 item=蓄能帆'


def _seed_invest_env(gs: GameState) -> str:
    gs.observe(gs.invest_env_opts, ['特权阶级', '二手市场', '过剩经费'], sig=_OBS)
    gs.observe(gs.invest_env_opts_xy,
               [(300, 500), (700, 500), (1100, 500)], sig=_OBS)
    return 'slot=2 name=二手市场'


def _seed_invest_strategy(gs: GameState) -> str:
    gs.observe(gs.invest_strategy_opts, ['特战资金', '经验到账', '免费午餐'], sig=_OBS)
    gs.observe(gs.invest_strategy_opts_xy,
               [(300, 500), (700, 500), (1100, 500)], sig=_OBS)
    return 'slot=1 name=特战资金'


def _seed_chimera(gs: GameState) -> str:
    gs.observe(gs.chimera_opts, [
        ChimeraOption(slot=1, name='甲', xy=(111, 222)),
        ChimeraOption(slot=2, name='乙', xy=(333, 444))], sig=_OBS)
    gs.observe(gs.chimera_selected, False, sig=_OBS)
    return 'slot=2 name=乙'


def _seed_module(gs: GameState) -> str:
    gs.observe(gs.machinist_module_opts, [
        MachinistModuleOption(slot=1, name='甲', xy=(111, 222)),
        MachinistModuleOption(slot=2, name='乙', xy=(333, 444))], sig=_OBS)
    return 'slot=2 name=乙'


def _seed_dance(gs: GameState) -> str:
    gs.observe(gs.dream_dance_opts, [
        DreamDanceOption(slot=1, name='甲', xy=(111, 222)),
        DreamDanceOption(slot=2, name='乙', xy=(333, 444))], sig=_OBS)
    return 'slots=[1] name=甲'


def _seed_planner(gs: GameState) -> str:
    gs.observe(gs.planner_opts, [
        PlannerOption(slot=1, text='扑满病毒'),
        PlannerOption(slot=2, text='提升费用至4费,变为1星银狼LV.999')], sig=_OBS)
    return 'slot=2 name=提升费用至4费,变为1星银狼LV.999'


def _seed_star_tome(gs: GameState) -> str:
    gs.observe(gs.star_tome_opts, ['巡猎星徽', '毁灭星徽'], sig=_OBS)
    gs.observe(gs.star_tome_opts_xy, [(300, 500), (700, 500)], sig=_OBS)
    return 'slot=2 name=毁灭星徽'


def _seed_box_card(gs: GameState) -> str:
    gs.observe(gs.box_card_names, ['蓄能帆', '反物质引擎'], sig=_OBS)
    gs.observe(gs.box_card_names_xy, [(300, 500), (700, 500)], sig=_OBS)
    return 'slot=2 name=反物质引擎'


def _seed_expert(gs: GameState) -> str:
    gs.observe(gs.expert_invite, ExpertInvitePayload(
        card_bonds=['仙舟', '记忆'], board={'仙舟': 2},
        card_points=[(100, 200), (300, 400), (500, 600), (700, 800)],
        cash_point=(50, 60)), sig=_OBS)
    return 'slot=2 name=记忆'


#: 选择族 11 个参数类(10 个动作 op,投资两类同指一个 op)的参数化样本:
#:(标签, 名单内的合法参数, 越界参数, 名单预置函数〔交回期望的回执 detail〕, 回执画面名)。
#: 越界参数各取一种越界形态(上界外 / 零值),名单长度见各预置函数。
_PICK_OP_CASES: tuple[tuple[str, object, object, Callable[[GameState], str], str], ...] = (
    ('PickEncounter', CwActionPickEncounterParam(slot=2),
     CwActionPickEncounterParam(slot=3), _seed_encounter, '货币战争-遭遇节点'),
    ('PickSupply', CwActionPickSupplyParam(slot=2),
     CwActionPickSupplyParam(slot=3), _seed_supply, '货币战争-补给'),
    ('PickInvestEnv', CwActionPickInvestEnvParam(slot=2),
     CwActionPickInvestEnvParam(slot=4), _seed_invest_env, '货币战争-投资环境'),
    ('PickInvestStrategy', CwActionPickInvestStrategyParam(slot=1),
     CwActionPickInvestStrategyParam(slot=0), _seed_invest_strategy, '货币战争-投资策略'),
    ('PickChimera', CwActionPickChimeraParam(slot=2),
     CwActionPickChimeraParam(slot=3), _seed_chimera, '货币战争-备战-奇兽花园选择'),
    ('PickModule', CwActionPickModuleParam(slot=2),
     CwActionPickModuleParam(slot=0), _seed_module, '货币战争-备战-机心巧匠改装'),
    ('SetDancePartners', CwActionSetDancePartnersParam(slots=(1,)),
     CwActionSetDancePartnersParam(slots=(3,)), _seed_dance, '货币战争-备战-梦境交织共舞'),
    ('PickPlanner', CwActionPickPlannerParam(slot=2),
     CwActionPickPlannerParam(slot=3), _seed_planner, '货币战争-银狼升星'),
    ('PickStarTome', CwActionPickStarTomeParam(slot=2),
     CwActionPickStarTomeParam(slot=3), _seed_star_tome, '货币战争-星徽秘典弹窗'),
    ('PickBoxCard', CwActionPickBoxCardParam(slot=2),
     CwActionPickBoxCardParam(slot=0), _seed_box_card, '货币战争-备战-武装箱选择'),
    ('PickExpertInvite', CwActionPickExpertInviteParam(slot=2),
     CwActionPickExpertInviteParam(slot=5), _seed_expert, '货币战争-备战-专家邀请函'),
)
_PICK_IDS: list[str] = [c[0] for c in _PICK_OP_CASES]


def _forbid_pick_read_screen(monkeypatch: pytest.MonkeyPatch, label: str) -> None:
    """把截图与查找打成抛异常桩。桩打在 ``CwOperation`` 上:货币战争动作 op 的
    ``screenshot`` 是它自己重写的,打在父类上拦不住。"""
    def _forbid(*_a, **_k):
        raise AssertionError(f'{label} 动作 op 不得截图或查找')

    monkeypatch.setattr(CwOperation, 'screenshot', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid)


def _assert_zero_mechanical(ctrl: _RecordingController, label: str) -> None:
    assert ctrl.recorded_clicks == [], f'{label} 不应点击,实际 {ctrl.recorded_clicks}'
    assert ctrl.recorded_drags == [], f'{label} 不应拖拽,实际 {ctrl.recorded_drags}'
    assert ctrl.recorded_mouse_moves == [], f'{label} 不应移动光标,实际 {ctrl.recorded_mouse_moves}'


def _pick_rows(journal: list[dict], actor: str) -> list[dict]:
    """流水里渠道来源名 = 该动作 op 的全部行(回执行 + 上报行;两种失败出口都应为空)。"""
    return [r for r in journal if row_sig(r).get('actor') == actor]


@pytest.mark.parametrize(('label', 'param', '_oob', '_seed', '_screen'),
                         _PICK_OP_CASES, ids=_PICK_IDS)
def test_pick_action_ops_fail_without_match_context(
        prep_op_env, monkeypatch: pytest.MonkeyPatch,
        label: str, param: object, _oob: object,
        _seed: Callable[[GameState], str], _screen: str) -> None:
    """没有对局上下文:入口第一句返回失败(文案指路先开局),零点击零回执。"""
    ctx, ctrl, journal = prep_op_env
    monkeypatch.setattr(ctx, 'cw_match', None, raising=False)
    op_cls = action_op_class_for(param)
    op = op_cls(ctx, param)

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success, f'{label} 无对局上下文应失败,实际 {result.status!r}'
    assert '没有对局上下文' in (result.status or ''), result.status
    _assert_zero_mechanical(ctrl, label)
    assert _pick_rows(journal, op_cls.__name__) == []


@pytest.mark.parametrize(('label', 'param', '_oob', '_seed', '_screen'),
                         _PICK_OP_CASES, ids=_PICK_IDS)
def test_pick_action_ops_roster_absent_fails_first_round(
        prep_op_env, monkeypatch: pytest.MonkeyPatch,
        label: str, param: object, _oob: object,
        _seed: Callable[[GameState], str], _screen: str) -> None:
    """名单缺席(对局状态没就绪):首轮即返回带原因的失败,不重试、零点击、零回执零上报。
    这类失败的原因要回得到调用方手上(bot 画面 op 读它结束本次访问,agent 读运行状态)。"""
    ctx, ctrl, journal = prep_op_env
    _pick_match(ctx, monkeypatch)       # 有对局状态,但这一屏的名单还没读进来
    op_cls = action_op_class_for(param)
    op = op_cls(ctx, param)

    with fast_sleep(op):
        result = op.run()

    assert not result.is_success, f'{label} 名单缺席应失败,实际 {result.status!r}'
    assert '未就绪' in (result.status or ''), result.status
    assert 'analyze_screen' in (result.status or ''), result.status
    _assert_zero_mechanical(ctrl, label)
    assert _pick_rows(journal, op_cls.__name__) == []


@pytest.mark.parametrize(('label', 'param', 'oob', '_seed', '_screen'),
                         _PICK_OP_CASES, ids=_PICK_IDS)
def test_pick_action_ops_slot_out_of_range_zero_click_through_retries(
        prep_op_env, monkeypatch: pytest.MonkeyPatch,
        label: str, param: object, oob: object,
        _seed: Callable[[GameState], str], _screen: str) -> None:
    """槽位相对名单越界(参数不合法)= 守卫断言。经引擎派发时节点异常被转成重试:
    重试预算内每一遍都在点卡之前断言,预算走满后返回失败,点击计数恒 0、零回执零上报。"""
    ctx, ctrl, journal = prep_op_env
    _seed(_pick_match(ctx, monkeypatch))
    rounds: list[int] = []

    def _count_round_shot(self) -> None:
        rounds.append(1)
        self.last_screenshot = None     # 引擎每轮自己截一张图;这里不截图也不存现场图

    monkeypatch.setattr(CwOperation, 'screenshot', _count_round_shot)
    op_cls = action_op_class_for(oob)
    op = op_cls(ctx, oob)
    enter_running_state(ctx)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(ctx, op)

    assert not result.success, f'{label} 越界应最终失败,实际 {result.status!r}'
    assert len(rounds) == 1 + op.node_max_retry_times, \
        f'{label} 重试预算应走满,实际跑了 {len(rounds)} 遍'
    _assert_zero_mechanical(ctrl, label)
    assert _pick_rows(journal, op_cls.__name__) == []


@pytest.mark.parametrize(('label', 'param', '_oob', 'seed', 'screen'),
                         _PICK_OP_CASES, ids=_PICK_IDS)
def test_pick_action_ops_single_receipt_and_zero_screenshot_zero_find(
        prep_op_env, monkeypatch: pytest.MonkeyPatch,
        label: str, param: object, _oob: object,
        seed: Callable[[GameState], str], screen: str) -> None:
    """名单就绪:零截图零查找,机械动作发出后恰写一条回执——``op`` = 参数类名、
    ``reason`` = ''、``screen`` = 动作发出画面名、``detail`` 带名单里的名字,
    渠道来源名 ``actor`` = op 类名。"""
    ctx, ctrl, journal = prep_op_env
    gs = _pick_match(ctx, monkeypatch)
    expected_detail = seed(gs)
    journal.clear()
    _forbid_pick_read_screen(monkeypatch, label)
    op_cls = action_op_class_for(param)
    op = op_cls(ctx, param)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, f'{label} 应成功,实际 {result.status!r}'
    assert ctrl.recorded_clicks or ctrl.recorded_drags, f'{label} 机械动作应已发出'

    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1, f'{label} 应恰写一条回执,实际 {receipts}'
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen']) == (
        type(param).__name__, '', screen), row
    assert row['detail'] == expected_detail, row

    receipt_rows = [r for r in journal if r.get('field') == 'receipts']
    assert len(receipt_rows) == 1, f'{label} 流水应恰一条回执行'
    assert row_sig(receipt_rows[0])['actor'] == op_cls.__name__

