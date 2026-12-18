"""主角光环选择画面 op 剧本集(CwScreenAuraSelect)。

- 剧本 1 = 三步链成功:观察走底层函数(光环名落 aura_select_opts 标准名)→ 动作节点调选主角光环
  动作 op(左卡 + 前排槽 1:点卡 → 拖角色 → 微距确认;确认发出即记账)→ 判效双锚过(回备战)
  → 成功;拖拽源坐标断言;记账由动作 op 写(光环名 + 归属槽);
- 剧本 2 = 判效 miss 不重试:确认后画面没离开光环屏 → 以失败交回外环,带双锚现场;光环名与
  归属槽已在动作 op 点确认时记账(点完即写——确认没生效时账停在没生效的新值,下一帧读屏
  看到还在光环画面就重调,账随重调纠正);
- 剧本 3 = 目标角色带光环:确认后弹替换确认弹窗 → 本 op 以成功交回主循环,不点弹窗
  (弹窗归 CwScreenAuraReplaceConfirm,由主循环按画面身份派发);
- 动作 op 交回失败 → 本次访问以失败结束,文案带动作 op 的状态;
- 名单里有认不出的格 = 观察照写状态(名单带标记),本次访问以失败交回重读
  (闸挡的是策略器,agent 看回执的 options)。

帧资产 = 光环屏三态归档帧(双缺态 both_unselected / 选卡态 / 拖入态)+ 备战帧 + 替换确认弹窗帧。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import (
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_round_result import (
    OperationRoundResult,
    OperationRoundResultEnum,
)
from sr_od.application.currency_war.kernel.cw_action_report.pick_aura import (
    AURA_REPLACE_CONFIRM_SCREEN,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import CwActionPickAuraParam
from sr_od.application.currency_war.obs.cw_aura_select_obs import (
    read_preview_slot_points,
)
from sr_od.application.currency_war.operations.cw_op.cw_pick_aura_action import (
    CwActionPickAura,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_aura_select as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_aura_select import (
    CwScreenAuraSelect,
)

_AURA: str = '货币战争-主角光环选择'
_POPUP = AURA_REPLACE_CONFIRM_SCREEN
#: 双缺态帧(横幅 = 「尚未选择主角角色和光环」,中央槽空;点卡推进)。
_F_AURA: tuple[str, str] = (_AURA, 'both_unselected')
#: 选卡态帧(横幅 = 「尚未选择角色作为主角」;拖拽推进)。
_F_CARD_SELECTED: tuple[str, str] = (_AURA, 'left_selected_slot_empty')
#: 拖入态帧(中央槽占用;微距确认推进)。
_F_SLOT_FILLED: tuple[str, str] = (_AURA, 'nakexia_selected_left')
#: 备战帧(判效的落点:普通 / 满级)。
_F_PREP: tuple[str, str] = ('货币战争-备战', 'deployed_2star')
_F_PREP_MAX_LEVEL: tuple[str, str] = ('货币战争-备战', '奇兽花园横幅-后台9格满编')
_F_POPUP: tuple[str, str] = (_POPUP, 'nakexia_aura_keep')

#: 动作 op 的机械步与判效帧一一对应:双缺(点卡推进)→ 选卡(拖拽推进)→ 入槽(微距确认推进)。
_AURA_CHAIN: list[dict] = [
    {'frame': _F_AURA, 'exit': ('on_click_in', _AURA, '卡-左光环')},
    {'frame': _F_CARD_SELECTED, 'exit': ('on_action',)},
    {'frame': _F_SLOT_FILLED, 'exit': ('on_action',)},
]


def _require_frames(test_context: SrTestContext, *frames: tuple[str, str]) -> None:
    for screen_name, state in (frames or (_F_AURA, _F_PREP)):
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _attach_gs(test_context: SrTestContext,
               monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    match = SimpleNamespace(session=SimpleNamespace(), gs=None)
    monkeypatch.setattr(test_context, 'cw_match', match)
    return match


def _run_op(test_context: SrTestContext, op: CwScreenAuraSelect):
    """跑完整流程;动作 op 模块里的固定等待也一并跳过(它不在画面 op 的类族里)。"""
    action_op = CwActionPickAura(
        test_context, CwActionPickAuraParam(aura_card_slot=1, row='front', slot=1))
    enter_running_state(test_context)
    try:
        with fast_sleep(op), fast_sleep(action_op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _char_drags(ctrl: CwFixtureController) -> list[tuple[int, int] | None]:
    """只取「拖角色入槽」的拖拽起点(预览区 y<900);确认钮的微距拖拽起点在 y≈955,排除。"""
    return [d[0] for d in ctrl.recorded_drags if d[0] is not None and d[0][1] < 900]


@pytest.mark.parametrize('prep_frame', [_F_PREP, _F_PREP_MAX_LEVEL],
                         ids=['普通备战帧', '满级备战帧'])
def test_three_step_chain_writes_account_and_verifies(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        prep_frame: tuple[str, str]) -> None:
    """剧本 1 三步链成功:观察上报光环名 → 动作 op 左卡 + 前排槽 1 → 判效过(回备战)交回;
    光环名与归属槽由动作 op 在确认发出时记账;拖拽源 = 画面档前排槽 1 产点。"""
    _require_frames(test_context, _F_AURA, _F_CARD_SELECTED, _F_SLOT_FILLED, prep_frame)
    match = _attach_gs(test_context, monkeypatch)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases(_AURA_CHAIN + [{'frame': prep_frame}])
    op = CwScreenAuraSelect(test_context)
    result = _run_op(test_context, op)

    assert result.success, f'三步链成功应 success,实际 {result.status!r}'
    gs = game_state_of(match.session)
    assert list(gs.aura_select_opts.value or []) == ['幸运勇者', '四维狂潮'], \
        f'光环名应标准化后写入,实际 {gs.aura_select_opts.value!r}'
    assert gs.aura_slot.value == 1 and gs.aura_slot.source == 'logic', \
        f'归属槽应记前排槽 1(动作 op 上报),实际 {gs.aura_slot.value!r}'
    assert gs.chosen_aura.value == '幸运勇者' and gs.chosen_aura.source == 'logic', \
        f'光环名应记左卡标准名,实际 {gs.chosen_aura.value!r}'
    receipts = list(gs.receipts.value or [])
    assert [r['op'] for r in receipts] == ['CwActionPickAuraParam']
    preview = read_preview_slot_points(test_context, 6)
    grabs = _char_drags(ctrl)
    assert len(grabs) == 1 and grabs[0] == preview['front'][0], \
        f'拖拽源应 = 画面档前排槽 1 产点({preview["front"][0]}),实际 {grabs!r}'
    assert len(ctrl.recorded_drags) == 2, \
        f'应有一次拖角色 + 一次确认钮微距拖拽,实际 {ctrl.recorded_drags!r}'


def test_verify_miss_fails_without_retry(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """剧本 2 判效 miss 不重试:确认后画面没离开光环屏(标题仍在)→ 以失败交回外环;
    账已在动作 op 点确认时写(点完即写)。"""
    _require_frames(test_context, _F_AURA, _F_CARD_SELECTED, _F_SLOT_FILLED)
    match = _attach_gs(test_context, monkeypatch)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases(_AURA_CHAIN + [{'frame': _F_SLOT_FILLED}])   # 确认后仍停在光环屏
    op = CwScreenAuraSelect(test_context)
    result = _run_op(test_context, op)

    assert not result.success, f'判效 miss 应 fail 交外环,实际 {result.status!r}'
    assert '判效双锚 miss' in (result.status or '')
    gs = game_state_of(match.session)
    assert gs.chosen_aura.value == '幸运勇者' and gs.aura_slot.value == 1
    assert len(_char_drags(ctrl)) == 1, '只拖一次角色,不换抓点重试'


def test_replace_popup_is_left_to_its_own_op(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """剧本 3 目标角色带光环:确认后弹替换确认弹窗 → 本 op 以成功交回主循环,不点弹窗。"""
    _require_frames(test_context, _F_AURA, _F_CARD_SELECTED, _F_SLOT_FILLED, _F_POPUP)
    match = _attach_gs(test_context, monkeypatch)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases(_AURA_CHAIN + [{'frame': _F_POPUP}])
    op = CwScreenAuraSelect(test_context)
    result = _run_op(test_context, op)

    assert result.success, f'弹窗在场应以成功交回主循环,实际 {result.status!r}'
    assert '替换确认弹窗在场' in (result.status or '')
    assert not ctrl.click_hit_area(_POPUP, '按钮-确认')
    assert not ctrl.click_hit_area(_POPUP, '按钮-取消')
    gs = game_state_of(match.session)
    assert gs.chosen_aura.value == '幸运勇者' and gs.aura_slot.value == 1


def test_action_op_failure_ends_visit(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """动作 op 交回失败(对局状态没就绪那类)→ 本次访问以失败结束,文案带动作 op 的状态。"""
    _require_frames(test_context, _F_AURA)

    class _FailingPickAura:
        def __init__(self, ctx, param):
            pass

        def run(self) -> OperationRoundResult:
            return OperationRoundResult(
                result=OperationRoundResultEnum.FAIL, status='光环名单没读到:测试')

    monkeypatch.setattr(omod, 'CwActionPickAura', _FailingPickAura)
    _attach_gs(test_context, monkeypatch)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _F_AURA}])
    op = CwScreenAuraSelect(test_context)
    result = _run_op(test_context, op)

    assert not result.success
    assert result.status == 'CwActionPickAura 未成功:光环名单没读到:测试'
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []


def test_unknown_names_fail_visit_but_write_marker_list(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """名单里有认不出的格(两卡都没读到字):观察照常写状态(名单两格都是标记,
    连带的选中卡位、主角槽角色照写),本次访问以失败交回、文案写「名单里有认不出的格」;
    零点击零拖拽(动作节点没跑,本闸挡的是策略器)。"""
    _require_frames(test_context, _F_AURA)
    match = _attach_gs(test_context, monkeypatch)

    from sr_od.application.currency_war.kernel.cw_obs_core import (
        SLOT_UNKNOWN,
        SlotResolve,
    )
    from sr_od.application.currency_war.operations.cw_screen import (
        cw_screen_aura_select_observer as obsmod,
    )

    real_read = obsmod.read_aura_select_frame

    def _marker_reading(ctx, screen):
        reading = real_read(ctx, screen)
        reading.raw_left = reading.raw_right = ''
        reading.resolved = [SlotResolve(canon=CANDIDATE_UNKNOWN, tier=SLOT_UNKNOWN)] * 2
        return reading

    monkeypatch.setattr(obsmod, 'read_aura_select_frame', _marker_reading)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _F_AURA}])
    op = CwScreenAuraSelect(test_context)
    result = _run_op(test_context, op)

    assert not result.success
    assert result.status == '主角光环名单里有认不出的格，交回重读'
    gs = game_state_of(match.session)
    assert list(gs.aura_select_opts.value or []) == [CANDIDATE_UNKNOWN] * 2
    assert ctrl.recorded_clicks == [] and ctrl.recorded_drags == []
