"""点晶矿动作 op(CwActionCollectOreOp)直接调用形态测试。

锁设计约定(直接调用 = 不传执行环境也能跑;点击点 = 参数给的坐标,
零截图零查找):
- 参数能从字典来(坐标点列表转整数对);逐点按参数顺序点;上报按坐标摘矿、
  恰一条回执(画面名 = 备战);
- 每个点必须落在备战画面档「区域-奖励」矩形内,有一个不在就报错、一个都不点;
- 没有对局上下文先失败、零点击;
- 收尾重读(零读屏的唯一登记例外):上报落了 bench/gold 随机态 → op 出口前强制
  重读备战帧转正;帧稳判据 = 点击点上的矿集与上次检查相比稳定、或首查即无矿,
  矿集有变(含消失)保守再等,预算尽放行读;读不出 = 保随机态 + 回执注记,不拒出口。
"""

from __future__ import annotations

import types
import weakref
from pathlib import Path

import pytest
from test.conftest import SrTestContext, narrow_cw_frame_libraries
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.cw_prep_read_stubs import stub_prep_frame_recognition
from test.harness.fixture_controller import fast_sleep

from one_dragon.base.geometry.point import Point
from sr_od.application.currency_war.kernel import cw_reconcile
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
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs import cw_observe_full as full_mod
from sr_od.application.currency_war.operations.cw_op import (
    cw_collect_ore_action as op_mod,
)
from sr_od.application.currency_war.operations.cw_op.cw_collect_ore_action import (
    CwActionCollectOreOp,
)
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation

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


# ===== 收尾重读门(读屏稳定性判据:点击点矿集稳定或首查无矿才读,预算尽放行)=====

#: 归档备战帧(单帧剧本:截图恒回这一张)。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_p1r9')


def _make_reread_env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                     tmp_path: Path,
                     *, block: str | None = None
                     ) -> tuple[CwFixtureController, object]:
    """收尾重读全链环境:单帧备战存档的假控制器 +「认一遍」识别打桩(备战席第 1 格
    认出爻光,占用只在这一格;门 = ``block``,None = 不挡)+ 金读数桩(识别打桩把真
    ``read_game_state`` 一并替掉,本桩照真链同位补回金观察写)。返回 (控制器, 状态容器)。"""
    if not test_context.has_screen(*_PREP_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_PREP_FRAME[0]}/{_PREP_FRAME[1]}.webp')
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    ctrl.set_phases([{'frame': _PREP_FRAME}])
    gs = game_state_of(match.session)
    # 模块级状态隔离(跨用例残留防,与备战观察器测试 manual_env 同族):
    # 未知格确认表/复核等待、留证目录(禁写项目目录)、合成特效窗冻结表
    monkeypatch.setattr(identity_mod, '_UNKNOWN_SLOT_CONFIRMED_BY_ID', {})
    monkeypatch.setattr(identity_mod, 'UNKNOWN_SLOT_RECHECK_WAIT', 0.0)
    import sr_od.application.currency_war.kernel.cw_observe as observe_mod
    monkeypatch.setattr(observe_mod, '_SHOT_DIR', tmp_path / 'shots')
    monkeypatch.setattr(cw_reconcile, '_MERGE_FREEZE', weakref.WeakKeyDictionary())
    monkeypatch.setattr(cw_reconcile, '_MERGE_FREEZE_BY_ID', {})
    narrow_cw_frame_libraries(test_context, monkeypatch)
    # 「认一遍」识别打桩:轻段也给空读(锁编排不锁识别),备战席只第 1 格有人
    slot_rect = dict(identity_mod._ctx_slots(test_context, '备战栏', 9))[1]
    stub_prep_frame_recognition(
        monkeypatch, test_context,
        occupied_at={((slot_rect.x1 + slot_rect.x2) // 2,
                      (slot_rect.y1 + slot_rect.y2) // 2)},
        deploy_count=0, block=block)
    monkeypatch.setattr(full_mod, 'read_prep_frame_light',
                        lambda *_a, **_k: full_mod.PrepFrameLight())

    def fake_read_game_state(*_a, **_k):
        from sr_od.application.currency_war.obs.cw_observation import (
            GameStateReadReceipt,
        )
        gs.observe(gs.gold, 34, sig=ChannelSig(family='obs', actor='cw_observation',
                                               screen='货币战争-备战', mode='read'))
        return GameStateReadReceipt(gold=34, gold_readable=True, deploy_count=0)

    monkeypatch.setattr(full_mod, 'read_game_state', fake_read_game_state)
    # 门读屏的晶矿读数:缺省 = 点击点无矿(门首查即放行读);门形态用例用
    # ``_script_ore_sights`` 覆写成带剧本的桩
    monkeypatch.setattr(op_mod, 'read_ore_sights', lambda *_a, **_k: [])
    return ctrl, gs


def _seed_incident_scene(gs: object) -> None:
    """事故同款种子(探索报告 §1 时间线):备战席 7 实 2 空、金账 32、晶矿附着 =
    生成侧掷好的猜测(角色:砂金 1★),点击 1 点。"""
    slots = ([BenchSlot(kind='unit', unit=Unit(char_id=f'c{i}', star=1))
              for i in range(7)]
             + [BenchSlot(kind='empty')] * 2)
    gs.observe(gs.bench, BenchView(slots=slots), sig=_OBS)
    gs.observe(gs.gold, 32, sig=_OBS)
    gs.observe(gs.spheres, OreSight(count=1, colors=('gray',),
                                    points=(('gray', 1300, 400, 18),)), sig=_OBS)
    gs.observe(gs.level, 8, sig=_OBS)
    gs.observe(gs.ore_rewards,
               {'1300,400': OreReward(kind='char', char_id='砂金', char_star=1)},
               sig=_OBS)


def _seed_partial_scene(gs: object) -> None:
    """席满跳点批种子(第 9 局 partial skip 形态):备战席 8 实 1 空、点击 2 点——
    第 1 点角色奖励开成(耗掉唯一空格)→ 第 2 点席满跳过(矿合法留场);金账 32、
    开成点附着 = 生成侧掷好的猜测(角色:砂金 1★)。"""
    slots = ([BenchSlot(kind='unit', unit=Unit(char_id=f'c{i}', star=1))
              for i in range(8)]
             + [BenchSlot(kind='empty')])
    gs.observe(gs.bench, BenchView(slots=slots), sig=_OBS)
    gs.observe(gs.gold, 32, sig=_OBS)
    gs.observe(gs.spheres, OreSight(count=2, colors=('gray',),
                                    points=(('gray', 1300, 400, 18),
                                            ('gray', 1450, 430, 18))), sig=_OBS)
    gs.observe(gs.level, 8, sig=_OBS)
    gs.observe(gs.ore_rewards,
               {'1300,400': OreReward(kind='char', char_id='砂金', char_star=1)},
               sig=_OBS)


def _count_observe_calls(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """给 op 模块引用的 ``observe_prep_screen`` 包一层计数(真函数照跑)。"""
    seen: list[int] = []
    real = op_mod.observe_prep_screen

    def counting(*args, **kwargs):   # noqa: ANN001, ANN002
        seen.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(op_mod, 'observe_prep_screen', counting)
    return seen


def _script_ore_sights(monkeypatch: pytest.MonkeyPatch,
                       returns: list[list[tuple[str, Point, int]]]) -> list[int]:
    """给 op 模块的 ``read_ore_sights`` 换成按调用次序出剧本的桩(剧本用尽后
    重复最后一个);返回调用计数列表,长度 = 门读屏次数,据此断言第几次转正。"""
    calls: list[int] = []

    def scripted(*_a, **_k) -> list[tuple[str, Point, int]]:
        idx = min(len(calls), len(returns) - 1)
        calls.append(1)
        return list(returns[idx])

    monkeypatch.setattr(op_mod, 'read_ore_sights', scripted)
    return calls


def test_rand_write_rereads_prep_frame_and_converts_before_exit(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    """全开批第 1 次转正(点击点无矿,门首查即放行):上报把猜测的砂金写进主域
    备战席、金标 32 随机态 → op 出口前强制重读备战帧,主域翻观察——砂金不裸露
    (实读爻光@1 + 空格),金被实读 34 覆盖;回执 detail 带「已转正」注记。"""
    ctrl, gs = _make_reread_env(test_context, monkeypatch, tmp_path)
    seen = _count_observe_calls(monkeypatch)
    ore_calls = _script_ore_sights(monkeypatch, [[]])
    param = CwActionCollectOreParam.from_dict({'points': [[1300, 400]]})
    op = CwActionCollectOreOp(test_context, param)
    _seed_incident_scene(gs)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [(1300, 400)]
    assert len(ore_calls) == 1, '点击点无矿:门首查即放行,只读一次屏'
    assert seen == [1]
    assert 'bench' not in gs.logic_rand_fields()
    assert 'gold' not in gs.logic_rand_fields()
    assert gs.bench.source == 'observation'
    assert gs.bench.value.slots[0] == BenchSlot(kind='unit', unit=Unit('爻光', star=1)), \
        '猜测的砂金被实读覆盖'
    assert all(s.kind == 'empty' for s in gs.bench.value.slots[1:])
    assert gs.gold.source == 'observation' and gs.gold.value == 34
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    row = receipts[0]
    assert row['detail'].startswith('采晶矿 1 个')
    assert '随机态已转正' in row['detail']


def test_reread_gives_up_on_transition_frames_keeps_rand(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    """重读失败既定口径(过渡帧形态):帧非备战画面 → 一次观察链都不跑,重试预算
    耗尽后保随机态 + 回执注记「未转正」,op 仍按成功出口(点击已机械完成,自愈
    归下一帧读屏,拒出口只会白烧重试预算)。"""
    ctrl, gs = _make_reread_env(test_context, monkeypatch, tmp_path)
    seen = _count_observe_calls(monkeypatch)
    monkeypatch.setattr(CwOperation, 'current_prep_screen',
                        lambda self, screen, extra_screens=(): None)
    param = CwActionCollectOreParam.from_dict({'points': [[1300, 400]]})
    op = CwActionCollectOreOp(test_context, param)
    _seed_incident_scene(gs)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert seen == [], '过渡帧:重读一次观察链都不跑'
    assert gs.bench.source == 'logic_rand', '随机态保留(不裸露问题交给下一帧读屏)'
    row = list(gs.receipts.value or [])[0]
    assert '未转正' in row['detail']


def test_reread_survives_observe_exception_keeps_rand(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    """重读失败既定口径(观察链异常形态):观察链每次尝试恒抛异常 → 逐次 warning
    后同口径放弃——op 不崩溃、按成功出口,随机态保留、回执注记「未转正」
    (异常只落日志不外抛,防节点异常上抛触发框架节点重跑 = 已发点击重放)。"""
    ctrl, gs = _make_reread_env(test_context, monkeypatch, tmp_path)

    def _boom(*_a, **_k) -> None:
        raise RuntimeError('观察链恒炸(测试桩)')

    monkeypatch.setattr(op_mod, 'observe_prep_screen', _boom)
    param = CwActionCollectOreParam.from_dict({'points': [[1300, 400]]})
    op = CwActionCollectOreOp(test_context, param)
    _seed_incident_scene(gs)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success, '异常失败不毒化已完成的动作'
    assert gs.bench.source == 'logic_rand', '随机态保留(不裸露问题交给下一帧读屏)'
    row = list(gs.receipts.value or [])[0]
    assert '未转正' in row['detail']


def test_blocked_frame_keeps_bench_rand_but_converts_gold(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    """重读失败既定口径(门挡形态):合成确认浮层在场 → 备战席整帧不写不沿用,
    bench 随机态保留 + 回执「未转正」;金不被门挡 → 照实读转正(部分转正也重试,
    预算尽后如实注记)。"""
    ctrl, gs = _make_reread_env(test_context, monkeypatch, tmp_path,
                                block='synthesis_overlay')
    param = CwActionCollectOreParam.from_dict({'points': [[1300, 400]]})
    op = CwActionCollectOreOp(test_context, param)
    _seed_incident_scene(gs)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert gs.bench.source == 'logic_rand'
    assert gs.gold.source == 'observation' and gs.gold.value == 34
    row = list(gs.receipts.value or [])[0]
    assert '未转正' in row['detail']


def test_stable_leftover_ore_set_converts_on_second_attempt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    """席满批两读稳定 → 第 2 次转正(判别用例,第 10 局 1-9 形态):点击点上的
    长存矿(席满跳点矿合法留场)第 1 次读建基线不读,第 2 次矿集稳定即读,
    观察链恰跑一次,bench/gold 翻 observation、回执「已转正」。门判据只用
    点击点集 + 矿集稳定性,不用内核预计开成点集(修前按它判:本场景第 1 次
    即读,读屏次数断言红)。"""
    ctrl, gs = _make_reread_env(test_context, monkeypatch, tmp_path)
    seen = _count_observe_calls(monkeypatch)
    ore_calls = _script_ore_sights(monkeypatch, [
        [('gray', Point(1455, 435), 18)],
        [('gray', Point(1455, 435), 18)],
    ])
    param = CwActionCollectOreParam.from_dict(
        {'points': [[1300, 400], [1450, 430]]})
    op = CwActionCollectOreOp(test_context, param)
    _seed_partial_scene(gs)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert [(int(p.x), int(p.y)) for p in ctrl.recorded_clicks] == [
        (1300, 400), (1450, 430)]
    assert len(ore_calls) == 2, '两读:第 1 次建基线,第 2 次矿集稳定才读'
    assert seen == [1], '矿集稳定后观察链恰跑一次'
    assert gs.bench.source == 'observation'
    assert gs.gold.source == 'observation' and gs.gold.value == 34
    row = list(gs.receipts.value or [])[0]
    assert row['reason'] == ''
    assert '随机态已转正' in row['detail']


def test_animation_vanish_waits_then_reads_on_third_attempt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    """动画形态(第 2 次矿消失)→ 第 3 次读:第 1 次点击点有矿建基线不读,
    第 2 次矿集有变(消失)保守再等一拍,第 3 次空集稳定即读转正
    (消失后紧跟的一帧可能是动画尾,不落读)。"""
    ctrl, gs = _make_reread_env(test_context, monkeypatch, tmp_path)
    seen = _count_observe_calls(monkeypatch)
    ore_calls = _script_ore_sights(monkeypatch, [
        [('gray', Point(1302, 401), 18)],
        [],
    ])
    param = CwActionCollectOreParam.from_dict({'points': [[1300, 400]]})
    op = CwActionCollectOreOp(test_context, param)
    _seed_incident_scene(gs)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert len(ore_calls) == 3, '第 1 次建基线、第 2 次矿消失再等、第 3 次空集稳定读'
    assert seen == [1]
    assert gs.bench.source == 'observation'
    assert gs.gold.source == 'observation' and gs.gold.value == 34
    row = list(gs.receipts.value or [])[0]
    assert '随机态已转正' in row['detail']


def test_jittery_ore_set_exhausts_budget_then_forces_read(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    """抖动形态 → 预算尽放行读:点击点矿集每次检查都有超稳定性容差的小变动 →
    逐次保守等,重试预算耗尽后无条件放行读一次,观察链恰跑一次、照常转正
    (兜底保证抖动循环下最坏 = 多等几秒,不差于放弃)。"""
    ctrl, gs = _make_reread_env(test_context, monkeypatch, tmp_path)
    seen = _count_observe_calls(monkeypatch)
    ore_calls = _script_ore_sights(monkeypatch, [
        [('gray', Point(1300, 400), 18)],
        [('gray', Point(1309, 405), 18)],
        [('gray', Point(1294, 396), 18)],
        [],
    ])
    param = CwActionCollectOreParam.from_dict({'points': [[1300, 400]]})
    op = CwActionCollectOreOp(test_context, param)
    _seed_incident_scene(gs)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert len(ore_calls) == 4, '3 次预算全耗在等稳,第 4 次放行读'
    assert seen == [1], '预算尽放行读一次'
    assert gs.bench.source == 'observation'
    assert gs.gold.source == 'observation' and gs.gold.value == 34
    row = list(gs.receipts.value or [])[0]
    assert '随机态已转正' in row['detail']


def test_no_rand_write_skips_reread(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path) -> None:
    """上报零写(载荷与画面晶矿无交集)→ 无新增随机态 → 不触发重读、detail 不带
    重读注记(既有出口语义零变化;开局种子本就把 bench/gold 种成随机态,本用例
    先把两域观察转正,锁「上报零写不加窗」这一语义)。"""
    ctrl, gs = _make_reread_env(test_context, monkeypatch, tmp_path)
    seen = _count_observe_calls(monkeypatch)
    param = CwActionCollectOreParam.from_dict({'points': [[1300, 400]]})
    op = CwActionCollectOreOp(test_context, param)
    slots = [BenchSlot(kind='empty')] * 9
    gs.observe(gs.bench, BenchView(slots=slots), sig=_OBS)
    gs.observe(gs.gold, 32, sig=_OBS)
    gs.observe(gs.spheres, OreSight(count=1, colors=('gray',),
                                    points=(('gray', 999, 999, 18),)), sig=_OBS)
    gs.observe(gs.level, 8, sig=_OBS)

    with fast_sleep(op):
        result = op.run()

    assert result.is_success
    assert seen == [], '无随机态:零重读'
    row = list(gs.receipts.value or [])[0]
    assert '收尾重读' not in row['detail']
