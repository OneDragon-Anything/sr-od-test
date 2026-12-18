"""环入口收店探针剧本集(CwScreenPrep._try_collapse_open_shop)。

锁的行为:
- 收起点击必须验到「货币战争-备战-开商店」画面消失才算收起(点了≠成了):
  点击落空(点击发出、面板仍在)要重试,不会一点就算收起;
- 点击落空耗尽重试 = 收店失败 → 观察节点 fail 交回外循环,本帧零 heavy
  观察:上阵两排不读、幻影未知格读数不写进对局状态;
- 收起成功 → heavy 观察照旧走常规路径(前置段序零变化)。

剧本构造(同构先例):点击落空 = 剧本不推进帧序列(游戏侧按钮零响应,
先例 = 探针锁定形态的构造);轻量判定翻转 = 打桩 ``read_prep_frame_light``
强制 ``shop_open=False``(裁剪识别对单字符 id_mark 偶发失手的同构);
误读读数 = ``read_prep_frame`` 打桩回带幻影未知格的读数(面板挡住的槽
判成未知格的事故形态)。harness = FixtureController(set_phases + click-hit
推进),``fast_sleep`` 包裹;画面帧 = sr-od-test/screens 存档(货币战争-备战 /
货币战争-备战-开商店,零新建档)。
"""

from __future__ import annotations

import types
from dataclasses import replace
from typing import Any

import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_strategy_session import (
    strategy_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionObsParam,
)
from sr_od.application.currency_war.obs import cw_observe_full
from sr_od.application.currency_war.obs.cw_observation import (
    GameStateReadReceipt,
    reset_phase_round_cache,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_prep import (
    CwScreenPrep,
)

#: 开商店帧存档(「按钮-收起」OCR 可命中,先例 = 探针非锁定剧本)。
_SHOP_OPEN_FRAME: tuple[str, str] = ('货币战争-备战-开商店', 'shop_open')
#: 常规备战帧存档(收起成功后的干净帧)。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_p1r9')

#: 前置段现行序(断言锚 = 生产 observe node 现行编排)。
_FRONT_SEGMENT_ORDER: list[str] = ['清场', '收店探针', 'heavy', '补采委派']

#: 夹具种子/断言共用的渠道签名(测试侧观察写只求通道合法)。
_TEST_OBS_SIG: ChannelSig = ChannelSig(family='obs', actor='CwScreenPrep',
                                       screen='货币战争-备战', mode='read')


class _PrepTestController(FixtureController):
    """补 ``park_cursor`` 触达面(基类缺 mouse_move → AttributeError 会被框架
    吞成异常重试,伪失败形态;先例 = 写端门剧本同款控制器)。"""

    def mouse_move(self, pos) -> None:
        pass


class _StrategyStub:
    """策略器替身:恒发 ``CwActionObsParam(scope='outer_loop')``(返回主循环
    重新观察——决策环内零动作执行面)。"""

    def __init__(self) -> None:
        self.calls: int = 0

    def decide_prep_screen(self) -> CwActionObsParam:
        self.calls += 1
        return CwActionObsParam(scope='outer_loop')


@pytest.fixture
def prep_env(test_context: SrTestContext,
             monkeypatch: pytest.MonkeyPatch,
             ) -> tuple[SrTestContext, _PrepTestController]:
    """剧本夹具:假控制器换装(monkeypatch 自动还原)。"""
    ctrl = _PrepTestController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    return test_context, ctrl


def _require_frame(test_context: SrTestContext,
                   *frames: tuple[str, str]) -> None:
    """存档缺失 skip(采到后自动恢复),不 error。"""
    for screen_name, state in frames:
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _attach_match(test_context: SrTestContext,
                  monkeypatch: pytest.MonkeyPatch,
                  strategy: _StrategyStub) -> types.SimpleNamespace:
    """挂常规路径 Match 桩(session 每测新建 = GameState 弱引用表新支,无跨测
    串染;opened_via 非 takeover = 不进 b 查接管探针)。"""
    match = types.SimpleNamespace(
        session=types.SimpleNamespace(),
        strategy=strategy,
        opened_via='new_game',
        probed=False,
        locked_resume=False,
        locked_round=0,
        locked_sync_done=True,
        gs=None)
    match.session.strategy_state = types.SimpleNamespace(
        cw4_counters={}, cw4_segment_serial=0, cw4_frame_action_record=None)
    monkeypatch.setattr(test_context, 'cw_match', match)
    return match


def _seed_regular_gs(gs: GameState) -> None:
    """常规路径前置条件:补采委派门两支按否(位面 boss 真值在场 + 词缀非
    随机态)→ 前置段直通,不委派 CwEntryPlaneIntel。"""
    gs.observe(gs.plane_bosses, ['boss-1', 'boss-2', 'boss-3'],
               evidence='test_seed', sig=_TEST_OBS_SIG)
    gs.observe(gs.enemy_affixes, [], evidence='test_seed', sig=_TEST_OBS_SIG)


def _seed_deployed(gs: GameState) -> None:
    """上阵种子真值:前排槽 1 有刃、槽 3 空(幻影未知格判别的靶位)。"""
    gs.observe(gs.deployed,
               DeployedView(front_slots=[Unit(char_id='刃', star=1), None,
                                         None, None],
                            back_slots=[]),
               evidence='test_seed', sig=_TEST_OBS_SIG)


def _stub_light_marks(monkeypatch: pytest.MonkeyPatch) -> None:
    """轻段带标记读(现有同款打桩边界):认一遍被打桩后没人补读晶矿和占用,
    轻段得带着标记自己读(heavy 继承的 light 才有占用/晶矿读数)。"""
    _real_light = cw_observe_full.read_prep_frame_light
    monkeypatch.setattr(cw_observe_full, 'read_prep_frame_light',
                        lambda ctx, screen, *, marks=True, is_screen:
                        _real_light(ctx, screen, marks=True, is_screen=is_screen))


def _flip_light_shop_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """轻量判定翻转桩:轻段照真读(带标记)后强制 ``shop_open=False``(裁剪识别
    对单字符 id_mark 偶发失手的同构——开商店帧被翻成普通备战帧的事故形态)。"""
    _stub_light_marks(monkeypatch)
    _patched_light = cw_observe_full.read_prep_frame_light

    def _flipped(ctx, screen, *, marks: bool = True, is_screen) -> Any:
        light = _patched_light(ctx, screen, marks=True, is_screen=is_screen)
        return replace(light, shop_open=False)

    monkeypatch.setattr(cw_observe_full, 'read_prep_frame_light', _flipped)


def _stub_heavy_with_fake_read(
        monkeypatch: pytest.MonkeyPatch,
        calls: list[MatLike],
        *,
        phantom_unknown_front: bool) -> None:
    """heavy 读链打桩:记录每次调用的帧,回固定读数。
    ``phantom_unknown_front`` = 回前排槽 3 幻影未知格 + portraits_loaded
    (事故形态读数:面板挡住的槽判成未知格;写端会把这格写进对局状态);
    False = 回什么都没认出来的空读数(轻段照真继承)。"""
    from sr_od.application.currency_war.kernel import cw_observe

    _stub_light_marks(monkeypatch)

    def _fake_read(ctx, screen, **kwargs):
        calls.append(screen)
        if not phantom_unknown_front:
            return cw_observe_full.PrepFrameReading(
                light=kwargs['light'], read_receipt=GameStateReadReceipt())
        return cw_observe_full.PrepFrameReading(
            light=kwargs['light'], read_receipt=GameStateReadReceipt(),
            portraits_loaded=True,
            front_hits=[], back_hits=[],
            front_unknown=frozenset({3}), back_unknown=frozenset(),
            back_layout_slots=6)

    monkeypatch.setattr(cw_observe_full, 'read_prep_frame', _fake_read)
    # 识别 MISS 采集口径 no-op(识别链有专测,本剧本零真实副作用)。
    monkeypatch.setattr(cw_observe, 'cw_shot', lambda image, name: None)
    monkeypatch.setattr(cw_observe, 'cw_shot_unique',
                        lambda image, label: None)


def _click_count_in_area(ctrl: FixtureController, screen_name: str,
                         area_name: str) -> int:
    """落点在指定画面档区域内的点击数(harness 现有同款判法)。"""
    area = ctrl.ctx.screen_loader.get_area(screen_name, area_name)
    if area is None:
        return 0
    rect = area.pc_rect
    n = 0
    for pos in ctrl.recorded_clicks:
        if (rect.x1 <= pos.x < rect.x2 and rect.y1 <= pos.y < rect.y2):
            n += 1
    return n


def test_collapse_miss_fails_visit_rows_unread_unwritten(
        prep_env: tuple[SrTestContext, _PrepTestController],
        monkeypatch: pytest.MonkeyPatch) -> None:
    """收店失败主场景:探针命中开商店 → 点收起落空(画面不变)→ 重试耗尽 →
    观察节点 fail 交回外循环;上阵两排不读、幻影未知格不写进对局状态。"""
    test_context, ctrl = prep_env
    _require_frame(test_context, _SHOP_OPEN_FRAME)
    reset_phase_round_cache()
    # 点击落空 = 剧本不推进:全程停在开商店帧(面板恒在)。
    ctrl.set_phases([{'frame': _SHOP_OPEN_FRAME}])
    strategy = _StrategyStub()
    match = _attach_match(test_context, monkeypatch, strategy)
    gs = game_state_of(match.session)
    _seed_regular_gs(gs)
    _seed_deployed(gs)
    heavy_calls: list[MatLike] = []
    _flip_light_shop_open(monkeypatch)
    _stub_heavy_with_fake_read(monkeypatch, heavy_calls,
                               phantom_unknown_front=True)

    op = CwScreenPrep(test_context)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    # —— 收店失败 = 访问 fail(交回外循环重新识别,主防线按开商店屏名路由)
    assert not result.success, \
        f'收店失败应 fail 交回外循环,实际 success({result.status!r})'
    assert '收起商店面板' in (result.status or ''), \
        f'失败状态应带收店失败原因,实际 {result.status!r}'
    # —— 本帧零 heavy 观察:上阵两排不读(读链未触达)
    assert heavy_calls == [], \
        (f'收店失败帧不得进 heavy 观察(两排不读),'
         f'实际读链跑了 {len(heavy_calls)} 次')
    # —— 幻影未知格不写进对局状态(种子真值保留)
    front = gs.deployed.value.front_slots
    assert front[2] is None, \
        (f'被面板挡住的槽 3 不得写进对局状态,实际写入 {front[2]!r}')
    assert front[0] is not None and front[0].char_id == '刃', \
        f'种子真值应保留,实际前排槽 1 = {front[0]!r}'
    # —— 本帧不进决策(策略器未被调)
    assert strategy.calls == 0, \
        f'收店失败帧不应进决策,实际策略器被调 {strategy.calls} 次'
    # —— 落空必重试:收店点击不止一次,且每次都落在「按钮-收起」
    collapse_clicks = _click_count_in_area(
        ctrl, '货币战争-备战-开商店', '按钮-收起')
    assert collapse_clicks >= 2, \
        (f'点击落空应重试(收店点击 ≥ 2),实际 {collapse_clicks} 次 '
         f'{ctrl.recorded_clicks}')
    assert collapse_clicks == len(ctrl.recorded_clicks), \
        (f'收店失败帧上应只有收店点击,实际 {ctrl.recorded_clicks}')


def test_collapse_success_regular_path_unchanged(
        prep_env: tuple[SrTestContext, _PrepTestController],
        monkeypatch: pytest.MonkeyPatch) -> None:
    """收起成功照旧:探针命中开商店 → 点收起生效(推进到备战帧)→ 验到面板
    消失 → heavy 观察照旧(前置段序、策略器路径零变化),零重试点击。"""
    test_context, ctrl = prep_env
    _require_frame(test_context, _SHOP_OPEN_FRAME, _PREP_FRAME)
    reset_phase_round_cache()
    ctrl.set_phases([
        {'frame': _SHOP_OPEN_FRAME,
         'exit': ('on_click_in', '货币战争-备战-开商店', '按钮-收起')},
        {'frame': _PREP_FRAME},
    ])
    strategy = _StrategyStub()
    match = _attach_match(test_context, monkeypatch, strategy)
    gs = game_state_of(match.session)
    _seed_regular_gs(gs)
    heavy_calls: list[MatLike] = []
    _stub_heavy_with_fake_read(monkeypatch, heavy_calls,
                               phantom_unknown_front=False)
    order: list[str] = []

    # 前置段序 spy(真方法透传,只记调用序)。
    real_clear = CwScreenPrep._clear_entry_overlays
    real_collapse = CwScreenPrep._try_collapse_open_shop
    real_observe = CwScreenPrep._observe
    real_delegate = CwScreenPrep._delegate_plane_intel_if_needed

    def _clear(self) -> None:
        order.append('清场')
        return real_clear(self)

    def _collapse(self):
        order.append('收店探针')
        return real_collapse(self)

    def _observe(self, heavy: bool, screen: MatLike | None = None):
        if heavy:
            order.append('heavy')
        return real_observe(self, heavy, screen)

    def _delegate(self, session) -> object | None:
        order.append('补采委派')
        return real_delegate(self, session)

    monkeypatch.setattr(CwScreenPrep, '_clear_entry_overlays', _clear)
    monkeypatch.setattr(CwScreenPrep, '_try_collapse_open_shop', _collapse)
    monkeypatch.setattr(CwScreenPrep, '_observe', _observe)
    monkeypatch.setattr(CwScreenPrep, '_delegate_plane_intel_if_needed',
                        _delegate)

    op = CwScreenPrep(test_context)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    # —— 常规访问 success(收起后走常规路径,策略器交回)
    assert result.success, \
        f'收起成功应走常规路径 success,实际 {result.status!r}'
    # —— 一次点中:收店点击恰 1 次(验到面板消失,不重试)
    collapse_clicks = _click_count_in_area(
        ctrl, '货币战争-备战-开商店', '按钮-收起')
    assert collapse_clicks == 1, \
        (f'收起成功应恰一次收店点击,实际 {collapse_clicks} 次 '
         f'{ctrl.recorded_clicks}')
    # —— heavy 观察照旧:收起成功帧进读链,前置段序零变化
    assert len(heavy_calls) >= 1, \
        f'收起成功帧应照旧进 heavy 观察,实际读链 {len(heavy_calls)} 次'
    assert order == _FRONT_SEGMENT_ORDER, \
        f'前置段应按现行序执行,实际 {order!r}'
    assert strategy.calls == 1, \
        f'策略器 decide_prep_screen 应恰调用一次,实际 {strategy.calls}'
    assert strategy_state_of(match.session).cw4_segment_serial == 1, \
        ('常规路径访问入口应置位段序号 +1,实际 '
         f'{strategy_state_of(match.session).cw4_segment_serial!r}')
