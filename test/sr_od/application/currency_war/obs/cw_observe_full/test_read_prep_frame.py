"""备战画面「认一遍」里判未知格那一段的测试（``cw_observe_full.read_prep_frame`` / ``read_unknown_slots``）。

锁的设计约定（契约正文 = ``read_unknown_slots`` docstring；规则出处 flow/guards.md「认不出的格子如实上报」）：

- **前后排的候选格** = 占用判断说有人、又没被认出的格子；历史图不复核，候选格直接是未知格（``back_unknown``），
  不再写成空格；
- **人数证据**：认出的角色规模合计已经等于画面上的上阵规模时，候选格全是被浮层骗的 → 不写未知、那一格是空，
  留一行 ``unknown_slot_overlay`` 证据；认出的比画面少时分不清，照写未知；
- **后排占用按当帧档位的槽位表算**：画面人数和占用数对得上，人数交叉核对不留「双源分歧」；
- **一帧只截一次第二帧**：备战席和前后排都有要复核的格子时，取第二帧的函数只被调一次，三处共用同一张；
- **备战席复核连物品精确档一起重跑**：第二帧认出是物品的格子算认出了，这一格这一帧写的是那件物品，不是未知格；
- **过门不重复识别浮层**：读链把并行段读到的浮层状态交给门，门不再自己识别。

样本（入画奇航赛季实机帧，存档在 ``货币战争-备战/``，文件名照归档库的惯例写这张帧画的是什么；括号里是原存档名和
拍摄时间；真值逐格看图核对过）：

- ``未知格-提示框压住后排空格``（原存档 ``screenshot_20261203_235434_450587``，2026-12-03 23:54 拍）：鼠标停在
  角色卡上弹出的提示框压住后排 7 格档第 7 格的右半边。那一格是空的占位框，占用判断却说有人（占用 [6, 7]）；
  认出的只有第 6 格的杨叔；画面上阵规模 1/4。
- ``奇兽花园横幅-后排8格只认出3格``（原存档 ``screenshot_20261129_201334_560993``，2026-11-29 20:13 拍）：后排
  8 格全有人，只认得出第 4、6、7 格；前排 4 个都认得出；画面上阵规模 13/13。这一帧带奇兽花园横幅。
- ``未知格-后排8格档6格有人``（原存档 ``screenshot_20261205_152522_087201``，2026-12-05 15:25 拍）：前排 4 个、
  后排 8 格里第 1、2、3、4、5、8 格有人；画面上阵规模 10/10。

真帧用例读链全真（不打桩），按历史图跑（不睡、不截图、不落留证图），登记在慢速集；缺帧 → skip。
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.base.screen import screen_utils
from one_dragon.base.screen.screen_utils import FindAreaResultEnum
from sr_od.application.currency_war.kernel import cw_observe as observe_mod
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    Unit,
    deployed_view_of_hits,
)
from sr_od.application.currency_war.obs import cw_back_layout as back_layout
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs import cw_observe_full as mod
from sr_od.application.currency_war.obs import cw_synthesis_overlay_obs as overlay_mod
from sr_od.application.currency_war.obs.cw_observation import (
    GameStateReadReceipt,
    reset_phase_round_cache,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)
from sr_od.context.frame_source import offline_frame

_SCREEN = '货币战争-备战'
_TOOLTIP_FRAME = '未知格-提示框压住后排空格'
_UNRECOGNIZED_BACK_FRAME = '奇兽花园横幅-后排8格只认出3格'
_ORIGIN_FRAME = '未知格-后排8格档6格有人'


def _load(test_context: SrTestContext, name: str) -> np.ndarray:
    if not test_context.has_screen(_SCREEN, name):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{name}.webp')
    return test_context.load_screen(_SCREEN, name)


def _find_area(test_context: SrTestContext):
    def find_area(screen, screen_name: str, area_name: str) -> bool:
        """按画面档直查（画面观察器给底层函数的就是这一种）。"""
        return screen_utils.find_area(test_context, screen, screen_name, area_name,
                                      crop_first=False) == FindAreaResultEnum.TRUE
    return find_area


def _is_screen(test_context: SrTestContext):
    def is_screen(screen, screen_name: str) -> bool:
        return screen_utils.is_target_screen(test_context, screen, screen_name=screen_name)
    return is_screen


def _read_offline(test_context: SrTestContext, frame: np.ndarray) -> mod.PrepFrameReading:
    """按历史图读一遍（不睡、不截图、不落留证图）。位面轮次的倒退保护、后排格数的未知计数是跨帧状态：
    每次读各从干净状态起。"""
    reset_phase_round_cache()
    back_layout.reset_layout_unknown_state()
    with offline_frame():
        light = mod.read_prep_frame_light(test_context, frame, marks=False,
                                          is_screen=_is_screen(test_context))
        return mod.read_prep_frame(test_context, frame, session=None,
                                   find_area=_find_area(test_context), light=light)


@pytest.fixture
def evidence_rows(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """这一帧留过的证据行（``obs_conflict`` 的第一个参数）。真函数换成记录器：历史图上它本来就只打日志。"""
    rows: list[str] = []
    monkeypatch.setattr(observe_mod, 'obs_conflict',
                        lambda field, old, new, screen=None, **_ctx: rows.append(field))
    return rows


@pytest.fixture
def overlay_reads(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """门自己识别浮层的次数（认一遍在并行段用的是另一个入口 ``read_synthesis_overlay``，不计）。"""
    reads: list[int] = []
    real = overlay_mod.read_synthesis_overlay_of
    monkeypatch.setattr(overlay_mod, 'read_synthesis_overlay_of',
                        lambda ctx, screen: (reads.append(1), real(ctx, screen))[1])
    return reads


def test_tooltip_over_empty_slot_is_cleared_by_head_count(
        test_context: SrTestContext, evidence_rows: list[str], overlay_reads: list[int]) -> None:
    """提示框压在空格上：占用判断被骗出来的候选格不写未知，那一格是空，留一条 ``unknown_slot_overlay`` 证据。

    期望表现（人数证据）：角色提示框不算上层画面、不挡这一帧；认出的规模合计（后排第 6 格一个）已经等于
    画面上阵规模 1，场上没有留给未知的位置，候选格（第 7 格）全是被浮层骗的。"""
    frame = _load(test_context, _TOOLTIP_FRAME)

    reading = _read_offline(test_context, frame)

    assert reading.prep_block is None, '角色提示框不挡这一帧，候选格才走得到人数证据这一步'
    assert reading.back_layout_slots == 7
    assert reading.light.back_occupied == frozenset({6, 7}), '前提：占用判断把被提示框压住的第 7 格也说成有人'
    assert {s for s, _u in reading.back_hits} == {6}, '前提：后排只认得出第 6 格'
    assert reading.front_unknown == frozenset() and reading.back_unknown == frozenset()
    view = deployed_view_of_hits(reading.front_hits, reading.back_hits,
                                 back_capacity=reading.back_layout_slots,
                                 unknown_front=reading.front_unknown, unknown_back=reading.back_unknown)
    assert view.back_slots[6] is None, '第 7 格写的是空'
    assert evidence_rows.count('unknown_slot_overlay') == 1
    assert overlay_reads == [], '门拿着并行段读到的浮层状态判，没有自己再识别一遍'


def test_back_row_slots_that_cannot_be_recognized_are_unknown(
        test_context: SrTestContext, evidence_rows: list[str], overlay_reads: list[int]) -> None:
    """后排 8 格全有人、只认得出 3 格：第 1、2、3、5、8 格记成未知格（占位，不再写成空格）。

    期望表现：认出 7 个、画面上阵规模 13，分不清——候选格照写未知，人数证据不留行。"""
    frame = _load(test_context, _UNRECOGNIZED_BACK_FRAME)

    reading = _read_offline(test_context, frame)

    assert reading.back_layout_slots == 8
    assert {s for s, _u in reading.front_hits} == {1, 2, 3, 4}
    assert {s for s, _u in reading.back_hits} == {4, 6, 7}
    assert reading.front_unknown == frozenset()
    assert reading.back_unknown == frozenset({1, 2, 3, 5, 8})
    assert 'unknown_slot_overlay' not in evidence_rows
    assert overlay_reads == []


def test_back_occupancy_follows_current_layout_so_cross_check_is_clean(
        test_context: SrTestContext, evidence_rows: list[str], overlay_reads: list[int]) -> None:
    """后排占用按当帧档位的槽位表算：8 格档的帧算出来是 {1,2,3,4,5,8}，加上前排 4 格正好是画面上阵规模 10，
    人数交叉核对不留「双源分歧」。

    期望表现：按 6 格的表硬算会得到 {1,2,3,4}，像素占用 8 对画面人数 10，留下假的分歧。交叉核对在
    ``observe_prep_screen`` 里，所以这一帧走它（历史图、没有对局上下文：不写状态）。"""
    frame = _load(test_context, _ORIGIN_FRAME)
    reset_phase_round_cache()
    back_layout.reset_layout_unknown_state()

    with offline_frame():
        obs, _ores = pmod.observe_prep_screen(test_context, frame, heavy=True, session=None,
                                              find_area=_find_area(test_context))

    reading = obs.reading
    assert reading.light.back_occupied == frozenset({1, 2, 3, 4, 5, 8})
    assert reading.light.front_occupied == frozenset({1, 2, 3, 4})
    assert reading.read_receipt.deploy_count == 10
    assert 'deployed_count_2src' not in evidence_rows
    assert overlay_reads == []


def _center(rect) -> tuple[int, int]:
    return (rect.x1 + (rect.x2 - rect.x1) // 2, rect.y1 + (rect.y2 - rect.y1) // 2)


class _LiveStub(NamedTuple):
    """假控制器上「认一遍」的桩交出来的东西：首帧、取第二帧和截图的次数、留证目录。"""
    first_frame: np.ndarray
    taken: list[int]
    shots: list[int]
    shot_dir: Path


def _stub_live_prep_read(monkeypatch: pytest.MonkeyPatch, test_context: SrTestContext,
                         tmp_path: Path, *, occupied_at: set[tuple[int, int]],
                         second_frame: np.ndarray | None = None,
                         items: Callable[..., dict[int, tuple[str, str]]] | None = None,
                         ) -> _LiveStub:
    """给「认一遍」打全套桩，只留判未知格那一段走真的。认角色、门、数字读数全打桩；
    占用判断只在 ``occupied_at`` 里的格子中心说有人；假控制器交回的第二帧 = ``second_frame``（不给 = 和首帧同一张）；
    ``items`` = 物品精确档读法的桩（不给 = 每次都没有命中）。取第二帧走真取帧口，复核前的等待调成 0。"""
    def occupied(screen, x, y, *_a, **_k) -> bool:
        return (x, y) in occupied_at

    back_slots = back_layout.back_row_slot_rects_ctx(test_context, '后排7槽')
    monkeypatch.setattr(mod, 'start_gold_probe', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_phase_round', lambda *_a, **_k: (1, 1))
    monkeypatch.setattr(mod, 'read_level', lambda *_a, **_k: 3)
    monkeypatch.setattr(mod, 'resolve_back_slots', lambda *_a, **_k: {
        'n': 7, 'prefix': '后排7槽', 'n_raw': 7, 'unknown': False, 'frozen': False})
    monkeypatch.setattr(mod, 'front_summon_extra', lambda *_a, **_k: 0)
    monkeypatch.setattr(mod, 'read_game_state',
                        lambda *_a, **_k: GameStateReadReceipt(deploy_count=8))
    monkeypatch.setattr(mod, 'ensure_portrait_templates', lambda _ctx: {'t': object()})
    monkeypatch.setattr(mod, 'ensure_equip_tm_templates', lambda _ctx: {'g': object()})
    monkeypatch.setattr(mod, 'identify_bench_row', lambda *_a, **_k: [(1, Unit('爻光', star=1))])
    monkeypatch.setattr(mod, 'identify_front_row', lambda *_a, **_k: [(1, Unit('绯英', star=2))])
    monkeypatch.setattr(mod, 'identify_back_row', lambda *_a, **_k: ([], back_slots))
    monkeypatch.setattr(mod, 'read_row_equipped', lambda *_a, **_k: {})
    monkeypatch.setattr(mod, 'read_ore_sights', lambda *_a: [])
    monkeypatch.setattr(mod, 'read_armory_boxes', lambda *_a: [])
    monkeypatch.setattr(mod, 'write_equipped_logs', lambda _logs: None)
    monkeypatch.setattr(mod, 'after_deployed_row_read', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'is_merge_effect_window', lambda _s: False)
    monkeypatch.setattr(mod, 'read_front_aura_slot', lambda *_a: None)
    monkeypatch.setattr(mod, '_read_synthesis_overlay', lambda *_a: (None, None, None))
    monkeypatch.setattr(mod, '_read_overflow_card', lambda *_a: '')
    monkeypatch.setattr(mod, 'read_node_sequence', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_owned_equips_cells', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_rail_shop', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_moon_game', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_elation_banner', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_chimera_banner_cv', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_chimera_energy_text', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_convert_marker', lambda *_a: None)
    monkeypatch.setattr(mod, 'prep_frame_block_reason', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'gold_info_overlay_open', lambda *_a: False)
    monkeypatch.setattr(mod, '_bench_item_kind_by_slot', items or (lambda *_a: {}))
    monkeypatch.setattr(mod, 'slot_occupied', occupied)
    monkeypatch.setattr(identity_mod, 'slot_occupied', occupied)   # 备战席视图在自己模块里判占用
    monkeypatch.setattr(identity_mod, 'UNKNOWN_SLOT_RECHECK_WAIT', 0.0)
    monkeypatch.setattr(identity_mod, '_UNKNOWN_SLOT_CONFIRMED_BY_ID', {})
    shot_dir = tmp_path / 'shots'
    monkeypatch.setattr(observe_mod, '_SHOT_DIR', shot_dir)
    taken: list[int] = []
    real_take = mod.reread_frame_after_wait
    monkeypatch.setattr(mod, 'reread_frame_after_wait',
                        lambda ctx: (taken.append(1), real_take(ctx))[1])
    shots: list[int] = []
    real_shot = test_context.controller.screenshot
    monkeypatch.setattr(test_context.controller, 'screenshot',
                        lambda *a, **k: (shots.append(1), real_shot(*a, **k))[1])
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    monkeypatch.setattr(test_context.controller, 'mock_screenshot',
                        frame if second_frame is None else second_frame)
    return _LiveStub(first_frame=frame, taken=taken, shots=shots, shot_dir=shot_dir)


def _read_stubbed(test_context: SrTestContext, stub: _LiveStub) -> mod.PrepFrameReading:
    return mod.read_prep_frame(test_context, stub.first_frame, session=None,
                               find_area=lambda *_a: False, light=mod.PrepFrameLight(),
                               parallel=False)


def test_second_frame_is_taken_once_for_all_domains(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        evidence_rows: list[str]) -> None:
    """一帧只截一次第二帧：备战席、前排、后排都有要复核的格子 → 取第二帧的函数只被调一次；第二帧和第一帧
    是同一张，三处仍认不出，都记成未知格，留证名单三处都有。

    期望表现（未知格双帧确认门）：三个域共用一张第二帧。认角色、物品、门、数字读数全打桩（只锁接线）；
    取第二帧走真取帧口（假控制器交回同一张图），复核前的等待调成 0。占用判断只在三格上说有人：
    备战席第 6 格、前排第 2 格、后排第 3 格。"""
    back_slots = back_layout.back_row_slot_rects_ctx(test_context, '后排7槽')
    occupied_at = {_center(dict(mod._ctx_slots(test_context, '备战栏', 9))[6]),
                   _center(dict(mod._ctx_slots(test_context, '前排', 4))[2]),
                   _center(dict(back_slots)[3])}
    stub = _stub_live_prep_read(monkeypatch, test_context, tmp_path, occupied_at=occupied_at)

    reading = _read_stubbed(test_context, stub)

    assert stub.taken == [1] and stub.shots == [1], '三个域都有要复核的格子,第二帧只取一次'
    assert {i: s.kind for i, s in enumerate(reading.bench_view.slots, 1) if s.kind != 'empty'} == {
        1: 'unit', 6: 'unknown'}
    assert {s for s, _u in reading.front_hits} == {1} and {s for s, _u in reading.back_hits} == set()
    assert reading.front_unknown == frozenset({2}) and reading.back_unknown == frozenset({3})
    assert reading.unknown_evidence == (('bench', 6), ('front', 2), ('back', 3))
    assert 'unknown_slot_overlay' not in evidence_rows, '场上认出 1 个、画面上阵规模 8:分不清,候选格照写未知'
    assert not stub.shot_dir.exists() or not any(stub.shot_dir.iterdir()), '读链只算不写盘'


def test_item_recognized_only_on_second_frame_is_written_as_that_item(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        evidence_rows: list[str]) -> None:
    """第二帧才认出的物品：备战席第 6 格第一帧认不出（候选格），第二帧物品模板精确档认出是特权武装箱 →
    视图里第 6 格是那件物品，不是未知格，留证名单里没有它。

    期望表现（未知格双帧确认门，备战席复核连物品精确档一起重跑）：第二帧认出是物品的格子算认出了——确认门
    的结论给 empty（只取「不是未知格」），物品并进第一帧的物品命中，拼视图时物品先于未知格落槽。
    打桩同上一条；第二帧是另一张图（假控制器交回第二张），物品精确档只在第二帧的第 6 格命中；占用判断只在
    备战席第 6 格说有人。"""
    second_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    box = ('supply_box', '特权武装箱')
    stub = _stub_live_prep_read(
        monkeypatch, test_context, tmp_path,
        occupied_at={_center(dict(mod._ctx_slots(test_context, '备战栏', 9))[6])},
        second_frame=second_frame,
        items=lambda _ctx, screen: {6: box} if screen is second_frame else {})

    reading = _read_stubbed(test_context, stub)

    assert stub.taken == [1], '第一帧第 6 格是候选格,复核一次'
    assert reading.bench_view.slots[5] == BenchSlot(kind='supply_box', item='特权武装箱'), \
        '第 6 格写的是那件物品,不是未知格'
    assert reading.unknown_evidence == (), '这一帧没有未知格,不留证'
