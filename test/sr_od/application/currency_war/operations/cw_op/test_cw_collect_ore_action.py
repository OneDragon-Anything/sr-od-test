"""点晶矿动作 op(CwActionCollectOreOp)直接调用形态测试。

锁设计约定(直接调用 = 不传执行环境也能跑;点击点 = 参数给的坐标,
零截图零查找):
- 参数能从字典来(坐标点列表转整数对);逐点按参数顺序点;上报按坐标摘矿、
  恰一条回执(画面名 = 备战);
- 每个点必须落在备战画面档「区域-奖励」矩形内,有一个不在就报错、一个都不点;
- 没有对局上下文先失败、零点击。
"""

from __future__ import annotations

import types

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    OreSight,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_ore_reward import OreReward
from sr_od.application.currency_war.kernel.cw_vocab import CwActionCollectOreParam
from sr_od.application.currency_war.operations.cw_op.cw_collect_ore_action import (
    CwActionCollectOreOp,
)

_OBS = ChannelSig(family='obs', actor='test')


def _make(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
          param: CwActionCollectOreParam) -> tuple[CwFixtureController, object,
                                                   CwActionCollectOreOp]:
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    gs = game_state_of(match.session)
    return ctrl, gs, CwActionCollectOreOp(test_context, param)


def test_direct_call_from_dict_clicks_points_and_reports(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """参数从字典来 → 按顺序点每个坐标;上报按坐标摘掉对局状态里的晶矿;
    恰一条回执(画面名 = 备战)。"""
    param = CwActionCollectOreParam.from_dict(
        {'points': [[1300, 400], [1450, 430]]})
    ctrl, gs, op = _make(test_context, monkeypatch, param)
    gs.observe(gs.spheres, OreSight(count=1, colors=('gold',),
                                    points=(('gold', 1300, 400, 18),)), sig=_OBS)
    gs.observe(gs.bench, BenchView(slots=[BenchSlot(kind='empty')] * 9), sig=_OBS)
    gs.observe(gs.level, 3, sig=_OBS)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [
        (1300, 400), (1450, 430)]
    assert gs.spheres.value is not None and gs.spheres.value.points == ()
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen']) == (
        'CwActionCollectOreParam', '', '货币战争-备战')
    assert row['detail'].startswith('采晶矿 2 个')


def test_point_outside_reward_region_raises_and_clicks_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有一个点不在画面档「区域-奖励」矩形内:构造 op 时报 ValueError、一个都不点、零回执。"""
    param = CwActionCollectOreParam.from_dict(
        {'points': [[1300, 400], [100, 100]]})
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    gs = game_state_of(match.session)

    with pytest.raises(ValueError, match='不在'):
        CwActionCollectOreOp(test_context, param)

    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []


def test_empty_or_oversized_payload_rejected_at_construction(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """载荷为空、或超过硬上限 12 个点:构造 op 时报 ValueError 并带原因,没有点击、没有回执
    (出处:skills/sr-od-dev-currency-war/references/flow/action-op.md §1「校验落点契约」)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(test_context, 'cw_match',
                        types.SimpleNamespace(session=types.SimpleNamespace()))
    gs = game_state_of(test_context.cw_match.session)
    for points, word in (((), '载荷为空'), (((1300, 400),) * 13, '超硬上限')):
        with pytest.raises(ValueError, match=word):
            CwActionCollectOreOp(test_context, CwActionCollectOreParam(points=points))

    assert ctrl.recorded_clicks == []
    assert list(gs.receipts.value or []) == []


def test_sim_synthetic_points_skip_region_check(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局的晶矿坐标是状态副本合成的身份键(不在画面坐标系里):不查奖励区、
    零机械点击,上报照走。"""
    # 开关要在构造 op 之前拨好,构造期检查在这一刻读它(真实模拟局里后端先装、后构造 op)。
    monkeypatch.setattr('sr_od.application.currency_war.sim.cw_sim_ports.'
                        'mechanical_io_allowed', lambda: False)
    param = CwActionCollectOreParam(points=((10, 10), (20, 10)))
    ctrl, gs, op = _make(test_context, monkeypatch, param)
    gs.observe(gs.spheres, OreSight(count=2, colors=('gold',),
                                    points=(('gold', 10, 10, 10),
                                            ('gold', 20, 10, 10))), sig=_OBS)
    gs.observe(gs.bench, BenchView(slots=[BenchSlot(kind='empty')] * 9), sig=_OBS)
    gs.observe(gs.level, 3, sig=_OBS)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert ctrl.recorded_clicks == []
    assert len(list(gs.receipts.value or [])) == 1


def test_no_match_context_fails_before_clicking(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(无局):入口先失败,零点击。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    param = CwActionCollectOreParam.from_dict({'points': [[1300, 400]]})
    op = CwActionCollectOreOp(test_context, param)
    with fast_sleep(op):
        result = op.run()
    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert ctrl.recorded_clicks == []


def test_bench_full_clicks_sent_receipt_records_block(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """状态容器判备战席满(kernel 全批跳点)→ 点击仍全部机械发出,回执 reason 记
    受阻码「未执行:备战席无空格(状态容器判席满)」、detail 说明已发 + 预计零开启;
    晶矿留在对局状态等腾格回补(受阻形态特例:已发点击但预计零开启,
    词表登记 = note_action_receipt docstring)。"""
    param = CwActionCollectOreParam.from_dict(
        {'points': [[1300, 400], [1450, 430]]})
    ctrl, gs, op = _make(test_context, monkeypatch, param)
    gs.observe(gs.spheres, OreSight(count=2, colors=('gold',),
                                    points=(('gold', 1300, 400, 18),
                                            ('gold', 1450, 430, 18))), sig=_OBS)
    gs.observe(gs.bench, BenchView(slots=[
        BenchSlot(kind='unit', unit=Unit(char_id=f'c{i}', star=1))
        for i in range(9)]), sig=_OBS)
    gs.observe(gs.level, 3, sig=_OBS)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [
        (1300, 400), (1450, 430)]
    assert gs.spheres.value is not None
    assert gs.spheres.value.points == (('gold', 1300, 400, 18),
                                       ('gold', 1450, 430, 18))
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen']) == (
        'CwActionCollectOreParam', '未执行:备战席无空格(状态容器判席满)',
        '货币战争-备战')
    assert '已全部机械发出' in row['detail']


def test_bench_full_partial_skips_noted_in_detail(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """部分点位席满跳过(kernel 逐点守卫)→ 点击全部机械发出,reason 保持空
    (已发出且部分开成,非受阻),detail 注记席满跳过;被跳的晶矿留在对局状态
    等下一帧回补。"""
    param = CwActionCollectOreParam.from_dict(
        {'points': [[1300, 400], [1450, 430]]})
    ctrl, gs, op = _make(test_context, monkeypatch, param)
    gs.observe(gs.spheres, OreSight(count=2, colors=('gold',),
                                    points=(('gold', 1300, 400, 18),
                                            ('gold', 1450, 430, 18))), sig=_OBS)
    # 备战席仅 1 空槽:第 1 点角色奖励落席耗掉空格 → 第 2 点席满跳过
    slots = [BenchSlot(kind='unit', unit=Unit(char_id=f'c{i}', star=1))
             for i in range(8)] + [BenchSlot(kind='empty')]
    gs.observe(gs.bench, BenchView(slots=slots), sig=_OBS)
    gs.observe(gs.level, 3, sig=_OBS)
    gs.observe(gs.ore_rewards, {
        '1300,400': OreReward(kind='char', char_id='流萤', char_star=1),
    }, sig=_OBS)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [
        (1300, 400), (1450, 430)]
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert (row['op'], row['reason'], row['screen']) == (
        'CwActionCollectOreParam', '', '货币战争-备战')
    assert '备战席满被跳过' in row['detail']
    assert gs.spheres.value is not None
    assert gs.spheres.value.points == (('gold', 1450, 430, 18),)
