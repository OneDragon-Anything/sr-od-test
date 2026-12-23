"""投资环境画面 op 的观察节点测试(镜像 cw_screen_invest_env.py)。

锁的设计约定:观察节点调底层函数一次,读数和写状态都在它里面;卡名对不上名单时这一轮失败
(读到的载荷不挂到 op 上);一张卡名都没读到时决策节点按「候选读缺」显式失败,不问策略、不点;
观察节点接到真正的底层函数上,读完状态容器里就是这一帧的读数。

演法 = 直调节点:画面门打桩放行,底层函数换成记录桩(接线那条只换读法),截图换成固定对象。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SLOT_EXACT,
    SLOT_UNKNOWN,
    SlotResolve,
    area_center,
)
from sr_od.application.currency_war.kernel.cw_screen_report.invest_env import (
    CwScreenInvestEnvObs,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionRefreshInvestCardsParam,
)
from sr_od.application.currency_war.obs.cw_invest_env_obs import InvestEnvFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_env as op_mod,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_env_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_env import (
    CwScreenInvestEnv,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_env_observer import (
    InvestEnvObservation,
)

_OPTIONS = [('小小巨人邀请', 438), ('二手市场', 960), ('过剩经费', 1480)]
_SHOT = object()


class _MoveClickController(FixtureController):
    """补 ``mouse_move`` 记录桩(safe_click 防吞点击的前置动作)。"""

    def __init__(self, ctx: SrTestContext) -> None:
        FixtureController.__init__(self, ctx)
        self.recorded_mouse_moves: list[tuple[int, int]] = []

    def mouse_move(self, pos) -> None:
        self.recorded_mouse_moves.append((int(pos.x), int(pos.y)))


@pytest.fixture
def env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """假控制器 + 画面门放行 + 截图换成固定对象 + 没有对局上下文;返回记录桩的账本。"""
    monkeypatch.setattr(test_context, 'controller', _MoveClickController(test_context))
    monkeypatch.setattr(CwScreenInvestEnv, 'round_by_find_area',
                        lambda self, *a, **k: _OK)
    monkeypatch.setattr(CwScreenInvestEnv, 'screenshot', lambda self: _SHOT)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    return []


_OK = SimpleNamespace(is_success=True)


def _reading(**overrides) -> InvestEnvFrameReading:
    """一份投资环境读数(三张卡都在名单里,刷新剩 1 次);``overrides`` 换掉其中几项。"""
    values = {'options': list(_OPTIONS),
              'resolved': [SlotResolve(canon=n, tier=SLOT_EXACT, raw=n)
                           for n, _x in _OPTIONS],
              'refresh': (1, 769, 982)}
    values.update(overrides)
    return InvestEnvFrameReading(**values)


def _install_bottom(monkeypatch: pytest.MonkeyPatch, ledger: list[str], **overrides) -> None:
    """把底层函数换成记录桩:记一笔「读」,交回一份观察载体(名单里有没有认不出的格由 ``overrides`` 定)。"""
    reading = _reading(**overrides)
    names = [r.canon for r in reading.resolved]

    def fake(ctx, screen, *, session):
        ledger.append('读')
        return InvestEnvObservation(
            reading=reading,
            invest_env=CwScreenInvestEnvObs(
                hit=True, options=list(zip(names, [x for _n, x in reading.options],
                                           strict=True)), refresh=reading.refresh))

    monkeypatch.setattr(op_mod, 'observe_invest_env_screen', fake)


def test_observe_reads_once_and_keeps_payload(env: list[str], test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """卡名都在名单里:底层函数调一次,读到的载荷挂到 op 上给决策节点用。"""
    _install_bottom(monkeypatch, env)
    op = CwScreenInvestEnv(test_context)

    with fast_sleep(op):
        assert op.observe().is_success

    assert env == ['读']
    assert op._obs.options == _OPTIONS and op._obs.refresh == (1, 769, 982)


def test_observe_unlisted_names_fail_without_keeping_payload(
        env: list[str], test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """名单里有认不出的格(对不上名单):这一轮失败交回重读,载荷不挂到 op 上
    (下一轮重新观察;名单本身已由底层函数写进对局状态)。"""
    _install_bottom(monkeypatch, env,
                    resolved=[SlotResolve(canon='小小巨人邀请', tier=SLOT_EXACT, raw='小小巨人邀请'),
                              SlotResolve(canon=CANDIDATE_UNKNOWN, tier=SLOT_UNKNOWN, raw='二手市埸'),
                              SlotResolve(canon='过剩经费', tier=SLOT_EXACT, raw='过剩经费')])
    op = CwScreenInvestEnv(test_context)

    with fast_sleep(op):
        result = op.observe()

    assert not result.is_success
    assert '认不出' in (result.status or '')
    assert env == ['读'] and op._obs is None


def test_observe_writes_state_through_the_real_bottom_function(
        env: list[str], test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """接线:观察节点 → 真正的底层函数 → 状态容器。只把读法换成桩、对局容器挂上;
    读完以后状态容器里的卡名和刷新次数就是这一帧读到的(画面 op 取会话的那一行写错时这条会红)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    monkeypatch.setattr(omod, 'read_invest_env_frame', lambda ctx, screen: _reading())
    op = CwScreenInvestEnv(test_context)

    with fast_sleep(op):
        assert op.observe().is_success

    assert (match.gs.invest_env_opts.value, match.gs.env_refresh_left.value) == (
        ['小小巨人邀请', '二手市场', '过剩经费'], 1)
    assert op._obs.options == _OPTIONS


def test_empty_options_fail_before_asking_strategy(env: list[str], test_context: SrTestContext) -> None:
    """一张卡名都没读到:决策节点显式失败,不问策略、不点击(没有对局上下文,问了就会报错)。"""
    op = CwScreenInvestEnv(test_context)
    op._obs = CwScreenInvestEnvObs(hit=True, options=[])

    with fast_sleep(op):
        result = op.act()

    assert not result.is_success and '读缺' in result.status


def test_refresh_click_hits_archive_area_center(
        env: list[str], test_context: SrTestContext,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """策略提议刷新、余量够:点击落在画面档「按钮-整组刷新」的中心,一次刷新只点一下
    (点击坐标只从画面档来,旧的「文字中心加偏移」算法已删)。"""
    strategy = SimpleNamespace(
        decide_invest_env=lambda: CwActionRefreshInvestCardsParam(slots=(1, 2, 3)))
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(strategy=strategy, gs=None), raising=False)
    op = CwScreenInvestEnv(test_context)
    op._obs = CwScreenInvestEnvObs(hit=True, options=list(_OPTIONS),
                                   refresh=(1, 769, 982))
    point = area_center(test_context, '按钮-整组刷新', CwScreenInvestEnv.SCREEN_NAME)
    assert point is not None, '画面档缺 按钮-整组刷新'

    with fast_sleep(op):
        result = op.act()

    assert result.is_success
    assert [(int(p.x), int(p.y)) for p in test_context.controller.recorded_clicks] == [
        (int(point.x), int(point.y))]
