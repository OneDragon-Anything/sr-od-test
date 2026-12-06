"""备战画面的观察函数与画面观察器测试(镜像 cw_screen_prep_observer.py)。

锁的设计约定:

- ``observe_prep_screen`` 分三步:轻段调 ``read_prep_frame_light``;做重段时调 ``read_prep_frame``
  一次(轻段读数交给它,不重读),这一帧的全部读数在 ``obs.reading``,交回的晶矿原始读数取自它;
  只做轻段时不调 ``read_prep_frame``,``obs.reading`` 为空;
- 观察器调 ``observe_prep_screen`` 一次(完整读、对局会话原样传、按画面档直查的 find_area),从
  读数拼出给 agent 看的结果;画面 op 的入口观察与观察器两条路径写进状态容器的字段集一致
  (两边是同一个函数);
- 没有对局上下文:回执原因写「没有对局上下文」,给 agent 看的读数照样有;
- 历史图(调用方传图片路径读的图):有对局上下文也不写,回执原因写明,读数照样有;
- 认不出的格子如实记成未知格写进状态容器(占位、不算角色),回执照常可用;给 agent 看的读数里是
  ``kind=unknown``,和状态里的格子对得上(规则出处 flow/guards.md「认不出的格子如实上报」);
- 被门挡住的帧那一域不写、不沿用、不对账,状态里留上一次的值,给 agent 看的读数里对应的键是 None:
  有上层画面盖着、合成确认浮层在场 → 备战席和上阵两排;金币说明浮层开着 → 只有备战席;门的读数抛异常 → 不挡;
- 认不出的格子留证经汇点落盘:一格一张裁片加一张整帧,同一格隔一段时间才再留;
- 开商店画面的观察器:结果省掉被面板挡住的键,多给商店牌、刷新概率、刷新钮免费次数三个键;
  三个变体画面多给一句 ``state_note``;
- 模拟后端下不产生回执。

真识别链的用例每张帧读一遍。它们锁的是编排(读几次、写哪些字段),不锁认装备读得对不对,
所以整帧读数用的装备模板库换成缩小的子集(``narrow_cw_frame_libraries``);认装备在全库下读得对,
由识别类测试锁。头像模板库保持全库:认不出的角色会让整帧回执变成不可用。
判未知格那一段和写入口的用例把「认一遍」里的识别全打成桩(单条不到 1 秒),只留判未知格、拼视图、写状态走真的。
这些用例按实时帧跑(观察器在实机上跑的也是实时帧,历史图不写状态):假控制器的画面设成用例
自己的帧(读数里的双帧门重读时拿到的还是同一张),留证目录、停机调用、节点图标采集都收口到
测试自己这边(见 ``manual_env``)。容器用 SimpleNamespace 仿造(观察器只读 session 一个字段),
session 每测新建 = 状态容器新支。
"""

from __future__ import annotations

import json
import types
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest
from test.conftest import SrTestContext, narrow_cw_frame_libraries

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.utils import cv2_utils
from sr_od.application.currency_war.kernel import (
    cw_game_state,
    cw_reconcile,
    cw_state_journal,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    Unit,
    bench_slot_is_unknown,
    game_state_of,
    unit_is_unknown,
)
from sr_od.application.currency_war.kernel.cw_prep_actions import (
    PrepObservation,
)
from sr_od.application.currency_war.obs import cw_back_layout as back_layout
from sr_od.application.currency_war.obs import cw_convert_marker as marker_mod
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs import cw_observe_full as full_mod
from sr_od.application.currency_war.obs.cw_observation import (
    GameStateReadReceipt,
    reset_phase_round_cache,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_observer as obase,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_prep import (
    CwScreenPrep,
)
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.context.frame_source import offline_frame

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from cv2.typing import MatLike

    from sr_od.application.currency_war.kernel.cw_game_state import GameState

#: 归档帧(画面名, 子态)。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_p1r9')
#: 本赛季的干净备战帧:每个占着的备战席槽都认得出,没有未知格。
_CLEAN_FRAME: tuple[str, str] = ('货币战争-备战', '后排7槽-佩佩')
#: 上赛季的免战帧:有认不出的槽位(占着却认不出),判成未知格。
_SKIP_FRAME: tuple[str, str] = ('货币战争-备战-免战', '跳过态')
_TEA_FRAME: tuple[str, str] = ('货币战争-备战-茶歇预告', '茶歇预告态')
#: 本赛季的选择主角形态备战帧:出战钮是「选择主角」;白厄在后排第 4 格,可转化标记在。
_SELECT_FRAME: tuple[str, str] = ('货币战争-备战-选择主角', 'convert_marker_on_back4')

#: 测试里状态流水行的运行记录号(任意非空常量:行落盘以运行记录号在场为前提)。
_RUN_ID = 'test_manual_match'


@pytest.fixture(autouse=True)
def _small_frame_libraries(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """整帧读数用的装备模板库换成缩小的子集(本文件锁编排,不锁认装备的读数)。"""
    narrow_cw_frame_libraries(test_context, monkeypatch)


@pytest.fixture
def manual_env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
               tmp_path: Path) -> Iterator[types.SimpleNamespace]:
    """有对局上下文的环境:上下文挂一个对局容器,状态流水装到 tmp_path;模块级状态(节点图标采集
    防抖表、已确认是未知格的小表、位面轮次缓存)都换成本用例自己的,不留给别的用例。
    状态流水的缓冲阈值调到很大:落盘只可能来自本用例显式调的 flush。

    这些用例按实时帧跑(观察器在实机上跑的也是实时帧;历史图不写状态,另有用例锁)。
    实时路径上会碰到的几处收口:留证目录指 tmp_path;停机调用换成空桩(真的运行上下文是全部
    用例共用的,不能被改成停止状态);节点行里没认出的图标不采集(采集会往项目目录写图);
    未知格复核前的等待调成 0(真机上是等动画过去,测试里画面是假的)。假控制器的画面由用例设成
    本用例自己的帧(见 ``_live_frame``)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    monkeypatch.setattr(identity_mod, '_UNKNOWN_SLOT_CONFIRMED_BY_ID', {})
    monkeypatch.setattr(identity_mod, 'UNKNOWN_SLOT_RECHECK_WAIT', 0.0)
    monkeypatch.setattr(pmod, '_NODE_ICON_SHOT_TS', {})
    reset_phase_round_cache()
    journal = tmp_path / 'state' / 'journal.jsonl'
    cw_state_journal.install_state_telemetry(
        journal, flush_every=1_000_000, run_id_provider=lambda: _RUN_ID)
    import sr_od.application.currency_war.kernel.cw_observe as observe_mod
    monkeypatch.setattr(observe_mod, '_SHOT_DIR', tmp_path / 'shots')
    monkeypatch.setattr(pmod, '_capture_unrecognized_node_icons', lambda *a, **k: None)
    monkeypatch.setattr(test_context, 'run_context', types.SimpleNamespace(
        stop_running=lambda **kwargs: None))
    yield types.SimpleNamespace(ctx=test_context, match=match, journal=journal,
                                shots=tmp_path / 'shots')
    cw_state_journal.reset_state_telemetry()


def _live_frame(env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
                frame: tuple[str, str]) -> MatLike:
    """读归档帧(缺帧 skip),并把假控制器的截图口设成这张帧的副本——实时路径上读数函数
    自己重读时拿到的还是同一张(副本:控制器截图后会就地涂黑 UID 区)。"""
    image = _load(env.ctx, frame)
    monkeypatch.setattr(env.ctx.controller, 'mock_screenshot', image.copy())
    return image


def _load(test_context: SrTestContext, frame: tuple[str, str]) -> MatLike:
    """读归档帧;缺帧 skip。"""
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    return test_context.load_screen(*frame)


def _count_observe_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """给 observe_prep_screen 包一层记录(真函数照跑),返回每次调用收到的关键字参数。"""
    calls: list[dict] = []
    real = pmod.observe_prep_screen

    def counting(*args, **kwargs):  # noqa: ANN001, ANN002
        calls.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(pmod, 'observe_prep_screen', counting)
    return calls


def _journal_rows(journal: Path) -> list[dict]:
    """把状态流水缓冲落盘后读出全部行。"""
    cw_state_journal.flush_pending()
    if not journal.exists():
        return []
    return [json.loads(line) for line in
            journal.read_text(encoding='utf-8').splitlines() if line]


def _rows_written_by(env: types.SimpleNamespace,
                     action: Callable[[], object]) -> list[dict]:
    """``action`` 期间状态流水新增的行。

    容器先建出来再数行:建容器时写的开局种子行不是观察写的,不算进去。
    """
    game_state_of(env.match.session)
    before = len(_journal_rows(env.journal))
    action()
    return _journal_rows(env.journal)[before:]


def _fields_written(rows: list[dict]) -> set[str]:
    return {row['field'] for row in rows if row.get('row') == 'write'}


def _actors_of(rows: list[dict]) -> set[str]:
    return {row['sig']['actor'] for row in rows}


def _fake_reading(shop_open: bool = False) -> full_mod.PrepFrameReading:
    """一份给观察器拼结果用的读数(带三个商店键要的回执字段)。"""
    receipt = GameStateReadReceipt(
        gold=73, gold_readable=True, hp=96, hp_readable=True, level=7, plane=2, round_num=5,
        streak=4, deploy_count=8, deploy_cap=8, xp_progress=(0, 52), levelup_cost=4,
        shop=[types.SimpleNamespace(kind='empty', card=None) for _ in range(5)],
        refresh_probs={1: 30.0},
        refresh_btn=types.SimpleNamespace(free=True, free_remaining=2))
    light = full_mod.PrepFrameLight(ores_raw=[('gray', types.SimpleNamespace(x=1316, y=284), 18)],
                                    shop_open=shop_open, event_overlay=None,
                                    front_occupied=frozenset({1, 2}), back_occupied=frozenset({1}))
    return full_mod.PrepFrameReading(
        light=light, read_receipt=receipt, portraits_loaded=True,
        front_hits=[(1, Unit('绯英', star=2))], back_hits=[], bench_hits=[],
        bench_view=BenchView(), back_layout_slots=6, owned_hits=[], owned_equip_xy={},
        occupied_equips={}, node_slots=[], substate={'node_seq': True, 'shop_cards': shop_open},
        bench_overflow=False, overflow_card='', armory_boxes=[], aura_slot=None,
        synthesis_overlay_state=None, synthesis_overlay_reading=None, merge_effect=False,
        giftbox=(), gold_reread=False, rail_shop=None, moon_game=None, elation_banner=None)


# ===== observe_prep_screen:轻段 → 认一遍 → 交回 =====

def _stub_frame_readers(monkeypatch: pytest.MonkeyPatch,
                        shop_open: bool = False) -> tuple[list[dict], list[dict], full_mod.PrepFrameReading]:
    """把 obs 层的两个读法换成记录桩;返回 (轻段调用, 认一遍调用, 假读数)。"""
    light_calls: list[dict] = []
    read_calls: list[dict] = []
    light = full_mod.PrepFrameLight(ores_raw=[], shop_open=shop_open, event_overlay='x',
                                    front_occupied=frozenset({1, 3}), back_occupied=frozenset())
    reading = _fake_reading(shop_open)

    def fake_light(ctx, screen, *, marks: bool = True, is_screen) -> full_mod.PrepFrameLight:
        light_calls.append({'marks': marks, 'is_screen': is_screen})
        return light

    def fake_read(ctx, screen, **kwargs) -> full_mod.PrepFrameReading:
        read_calls.append(kwargs)
        return reading

    monkeypatch.setattr(full_mod, 'read_prep_frame_light', fake_light)
    monkeypatch.setattr(full_mod, 'read_prep_frame', fake_read)
    return light_calls, read_calls, reading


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


# ===== 有对局上下文:调一次、写状态 =====

#: 回执里三个域都没写进对局状态时的 unknown_slots(没有对局上下文、传的是历史图、被门挡住的帧)。
_NO_SLOTS: dict[str, list[int] | None] = {'bench': None, 'front': None, 'back': None}


def _assert_usable(receipt: dict, *, shop_open: bool = False) -> None:
    assert (receipt['written'], receipt['reason']) == (True, None)
    assert set(receipt['unknown_slots']) == {'bench', 'front', 'back'}
    expected = set(full_mod.PREP_EXTRAS_DOC) if not shop_open else set(full_mod.SHOP_OPEN_EXTRAS_DOC)
    assert expected <= set(receipt['extras'])


def test_clean_prep_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """干净的备战帧(本赛季的画面,每个占着的槽都认得出):观察器调一次完整读,对局会话原样传,
    备战席和上场阵容写进了状态容器,回执可用并带全部读数。"""
    image = _live_frame(manual_env, monkeypatch, _CLEAN_FRAME)
    calls = _count_observe_calls(monkeypatch)
    receipts: list[dict] = []

    rows = _rows_written_by(
        manual_env,
        lambda: receipts.append(pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)))

    assert len(calls) == 1
    assert calls[0]['heavy'] is True and calls[0]['session'] is manual_env.match.session
    assert calls[0]['prev_spheres_raw'] is None and calls[0]['gold_reread'] is None
    _assert_usable(receipts[0])
    assert set(receipts[0]['extras']) == set(full_mod.PREP_EXTRAS_DOC)
    assert {'bench', 'deployed'} <= _fields_written(rows)


def test_clean_skip_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """免战帧:免战画面的观察器同样调一次、写状态;帧上认不出的槽位写进状态的是未知格。

    期望表现(画面观察器在备战家族画面上写状态;认不出的格子如实上报,flow/guards.md「认不出的格子如实上报」):
    只给普通备战画面配观察器的话,这种帧上状态就断了。这张归档帧是上赛季的画面,备战席第 1、3 格和前排第 1 格
    放的是同一张粉发角色卡,头像模板认不出(真值逐格看图核对过:三格都有卡)——占着却认不出的格子
    记成未知格(占位、不算角色),给 agent 看的读数和状态里的格子对得上。"""
    image = _live_frame(manual_env, monkeypatch, _SKIP_FRAME)
    calls = _count_observe_calls(monkeypatch)
    receipts: list[dict] = []

    rows = _rows_written_by(
        manual_env,
        lambda: receipts.append(pmod.BattlePrepSkipObserver().observe(manual_env.ctx, image, None)))

    assert len(calls) == 1
    assert {'bench', 'deployed'} <= _fields_written(rows)
    receipt = receipts[0]
    assert (receipt['written'], receipt['reason']) == (True, None)
    assert set(full_mod.PREP_EXTRAS_DOC) <= set(receipt['extras'])
    # 有未知格的帧回执照常可用:written 为真,unknown_slots 三个键都在,列表里的就是上面那三格
    assert receipt['unknown_slots'] == {'bench': [1, 3], 'front': [1], 'back': []}
    assert _assert_unknown_slots_agree(game_state_of(manual_env.match.session),
                                       receipt['extras']) == {
        'bench': {1, 3}, 'front': {1}, 'back': set()}


def test_clean_tea_notice_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """茶歇预告帧:茶歇预告画面的观察器同样写一次,回执可用。"""
    image = _live_frame(manual_env, monkeypatch, _TEA_FRAME)
    calls = _count_observe_calls(monkeypatch)
    receipts: list[dict] = []

    _rows_written_by(
        manual_env,
        lambda: receipts.append(
            pmod.BattlePrepTeaNoticeObserver().observe(manual_env.ctx, image, None)))

    assert len(calls) == 1
    _assert_usable(receipts[0])


def test_clean_select_hero_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """选择主角帧:选择主角画面的观察器同样调一次、写状态,回执可用。"""
    image = _live_frame(manual_env, monkeypatch, _SELECT_FRAME)
    calls = _count_observe_calls(monkeypatch)
    receipts: list[dict] = []

    _rows_written_by(
        manual_env,
        lambda: receipts.append(
            pmod.BattlePrepSelectHeroObserver().observe(manual_env.ctx, image, None)))

    assert len(calls) == 1
    _assert_usable(receipts[0])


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


# ===== 白厄「可转化」标记 =====

#: 白厄在上阵的前后排、标记不在的本赛季备战帧。
_MARKER_OFF_FRAME: tuple[str, str] = ('货币战争-备战', 'convert_marker_off_phainon_deployed')


def _marker_reading(seen: bool, plane: int | None = 2) -> full_mod.PrepFrameReading:
    """一份「白厄在后排第 4 格、单帧看到 = ``seen``」的备战读数(其余读数同 ``_fake_reading``);
    ``plane`` = 这一帧读到的位面(None = 没读到)。"""
    reading = replace(_fake_reading(), convert_marker=marker_mod.ConvertMarkerReading(
        row='back', slot=4, rect=Rect(967, 600, 1097, 739), score=0.0, seen=seen))
    return replace(reading, read_receipt=replace(reading.read_receipt, plane=plane))


def test_convert_marker_unseen_frame_is_reread_before_writing(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """单帧没看到标记:先重新截图复看,复看到一次就定「在」;连续复看没看到才定「不在」。
    定下的值写进状态容器(证据标签 = 本节点的位面和轮次),给 agent 看的也是这个值。
    本节点已经定过「不在」以后,再没看到的帧不复看;位面没读到的帧不算同一个节点,照样复看。"""
    image = _live_frame(manual_env, monkeypatch, _CLEAN_FRAME)
    _stub_frame_readers(monkeypatch)
    monkeypatch.setattr(marker_mod, 'CONFIRM_INTERVAL_S', 0.0)
    reread_results: list[bool] = []
    shots: list[int] = []
    monkeypatch.setattr(marker_mod, 'reread_seen',
                        lambda frame, _reading: (shots.append(id(frame)), reread_results.pop(0))[1])
    gs = game_state_of(manual_env.match.session)

    def observe(reading: full_mod.PrepFrameReading, results: list[bool]) -> tuple[dict, set[str]]:
        """这一帧的读数是 ``reading``,复看按 ``results`` 依次交回;返回 (回执, 写了的字段集)。"""
        reread_results.extend(results)
        monkeypatch.setattr(full_mod, 'read_prep_frame', lambda *_a, **_k: reading)
        receipts: list[dict] = []
        rows = _rows_written_by(manual_env, lambda: receipts.append(
            pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)))
        return receipts[0], _fields_written(rows)

    receipt, fields = observe(_marker_reading(False), [False, True])
    assert gs.phainon_convert_ready.value is True and gs.phainon_convert_ready.evidence == 'convert#p2-r5'
    assert 'phainon_convert_ready' in fields and receipt['extras']['phainon_convert_ready'] is True
    assert len(shots) == 2, '每次复看重新截一帧'

    receipt, _fields = observe(_marker_reading(False), [False, False, False])
    assert gs.phainon_convert_ready.value is False and receipt['extras']['phainon_convert_ready'] is False
    assert len(shots) == 5

    receipt, _fields = observe(_marker_reading(False), [])
    assert gs.phainon_convert_ready.value is False and receipt['extras']['phainon_convert_ready'] is False
    assert len(shots) == 5, '本节点已经定过不在:不复看'

    receipt, _fields = observe(_marker_reading(False, plane=None), [False, False, False])
    assert gs.phainon_convert_ready.value is False and gs.phainon_convert_ready.evidence == 'convert#pNone-r5'
    assert len(shots) == 8, '位面没读到:不算本节点确认过,照样复看'

    observe(_marker_reading(False, plane=None), [False, False, False])
    assert len(shots) == 11, '连续两帧都没读到位面:前一面定下的不作数'


def test_no_marker_reading_writes_nothing(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """白厄不在上阵的前后排(没有标记读数):这个字段一步不写、保原来的值,也不重新截图;
    给 agent 看的读数是空。"""
    image = _live_frame(manual_env, monkeypatch, _CLEAN_FRAME)
    _stub_frame_readers(monkeypatch)
    shots: list[int] = []
    monkeypatch.setattr(marker_mod, 'reread_seen', lambda frame, _reading: shots.append(1))
    receipts: list[dict] = []

    rows = _rows_written_by(manual_env, lambda: receipts.append(
        pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)))

    assert 'phainon_convert_ready' not in _fields_written(rows)
    assert game_state_of(manual_env.match.session).phainon_convert_ready.value is None
    assert receipts[0]['extras']['phainon_convert_ready'] is None
    assert shots == []


@pytest.mark.parametrize(('frame', 'observer_type', 'expected'), [
    (_SELECT_FRAME, pmod.BattlePrepSelectHeroObserver, True),
    (_MARKER_OFF_FRAME, pmod.BattlePrepObserver, False),
], ids=['marker-on', 'marker-off-phainon-deployed'])
def test_convert_marker_read_on_archived_frame(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
        frame: tuple[str, str], observer_type: type, expected: bool) -> None:
    """真识别链:白厄在上阵的前后排的归档帧上读到标记在不在;给 agent 看的读数和写进状态容器的值一致。"""
    image = _live_frame(manual_env, monkeypatch, frame)
    monkeypatch.setattr(marker_mod, 'CONFIRM_INTERVAL_S', 0.0)
    receipts: list[dict] = []

    rows = _rows_written_by(manual_env, lambda: receipts.append(
        observer_type().observe(manual_env.ctx, image, None)))

    assert receipts[0]['extras']['phainon_convert_ready'] is expected
    assert game_state_of(manual_env.match.session).phainon_convert_ready.value is expected
    assert 'phainon_convert_ready' in _fields_written(rows)


# ===== 没有对局上下文 =====

@pytest.mark.parametrize('match', [
    None,
    types.SimpleNamespace(session=None),
    types.SimpleNamespace(),
], ids=['no-match', 'match-without-session', 'match-without-session-field'])
def test_without_match_context_receipt_says_so_and_extras_still_there(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        match: object) -> None:
    """没有对局容器 / 容器没有会话:照样调一次完整读(会话传空,底层函数自己不写状态),
    回执原因写「没有对局上下文」,给 agent 看的读数照样有;回执里三个域都是没写(None)。"""
    monkeypatch.setattr(test_context, 'cw_match', match)
    reading = _fake_reading()
    monkeypatch.setattr(pmod, 'observe_prep_screen',
                        lambda *args, **kwargs: (PrepObservation(reading=reading), []))

    receipt = pmod.BattlePrepObserver().observe(test_context, object(), None)

    assert (receipt['written'], receipt['reason'], receipt['unknown_slots']) == (
        False, obase.NO_MANUAL_MATCH_REASON, _NO_SLOTS)
    assert receipt['extras'] == full_mod.prep_extras_of(reading, full_read=True)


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


def test_observer_on_historical_image_reads_without_writing(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """观察器收历史图:有对局上下文也不写,回执写明原因;给 agent 看的读数照样有;回执里三个域都是没写(None)。"""
    reading = _fake_reading()
    monkeypatch.setattr(pmod, 'observe_prep_screen',
                        lambda *args, **kwargs: (PrepObservation(reading=reading), []))
    ctx = types.SimpleNamespace(cw_match=types.SimpleNamespace(session=object()))

    with offline_frame():
        receipt = pmod.BattlePrepObserver().observe(ctx, object(), None)

    assert (receipt['written'], receipt['reason'], receipt['unknown_slots']) == (
        False, obase.OFFLINE_FRAME_REASON, _NO_SLOTS)
    assert receipt['extras'] == full_mod.prep_extras_of(reading, full_read=True)


# ===== 开商店画面与变体画面的观察器 =====

def test_shop_open_observer_gives_shop_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """开商店画面的观察器:调的是同一个底层函数;结果省掉被面板挡住的键,多给商店牌、刷新概率、
    刷新钮免费次数;字段说明和结果的键集一致。"""
    reading = _fake_reading(shop_open=True)
    seen: list[dict] = []

    def fake_observe(*args, **kwargs):  # noqa: ANN001, ANN002
        seen.append(kwargs)
        return PrepObservation(reading=reading), []

    monkeypatch.setattr(pmod, 'observe_prep_screen', fake_observe)
    observer = pmod.BattlePrepShopOpenObserver()
    ctx = types.SimpleNamespace(cw_match=types.SimpleNamespace(session=object()))

    receipt = observer.observe(ctx, object(), None)

    assert observer.screen_name == '货币战争-备战-开商店' and seen[0]['heavy'] is True
    assert (receipt['written'], receipt['reason']) == (True, None)
    assert receipt['unknown_slots'] == _NO_SLOTS
    extras = receipt['extras']
    assert set(observer.extras_doc) == set(extras) | {'state_note'}
    assert '不识别前排' in observer.extras_doc['state_note']
    assert set(extras) == (set(full_mod.PREP_EXTRAS_DOC) - full_mod._SHOP_OPEN_OMIT_KEYS
                           | {'shop_cards', 'refresh_probs', 'refresh_free_count'})
    assert len(extras['shop_cards']) == 5 and extras['refresh_probs'] == {'1': 30.0}
    assert extras['refresh_free_count'] == 2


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


@pytest.mark.parametrize(('observer_type', 'screen_name'), [
    (pmod.BattlePrepSkipObserver, '货币战争-备战-免战'),
    (pmod.BattlePrepSelectHeroObserver, '货币战争-备战-选择主角'),
    (pmod.BattlePrepTeaNoticeObserver, '货币战争-备战-茶歇预告'),
], ids=['免战', '选择主角', '茶歇预告'])
def test_variant_observers_add_state_note(observer_type: type, screen_name: str) -> None:
    """三个变体画面的观察器:给的是备战全量读数的字段说明,多一句说明这个画面的出战钮形态。"""
    observer = observer_type()
    assert observer.screen_name == screen_name
    assert set(observer.extras_doc) == set(full_mod.PREP_EXTRAS_DOC) | {'state_note'}
    assert observer.extras_doc['state_note'] == full_mod.PREP_VARIANT_STATE_NOTES[screen_name]


# ===== 认不出的格子与过门:写入口、留证 =====

#: 全桩读链里占用判断说有人的格子,按域分组 ``{域: {槽号}}``(槽号 = 域内 1 基物理槽号)。
_OCCUPIED: dict[str, set[int]] = {'bench': {1, 6}, 'front': {1, 2}, 'back': {3}}
#: 其中认不出的格子 ``{域: 槽号}``:备战席第 1 格、前排第 1 格认得出,这三格认不出。
_UNKNOWN: dict[str, int] = {'bench': 6, 'front': 2, 'back': 3}
_UNKNOWN_SETS: dict[str, set[int]] = {d: {s} for d, s in _UNKNOWN.items()}
#: 留证文件名里对这三个格子的叫法(按设计定死:``unknown_slot_<排名><槽号>__<内容哈希>.png``、
#: ``unknown_slot_frame_<排名><槽号>.png``,建档的人按这个名字找文件),和取样色(三个域各一种)。
_EVIDENCE_WHERE: dict[str, str] = {'bench': '备战席6', 'front': '前排2', 'back': '后排3'}
_PAINT: dict[str, tuple[int, int, int]] = {
    'bench': (200, 30, 40), 'front': (30, 200, 40), 'back': (30, 40, 200)}

_SEEDED_BENCH = BenchView(slots=[BenchSlot(kind='unit', unit=Unit('卡芙卡', star=1))]
                          + [BenchSlot(kind='empty')] * 8)
_SEEDED_DEPLOYED = DeployedView(
    front_slots=[Unit('停云', star=1), None, None, None],
    back_slots=[Unit('火花', star=1)] + [None] * 5)


def _slot_rects(ctx: SrTestContext) -> dict[str, dict[int, Rect]]:
    """画面档里三个域的槽位矩形 ``{域: {槽号: 矩形}}``(后排按 7 格档)。"""
    return {'bench': dict(identity_mod._ctx_slots(ctx, '备战栏', 9)),
            'front': dict(identity_mod._ctx_slots(ctx, '前排', 4)),
            'back': dict(back_layout.back_row_slot_rects_ctx(ctx, '后排7槽'))}


def _stub_frame_recognition(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch, *,
        block: str | Exception | None = None, gold_overlay: bool = False,
        paint: dict[str, tuple[int, int, int]] | None = None,
) -> np.ndarray:
    """把「认一遍」里的识别全换成桩,只留判未知格那一段、拼视图、写状态走真的;返回首帧(1080p)。
    ``block`` = 过门交回的结果(None = 不挡;给异常 = 门的读数抛异常),``gold_overlay`` = 金币说明浮层开没开;
    占用判断只在 ``_OCCUPIED`` 的格子中心说有人,认角色固定认出备战席第 1 格、前排第 1 格,后排 7 格档一个都认不出;
    画面上阵规模取前后排占用格数(人数交叉核对不留分歧)。``paint`` = ``{域: 颜色}``,把该域那个认不出的格子涂上
    这种颜色(验留证裁片用)。假控制器交回的第二帧与首帧同一张。"""
    ctx = manual_env.ctx
    rects = _slot_rects(ctx)

    def _centre(rect: Rect) -> tuple[int, int]:
        return (rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2

    occupied_at = {_centre(rects[d][s]) for d, slots in _OCCUPIED.items() for s in slots}

    def _occupied(screen, x, y, *_a, **_k) -> bool:   # noqa: ANN001, ANN002
        return (x, y) in occupied_at

    def _gate(*_a, **_k) -> str | None:
        if isinstance(block, Exception):
            raise block
        return block

    back_slots = list(rects['back'].items())
    monkeypatch.setattr(full_mod, 'read_prep_frame_light',
                        lambda *_a, **_k: full_mod.PrepFrameLight())
    monkeypatch.setattr(full_mod, 'start_gold_probe', lambda *_a: None)
    monkeypatch.setattr(full_mod, 'read_phase_round', lambda *_a, **_k: (1, 1))
    monkeypatch.setattr(full_mod, 'read_level', lambda *_a, **_k: 3)
    monkeypatch.setattr(full_mod, 'resolve_back_slots', lambda *_a, **_k: {
        'n': 7, 'prefix': '后排7槽', 'n_raw': 7, 'unknown': False, 'frozen': False})
    monkeypatch.setattr(full_mod, 'front_summon_extra', lambda *_a, **_k: 0)
    monkeypatch.setattr(full_mod, 'read_game_state', lambda *_a, **_k: GameStateReadReceipt(
        deploy_count=sum(len(slots) for d, slots in _OCCUPIED.items() if d != 'bench')))
    monkeypatch.setattr(full_mod, 'ensure_portrait_templates', lambda _ctx: {'t': object()})
    monkeypatch.setattr(full_mod, 'ensure_equip_tm_templates', lambda _ctx: {'g': object()})
    monkeypatch.setattr(full_mod, 'identify_bench_row',
                        lambda *_a, **_k: [(1, Unit('爻光', star=1))])
    monkeypatch.setattr(full_mod, 'identify_front_row',
                        lambda *_a, **_k: [(1, Unit('绯英', star=2))])
    monkeypatch.setattr(full_mod, 'identify_back_row', lambda *_a, **_k: ([], back_slots))
    monkeypatch.setattr(full_mod, 'slot_occupied', _occupied)
    monkeypatch.setattr(identity_mod, 'slot_occupied', _occupied)
    monkeypatch.setattr(full_mod, 'prep_frame_block_reason', _gate)
    monkeypatch.setattr(full_mod, 'gold_info_overlay_open', lambda *_a: gold_overlay)
    # 其余读数都给「没有」:不认穿戴装备、晶矿、武装箱、占槽物品、节点行、各处横幅和图标,不认白厄标记
    monkeypatch.setattr(full_mod, 'read_row_equipped', lambda *_a, **_k: {})
    monkeypatch.setattr(full_mod, 'read_ore_sights', lambda *_a: [])
    monkeypatch.setattr(full_mod, 'read_armory_boxes', lambda *_a: [])
    monkeypatch.setattr(full_mod, '_bench_item_kind_by_slot', lambda *_a: {})
    for name in ('after_deployed_row_read', 'read_node_sequence', 'read_owned_equips_cells',
                 'read_rail_shop', 'read_moon_game', 'read_elation_banner',
                 'read_chimera_banner_cv', 'read_chimera_energy_text', 'read_convert_marker',
                 'read_front_aura_slot'):
        monkeypatch.setattr(full_mod, name, lambda *_a, **_k: None)
    monkeypatch.setattr(full_mod, 'write_equipped_logs', lambda _logs: None)
    monkeypatch.setattr(full_mod, 'is_merge_effect_window', lambda _s: False)
    monkeypatch.setattr(full_mod, '_read_synthesis_overlay', lambda *_a: (None, None, None))
    monkeypatch.setattr(full_mod, '_read_overflow_card', lambda *_a: '')
    monkeypatch.setattr(pmod, 'find_area', lambda *_a, **_k: False)
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    for domain, color in (paint or {}).items():
        r = rects[domain][_UNKNOWN[domain]]
        frame[r.y1:r.y2, r.x1:r.x2] = color
    monkeypatch.setattr(ctx.controller, 'mock_screenshot', frame.copy())
    return frame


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


def _unknown_slots_of_state(gs: GameState) -> dict[str, set[int]]:
    """状态容器三个域里的未知格子号 ``{域: {槽号}}``(槽号 = 域内 1 基物理槽号)。"""
    deployed = gs.deployed.value
    return {'bench': {i for i, s in enumerate(gs.bench.value.slots, 1)
                      if bench_slot_is_unknown(s)},
            **{row: {i for i, u in enumerate(getattr(deployed, f'{row}_slots'), 1)
                    if unit_is_unknown(u)}
               for row in ('front', 'back')}}


def _unknown_slots_of_extras(extras: dict, row: str) -> set[int]:
    """给 agent 看的读数里 ``<排>_line`` 上 kind=unknown 的格子号。"""
    return {s['slot'] for s in extras[f'{row}_line'] if s['kind'] == 'unknown'}


def _assert_unknown_slots_agree(gs: GameState, extras: dict) -> dict[str, set[int]]:
    """状态里的未知格和给 agent 看的读数里 kind=unknown 的格子是同一批(两面同集);返回状态里的 ``{域: {槽号}}``。"""
    unknown = _unknown_slots_of_state(gs)
    shown = {'bench': {i for i, s in enumerate(extras['bench']['slots'], 1)
                       if s['kind'] == 'unknown'},
             **{row: _unknown_slots_of_extras(extras, row) for row in ('front', 'back')}}
    assert unknown == shown
    return unknown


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


def test_unknown_slot_evidence_saved_once_per_interval(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """留证:认不出的格子(备战席第 6 格、前排第 2 格、后排第 3 格)每格留一张裁片和一张整帧,落在留证目录;
    裁片就是画面档里那一格的矩形,每边不加余量。同一格马上再读一次不新增文件。

    期望表现(认不出的格子如实上报,flow/guards.md「留证与建档」):同一格两次留证之间至少隔
    ``UNKNOWN_SLOT_EVIDENCE_INTERVAL`` 秒,间隔由读链算——不然一张整局认不出的卡,每读一屏就多存一套。"""
    frame = _stub_frame_recognition(manual_env, monkeypatch, paint=_PAINT)
    session = manual_env.match.session

    def read() -> full_mod.PrepFrameReading:
        return pmod.observe_prep_screen(manual_env.ctx, frame, heavy=True, session=session,
                                        find_area=lambda *_a: False)[0].reading

    first = read()
    names = sorted(p.name for p in manual_env.shots.iterdir())
    second = read()

    assert first.unknown_evidence == (('bench', 6), ('front', 2), ('back', 3))
    assert second.unknown_evidence == (), '同一格的留证间隔没到,这一帧不留'
    assert sorted(p.name for p in manual_env.shots.iterdir()) == names, '同一格马上再读不新增'
    assert [n for n in names if n.startswith('unknown_slot_frame_')] == sorted(
        f'unknown_slot_frame_{where}.png' for where in _EVIDENCE_WHERE.values())
    assert len(names) == 2 * len(_EVIDENCE_WHERE)
    rects = _slot_rects(manual_env.ctx)
    for domain, where in _EVIDENCE_WHERE.items():
        r = rects[domain][_UNKNOWN[domain]]
        crop = cv2_utils.read_image(str(manual_env.shots / next(
            n for n in names if n.startswith(f'unknown_slot_{where}__'))))
        assert crop is not None and crop.shape == (r.height, r.width, 3), \
            f'{where}: 裁片 = 画面档里这一格的矩形'
        assert (crop == np.array(_PAINT[domain], dtype=np.uint8)).all(), \
            f'{where}: 裁片里只有这一格的画面'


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


# ===== 模拟后端 =====

def test_sim_backend_yields_no_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """装了模拟后端:观察器不产生回执、不跑实机读链(停光标由 analyze_screen 管,观察器不管)。"""
    monkeypatch.setattr(cw_sim_ports, '_BACKEND', object())
    monkeypatch.setattr(pmod, 'observe_prep_screen',
                        lambda *args, **kwargs: pytest.fail('模拟后端下不该跑实机读链'))

    assert pmod.BattlePrepObserver().observe(test_context, object(), None) is None


# ===== 未识别图标采集钩子 =====

def test_capture_unrecognized_node_icons_only_for_unmatched_upcoming_icons(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """采集钩子只采「未来格里、官方图标库对不上的」:库里有、只是没有类型词的图标(菱形)不采;
    走过的格子不采;最右一格的首领头像本来就不是图标,不采。存盘函数换成记录器,零文件 IO。"""
    import numpy as np

    from sr_od.application.currency_war.kernel import cw_observe
    from sr_od.application.currency_war.obs.cw_node_reader import NodeSlot
    shots: list[str] = []
    monkeypatch.setattr(cw_observe, 'cw_shot_unique',
                        lambda img, tag: shots.append(tag) and None)
    monkeypatch.setattr(pmod, '_NODE_ICON_SHOT_TS', {})
    screen = np.zeros((130, 900, 3), dtype=np.uint8)
    slots = [
        NodeSlot(idx=0, cx=50, cy=60, state='current', node_type=None, icon_dist=None),
        NodeSlot(idx=1, cx=150, cy=60, state='upcoming', node_type=None, icon_dist=0.14, icon='diamond'),
        NodeSlot(idx=2, cx=250, cy=60, state='upcoming', node_type=None, icon_dist=0.6, icon=None),
        NodeSlot(idx=3, cx=350, cy=60, state='past', node_type=None, icon_dist=None),
        NodeSlot(idx=4, cx=450, cy=60, state='upcoming', node_type=None, icon_dist=0.5, icon=None),
    ]

    pmod._capture_unrecognized_node_icons(screen, slots, (0, 0, 900, 130))

    assert shots == ['node_unknown_2']
