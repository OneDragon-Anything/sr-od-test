"""``observe_prep_screen`` 的测试:轻段和重段怎么编排,读到的读数怎么写进状态容器
(镜像 cw_screen_prep_observer.py)。

锁的设计约定:
- 做重段时认一遍只调一次、拿到轻段读数,全部读数在观察载体上,交回的晶矿原始读数取自它;
  只做轻段时不认一遍;
- 画面 op 的入口观察与画面观察器两条路径写进状态容器的字段集一致(两边是同一个函数);
- 传的是历史图:认一遍照做(对局会话传空),上报一步不做,读数照样交回;
- 被门挡住的域不写、不沿用、不对账,状态里留上一次的值,给 agent 看的读数里对应的键是 None,
  回执里给 None:有上层画面盖着、合成确认浮层在场 → 备战席和上阵两排;金币说明浮层开着 → 只有备战席;
  门的读数抛异常 → 不挡,照判照写,认不出的格子记成未知格(规则出处 flow/guards.md
  「认不出的格子如实上报」);
- 合成特效窗的写端门有时长上限:门连续命中时,没到上限的帧备战席和上阵两排都不写;到了上限的帧照判照写
  (规则出处 flow/guards.md「不判也不写的帧」);
- 合成特效窗内:读数里认不出的格子是未知格;对局状态照旧不写,不取第二帧、不留证,回执里三个域仍是 None;
- 备战席读成全空(判了、不在窗内):给 agent 的读数给活跃容量个空格,对局状态走沿用;窗内的全空读数不给;
- 备战席读成零占用(视图是空的,不是「9 格全空」)→ 走沿用;
- 商店开着时不清空、不覆盖已上阵的阵容、已穿装备、右侧装备栏和晶矿,备战席照常更新;
- 入口画面判定命中开商店、轻段重判翻转成 False 的帧:读链仍按商店帧走,上阵两排不读不写,
  回执里两排是 null(入口精准命中为准);
- 认出的人数加候选格数超过画面上阵人数(人数证据对不上):上阵两排这一帧不采——不写、
  不沿用、对账收空值、读数两排是 None、回执两排是 null,备战席照常;
- 读数里认出的左上角件(``corner_equips``)进对账前放到上阵读数对应的角色上(写进上阵视图),
  读数里没有的帧经对账续接沿用现账;给 agent 的读数只给本帧读到的。

真识别链的用例(两条路径字段集)锁的是编排、不锁认装备读得对不对,整帧读数用的装备模板库换成缩小的子集
(见 ``conftest.py`` 的 ``_small_frame_libraries``)。写入口的用例把「认一遍」里的识别
全打成桩(``harness._stub_frame_recognition``),只留判未知格、拼视图、写状态走真的,按实时帧跑:
环境见 ``conftest.py`` 的 ``manual_env``,同目录几个文件共用的辅助函数在 ``harness.py``。
"""

from __future__ import annotations

import types
from dataclasses import replace
from typing import TYPE_CHECKING

import numpy as np
import pytest
from test.sr_od.application.currency_war.operations.cw_screen.cw_screen_prep_observer.harness import (
    _NO_SLOTS,
    _OCCUPIED,
    _PREP_FRAME,
    _UNKNOWN_SETS,
    _assert_unknown_slots_agree,
    _fake_reading,
    _fields_written,
    _live_frame,
    _rows_written_by,
    _slot_rects,
    _stub_frame_readers,
    _stub_frame_recognition,
    _unknown_slots_of_extras,
    _unknown_slots_of_state,
)

from sr_od.application.currency_war.kernel import cw_game_state, cw_reconcile
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    Unit,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_prep_actions import PrepObservation
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs import cw_observe_full as full_mod
from sr_od.application.currency_war.obs.cw_observation import GameStateReadReceipt
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_prep import (
    CwScreenPrep,
)
from sr_od.context.frame_source import offline_frame

if TYPE_CHECKING:
    from sr_od.application.currency_war.kernel.cw_game_state import GameState


def _actors_of(rows: list[dict]) -> set[str]:
    return {row['sig']['actor'] for row in rows}


# ===== observe_prep_screen:轻段 → 认一遍 → 交回 =====


def test_heavy_observation_reads_frame_once_and_hands_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """完整读:轻段不带晶矿和占用(留给认一遍),认一遍只调一次、拿到轻段读数;观察载体上的
    商店开没开、事件浮层、占用、可读性标注、全部读数都来自认一遍的结果;交回的晶矿原始读数
    也是。没有对局上下文,不写状态。"""
    light_calls, read_calls, reading = _stub_frame_readers(monkeypatch)
    find_area = lambda *_a: False   # noqa: E731
    is_screen = lambda *_a: False   # noqa: E731

    obs, ores = pmod.observe_prep_screen(types.SimpleNamespace(), object(), heavy=True,
                                         session=None, find_area=find_area,
                                         is_screen=is_screen)

    assert light_calls == [{'marks': False, 'is_screen': is_screen}]
    assert len(read_calls) == 1
    assert read_calls[0]['session'] is None and read_calls[0]['find_area'] is find_area
    assert read_calls[0]['light'] is not reading.light, '认一遍收到的是轻段读数,不是它自己的返回'
    assert obs.reading is reading and obs.substate == {'node_seq': True, 'shop_cards': False}
    assert obs.shop_open is False and obs.event_overlay is None
    assert obs.front_occupied == frozenset({1, 2}) and obs.back_occupied == frozenset({1})
    assert ores == reading.light.ores_raw


def test_light_observation_skips_frame_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """只做轻段:轻段连晶矿一起读,认一遍不调,观察载体上没有全部读数;交回的就是轻段读到的晶矿。"""
    light_calls: list[bool] = []
    ores = [('gray', types.SimpleNamespace(x=1316, y=284), 18)]

    def fake_light(ctx, screen, *, marks: bool = True, is_screen) -> full_mod.PrepFrameLight:
        light_calls.append(marks)
        return full_mod.PrepFrameLight(ores_raw=list(ores), shop_open=False, event_overlay='x',
                                       front_occupied=frozenset({1, 3}), back_occupied=frozenset())

    read_calls: list = []
    monkeypatch.setattr(full_mod, 'read_prep_frame_light', fake_light)
    monkeypatch.setattr(full_mod, 'read_prep_frame', lambda *a, **k: read_calls.append(k))

    obs, returned = pmod.observe_prep_screen(types.SimpleNamespace(), object(), heavy=False,
                                             session=object(), find_area=lambda *_a: False)

    assert light_calls == [True] and read_calls == []
    assert obs.reading is None and returned == ores
    assert obs.shop_open is False and obs.event_overlay == 'x'
    assert obs.front_occupied == frozenset({1, 3}) and obs.back_occupied == frozenset()


# ===== 两条路径写入的字段集 =====

def test_observer_and_screen_op_write_same_fields(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """同一张帧走画面 op 的入口观察与观察器:写进状态容器的字段集一致、写入者相同;
    两路写出的行靠来源名分得开——观察器写的行来源名带 ``@mcp`` 后缀。

    期望表现(画面观察器):观察器调的就是画面 op 观察节点里「读屏 + 写入」那一个
    函数,不是第二套实现;观察器把自己写状态那一段标成 MCP 这条路。"""
    image = _live_frame(manual_env, monkeypatch, _PREP_FRAME)
    ctx = manual_env.ctx

    observer_rows = _rows_written_by(
        manual_env, lambda: pmod.BattlePrepObserver().observe(ctx, image, None))
    # 换一个新 session = 新的状态容器,两条路径的行不混在一起。
    manual_env.match.session = types.SimpleNamespace()
    screen_op_rows = _rows_written_by(
        manual_env,
        lambda: CwScreenPrep(ctx)._observe(heavy=True, screen=image))

    observer_fields = _fields_written(observer_rows)
    screen_op_fields = _fields_written(screen_op_rows)
    assert observer_fields, '观察器路径应有写入'
    assert screen_op_fields, '画面 op 路径应有写入'
    assert observer_fields == screen_op_fields

    suffix = cw_game_state.MCP_ACTOR_SUFFIX
    assert _actors_of(observer_rows) == {actor + suffix
                                          for actor in _actors_of(screen_op_rows)}


# ===== 历史图(调用方传图片路径读的图) =====

def test_historical_image_is_read_but_not_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """给了对局上下文、但这一帧是历史图:按没有对局上下文处理——认一遍照做(对局会话传空),
    上报一步不做,读数照样交回。"""
    _light_calls, read_calls, reading = _stub_frame_readers(monkeypatch)

    with offline_frame():
        obs, ores = pmod.observe_prep_screen(types.SimpleNamespace(), object(), heavy=True,
                                             session=object(), find_area=lambda *_a: False)

    assert obs.reading is reading and ores == reading.light.ores_raw
    assert len(read_calls) == 1 and read_calls[0]['session'] is None


def test_shop_open_observe_preserves_occluded_game_state(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """商店开着时做 heavy 观察：不覆盖对局状态里已有的前排/后排阵容、已穿装备、右侧装备栏与晶矿，
    备战席照常更新。"""
    session = types.SimpleNamespace()
    gs = game_state_of(session)
    init_sig = cw_game_state.ChannelSig(
        family='obs', actor='CwScreenPrep', screen='货币战争-备战', mode='read')
    init_deployed = cw_game_state.DeployedView(
        front_slots=[Unit('绯英', star=2), None, None, None],
        back_slots=[Unit('火花', star=2)] + [None] * 5,
    )
    init_equips = ['和平手枪']
    init_occupied = {'front:1': ['随便骰子']}
    init_spheres = cw_game_state.OreSight(count=1, colors=('gold',), points=(('gold', 1300, 280, 18),))
    gs.observe(gs.deployed, init_deployed, sig=init_sig)
    gs.observe(gs.equips, init_equips, sig=init_sig)
    gs.observe(gs.occupied_equips, init_occupied, sig=init_sig)
    gs.observe(gs.spheres, init_spheres, sig=init_sig)

    new_bench = BenchView(
        slots=[cw_game_state.BenchSlot(kind='unit', unit=Unit('卡芙卡', star=1))]
        + [cw_game_state.BenchSlot(kind='empty')] * 8)
    light = full_mod.PrepFrameLight(
        ores_raw=[], shop_open=True, event_overlay=None,
        front_occupied=frozenset(), back_occupied=frozenset())
    reading = full_mod.PrepFrameReading(
        light=light,
        read_receipt=GameStateReadReceipt(gold=20, gold_readable=True, level=5, plane=1, round_num=4),
        portraits_loaded=True,
        front_hits=[],
        back_hits=[],
        bench_hits=[(1, Unit('卡芙卡', star=1))],
        bench_view=new_bench,
        back_layout_slots=None,
        owned_hits=None,
        owned_cells=None,
        owned_equip_xy=None,
        occupied_equips=None,
        node_slots=None,
        substate={'node_seq': False, 'shop_cards': True},
    )
    monkeypatch.setattr(full_mod, 'read_prep_frame_light', lambda *_a, **_k: light)
    monkeypatch.setattr(full_mod, 'read_prep_frame', lambda *_a, **_k: reading)

    pmod.observe_prep_screen(
        types.SimpleNamespace(), object(), heavy=True, session=session,
        find_area=lambda *_a: False)

    assert gs.deployed.value == init_deployed, '商店开着不能清空或覆盖上场阵容'
    assert gs.equips.value == init_equips, '商店开着不能覆盖右侧装备栏'
    assert gs.occupied_equips.value == init_occupied, '商店开着不能清空已穿装备'
    assert gs.spheres.value == init_spheres, '商店开着不能清零奖励晶矿'
    assert gs.bench.value.slots[0].unit.char_id == '卡芙卡', '备战席照常更新'


def test_owned_cells_domain_unready_keeps_current(monkeypatch: pytest.MonkeyPatch) -> None:
    """装备逐格伴随读数的域缺席(产物无键 = 识别域未就绪):``owned_equip_cells`` 不写保现值,
    装备名单和坐标伴随域照写(三个写端各自判,名单写端不拦)。"""
    session = types.SimpleNamespace()
    gs = game_state_of(session)
    sig = ChannelSig(family='obs', actor='CwScreenPrep', screen='货币战争-备战', mode='read')
    stale = [{'slot': 4, 'name': '旧件', 'cx': 1843, 'cy': 247}]
    gs.observe(gs.equips, ['旧件'], sig=sig)
    gs.observe(gs.owned_equip_cells, stale, sig=sig)
    light = full_mod.PrepFrameLight(ores_raw=[], shop_open=False, event_overlay=None,
                                    front_occupied=frozenset(), back_occupied=frozenset())
    reading = full_mod.PrepFrameReading(
        light=light,
        read_receipt=GameStateReadReceipt(gold=20, gold_readable=True, level=5, plane=1, round_num=4),
        portraits_loaded=True,
        front_hits=[], back_hits=[], bench_hits=[], bench_view=None,
        back_layout_slots=None,
        owned_hits=[('新件', (1843, 247), 50, '', ())],
        owned_cells=[], owned_equip_xy={'新件': [(1843, 247)]},
        owned_equip_cells=None,
        occupied_equips=None, node_slots=None,
        substate={'node_seq': False, 'shop_cards': False},
    )
    monkeypatch.setattr(full_mod, 'read_prep_frame_light', lambda *_a, **_k: light)
    monkeypatch.setattr(full_mod, 'read_prep_frame', lambda *_a, **_k: reading)

    pmod.observe_prep_screen(
        types.SimpleNamespace(), object(), heavy=True, session=session,
        find_area=lambda *_a: False)

    assert gs.equips.value == ['新件'], '装备名单照写'
    assert gs.owned_equip_xy.value == {'新件': [(1843, 247)]}, '坐标伴随域照写'
    assert gs.owned_equip_cells.value == stale, '逐格伴随读数缺席不写保现值'


def test_owned_cells_written_on_ready_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    """装备逐格伴随读数的正向写路径(域在 = 产物有键):观察器把读数原样写进
    ``owned_equip_cells``,逐格直值核对(槽位号/名字/名义格心;名字空串 = 认不出
    的格照写)。"""
    session = types.SimpleNamespace()
    gs = game_state_of(session)
    light = full_mod.PrepFrameLight(ores_raw=[], shop_open=False, event_overlay=None,
                                    front_occupied=frozenset(), back_occupied=frozenset())
    cells = [{'slot': 4, 'name': '新件', 'cx': 1843, 'cy': 247},
             {'slot': 7, 'name': '', 'cx': 1843, 'cy': 472}]
    reading = full_mod.PrepFrameReading(
        light=light,
        read_receipt=GameStateReadReceipt(gold=20, gold_readable=True, level=5, plane=1, round_num=4),
        portraits_loaded=True,
        front_hits=[], back_hits=[], bench_hits=[], bench_view=None,
        back_layout_slots=None,
        owned_hits=[('新件', (1843, 247), 50, '', ())],
        owned_cells=[], owned_equip_xy={'新件': [(1843, 247)]},
        owned_equip_cells=cells,
        occupied_equips=None, node_slots=None,
        substate={'node_seq': False, 'shop_cards': False},
    )
    monkeypatch.setattr(full_mod, 'read_prep_frame_light', lambda *_a, **_k: light)
    monkeypatch.setattr(full_mod, 'read_prep_frame', lambda *_a, **_k: reading)

    pmod.observe_prep_screen(
        types.SimpleNamespace(), object(), heavy=True, session=session,
        find_area=lambda *_a: False)

    assert gs.owned_equip_cells.value == cells, '逐格伴随读数按读数直写(含认不出的空名格)'


def test_shop_screen_light_flip_still_skips_rows(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """入口画面判定命中开商店、轻段重判翻转成 False 的帧:读链仍按商店帧走——上阵两排不读不写、
    对账收空值、状态保住,回执里两排是 null(备战席照常更新)。

    期望表现(认不出的格子如实上报,flow/guards.md「不判也不写的帧」):入口精准命中与轻段重判
    是两条 OCR 路径,同一帧可能只翻转一边;翻转帧会按普通备战帧全读上阵两排,把商店面板挡住的
    格子判成未知格写进状态。入口精准命中为准。"""
    gs = _seed_bench_and_deployed(manual_env.match.session)
    reconciled = _record_reconcile_inputs(monkeypatch)
    read_lights: list[full_mod.PrepFrameLight] = []

    def fake_light(*_a, **_k) -> full_mod.PrepFrameLight:
        return full_mod.PrepFrameLight(ores_raw=[], shop_open=False, event_overlay=None,
                                       front_occupied=frozenset(), back_occupied=frozenset())

    def fake_read(_ctx, _screen, *, light: full_mod.PrepFrameLight,
                  **_kwargs) -> full_mod.PrepFrameReading:
        read_lights.append(light)
        return replace(_fake_reading(shop_open=True), light=light, bench_view=BenchView(
            slots=[BenchSlot(kind='unit', unit=Unit('爻光', star=1))]
            + [BenchSlot(kind='empty')] * 8))

    monkeypatch.setattr(full_mod, 'read_prep_frame_light', fake_light)
    monkeypatch.setattr(full_mod, 'read_prep_frame', fake_read)
    seen: list[PrepObservation] = []
    real = pmod.observe_prep_screen

    def counting(*args, **kwargs):   # noqa: ANN001, ANN002
        obs, ores = real(*args, **kwargs)
        seen.append(obs)
        return obs, ores

    monkeypatch.setattr(pmod, 'observe_prep_screen', counting)
    receipts: list[dict] = []
    _rows_written_by(manual_env, lambda: receipts.append(
        pmod.BattlePrepShopOpenObserver().observe(manual_env.ctx, object(), None)))

    receipt, obs = receipts[0], seen[0]
    assert read_lights[0].shop_open is True, '翻转的轻段判定以入口精准命中为准修正成商店开着'
    assert len(reconciled) == 1 and reconciled[0][1] is None, '上阵两排不读不写,对账收空值'
    assert gs.deployed.source == 'observation' and gs.deployed.value == _SEEDED_DEPLOYED
    assert obs.slots_written == {'bench': True, 'front': False, 'back': False}
    assert receipt['unknown_slots'] == {'bench': [], 'front': None, 'back': None}


# ===== 认不出的格子与过门:写入口 =====


_SEEDED_BENCH = BenchView(slots=[BenchSlot(kind='unit', unit=Unit('卡芙卡', star=1))]
                          + [BenchSlot(kind='empty')] * 8)
_SEEDED_DEPLOYED = DeployedView(
    front_slots=[Unit('停云', star=1), None, None, None],
    back_slots=[Unit('火花', star=1)] + [None] * 5)


def _seed_bench_and_deployed(session: object) -> GameState:
    """给状态容器的备战席和上阵位各写一份已知值(观察态),返回状态容器。"""
    gs = game_state_of(session)
    sig = ChannelSig(family='obs', actor='test')
    gs.observe(gs.bench, _SEEDED_BENCH, sig=sig)
    gs.observe(gs.deployed, _SEEDED_DEPLOYED, sig=sig)
    return gs


def _record_reconcile_inputs(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """给跟踪对账包一层记录(真函数照跑),返回每次调用收到的 (备战席视图, 上阵视图)。"""
    seen: list[tuple] = []
    real = cw_reconcile.reconcile_tracking

    def recording(session, bench, deployed, *args, **kwargs):   # noqa: ANN001, ANN002
        seen.append((bench, deployed))
        return real(session, bench, deployed, *args, **kwargs)

    monkeypatch.setattr(cw_reconcile, 'reconcile_tracking', recording)
    return seen


def _observe(manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
             image: object) -> tuple[dict, PrepObservation, list[dict]]:
    """普通备战画面的观察器读一帧;返回 (回执, 观察载体, 这一帧状态流水新增的行)。"""
    seen: list[PrepObservation] = []
    real = pmod.observe_prep_screen

    def counting(*args, **kwargs):   # noqa: ANN001, ANN002
        obs, ores = real(*args, **kwargs)
        seen.append(obs)
        return obs, ores

    monkeypatch.setattr(pmod, 'observe_prep_screen', counting)
    receipts: list[dict] = []
    rows = _rows_written_by(manual_env, lambda: receipts.append(
        pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)))
    return receipts[0], seen[0], rows


@pytest.mark.parametrize('block', ['upper:货币战争-备战-角色详情', 'synthesis_overlay'],
                         ids=['上层画面在场', '合成确认浮层在场'])
def test_blocked_frame_leaves_bench_and_deployed_untouched(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
        block: str) -> None:
    """被门挡住(有上层画面盖着、合成确认浮层在场):备战席和上阵两排这一帧都不写——状态里没变、
    字段来源没被改成「沿用」、状态流水里这两个字段没有写入行、对账函数收到的两个视图参数都是空值、
    给 agent 看的读数里 bench、front_line、back_line、board 是 None,回执里三个域都是 None。

    期望表现(认不出的格子如实上报,flow/guards.md「不判也不写的帧」):被盖住的格子判不了,照常写会把
    被盖住的格子当成空格;沿用会把字段的来源改成「沿用」,刚做完的动作的对账就被跳过了,对账不停下还会
    留假的「对账纠漂」。所以对账和读数一起停,状态原样不动。"""
    frame = _stub_frame_recognition(manual_env, monkeypatch, block=block)
    gs = _seed_bench_and_deployed(manual_env.match.session)
    reconciled = _record_reconcile_inputs(monkeypatch)

    receipt, obs, rows = _observe(manual_env, monkeypatch, frame)

    assert reconciled == [(None, None)], '对账函数收到的两个视图参数都是空值'
    assert gs.bench.source == 'observation' and gs.deployed.source == 'observation'
    assert gs.bench.value == _SEEDED_BENCH and gs.deployed.value == _SEEDED_DEPLOYED
    assert {'bench', 'deployed'}.isdisjoint(row['field'] for row in rows)
    assert obs.slots_written == {'bench': False, 'front': False, 'back': False}
    assert {k: receipt['extras'][k]
            for k in ('bench', 'front_line', 'back_line', 'board')} == {
        'bench': None, 'front_line': None, 'back_line': None, 'board': None}
    assert receipt['unknown_slots'] == _NO_SLOTS


def test_gold_info_overlay_blocks_only_bench(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """金币说明浮层开着(只盖住备战席右端):只有备战席不写、不沿用、对账传空值、读数给 None、回执里给 None;
    前后排照常读、照常写,认不出的格子写的是上场未知格,读数里是 kind=unknown,回执里列出格子号。

    期望表现(认不出的格子如实上报,flow/guards.md「不判也不写的帧」):金币说明浮层盖不到上阵两排。"""
    frame = _stub_frame_recognition(manual_env, monkeypatch, gold_overlay=True)
    gs = _seed_bench_and_deployed(manual_env.match.session)
    reconciled = _record_reconcile_inputs(monkeypatch)

    receipt, obs, _rows = _observe(manual_env, monkeypatch, frame)

    assert reconciled[0][0] is None
    assert gs.bench.source == 'observation' and gs.bench.value == _SEEDED_BENCH
    assert gs.deployed.source == 'observation'
    assert obs.slots_written == {'bench': False, 'front': True, 'back': True}
    unknown = _unknown_slots_of_state(gs)
    assert unknown == {'bench': set(), **{d: _UNKNOWN_SETS[d] for d in ('front', 'back')}}
    assert all(_unknown_slots_of_extras(receipt['extras'], d) == _UNKNOWN_SETS[d]
               for d in ('front', 'back'))
    assert receipt['extras']['bench'] is None and receipt['extras']['board'] is not None
    assert receipt['unknown_slots'] == {'bench': None, 'front': [2], 'back': [3]}


def test_gate_read_error_does_not_block_writes(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """门的读数抛异常:这一帧不挡,照判照写——备战席和上阵照常写进状态,认不出的格子写的是未知格,
    给 agent 看的读数和状态里的格子对得上,回执里列出三个域的未知格子号。

    期望表现(认不出的格子如实上报,flow/guards.md「不判也不写的帧」):门的异常要是挡住写入,
    备战席会一直停在上一次的值上,比写错一帧更糟。"""
    frame = _stub_frame_recognition(manual_env, monkeypatch, block=RuntimeError('识别异常'))

    receipt, obs, rows = _observe(manual_env, monkeypatch, frame)

    assert {'bench', 'deployed'} <= _fields_written(rows)
    assert obs.slots_written == {'bench': True, 'front': True, 'back': True}
    assert _assert_unknown_slots_agree(game_state_of(manual_env.match.session),
                                       receipt['extras']) == _UNKNOWN_SETS
    assert receipt['unknown_slots'] == {'bench': [6], 'front': [2], 'back': [3]}


def test_over_count_frame_withholds_deployed_rows(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """认出的人数加候选格数超过画面上阵人数:上阵两排这一帧不采——不写、不沿用、对账收空值、
    给 agent 的读数两排是 None、回执里两排是 null;备战席照常判照常写。

    期望表现(认不出的格子如实上报,flow/guards.md「认不出的格子如实上报」):占用判断被遮挡
    骗出候选格时,认出+候选的人数可能超过画面上阵人数——读数当不了真,整排按被挡帧处理
    (清成空格会把被遮的真身抹掉);画面人数读不到时这道证据不启用(照判照写)。
    打桩把画面上阵人数调成 2:认出 1 + 候选 2 = 3 > 2。"""
    frame = _stub_frame_recognition(manual_env, monkeypatch, deploy_count=2)
    gs = _seed_bench_and_deployed(manual_env.match.session)
    reconciled = _record_reconcile_inputs(monkeypatch)

    receipt, obs, rows = _observe(manual_env, monkeypatch, frame)

    assert len(reconciled) == 1 and reconciled[0][1] is None, '上阵两排对账收空值'
    assert gs.deployed.value == _SEEDED_DEPLOYED and gs.deployed.source == 'observation'
    assert {'deployed'}.isdisjoint(row['field'] for row in rows)
    assert obs.slots_written == {'bench': True, 'front': False, 'back': False}
    assert receipt['unknown_slots'] == {'bench': [6], 'front': None, 'back': None}
    extras = receipt['extras']
    assert (extras['front_line'], extras['back_line'], extras['board']) == (None, None, None)
    assert extras['bench'] is not None, '备战席照常出读数'


def test_corner_equip_recognized_writes_row_then_carries_without(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """写端:读数里前排认出左上角件 → 进对账前放到上阵读数对应的角色上,写进上阵视图那一格;
    读数里没有 → 经对账续接沿用现账。给 agent 的读数只给本帧读到的:
    认出帧给名字,没认出帧是 null(与状态里沿用的值无关)。"""
    gs = _seed_bench_and_deployed(manual_env.match.session)
    frame = _stub_frame_recognition(manual_env, monkeypatch,
                                    corner_at={('front', 1): '数据拷贝仪'})

    receipt, _obs, _rows = _observe(manual_env, monkeypatch, frame)

    front1 = gs.deployed.value.front_slots[0]
    assert front1 is not None and front1.char_id == '绯英' \
        and front1.corner_equip == '数据拷贝仪', '认出的左上角件写进上阵视图对应的角色'
    assert receipt['extras']['front_line'][0]['unit']['corner_equip'] == '数据拷贝仪'

    frame2 = _stub_frame_recognition(manual_env, monkeypatch)
    receipt2, _obs2, _rows2 = _observe(manual_env, monkeypatch, frame2)

    front1_after = gs.deployed.value.front_slots[0]
    assert front1_after.corner_equip == '数据拷贝仪', '读数里没有的帧经续接沿用现账'
    assert receipt2['extras']['front_line'][0]['unit']['corner_equip'] is None, \
        '读数只给本帧读到的,不拿状态里的值补'


def test_zero_occupancy_read_carries_bench(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """备战席读成零占用(视图是空的,不是「9 格全空」):走沿用——值保上一次的,字段来源改成「沿用」,
    这一帧不算写进了备战席,回执里 unknown_slots.bench 是 None;上阵照常写,没有未知格是空列表。"""
    _stub_frame_readers(monkeypatch)
    # 上阵两排判过、没有未知格(读数里的未知格集合是空集合,不是「没判」的 None)
    monkeypatch.setattr(full_mod, 'read_prep_frame',
                        lambda *_a, **_k: replace(
                            _fake_reading(), bench_view=None,
                            front_unknown=frozenset(), back_unknown=frozenset()))
    gs = _seed_bench_and_deployed(manual_env.match.session)

    receipt, obs, _rows = _observe(manual_env, monkeypatch,
                                   np.zeros((1080, 1920, 3), dtype=np.uint8))

    assert gs.bench.source == 'carried' and gs.bench.value == _SEEDED_BENCH
    assert obs.slots_written == {'bench': False, 'front': True, 'back': True}
    assert receipt['unknown_slots'] == {'bench': None, 'front': [], 'back': []}


def test_merge_effect_window_blocks_writes_until_limit(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """合成特效窗的写端门有时长上限:门恒真时,没到上限的帧备战席和上阵两排都不写(状态里留上一次的值);
    时钟拨到上限再读一帧,这一帧两排照常写进状态,备战席上认出的物品是那件物品、不是未知格。

    期望表现(认不出的格子如实上报,flow/guards.md「不判也不写的帧」):窗内 = 门命中,并且这一局里门
    连续命中的时长还没到上限(``cw_reconcile.MERGE_EFFECT_FREEZE_MAX_S``);到了上限的帧不算窗内,照判照写。
    门在普通备战帧上会误报,写端的门没有上限时对局状态会一直冻着。打桩工厂把读口换成了恒假的桩,
    这里要测有界的读口,所以换回真的;计时表和门的原值由 ``manual_env`` 隔离、还原。"""
    frame = _stub_frame_recognition(manual_env, monkeypatch)
    monkeypatch.setattr(full_mod, 'is_merge_effect_window',
                        cw_reconcile.is_merge_effect_window)
    monkeypatch.setattr(full_mod, '_bench_item_kind_by_slot',
                        lambda _ctx, _screen: {6: ('supply_box', '特权武装箱')})
    now = [1000.0]
    monkeypatch.setattr(cw_reconcile, 'time',
                        types.SimpleNamespace(monotonic=lambda: now[0]))
    cw_reconcile.set_merge_effect_gate(lambda _screen: True)

    _receipt, obs, _rows = _observe(manual_env, monkeypatch, frame)
    assert obs.slots_written == {'bench': False, 'front': False, 'back': False}, \
        '没到上限:窗内,两排都不写'

    now[0] += cw_reconcile.MERGE_EFFECT_FREEZE_MAX_S
    _receipt, obs, _rows = _observe(manual_env, monkeypatch, frame)
    assert obs.slots_written == {'bench': True, 'front': True, 'back': True}, \
        '到了上限:超限,两排照常写'
    assert game_state_of(manual_env.match.session).bench.value.slots[5] == BenchSlot(
        kind='supply_box', item='特权武装箱'), '超限的帧照常认物品,不记成未知格'


def test_merge_window_marks_unread_slots_in_reading_but_writes_nothing(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """合成特效窗内:读数里认不出的格子是未知格;对局状态一步不写、不沿用;不取第二帧、不留证;
    回执里三个域都是 None。

    期望表现(窗是本用例的前提,不是被测的东西):门换成恒命中、时钟没到上限;识别已打桩
    (备战席第 1 格、前排第 1 格认得出,占用判断在备战席第 6 格、前排第 2 格、后排第 3 格说有人)。"""
    frame = _stub_frame_recognition(manual_env, monkeypatch)
    monkeypatch.setattr(full_mod, 'is_merge_effect_window',
                        cw_reconcile.is_merge_effect_window)
    now = [1000.0]
    monkeypatch.setattr(cw_reconcile, 'time',
                        types.SimpleNamespace(monotonic=lambda: now[0]))
    cw_reconcile.set_merge_effect_gate(lambda _screen: True)
    gs = _seed_bench_and_deployed(manual_env.match.session)
    taken: list[int] = []
    real_take = full_mod.reread_frame_after_wait
    monkeypatch.setattr(full_mod, 'reread_frame_after_wait',
                        lambda ctx: (taken.append(1), real_take(ctx))[1])

    receipt, obs, _rows = _observe(manual_env, monkeypatch, frame)

    assert obs.slots_written == {'bench': False, 'front': False, 'back': False}, '窗内:三个域都不写'
    assert gs.bench.value == _SEEDED_BENCH and gs.bench.source == 'observation'
    assert gs.deployed.value == _SEEDED_DEPLOYED and gs.deployed.source == 'observation'
    extras = receipt['extras']
    assert [s['kind'] for s in extras['bench']['slots']][5] == 'unknown', '备战席第 6 格:读数是未知格'
    assert [s['kind'] for s in extras['front_line']][1] == 'unknown', '前排第 2 格:读数是未知格'
    assert [s['kind'] for s in extras['back_line']][2] == 'unknown', '后排第 3 格:读数是未知格'
    assert receipt['unknown_slots'] == _NO_SLOTS, '没写进状态的域,回执里是 null'
    assert taken == [] and obs.reading.unknown_evidence == (), '窗内不复核、不留证'


@pytest.mark.parametrize('in_window', [False, True], ids=['不在窗内', '窗内'])
def test_vacant_bench_empty_slots_in_reading_and_carried_in_state(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch, in_window: bool) -> None:
    """备战席读成全空:读数给空格,对局状态沿用上一次的值;窗内的空读不给。
    不在窗内那一项把活跃容量钉成 6,验格数跟着活跃容量走。

    期望表现(打桩同上一条,备战席改成没人):占用判断只在上阵两排那三个认不出的格子中心说有人,
    备战席九格判了、逐格都是空;识别打桩已把读口换成恒假,不在窗内那一项直接走假读口。"""
    frame = _stub_frame_recognition(manual_env, monkeypatch)
    rects = _slot_rects(manual_env.ctx)

    def _centre(rect) -> tuple[int, int]:   # noqa: ANN001
        return (rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2

    occupied_at = {_centre(rects[d][s]) for d in ('front', 'back') for s in _OCCUPIED[d]}

    def occupied(screen, x, y, *_a, **_k) -> bool:   # noqa: ANN001
        return (x, y) in occupied_at

    monkeypatch.setattr(full_mod, 'slot_occupied', occupied)
    monkeypatch.setattr(identity_mod, 'slot_occupied', occupied)
    monkeypatch.setattr(full_mod, 'identify_bench_row', lambda *_a, **_k: [])
    if in_window:
        monkeypatch.setattr(full_mod, 'is_merge_effect_window',
                            cw_reconcile.is_merge_effect_window)
        monkeypatch.setattr(cw_reconcile, 'time',
                            types.SimpleNamespace(monotonic=lambda: 1000.0))
        cw_reconcile.set_merge_effect_gate(lambda _screen: True)
    else:
        monkeypatch.setattr(identity_mod, 'active_capacity_limit', lambda _gs: 6)
    gs = _seed_bench_and_deployed(manual_env.match.session)

    receipt, obs, _rows = _observe(manual_env, monkeypatch, frame)

    assert gs.bench.value == _SEEDED_BENCH and gs.bench.source == 'carried', '空读:状态沿用上一次的值'
    assert obs.slots_written['bench'] is False
    assert receipt['unknown_slots']['bench'] is None
    if in_window:
        assert receipt['extras']['bench'] is None, '窗内的空读不当真'
    else:
        assert [s['kind'] for s in receipt['extras']['bench']['slots']] == ['empty'] * 6, \
            '活跃容量 6:6 个空格'
