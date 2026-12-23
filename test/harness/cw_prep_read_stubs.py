"""「认一遍」(``cw_observe_full.read_prep_frame``)里识别的打桩工厂(测试 harness)。

货币战争备战画面有两处测试要让「认一遍」里的识别全变成桩、只留判未知格那一段走真的:备战画面观察器的测试
(``operations/cw_screen/cw_screen_prep_observer/harness.py``)和认一遍自己的测试
(``obs/cw_observe_full/test_read_prep_frame.py``)。要打桩的属性名单只在这一个函数里,两处按参数取用;
假控制器交回哪一帧、留证目录、复核前的等待、取第二帧的次数这些环境准备仍由各处的调用方自己做。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.kernel.cw_game_state import Unit
from sr_od.application.currency_war.obs import cw_back_layout as back_layout
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs import cw_observe_full as mod
from sr_od.application.currency_war.obs.cw_observation import GameStateReadReceipt

if TYPE_CHECKING:
    from collections.abc import Callable

    from sr_od.context.sr_context import SrContext


def stub_prep_frame_recognition(
        monkeypatch: pytest.MonkeyPatch, ctx: SrContext, *,
        occupied_at: set[tuple[int, int]], deploy_count: int,
        block: str | Exception | None = None, gold_overlay: bool = False,
        items: Callable[..., dict[int, tuple[str, str]]] | None = None,
        corner_at: dict[tuple[str, int], str] | None = None) -> None:
    """把「认一遍」里的识别全换成桩,只留判未知格那一段走真的。
    占用判断只在 ``occupied_at`` 里的格子中心说有人;认角色固定认出备战席第 1 格(爻光)、前排第 1 格(绯英),
    后排 7 格档一个都认不出;画面上阵规模 = ``deploy_count``。
    ``block`` = 过门交回的结果(None = 不挡;给异常 = 门的读数抛异常),``gold_overlay`` = 金币说明浮层开没开,
    ``items`` = 物品精确档读法的桩(不给 = 每次都没有命中),
    ``corner_at`` = 这一帧认出的卡片左上角件 ``{(排, 槽号): 件名}``(不给 = 一格都不认出)。
    其余读数都给「没有」:不认穿戴装备、晶矿、武装箱、节点行、各处横幅和图标,不认白厄标记,不判合成特效窗。"""
    def occupied(screen, x, y, *_a, **_k) -> bool:   # noqa: ANN001, ANN002
        return (x, y) in occupied_at

    def gate(*_a, **_k) -> str | None:
        if isinstance(block, Exception):
            raise block
        return block

    def corner_equips(_ctx, _screen, _hack, prefix: str, _count) -> dict[int, str]:
        row = 'front' if prefix == '前排' else 'back'
        return {slot: name for (r, slot), name in (corner_at or {}).items() if r == row}

    back_slots = back_layout.back_row_slot_rects_ctx(ctx, '后排7槽')
    monkeypatch.setattr(mod, 'start_gold_probe', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_phase_round', lambda *_a, **_k: (1, 1))
    monkeypatch.setattr(mod, 'read_level', lambda *_a, **_k: 3)
    monkeypatch.setattr(mod, 'resolve_back_slots', lambda *_a, **_k: {
        'n': 7, 'prefix': '后排7槽', 'n_raw': 7, 'unknown': False, 'frozen': False})
    monkeypatch.setattr(mod, 'front_summon_extra', lambda *_a, **_k: 0)
    monkeypatch.setattr(mod, 'read_game_state',
                        lambda *_a, **_k: GameStateReadReceipt(deploy_count=deploy_count))
    monkeypatch.setattr(mod, 'ensure_portrait_templates', lambda _ctx: {'t': object()})
    monkeypatch.setattr(mod, 'ensure_equip_tm_templates', lambda _ctx: {'g': object()})
    monkeypatch.setattr(mod, 'ensure_worn_hack_templates', lambda _ctx: None)
    monkeypatch.setattr(mod, 'identify_bench_row', lambda *_a, **_k: [(1, Unit('爻光', star=1))])
    monkeypatch.setattr(mod, 'identify_front_row', lambda *_a, **_k: [(1, Unit('绯英', star=2))])
    monkeypatch.setattr(mod, 'identify_back_row', lambda *_a, **_k: ([], back_slots))
    monkeypatch.setattr(mod, 'read_row_equipped', lambda *_a, **_k: {})
    monkeypatch.setattr(mod, 'read_row_corner_equips', corner_equips)
    monkeypatch.setattr(mod, 'read_ore_sights', lambda *_a: [])
    monkeypatch.setattr(mod, 'read_armory_boxes', lambda *_a: [])
    monkeypatch.setattr(mod, 'write_equipped_logs', lambda _logs: None)
    monkeypatch.setattr(mod, 'after_deployed_row_read', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'is_merge_effect_window', lambda *_a, **_k: False)
    monkeypatch.setattr(mod, 'read_front_aura_slot', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, '_read_synthesis_overlay', lambda *_a: (None, None, None))
    monkeypatch.setattr(mod, '_read_overflow_card', lambda *_a: '')
    monkeypatch.setattr(mod, 'read_node_sequence', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'read_owned_equips_cells', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'read_rail_shop', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'read_moon_game', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'read_elation_banner', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'read_chimera_banner_cv', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'read_chimera_energy_text', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'read_convert_marker', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'prep_frame_block_reason', gate)
    monkeypatch.setattr(mod, 'gold_info_overlay_open', lambda *_a: gold_overlay)
    monkeypatch.setattr(mod, '_bench_item_kind_by_slot', items or (lambda *_a: {}))
    monkeypatch.setattr(mod, 'slot_occupied', occupied)
    monkeypatch.setattr(identity_mod, 'slot_occupied', occupied)   # 备战席视图在自己模块里判占用
