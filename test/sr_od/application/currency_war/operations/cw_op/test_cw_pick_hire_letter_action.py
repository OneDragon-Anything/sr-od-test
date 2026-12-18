"""聘用书选择选卡动作 op 的行为测试(文件镜像 cw_op/cw_pick_hire_letter_action.py)。

锁的设计约定:
- 入口画面判定:不在聘用书选择画面 → 带原因失败、零点击零回执(判定走画面档识别标志,
  证据帧 = sr-od-test/screens/货币战争-备战/bench_hire_letter_slot7_dialog);
- 点击点 = 画面档「候选卡-N」中心(零查找:找钮打成抛异常桩以后 ``run()`` 照常跑完);
- 点击后上报零字段写(流水里除回执以外没有写入行;披露行 ``zero_write(pick_hire_letter)``)、
  写恰一条回执(detail 带卡位);
- 卡位越界 / 不是整数 → 构造 op 时抛 ValueError,零点击零回执;
- 模拟局点击段跳过,上报与回执照旧;没有对局上下文在入口失败、零点击。
"""

from __future__ import annotations

import types

import numpy as np
import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_action_report.zero_writes import (
    report_action_pick_hire_letter_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    area_center,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickHireLetterParam,
)
from sr_od.application.currency_war.obs.cw_hire_letter_obs import (
    HIRE_LETTER_SCREEN,
)
from sr_od.application.currency_war.operations.cw_op import (
    cw_pick_hire_letter_action as mod,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.operations.cw_screen import _overlay_confirm
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.backend.operation_registry import coerce_params

_FRAME: tuple[str, str] = ('货币战争-备战', 'bench_hire_letter_slot7_dialog')

_OBS = ChannelSig(family='obs', actor='test')


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          *, screen: np.ndarray | None = None
          ) -> tuple[CwFixtureController, object, list]:
    """挂记录控制器与带状态容器的对局对象;``screen`` 不是 None 时截图桩返回它(画面判定用)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    gs = game_state_of(match.session)
    journal: list = []
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER',
                        lambda: 'run_pick_hire_letter_test')
    if screen is not None:
        monkeypatch.setattr(CwOperation, 'screenshot', lambda self: screen)
    return ctrl, gs, journal


def _load_frame(test_context: SrTestContext) -> np.ndarray:
    """聘用书选择弹窗的存档证据帧(缺失跳过)。"""
    screen_name, state = _FRAME
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    return test_context.load_screen(screen_name, state)


def _forbid_find(*_a, **_k) -> None:
    raise AssertionError('动作 op 不得截图找目标(点击点只从画面档直算)')


def _op(test_context: SrTestContext,
        param: CwActionPickHireLetterParam) -> mod.CwActionPickHireLetter:
    return mod.CwActionPickHireLetter(test_context, param)


def test_direct_call_picks_card_zero_write_and_one_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """真帧画面判定通过 → 点画面档「候选卡-2」中心;上报零字段写(流水里只有一行回执写入,
    披露行 = zero_write(pick_hire_letter));回执恰一条,detail 带卡位。"""
    param = coerce_params(mod.CwActionPickHireLetter,
                          {'param': {'slot': 2, 'reason': '试用卡优先'}})['param']
    assert isinstance(param, CwActionPickHireLetterParam) \
        and param.slot == 2 and param.reason == '试用卡优先'
    frame = _load_frame(test_context)
    ctrl, gs, journal = _make(test_context, monkeypatch, screen=frame)

    # 查找桩:动作 op 的点击点只从画面档直算,零查找
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _forbid_find)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _forbid_find)
    op = _op(test_context, param)
    with fast_sleep(op):
        result = op.run()

    assert result.is_success, result.status
    pt = area_center(test_context, '候选卡-2', HIRE_LETTER_SCREEN)
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(int(pt.x), int(pt.y))]
    writes = [r for r in journal if r.get('row') == 'write']
    assert [r.get('field') for r in writes] == ['receipts']
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen'], row['detail']) == (
        'CwActionPickHireLetterParam', '', HIRE_LETTER_SCREEN, '聘用书选卡(第 2 张)')

    journal.clear()
    outcome = report_action_pick_hire_letter_param(
        gs, param, ChannelSig(family='logic_action', actor='test', mode='compute'))
    assert outcome.applied and outcome.reason == 'zero_write(pick_hire_letter)'
    assert outcome.world_decl is None
    assert [r for r in journal if r.get('row') == 'write'] == []


def test_wrong_screen_fails_without_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """画面判定不过(空白帧,识别标志全不中):带原因失败、零点击零回执零上报。"""
    ctrl, gs, journal = _make(test_context, monkeypatch,
                              screen=np.zeros((1080, 1920, 3), dtype=np.uint8))
    op = _op(test_context, CwActionPickHireLetterParam(slot=1))
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '不在聘用书选择画面' in (result.status or '')
    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []
    assert [r for r in journal if r.get('row') == 'write'] == []


def test_slot_out_of_range_rejected_at_construction(
        test_context: SrTestContext) -> None:
    """卡位越界 / 不是整数:构造 op 时抛 ValueError 带原因(op 没有被执行,零点击零回执)。"""
    for bad in (0, 5, -1):
        with pytest.raises(ValueError, match='1-4'):
            _op(test_context, CwActionPickHireLetterParam(slot=bad))
    for bad in (2.5, '2', True):
        with pytest.raises(ValueError, match='整数'):
            _op(test_context, CwActionPickHireLetterParam(slot=bad))


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口先失败(在画面判定之前,零截图),零点击。"""
    ctrl, _gs, _journal = _make(test_context, monkeypatch)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)

    def _forbid_shot(*_a, **_k):
        raise AssertionError('无对局上下文时不得截图')

    monkeypatch.setattr(CwOperation, 'screenshot', _forbid_shot)
    op = _op(test_context, CwActionPickHireLetterParam(slot=1))
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []


def test_sim_skips_click_but_reports_and_notes_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:点击段跳过,上报与回执照旧(画面判定走真帧证据)。"""
    frame = _load_frame(test_context)
    ctrl, gs, _journal = _make(test_context, monkeypatch, screen=frame)
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    monkeypatch.setattr(_overlay_confirm, 'mechanical_io_allowed', lambda: False)
    op = _op(test_context, CwActionPickHireLetterParam(slot=3))
    with fast_sleep(op):
        result = op.run()
    assert result.is_success
    assert ctrl.recorded_clicks == []
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1 and receipts[0]['detail'] == '聘用书选卡(第 3 张)'
