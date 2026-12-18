"""茶歇奖励推进 op 剧本集(CwScreenTeaBreakReward;迭代 2026-11-20-cw-p0-chain
tasks 3.2,design §2.1 op2):

- 剧本 1 = 推进成功:点「开启」→ 重入时奖励标题已不在 → success 交回主循环;
  落点是备战家族画面时 status 写「已回备战」(走框架画面判定,满级备战帧
  同样认得出),落点是别的画面时 status 写「已离开本画面」,都交回主循环
  按实际画面分发;
- 剧本 2 = 落点失配:开启后画面不变(奖励标题恒在)→ 连等封顶 fail 交回
  主循环(安全网语义,op 内零二次猜测);
- 分侧断言 = 无 report 形态(report 函数不在场,obs 构造即弃零保留);
- 节点收尾上报 = 「开启」点击发出过至少一次才上报(kernel report_node_advance
  直调,trigger = tea_break_finish,来源名 = 屏 op):点过后指针前进、来源名
  是屏 op;点击执行桩成没找到(一下没点)时不上报、指针不动。

帧资产 = 归档帧进仓(奖励页 = 200623);备战帧 = 现役存档。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from one_dragon.base.screen.screen_utils import OcrClickResultEnum
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.kernel import cw_game_state
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    NodeKey,
    advance_node_effective,
    effective_node_pos,
    game_state_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_tea_break_reward import (
    CwScreenTeaBreakReward,
)

_REWARD: str = '货币战争-茶歇奖励'
_F_REWARD: tuple[str, str] = (_REWARD, 'default')
#: 落点 = 普通备战帧 / 满级备战帧(等级满 10 级,左下显示「满级」)。
_F_PREP: tuple[str, str] = ('货币战争-备战', 'deployed_2star')
_F_PREP_MAX_LEVEL: tuple[str, str] = ('货币战争-备战', '奇兽花园横幅-后台9格满编')
#: 落点 = 别的画面(不是备战)。
_F_TEA: tuple[str, str] = ('货币战争-幕后茶歇', '分支选项')

_OBS = ChannelSig(family='obs', actor='test')
#: 茶歇节点 = 被替换的奖励节点(节点表类型仍是 reward),取位面 1 轮 5。
_TEA_POS: tuple[int, int] = (1, 5)
_NOT_FOUND: OcrClickResultEnum = OcrClickResultEnum.OCR_CLICK_NOT_FOUND


def _require_frames(test_context: SrTestContext, *frames: tuple[str, str]) -> None:
    for screen_name, state in frames:
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _run_op(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
            phases: list[dict]) -> tuple[CwScreenTeaBreakReward, object, object]:
    from test.harness.cw_fixture_controller import CwFixtureController
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases(phases)
    op = CwScreenTeaBreakReward(test_context)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)
    return op, result, ctrl


@pytest.mark.parametrize('prep_frame', [_F_PREP, _F_PREP_MAX_LEVEL],
                         ids=['普通备战帧', '满级备战帧'])
def test_open_click_advances_to_prep(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        prep_frame: tuple[str, str]) -> None:
    """剧本 1 推进成功:点「开启」→ 落点是备战(框架画面判定)→ success,
    status 写已回备战。"""
    _require_frames(test_context, _F_REWARD, prep_frame)
    _, result, ctrl = _run_op(test_context, monkeypatch, [
        {'frame': _F_REWARD,
         'exit': ('on_click_in', _REWARD, '按钮-开启')},
        {'frame': prep_frame},
    ])

    assert result.success, f'推进成功应 success,实际 {result.status!r}'
    assert '已回备战' in (result.status or ''), \
        f'落点是备战时 status 应写已回备战,实际 {result.status!r}'
    assert ctrl.click_hit_area(_REWARD, '按钮-开启'), \
        f'应点击按钮-开启,实际点击 {ctrl.recorded_clicks}'


def test_open_click_landing_elsewhere_hands_back_to_loop(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """剧本 1 变体:点「开启」→ 落点不是备战 → 仍 success 交回主循环,
    status 写已离开本画面(落点由主循环按实际画面分发)。"""
    _require_frames(test_context, _F_REWARD, _F_TEA)
    _, result, ctrl = _run_op(test_context, monkeypatch, [
        {'frame': _F_REWARD,
         'exit': ('on_click_in', _REWARD, '按钮-开启')},
        {'frame': _F_TEA},
    ])

    assert result.success, f'已离开奖励页应 success 交回主循环,实际 {result.status!r}'
    assert '已离开本画面' in (result.status or ''), \
        f'落点不是备战时 status 应写已离开本画面,实际 {result.status!r}'
    assert ctrl.click_hit_area(_REWARD, '按钮-开启'), \
        f'应点击按钮-开启,实际点击 {ctrl.recorded_clicks}'


def test_open_click_landing_mismatch_fails_back_to_loop(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """剧本 2 落点失配:开启后画面不变(奖励标题恒在)→ 连等封顶
    fail 交回主循环(失配兜底语义;点击有界 = 节点预算)。"""
    _require_frames(test_context, _F_REWARD)
    _, result, ctrl = _run_op(test_context, monkeypatch, [
        {'frame': _F_REWARD},   # 无 exit:画面不变
    ])

    assert not result.success, \
        f'落点失配应 fail 交回主循环,实际 {result.status!r}'
    assert ctrl.click_hit_area(_REWARD, '按钮-开启'), \
        f'失配形态开启点击应已发出,实际点击 {ctrl.recorded_clicks}'


def test_no_report_form_report_function_absent() -> None:
    """分侧断言:推进型无 report 形态——report 函数不在场(obs 构造即弃
    零保留,design §2.5 申报;完备测试分侧 = 不在场)。"""
    from sr_od.application.currency_war.kernel.cw_screen_report import (
        tea_break_reward as mod,
    )
    assert not hasattr(mod, 'report_screen_tea_break_reward_obs'), \
        '推进型茶歇奖励不应有 report 函数(无 report 形态申报)'


def _gs_at_tea_break(test_context: SrTestContext,
                     monkeypatch: pytest.MonkeyPatch,
                     journal: list[dict]) -> object:
    """对局容器挂 ctx:观察态指针停在茶歇节点(位面 1 轮 5)+ 同位镜像;
    状态流水行落 ``journal``(推进行的来源名断言载体)。"""
    gs = game_state_of(SimpleNamespace())
    advance_node_effective(gs, _TEA_POS, actor='test', sig=_OBS,
                           source='observation')
    gs.observe(gs.node,
               NodeKey(plane=_TEA_POS[0], round_num=_TEA_POS[1], kind='reward'),
               sig=_OBS)
    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session, gs=gs), raising=False)
    monkeypatch.setattr(cw_game_state, '_STATE_JOURNAL_SINK', journal.append)
    monkeypatch.setattr(cw_game_state, '_RUN_ID_PROVIDER',
                        lambda: 'run_tea_break_advance')
    return gs


def test_open_click_reports_node_advance_as_screen_op(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点击上报:点过「开启」至少一次后节点指针前进一格,推进行的来源名
    = 屏 op(宿主类名带进 sig)。"""
    _require_frames(test_context, _F_REWARD, _F_PREP)
    journal: list[dict] = []
    gs = _gs_at_tea_break(test_context, monkeypatch, journal)
    _, result, ctrl = _run_op(test_context, monkeypatch, [
        {'frame': _F_REWARD,
         'exit': ('on_click_in', _REWARD, '按钮-开启')},
        {'frame': _F_PREP},
    ])

    assert result.success, f'推进成功应 success,实际 {result.status!r}'
    assert ctrl.click_hit_area(_REWARD, '按钮-开启'), \
        f'应点击按钮-开启,实际点击 {ctrl.recorded_clicks}'
    assert effective_node_pos(gs) == (1, 6), '点过「开启」后指针前进一格'
    advance_rows = [r for r in journal if r.get('row') == 'write'
                    and r.get('field') == 'node_pos']
    assert advance_rows, '推进行应落状态流水'
    assert all((r.get('sig') or {}).get('actor') == 'CwScreenTeaBreakReward'
               for r in advance_rows), \
        f'推进行来源名应是屏 op,实际 {[(r.get("sig") or {}).get("actor") for r in advance_rows]}'


def test_area_not_found_does_not_advance(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点击执行桩成没找到:一下没点 → 不上报、指针不动。"""
    _require_frames(test_context, _F_REWARD)
    journal: list[dict] = []
    gs = _gs_at_tea_break(test_context, monkeypatch, journal)
    monkeypatch.setattr(
        'one_dragon.base.screen.screen_utils.find_and_click_area',
        lambda *args, **kwargs: _NOT_FOUND)
    _, _, ctrl = _run_op(test_context, monkeypatch, [
        {'frame': _F_REWARD},   # 无 exit:画面不变
    ])

    assert ctrl.recorded_clicks == [], '一下没点'
    assert effective_node_pos(gs) == _TEA_POS, '没找到区域时不推进'
    assert not [r for r in journal if r.get('row') == 'write'
                and r.get('field') == 'node_pos'], '没点不上报'
