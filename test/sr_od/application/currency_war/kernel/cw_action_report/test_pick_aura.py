"""选主角光环动作上报与取消替换回滚的记账测试(文件镜像 kernel/cw_action_report/pick_aura.py)。

锁的设计约定(契约正文 = pick_aura.py 两个函数的 docstring + aura_slot / chosen_aura 字段注释):
- 上报:光环名按卡位(1 = 左 / 2 = 右)取自 aura_select_opts 名单单一源,写 chosen_aura;
  光环给前排角色时同拍写 aura_slot(1..前排容量),给后台角色时这一笔不写 aura_slot;
- 两类校验失败整笔零写:卡位越界 / 名单缺席 = AssertionError(动作 op 点卡前查过,这里是第二道);
  前排槽号域外 / 渠道族不对 = ValueError;
- 目标卡是认不出的卡:参数没带 force_card_unknown = 拒单(末道守卫,对所有调用方生效),
  reason = target_unknown:aura_select_opts[<格号>],零写;带了照常受理——归属槽照记(位置事实),
  chosen_aura 写空(未记,旧名字作废),落一行语义申报;
- 上报行的来源名固定是动作 op 类名,回滚行的来源名是替换确认弹窗画面 op 类名(渲染器按它分开);
- 回滚:按调用方传回的旧值写字段——prev 里有 aura_slot 键才写 aura_slot;缺 chosen_aura 键 =
  AssertionError;旧值不合字段值域 = ValueError 整笔零写。
"""
from __future__ import annotations

import pytest

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_action_report.pick_aura import (
    AURA_REPLACE_CONFIRM_SCREEN,
    AURA_SELECT_SCREEN,
    PICK_AURA_ACTOR,
    ROLLBACK_ACTOR,
    report_action_pick_aura_param,
    rollback_pick_aura,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
    ChannelSig,
    GameState,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import CwActionPickAuraParam
from sr_od.application.currency_war.telemetry.journal_query import row_sig

_OBS = ChannelSig(family='obs', actor='test', mode='read')
_PICK_SIG = ChannelSig(family='logic_action', actor=PICK_AURA_ACTOR,
                       screen=AURA_SELECT_SCREEN, mode='compute')
_ROLLBACK_SIG = ChannelSig(family='logic_action', actor=ROLLBACK_ACTOR,
                           screen=AURA_REPLACE_CONFIRM_SCREEN, mode='compute')
_OPTS = ['高傲巨人', '从师']


def _gs(opts: list[str] | None = _OPTS) -> GameState:
    gs = game_state_of(object())
    if opts is not None:
        gs.observe(gs.aura_select_opts, list(opts), sig=_OBS)
    return gs


def _param(card: int = 1, row: str = 'front', slot: int = 1) -> CwActionPickAuraParam:
    return CwActionPickAuraParam(aura_card_slot=card, row=row, slot=slot)


def _state(gs: GameState) -> tuple:
    return (gs.aura_slot.value, gs.chosen_aura.value)


def test_front_row_writes_both_fields_from_opts_by_card() -> None:
    """光环给前排角色:归属槽与光环名同拍写(逻辑态);名字按卡位取自名单单一源
    (左卡 1 / 右卡 2);重选覆盖写;出参 applied=True、reason = chosen_written。"""
    gs = _gs()
    outcome = report_action_pick_aura_param(gs, _param(1, 'front', 1), sig=_PICK_SIG)
    assert outcome.applied is True and outcome.reason == 'chosen_written'
    assert _state(gs) == (1, '高傲巨人')
    assert gs.aura_slot.source == 'logic' and gs.chosen_aura.source == 'logic'

    report_action_pick_aura_param(gs, _param(2, 'front', 3), sig=_PICK_SIG)
    assert _state(gs) == (3, '从师')


def test_back_row_writes_only_aura_name() -> None:
    """光环给后台角色:只写光环名,归属槽不动(它的值域只有前排槽号,装不下后台的持有者)。"""
    gs = _gs()
    report_action_pick_aura_param(gs, _param(1, 'front', 2), sig=_PICK_SIG)
    seq_before = gs.write_seq

    report_action_pick_aura_param(gs, _param(2, 'back', 5), sig=_PICK_SIG)

    assert _state(gs) == (2, '从师')
    assert gs.write_seq == seq_before + 1   # 只多一行(光环名)


@pytest.mark.parametrize('slot', [0, -1, 5, 99])
def test_out_of_domain_front_slot_raises_and_writes_nothing(slot: int) -> None:
    """前排槽号域外(1..前排容量之外)= ValueError,禁钳位禁静默;两个字段都不写。"""
    gs = _gs()
    with pytest.raises(ValueError):
        report_action_pick_aura_param(gs, _param(1, 'front', slot), sig=_PICK_SIG)
    assert _state(gs) == (None, None)


@pytest.mark.parametrize(('opts', 'card'), [
    (_OPTS, 3), (_OPTS, 0), (_OPTS, -1), (None, 1), ([], 1),
])
def test_bad_card_or_missing_opts_raises(opts, card: int) -> None:
    """卡位越界 / 名单缺席 = AssertionError(没读屏就选 = 调用方 bug),两个字段都不写。"""
    gs = _gs(opts)
    with pytest.raises(AssertionError):
        report_action_pick_aura_param(gs, _param(card, 'front', 1), sig=_PICK_SIG)
    assert _state(gs) == (None, None)


def test_unknown_card_without_force_rejects_for_all_callers() -> None:
    """目标卡是认不出的卡、参数没带 force_card_unknown:最后一道守卫拒单(对所有调用方生效,
    标记不是名字、不能进 chosen_aura),reason = target_unknown:aura_select_opts[<格号>],
    两个字段都不写。"""
    gs = _gs(['高傲巨人', CANDIDATE_UNKNOWN])

    outcome = report_action_pick_aura_param(gs, _param(2, 'front', 3), sig=_PICK_SIG)

    assert outcome.applied is False
    assert outcome.reason == 'target_unknown:aura_select_opts[2]'
    assert _state(gs) == (None, None)


def test_unknown_card_forced_writes_slot_and_clears_chosen_aura(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """带 force_card_unknown=True:受理;归属槽照记(位置事实),chosen_aura 写空
    (未记,上一轮的旧名字作废——留着会把上一次光环的规模占用算进这一次),
    落一行语义申报,reason = forced_unknown:chosen_aura_not_recorded。"""
    sink: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_DEFECT_SINK', sink.append)
    gs = _gs(['高傲巨人', CANDIDATE_UNKNOWN])
    gs.observe(gs.chosen_aura, '高傲巨人', sig=_OBS)
    gs.observe(gs.aura_slot, 2, sig=_OBS)

    outcome = report_action_pick_aura_param(
        gs, CwActionPickAuraParam(aura_card_slot=2, row='front', slot=1,
                                  force_card_unknown=True), sig=_PICK_SIG)

    assert outcome.applied is True
    assert outcome.reason == 'forced_unknown:chosen_aura_not_recorded'
    assert _state(gs) == (1, None)
    assert [r['kind'] for r in sink] == ['forced_unknown_pick']
    assert sink[0]['observed_evidence'] == 'forced_unknown_pick:aura_select_opts[2]'


def test_unknown_card_forced_back_row_writes_only_empty_name(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """强制的目标卡给后台角色:只写 chosen_aura 空(归属槽不写,它的值域装不下后台),
    落一行语义申报。"""
    sink: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_DEFECT_SINK', sink.append)
    gs = _gs(['高傲巨人', CANDIDATE_UNKNOWN])
    report_action_pick_aura_param(gs, _param(1, 'front', 2), sig=_PICK_SIG)
    seq_before = gs.write_seq

    outcome = report_action_pick_aura_param(
        gs, CwActionPickAuraParam(aura_card_slot=2, row='back', slot=5,
                                  force_card_unknown=True), sig=_PICK_SIG)

    assert outcome.applied is True
    assert _state(gs) == (2, None)
    assert gs.write_seq == seq_before + 1   # 只多一行(chosen_aura)
    assert [r['kind'] for r in sink] == ['forced_unknown_pick']


def test_wrong_sig_family_rejected() -> None:
    """渠道族守卫:obs 族签名进动作上报 / 回滚 = 显式报错,零写。"""
    gs = _gs()
    obs_sig = ChannelSig(family='obs', actor='test', mode='read')
    with pytest.raises(ValueError):
        report_action_pick_aura_param(gs, _param(), sig=obs_sig)
    with pytest.raises(ValueError):
        rollback_pick_aura(gs, {'chosen_aura': '从师'}, sig=obs_sig)
    assert _state(gs) == (None, None)


def test_report_rows_carry_action_op_actor(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """上报行的来源名固定是动作 op 类名(效果行与回执同来源名,渲染器按它归章)。"""
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_pick_aura')

    report_action_pick_aura_param(_gs(), _param(1, 'front', 1), sig=_PICK_SIG)

    rows = [r for r in journal if r.get('row') == 'write'
            and r.get('field') in ('aura_slot', 'chosen_aura')]
    assert [r['field'] for r in rows] == ['aura_slot', 'chosen_aura']
    assert {row_sig(r)['actor'] for r in rows} == {PICK_AURA_ACTOR}


def test_rollback_restores_prev_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """取消替换:按 prev 写回旧值(含空值);prev 里有 aura_slot 键才写 aura_slot;
    回滚行来源名 = 替换确认弹窗画面 op。"""
    journal: list[dict] = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER', lambda: 'run_pick_aura')
    gs = _gs()
    report_action_pick_aura_param(gs, _param(2, 'front', 3), sig=_PICK_SIG)
    journal.clear()

    rollback_pick_aura(gs, {'chosen_aura': '高傲巨人', 'aura_slot': 1}, sig=_ROLLBACK_SIG)

    assert _state(gs) == (1, '高傲巨人')
    rows = [r for r in journal if r.get('row') == 'write']
    assert [r['field'] for r in rows] == ['aura_slot', 'chosen_aura']
    assert {row_sig(r)['actor'] for r in rows} == {ROLLBACK_ACTOR}

    # 旧值本来就是空(这一位面第一次选光环以前就取消替换):如实写回空
    rollback_pick_aura(gs, {'chosen_aura': None, 'aura_slot': None}, sig=_ROLLBACK_SIG)
    assert _state(gs) == (None, None)


def test_rollback_without_aura_slot_key_leaves_slot_alone() -> None:
    """prev 没有 aura_slot 键 = 那一笔是「光环给后台角色」,没写过归属槽;回滚也只改光环名。"""
    gs = _gs()
    report_action_pick_aura_param(gs, _param(1, 'front', 2), sig=_PICK_SIG)
    report_action_pick_aura_param(gs, _param(2, 'back', 1), sig=_PICK_SIG)

    rollback_pick_aura(gs, {'chosen_aura': '高傲巨人'}, sig=_ROLLBACK_SIG)

    assert _state(gs) == (2, '高傲巨人')


def test_rollback_rejects_missing_or_malformed_prev() -> None:
    """缺 chosen_aura 键 = AssertionError;旧值不合字段值域 = ValueError;都整笔零写。"""
    gs = _gs()
    report_action_pick_aura_param(gs, _param(1, 'front', 1), sig=_PICK_SIG)
    before = _state(gs)

    with pytest.raises(AssertionError):
        rollback_pick_aura(gs, {'aura_slot': 2}, sig=_ROLLBACK_SIG)
    for bad in ({'chosen_aura': 5}, {'chosen_aura': '从师', 'aura_slot': 0},
                {'chosen_aura': '从师', 'aura_slot': '2'},
                {'chosen_aura': '从师', 'aura_slot': True}):
        with pytest.raises(ValueError):
            rollback_pick_aura(gs, bad, sig=_ROLLBACK_SIG)
    assert _state(gs) == before
