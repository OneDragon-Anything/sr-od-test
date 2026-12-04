"""主角光环替换确认弹窗画面 op 的行为测试(文件镜像 cw_screen/cw_screen_aura_replace_confirm.py)。

锁的设计约定:
- 入口认画面:不是本弹窗 → 失败,零点击;
- 确认分支:点「按钮-确认」,弹窗的识别标志消失才算成(没消失就再点);对局状态零写
  (账已在选主角光环动作 op 点确认时记成新值);
- 取消分支:点「按钮-取消」,弹窗消失以后按 prev 把对局状态里的光环记录改回旧值
  (回滚只做一次,不随重点的次数翻倍);prev 里有 aura_slot 键才写归属槽;
- 取消缺 prev、decision 取值非法 → 构造时报 ValueError,op 不运行(任何点击之前);
- 两向识别:弹窗帧认得出弹窗、认不成主角光环选择画面;主角光环选择帧认不成弹窗
  (弹窗帧背景的光环标题区被完全模糊)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.screen.screen_utils import is_target_screen
from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_action_report.pick_aura import (
    AURA_REPLACE_CONFIRM_SCREEN,
    ROLLBACK_ACTOR,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_aura_replace_confirm import (
    CwScreenAuraReplaceConfirm,
)
from sr_od.application.currency_war.telemetry.journal_query import row_sig

_POPUP = AURA_REPLACE_CONFIRM_SCREEN
_AURA = '货币战争-主角光环选择'
_POPUP_FRAME: tuple[str, str] = (_POPUP, 'default')
_POPUP_FRAME_2: tuple[str, str] = (_POPUP, 'nakexia_aura_keep')
#: 弹窗消失后的落点帧:备战。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_2star')
_AURA_FRAMES: tuple[tuple[str, str], ...] = (
    (_AURA, 'default'), (_AURA, 'both_unselected'), (_AURA, 'nakexia_selected_left'))


class _Watched(WatchdogOperationMixin, CwScreenAuraReplaceConfirm):
    """带看门狗的 op(流程测试防无限轮)。"""


def _require(test_context: SrTestContext, *frames: tuple[str, str]) -> None:
    for screen_name, state in frames:
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _run(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
         phases: list[dict], seed: dict | None = None, **kwargs):
    """挂假控制器、喂帧、跑完整 execute();返回(控制器, 运行结果, 流水行, 状态容器)。

    ``seed`` = 动作 op 在弹窗出现以前已经记进对局状态的新值(光环名 / 归属槽),在跑 op 之前写入;
    流水从这一步之后开始记,行里只有本 op 写的。"""
    session = SimpleNamespace()
    gs = game_state_of(session)
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session, gs=gs), raising=False)
    seed_sig = ChannelSig(family='logic_action', actor='seed', mode='compute')
    if seed:
        if 'chosen_aura' in seed:
            gs.write_logic(gs.chosen_aura, seed['chosen_aura'], produced_by='seed', sig=seed_sig)
        if 'aura_slot' in seed:
            gs.write_logic(gs.aura_slot, seed['aura_slot'], produced_by='seed', sig=seed_sig)
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_replace_confirm_test')
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases(phases)
    op = _Watched(test_context, **kwargs)
    op._init_watchdog()  # type: ignore[attr-defined]
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)
    return ctrl, result, journal, gs


def _state_rows(journal: list[dict]) -> list[dict]:
    """流水里写光环名 / 归属槽两个字的行。"""
    return [r for r in journal if r.get('row') == 'write'
            and r.get('field') in ('chosen_aura', 'aura_slot')]


def test_gate_miss_fails_back(test_context: SrTestContext,
                              monkeypatch: pytest.MonkeyPatch) -> None:
    """入口认画面:非弹窗帧 → 失败交回,零点击。"""
    _require(test_context, _PREP_FRAME)
    ctrl, result, _journal, _gs = _run(test_context, monkeypatch, [{'frame': _PREP_FRAME}])

    assert not result.success and result.status == '非主角光环替换确认弹窗'
    assert ctrl.recorded_clicks == []


def test_confirm_clicks_and_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """确认分支:点「按钮-确认」一次,弹窗消失后成功;对局状态零写(账已是新值),
    运行结果 data 标记已替换。"""
    _require(test_context, _POPUP_FRAME, _PREP_FRAME)
    ctrl, result, journal, gs = _run(test_context, monkeypatch, [
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', _POPUP, '按钮-确认')},
        {'frame': _PREP_FRAME},
    ], seed={'chosen_aura': '富翁的梦泡', 'aura_slot': 1})

    assert result.success, result.status
    assert len(ctrl.recorded_clicks) == 1
    assert ctrl.click_hit_area(_POPUP, '按钮-确认')
    assert result.data == {'replaced': True}
    assert gs.chosen_aura.value == '富翁的梦泡' and gs.aura_slot.value == 1
    assert _state_rows(journal) == []


def test_cancel_restores_prev_values(test_context: SrTestContext,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """取消分支:点「按钮-取消」,弹窗消失后按 prev 写回旧值(光环名 + 归属槽);
    回滚行来源名 = 画面 op 类名。"""
    _require(test_context, _POPUP_FRAME, _PREP_FRAME)
    ctrl, result, journal, gs = _run(test_context, monkeypatch, [
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', _POPUP, '按钮-取消')},
        {'frame': _PREP_FRAME},
    ], seed={'chosen_aura': '富翁的梦泡', 'aura_slot': 1},
        decision='cancel', prev={'chosen_aura': '闪耀蓝星', 'aura_slot': 3})

    assert result.success, result.status
    assert len(ctrl.recorded_clicks) == 1
    assert ctrl.click_hit_area(_POPUP, '按钮-取消')
    assert result.data == {'replaced': False}
    assert gs.chosen_aura.value == '闪耀蓝星' and gs.aura_slot.value == 3
    rows = _state_rows(journal)
    assert [r['field'] for r in rows] == ['aura_slot', 'chosen_aura']
    assert {row_sig(r)['actor'] for r in rows} == {ROLLBACK_ACTOR}


def test_cancel_without_aura_slot_key_leaves_slot_alone(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """prev 没有 aura_slot 键(那一笔是把光环给了后台角色):回滚只改光环名。"""
    _require(test_context, _POPUP_FRAME, _PREP_FRAME)
    ctrl, result, journal, gs = _run(test_context, monkeypatch, [
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', _POPUP, '按钮-取消')},
        {'frame': _PREP_FRAME},
    ], seed={'chosen_aura': '富翁的梦泡', 'aura_slot': 2},
        decision='cancel', prev={'chosen_aura': '闪耀蓝星'})

    assert result.success, result.status
    assert gs.chosen_aura.value == '闪耀蓝星' and gs.aura_slot.value == 2
    assert [r['field'] for r in _state_rows(journal)] == ['chosen_aura']


def test_cancel_reclicks_until_popup_gone_and_rolls_back_once(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """第一下没点掉弹窗(下一帧弹窗还在)→ 再点;弹窗消失以后回滚只做一次。"""
    _require(test_context, _POPUP_FRAME, _POPUP_FRAME_2, _PREP_FRAME)
    ctrl, result, journal, gs = _run(test_context, monkeypatch, [
        {'frame': _POPUP_FRAME, 'exit': ('on_click_in', _POPUP, '按钮-取消')},
        {'frame': _POPUP_FRAME_2, 'exit': ('on_click_in', _POPUP, '按钮-取消')},
        {'frame': _PREP_FRAME},
    ], seed={'chosen_aura': '富翁的梦泡'},
        decision='cancel', prev={'chosen_aura': '闪耀蓝星'})

    assert result.success, (result.status, ctrl.phase_idx, ctrl.recorded_clicks)
    assert ctrl.phase_idx == 2 and len(ctrl.recorded_clicks) == 2
    assert gs.chosen_aura.value == '闪耀蓝星'
    assert [r['field'] for r in _state_rows(journal)] == ['chosen_aura']   # 回滚只一次


@pytest.mark.parametrize('kwargs', [
    {'decision': 'cancel'},
    {'decision': 'cancel', 'prev': {'aura_slot': 1}},
    {'decision': 'maybe'},
], ids=['取消缺旧值', '取消的旧值缺光环名', '非法的分支'])
def test_bad_constructor_args_raise_before_running(
        test_context: SrTestContext, kwargs: dict) -> None:
    """取消缺 prev / decision 非法 → 构造时报 ValueError(文案带可用值),op 不运行。"""
    with pytest.raises(ValueError):
        _Watched(test_context, **kwargs)


@pytest.mark.parametrize('state', ['default', 'nakexia_aura_keep'])
def test_popup_frame_is_recognized_as_popup_only(
        test_context: SrTestContext, state: str) -> None:
    """弹窗帧:框架认画面认得出替换确认弹窗,认不成主角光环选择画面。"""
    _require(test_context, (_POPUP, state))
    frame = test_context.load_screen(_POPUP, state)
    assert is_target_screen(test_context, frame, screen_name=_POPUP)
    assert not is_target_screen(test_context, frame, screen_name=_AURA)


@pytest.mark.parametrize('frame', _AURA_FRAMES, ids=[f[1] for f in _AURA_FRAMES])
def test_aura_frame_is_not_recognized_as_popup(
        test_context: SrTestContext, frame: tuple[str, str]) -> None:
    """主角光环选择帧(没选 / 选了卡 / 选了主角):认不成替换确认弹窗。"""
    _require(test_context, frame)
    image = test_context.load_screen(*frame)
    assert not is_target_screen(test_context, image, screen_name=_POPUP)
