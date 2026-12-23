"""备战画面观察器测试(``cw_screen_prep_observer``)的目录内共用装置。

同目录的测试文件按被测方法拆开以后,几个文件都要用的帧名、辅助函数和「认一遍」的打桩放在这里;
只被一个文件用的留在各自的测试文件里,夹具 ``manual_env`` 在 ``conftest.py``。
「认一遍」里识别的打桩名单跟认一遍自己的测试(``obs/cw_observe_full/test_read_prep_frame.py``)
共用一份工厂:``test/harness/cw_prep_read_stubs.py``。
"""

from __future__ import annotations

import json
import types
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest
from test.conftest import SrTestContext
from test.harness.cw_prep_read_stubs import stub_prep_frame_recognition

from one_dragon.base.geometry.rectangle import Rect
from sr_od.application.currency_war.kernel import cw_state_journal
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchView,
    Unit,
    bench_slot_is_unknown,
    game_state_of,
    unit_is_unknown,
)
from sr_od.application.currency_war.obs import cw_back_layout as back_layout
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs import cw_observe_full as full_mod
from sr_od.application.currency_war.obs.cw_observation import GameStateReadReceipt
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)

if TYPE_CHECKING:
    from collections.abc import Callable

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


def _fake_reading(shop_open: bool = False) -> full_mod.PrepFrameReading:
    """一份给观察器拼结果用的读数(带三个商店键要的回执字段)。"""
    receipt = GameStateReadReceipt(
        gold=73, gold_readable=True, hp=96, hp_readable=True, level=7, plane=2, round_num=5,
        phase_readable=True, streak=4, streak_on_screen=4,
        deploy_count=8, deploy_cap=8, xp_progress=(0, 52), levelup_cost=4,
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
        owned_equip_cells=[],
        occupied_equips={}, node_slots=[], substate={'node_seq': True, 'shop_cards': shop_open},
        bench_overflow=False, overflow_card='', armory_boxes=[], aura_slot=None,
        synthesis_overlay_state=None, synthesis_overlay_reading=None, merge_effect=False,
        giftbox=(), gold_reread=False, rail_shop=None, moon_game=None, elation_banner=None)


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


#: 回执里三个域都没写进对局状态时的 unknown_slots(没有对局上下文、传的是历史图、被门挡住的帧)。
_NO_SLOTS: dict[str, list[int] | None] = {'bench': None, 'front': None, 'back': None}


#: 全桩读链里占用判断说有人的格子,按域分组 ``{域: {槽号}}``(槽号 = 域内 1 基物理槽号)。
_OCCUPIED: dict[str, set[int]] = {'bench': {1, 6}, 'front': {1, 2}, 'back': {3}}
#: 其中认不出的格子 ``{域: 槽号}``:备战席第 1 格、前排第 1 格认得出,这三格认不出。
_UNKNOWN: dict[str, int] = {'bench': 6, 'front': 2, 'back': 3}
_UNKNOWN_SETS: dict[str, set[int]] = {d: {s} for d, s in _UNKNOWN.items()}


def _slot_rects(ctx: SrTestContext) -> dict[str, dict[int, Rect]]:
    """画面档里三个域的槽位矩形 ``{域: {槽号: 矩形}}``(后排按 7 格档)。"""
    return {'bench': dict(identity_mod._ctx_slots(ctx, '备战栏', 9)),
            'front': dict(identity_mod._ctx_slots(ctx, '前排', 4)),
            'back': dict(back_layout.back_row_slot_rects_ctx(ctx, '后排7槽'))}


def _stub_frame_recognition(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch, *,
        block: str | Exception | None = None, gold_overlay: bool = False,
        paint: dict[str, tuple[int, int, int]] | None = None,
        deploy_count: int | None = None,
        corner_at: dict[tuple[str, int], str] | None = None,
) -> np.ndarray:
    """把「认一遍」里的识别全换成桩,只留判未知格那一段、拼视图、写状态走真的;返回首帧(1080p)。
    ``block`` = 过门交回的结果(None = 不挡;给异常 = 门的读数抛异常),``gold_overlay`` = 金币说明浮层开没开;
    占用判断只在 ``_OCCUPIED`` 的格子中心说有人,认角色固定认出备战席第 1 格、前排第 1 格,后排 7 格档一个都认不出;
    画面上阵规模取前后排占用格数(人数交叉核对不留分歧),``deploy_count`` 给了就用它
    (调低可以造出「认出+候选超过画面人数」的帧)。``paint`` = ``{域: 颜色}``,把该域那个认不出的格子涂上
    这种颜色(验留证裁片用);``corner_at`` = 这一帧认出的左上角件 ``{(排, 槽号): 件名}``(不给 = 不认出)。
    假控制器交回的第二帧与首帧同一张。"""
    ctx = manual_env.ctx
    rects = _slot_rects(ctx)

    def _centre(rect: Rect) -> tuple[int, int]:
        return (rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2

    occupied_at = {_centre(rects[d][s]) for d, slots in _OCCUPIED.items() for s in slots}
    stub_prep_frame_recognition(
        monkeypatch, ctx, occupied_at=occupied_at,
        deploy_count=(sum(len(slots) for d, slots in _OCCUPIED.items() if d != 'bench')
                      if deploy_count is None else deploy_count),
        block=block, gold_overlay=gold_overlay, corner_at=corner_at)
    monkeypatch.setattr(full_mod, 'read_prep_frame_light',
                        lambda *_a, **_k: full_mod.PrepFrameLight())
    monkeypatch.setattr(pmod, 'find_area', lambda *_a, **_k: False)
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    for domain, color in (paint or {}).items():
        r = rects[domain][_UNKNOWN[domain]]
        frame[r.y1:r.y2, r.x1:r.x2] = color
    monkeypatch.setattr(ctx.controller, 'mock_screenshot', frame.copy())
    return frame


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
