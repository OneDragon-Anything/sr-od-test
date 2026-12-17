"""主循环阶段二备战认领 + 压在备战上的面板分派(框架认画面)的流程测试。

锁的设计约定(operations/cw_loop.py::CwLoop.loop 阶段二与 ``_dispatch_identity_screen``):
- 备战认领判据 = 框架认出备战家族画面(含满级帧、茶歇预告形态)或压在备战上的
  奇遇介绍浮层 → 派 ``CwScreenPrep``;不靠左下角「购买经验」那块文字(满级时它显示「满级」);
- 压在备战上的商店面板(开拓商店 / 黑市商店)不算备战:阶段一按画面身份派给各自的
  收面板 op——面板在时点击落不到备战界面上,不能当备战帧派给备战 op;
- 开拓商店面板走链形分支(先解锁、拒绝即收店):展示卡形态(首开空池锁住态,徽记
  不渲染)先派解锁 op 点展示卡(只有一种选择的直接写死);解锁 op 对非展示卡形态
  带原因拒绝,拒绝即接派收店 op;
- 备战暗色锁定态(右上角两个图标被返回钮盖掉)不被认成备战。
- 补给锁定帧(右上角是「返回补给阶段」钮)按「要不要回补给画面」分两路:当前节点是补给、
  补给没选过 → 派锁定返回 op 点返回钮;补给已选过 → 当备战派备战 op。
演法 = ``CwLoop.__new__`` 壳直驱真实 ``loop()`` 一轮:画面 = 存档真帧走真识别,
派发出的画面 op 换成记录桩(只记「派了谁」)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_round_result import (
    OperationRoundResult,
    OperationRoundResultEnum,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.operations import cw_loop as cw_loop_module
from sr_od.application.currency_war.operations.cw_loop import CwLoop
from sr_od.application.currency_war.operations.cw_screen.cw_screen_battle_wait import (
    SettlementState,
)


class _RecordingOp:
    """派发出的画面 op 替身:``execute`` 记一笔后回成功(不跑真 op)。"""

    journal: list[str] = []

    def __init__(self, ctx, *args) -> None:
        pass

    def execute(self):
        _RecordingOp.journal.append(type(self).__name__)
        return SimpleNamespace(success=True, status='stub')


class _FakePrep(_RecordingOp):
    pass


class _FakeUnlock(_RecordingOp):
    """解锁 op 替身:回成功(模拟展示卡形态解锁成功);``fail_status`` 给值时回失败
    (模拟真实 op 对非展示卡形态的带原因拒绝)。真实 op 交回的是轮次结果对象,
    替身同构——分派包装只透传轮次结果型,链首按它的 result 枚举走分岔。"""

    fail_status: str | None = None

    def execute(self):
        _RecordingOp.journal.append(type(self).__name__)
        if _FakeUnlock.fail_status is None:
            return OperationRoundResult(result=OperationRoundResultEnum.SUCCESS,
                                        status='stub-unlock-ok')
        return OperationRoundResult(result=OperationRoundResultEnum.FAIL,
                                    status=_FakeUnlock.fail_status)


class _FakePioneerClose(_RecordingOp):
    pass


class _FakeBlackClose(_RecordingOp):
    pass


class _FakeLockReturn(_RecordingOp):
    """锁定返回 op 替身:另记构造传入的 (画面档, 返回按钮识别标志)。"""

    pairs: list[tuple[str, str]] = []

    def __init__(self, ctx, screen_name: str, area_name: str) -> None:
        super().__init__(ctx)
        _FakeLockReturn.pairs.append((screen_name, area_name))


def _drive_one_iter(test_context: SrTestContext,
                    monkeypatch: pytest.MonkeyPatch, tmp_path,
                    frame: tuple[str, str],
                    unlock_fail_status: str | None = None,
                    ) -> tuple[list[str], OperationRoundResultEnum]:
    """壳直驱 ``loop()`` 一轮,返回 (这一轮派发出去的 op 类名, 按先后; 轮次结果)。

    阶段一身份解析照真跑(面板帧靠它派出去);``identity_stub`` 给值时换成桩。
    ``unlock_fail_status`` 给值时解锁替身回失败(模拟非展示卡形态被拒)。"""
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    _RecordingOp.journal = []
    _FakeLockReturn.pairs = []
    _FakeUnlock.fail_status = unlock_fail_status
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])
    # 决策帧留存证据桩 + 项目根重定向(分派包装留证面零落盘)
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_loop.'
        'save_decision_frame', lambda *a, **k: None)
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.decision_frame_hooks.'
        'get_project_root', lambda: tmp_path)
    monkeypatch.setattr(cw_loop_module, 'CwScreenPrep', _FakePrep)
    monkeypatch.setattr(cw_loop_module, 'CwUnlockTrainShop', _FakeUnlock)
    monkeypatch.setattr(cw_loop_module, 'CwScreenPioneerShopClose', _FakePioneerClose)
    monkeypatch.setattr(cw_loop_module, 'CwScreenBlackMarketClose', _FakeBlackClose)
    monkeypatch.setattr(cw_loop_module, 'CwScreenPrepLockedReturn', _FakeLockReturn)
    shell = CwLoop.__new__(CwLoop)
    shell.ctx = test_context
    shell.last_screenshot = ctrl.current_frame
    shell._cleanup_delegate = False
    shell._iter = 2   # 跳过 iter1 预检;非 10 倍数跳过焦点防线
    shell._stop_at_prep = False
    shell._max_rounds = None
    shell._settle = SettlementState(rounds_done=0)
    shell._battle_wait_active = False
    enter_running_state(test_context)
    try:
        with fast_sleep(shell):
            res = shell.loop()
    finally:
        reset_running_state(test_context, shell)
    return list(_RecordingOp.journal), res.result


#: (存档帧, 这一类帧的形态)。满级帧左下角显示「满级」而不是「购买经验」;茶歇预告帧
#: 右下主按钮是「幕后茶歇」;奇遇介绍浮层压在备战上。
_PREP_FRAMES: list[tuple[tuple[str, str], str]] = [
    (('货币战争-备战', 'deployed_2star'), '干净备战'),
    (('货币战争-备战', '奇兽花园横幅-后台9格满编'), '满级备战'),
    (('货币战争-备战-茶歇预告', '茶歇预告态'), '茶歇预告'),
    (('货币战争-备战-奇遇介绍', '介绍浮层'), '奇遇介绍浮层'),
]
_PREP_IDS: list[str] = [form for _frame, form in _PREP_FRAMES]


@pytest.mark.parametrize(('frame', 'form'), _PREP_FRAMES, ids=_PREP_IDS)
def test_prep_family_and_intro_frames_dispatch_prep_op(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path, frame: tuple[str, str], form: str) -> None:
    """备战家族四种形态 + 压着奇遇介绍浮层的备战帧 → 都派备战 op,别的 op 不派。

    期望表现(阶段二认领判据):认领看的是画面档识别标志全中,不看「购买经验」在不在——
    满级帧、茶歇预告帧照常派备战 op(按文字判的话这两种帧会落进未知画面计数,停局)。"""
    dispatched, _ = _drive_one_iter(test_context, monkeypatch, tmp_path, frame)
    assert dispatched == ['_FakePrep'], form


#: (存档帧, 应派出的 op 替身类名按先后, 解锁替身回不回失败)。四槽面板帧先派解锁
#: (替身模拟真实 op 对非展示卡形态的拒绝)再派收店;黑市面板帧直接派收店。
_PANEL_FRAMES: list[tuple[tuple[str, str], list[str], str | None]] = [
    (('货币战争-备战-开拓商店', 'panel_slots_a_r13'),
     ['_FakeUnlock', '_FakePioneerClose'], '四槽形态拒绝'),
    (('货币战争-备战-黑市商店', '一星翡翠_轮换好运令牌'), ['_FakeBlackClose'], None),
]
_PANEL_IDS: list[str] = ['开拓商店面板四槽', '黑市商店面板']


@pytest.mark.parametrize(('frame', 'expected_ops', 'unlock_fail_status'),
                         _PANEL_FRAMES, ids=_PANEL_IDS)
def test_panels_over_prep_dispatch_their_own_close_op(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path, frame: tuple[str, str], expected_ops: list[str],
        unlock_fail_status: str | None) -> None:
    """压在备战上的商店面板帧 → 派各自的处理 op,不派备战 op。

    期望表现:面板在时点击落不到备战界面上,备战 op 在它上面跑不了。开拓商店四槽
    面板帧先派解锁(非展示卡形态被拒)再接派收店;黑市面板帧直接派收店;下一帧回到
    备战分支。"""
    dispatched, _ = _drive_one_iter(test_context, monkeypatch, tmp_path, frame,
                                    unlock_fail_status=unlock_fail_status)
    assert dispatched == expected_ops


#: 展示卡帧存档(首开空池锁住态:中央只有一张展示卡,左缘徽记不渲染)。
_SHOWCASE_FRAME: tuple[str, str] = ('货币战争-备战-开拓商店', 'panel_showcase_r13')


def test_showcase_panel_frame_dispatches_unlock_not_close(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """展示卡形态面板帧 → 派解锁 op 点展示卡,不派收店 op。

    期望表现(用户裁定:只有一种选择的局面直接写死):展示卡形态徽记不渲染,
    收店 op 点不到、收店即显式失败;主循环先派解锁 op,解锁成功下一帧面板已是
    四槽形态再走收店。"""
    dispatched, _ = _drive_one_iter(test_context, monkeypatch, tmp_path,
                                    _SHOWCASE_FRAME)
    assert dispatched == ['_FakeUnlock'], (
        f'展示卡形态应派解锁 op 且不派收店,实际 {dispatched}')


def test_non_prep_frame_is_not_claimed_by_stage_two(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """认不出备战家族的帧 → 不派任何 op,落未知画面兜底(round_retry)。

    期望表现(阶段二不是「什么都往备战派」):阶段一没认出画面、画面也不是备战家族
    (例:开局的投资环境画面,连阶段一也当成没认出来)就不认领。"""
    monkeypatch.setattr(CwLoop, '_resolve_frame_identity',
                        lambda self, screen: (None, []))
    dispatched, result = _drive_one_iter(
        test_context, monkeypatch, tmp_path, ('货币战争-投资环境', 'default'))
    assert dispatched == []
    assert result == OperationRoundResultEnum.RETRY


#: 补给锁定帧存档:右上角「返回补给阶段」钮在场(备战的两个图标识别标志被盖掉),
#: 节点序列当前节点 = 补给。
_SUPPLY_LOCK_FRAME: tuple[str, str] = ('货币战争-备战-补给锁定', '补给节点')

#: 测试侧观察写用的渠道签名(只求通道合法)。
_TEST_OBS_SIG = ChannelSig(family='obs', actor='CwLoop',
                           screen='货币战争-备战-补给锁定', mode='read')


def test_supply_lock_frame_unconfirmed_dispatches_lock_return_op(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """补给锁定帧、当前节点是补给、补给没选过 → 派锁定返回 op 点返回钮,不派备战 op。

    期望表现:锁定态的备战不能当正常备战操作(会把暗牌当明牌读);没有对局状态
    = 补没选过。带参对 = (画面档, 该档的返回按钮识别标志),按钮名写错派出去点不到。"""
    dispatched, _ = _drive_one_iter(test_context, monkeypatch, tmp_path, _SUPPLY_LOCK_FRAME)
    assert dispatched == ['_FakeLockReturn'], (
        f'补给没选过的锁定帧只派锁定返回 op、不派备战 op,实际 {dispatched}')
    assert _FakeLockReturn.pairs == [('货币战争-备战-补给锁定', '按钮-返回补给阶段')], (
        f'带参对应是补给锁定画面档和它的返回钮,实际 {_FakeLockReturn.pairs!r}')


def test_supply_lock_frame_confirmed_dispatches_prep_op(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """补给锁定帧、当前节点是补给、但补给已经选过 → 当备战派备战 op,不派锁定返回 op。

    期望表现:补给选过以后游戏回备战、自动弹店,出战才完成节点;这种帧再回补给画面
    就来回打转。"""
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match', SimpleNamespace(session=session))
    gs = game_state_of(session)
    gs.observe(gs.chosen_supply, ('角色·测试', ('装备甲', '装备乙')),
               evidence='test_seed', sig=_TEST_OBS_SIG)
    dispatched, _ = _drive_one_iter(test_context, monkeypatch, tmp_path, _SUPPLY_LOCK_FRAME)
    assert dispatched == ['_FakePrep'], f'补给已选过的带钮帧应派备战 op,实际 {dispatched}'
    assert _FakeLockReturn.pairs == [], f'不应派锁定返回 op,实际 {_FakeLockReturn.pairs!r}'
