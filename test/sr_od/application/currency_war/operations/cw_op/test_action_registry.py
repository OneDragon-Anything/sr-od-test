"""动作注册表完备性机械约束测试 + 备战域动作 op 通用契约参数化测试。

锁的设计约定(注册表单一源 = cw_action_registry,词表外类型 = AssertionError):
- 统一词表 ``CW_ACTION_TYPES`` 与事件线 pick 族 ``PICK_ACTION_TYPES`` 逐类
  断言类级解析可命中——漏登记 = 执行面拒「动作词表外类型」,动作从未真正
  执行(登记是入口门;CwActionOpenTomeParam 曾漏登记数百次拒绝被误读为
  执行失败的教训)。
- 备战域全部 13 个执行型动作 op(10 个已可无 env 直调 + 3 个传 PrepExecEnv;
  开店占位 ``CwActionOpenShopOp`` 暂排,转真后再并入)共守三条契约:
  1) 没有对局上下文 → 入口第一句返回失败(文案带「没有对局上下文」),
     零点击零拖拽零回执;
  2) 有对局上下文 → 机械发出并上报后自己写恰一条回执(``op`` = 参数类名,
     ``reason`` = '', ``detail`` = round status, ``screen`` = 备战,
     渠道来源名 ``actor`` = op 类名);
  3) 零截图零查找:把 ``screenshot`` 与 ``round_by_find_*`` 打成抛异常桩
     后执行不抛。
"""

import importlib
import types

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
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
    CwActionOpenTomeParam,
    CwActionRefreshChimeraParam,
    CwActionRefreshInvestCardsParam,
    CwActionRefreshNodeOptionsParam,
    CwActionRefreshSupplyParam,
    CwActionSellBenchParam,
    CwActionSellDeployedParam,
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
from sr_od.operations.sr_operation import SrOperation

#: 四刷新建议动作不经注册表(分屏形态各异,刷新链由画面 op 内置动作
#: 承载,action-op.md §2;词表在场但注册表解析不辖)。
_NOT_IN_REGISTRY: tuple[type, ...] = (
    CwActionRefreshNodeOptionsParam,
    CwActionRefreshSupplyParam,
    CwActionRefreshInvestCardsParam,
    CwActionRefreshChimeraParam,
)

#: 暂排在参数化契约之外的备战域占位 op(开店占位执行即抛,转真后移出本集合)。
_DEFERRED_PREP_OPS: tuple[type, ...] = (CwActionOpenShopOp,)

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


#: 备战域 13 个动作 op 的参数化样本:(参数工厂, bench 首槽种类, 是否还需传 env)。
#: 前 10 个已可无 env 直调(env=None),后 3 个(买经验 / 拾晶矿 / 出战)由执行环境承载。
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
    """统一词表全量可解析(刷新四动作豁免;行序 isinstance 首中语义的
    类级同构)。"""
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
    """没有对局上下文:13 个备战域动作 op 入口第一句返回失败,零点击零拖拽零回执。"""
    ctx, ctrl, journal = prep_op_env
    monkeypatch.setattr(ctx, 'cw_match', None, raising=False)
    op_cls, op = _make_op(ctx, param, needs_env)
    assert op_cls not in _DEFERRED_PREP_OPS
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
    """有对局上下文:13 个备战域动作 op 零截图零查找、恰写一条备战回执且
    渠道来源名 actor = op 类名。"""
    ctx, _ctrl, journal = prep_op_env
    gs = _seed_prep_gs(ctx, monkeypatch, bench_kind)
    journal.clear()

    def _forbid(*_a, **_k):
        raise AssertionError(f'{label} 动作 op 不得截图或查找')

    monkeypatch.setattr(SrOperation, 'screenshot', _forbid)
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
    assert row['detail'] == result.status
    assert row['screen'] == _PREP_SCREEN

    receipt_rows = [r for r in journal if r.get('field') == 'receipts']
    assert len(receipt_rows) == 1, f'{label} 流水应恰一条回执行'
    assert row_sig(receipt_rows[0])['actor'] == op_cls.__name__

