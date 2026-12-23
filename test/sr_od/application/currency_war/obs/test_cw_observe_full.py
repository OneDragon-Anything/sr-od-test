"""货币战争备战画面「认一遍」的测试（``cw_observe_full``：轻段、``read_prep_frame``、拼给 agent 看的结果）。

锁的设计约定（契约正文 = 各函数 docstring；并行段的线程规矩 = 模块 docstring）:

- **读法只调一次、结果交回各处**：金币探针交给数字类读数（稳定门就不用干等）；先认前排、再算后排格数
  （公式要带上「前排有没有饮月」）、再认后排——前排和后排格数都在主线程算一次，交给认角色那一段；后排
  格数只算一次，后排角色、后排穿戴装备、写状态三处共用；穿戴装备的日志攒着、回到主线程才写（写的时候
  前排在先、后排在后）；节点行和可读性标注各读一次。
- **编排**：数字类读数在主线程做的同时，两个线程在认角色、认图标和图案；哪一路先出了错，都要等全部做完
  才在调用线程里处理。
- **并行和顺着做的读数完全相同**：同一张帧两种跑法逐字段相同；商店关着的帧，读商店牌只走快路
  （带整图文字识别结果的那个入口），不走二值化慢路。
- **给 agent 看的结果**（``prep_extras_of``）：键集和字段说明一致；开商店画面省掉的键不出现；合成确认浮层
  读不准时那个键不出现；羁绊计数用这一帧的上阵行现算；左侧面板两个商店状态都给。佩佩帧的全槽行、
  特权箱帧的武装箱分型 = 归档帧上人工核过的值。
- **装备栏三键**：名单、坐标、逐格伴随读数从同一次识别派生；逐格读数里认不出的格名字是空串（读数那份仍是 unknown）；识别用的模板没加载 → None。

真帧用例读链全真（模板匹配 / 文字识别都不打桩），按历史图跑（不睡、不截图、不落留证图），
登记在慢速集。
"""
from __future__ import annotations

import dataclasses
import threading
import time
from types import SimpleNamespace
from typing import TYPE_CHECKING, NamedTuple

import pytest

from one_dragon.base.screen import screen_utils
from one_dragon.base.screen.screen_utils import FindAreaResultEnum
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    Unit,
)
from sr_od.application.currency_war.obs import cw_equipment
from sr_od.application.currency_war.obs import cw_observe_full as mod
from sr_od.application.currency_war.obs.cw_back_layout import (
    reset_layout_unknown_state,
)
from sr_od.application.currency_war.obs.cw_equipment import EquippedLog
from sr_od.application.currency_war.obs.cw_observation import (
    GameStateReadReceipt,
    reset_phase_round_cache,
)
from sr_od.context.frame_source import offline_frame

if TYPE_CHECKING:
    import numpy as np
    from test.conftest import SrTestContext


def _receipt(**kwargs) -> GameStateReadReceipt:
    base = {'gold': 73, 'gold_readable': True, 'hp': 96, 'hp_readable': True, 'level': 7,
                'plane': 2, 'round_num': 5, 'phase_readable': True, 'streak_on_screen': 4,
                'node_type': 'encounter', 'streak': 4,
                'deploy_count': 8, 'deploy_cap': 8, 'xp_progress': (0, 52), 'levelup_cost': 4}
    base.update(kwargs)
    return GameStateReadReceipt(**base)


def _reading(**overrides) -> mod.PrepFrameReading:
    """一张「满画面」的读数：前排 2 人、后排 2 人（含系统单位佩佩）、备战席 1 人 1 箱。"""
    fields = {
        'light': mod.PrepFrameLight(ores_raw=[('gray', SimpleNamespace(x=1316, y=284), 18)],
                                 shop_open=False, event_overlay=None,
                                 front_occupied=frozenset({1, 2}), back_occupied=frozenset({1, 2})),
        'read_receipt': _receipt(),
        'portraits_loaded': True,
        'front_hits': [(1, Unit('绯英', star=2)), (2, Unit('星期日', star=2))],
        'back_hits': [(1, Unit('火花', star=2)), (7, Unit('佩佩', star=1))],
        'bench_hits': [(1, Unit('爻光', star=1))],
        'bench_view': BenchView(slots=[BenchSlot(kind='unit', unit=Unit('爻光', star=1)),
                                    BenchSlot(kind='supply_box', item='特权武装箱')]
                             + [BenchSlot(kind='empty')] * 7),
        'back_layout_slots': 7,
        'owned_hits': [('和平手枪', (1740, 210), 50, '', ())],
        'owned_equip_xy': {'和平手枪': [(1740, 210)]},
        'occupied_equips': {('front', 1): ['随便骰子'], ('back', 1): ['掩体生成枪']},
        'node_slots': [],
        'substate': {'node_seq': True, 'shop_cards': False},
        'bench_overflow': False,
        'overflow_card': '',
        'armory_boxes': [(8, SimpleNamespace(x=1312, y=912), '特权武装箱')],
        'aura_slot': None,
        'synthesis_overlay_state': mod.STATE_ABSENT,
        'synthesis_overlay_reading': None,
        'merge_effect': False,
        'giftbox': (),
        'gold_reread': False,
        'rail_shop': {'present': True, 'cx': 400, 'cy': 372, 'open_cx': 539, 'open_cy': 357,
                   'balance': 50, 'buyable': True},
        'moon_game': {'present': True, 'cx': 441, 'cy': 224, 'level': (79, 80)},
        'elation_banner': {'present': True, 'cx': 427, 'cy': 299},
    }
    fields.update(overrides)
    return mod.PrepFrameReading(**fields)


# ===== read_prep_frame：读法只调一次、结果交回各处（识别全部打桩，只锁接线）=====

class _Recorder:
    """按名字记每次调用；返回值由 ``ret`` 给。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def stub(self, name: str, ret=None):
        def fn(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return ret
        return fn


_LAYOUT = {'n': 7, 'prefix': '后排7槽', 'n_raw': 7, 'cv_n': 7, 'cap': 8, 'level': 7,
           'formula_raw': 7, 'cv_readings': None, 'unknown': False, 'frozen': False,
           'unknown_streak': 0}


@pytest.mark.parametrize('with_session', [True, False], ids=['有对局上下文', '没有对局上下文'])
def test_read_prep_frame_reads_once_and_hands_results_out(monkeypatch: pytest.MonkeyPatch,
                                                          with_session: bool) -> None:
    """顺着做（并行关）跑一遍：每个读法只调一次，读数按约定交给后面的步骤——金币探针交给数字类读数、
    前排命中和后排格数交给认角色那一段、穿戴装备的日志攒着回主线程写、对局会话原样传给认角色。
    顺序是先认前排、再算后排格数、再认后排：算后排格数时收到的「前排召唤物占格」就是前排命中算出来的
    （前排站了丹恒·饮月 → 1）。
    后排格数只算一次，三处用的是同一份：认后排角色、认后排穿戴装备、交给写状态的 ``back_layout_slots``。
    后排格数用的等级：有对局上下文时不读画面上的（公式取状态里的）；没有时先读画面上的位面、轮次，
    再读等级（等级读不到时按位面、轮次估），读到的等级交给后排格数。"""
    rec = _Recorder()
    probe = object()
    receipt = _receipt()
    layout, back_slots = dict(_LAYOUT), [(1, object()), (7, object())]
    front_hits = [(1, Unit('姬子·启行', star=1)), (3, Unit('丹恒·饮月', star=2))]
    session = object() if with_session else None
    monkeypatch.setattr(mod, 'start_gold_probe', rec.stub('probe', probe))
    monkeypatch.setattr(mod, 'read_phase_round', rec.stub('phase', (2, 5)))
    monkeypatch.setattr(mod, 'read_level', rec.stub('level', 7))

    def resolve_stub(*_a, **kwargs):
        rec.calls.append(('resolve', _a, kwargs))
        return layout

    monkeypatch.setattr(mod, 'resolve_back_slots', resolve_stub)
    monkeypatch.setattr(mod, 'front_summon_extra',
                        rec.stub('front_extra', 1))   # 公式加项本身另有一组测试;这里只锁接线
    monkeypatch.setattr(mod, 'read_game_state', rec.stub('game_state', receipt))
    monkeypatch.setattr(mod, 'ensure_portrait_templates', rec.stub('portraits', {'t': object()}))
    monkeypatch.setattr(mod, 'ensure_equip_tm_templates', rec.stub('equip_grays', {'g': object()}))
    monkeypatch.setattr(mod, 'ensure_equip_sift_templates', rec.stub('equip_sift', {'s': object()}))
    monkeypatch.setattr(mod, 'ensure_tool_band_templates', lambda _ctx: None)
    monkeypatch.setattr(mod, 'ensure_worn_hack_templates', lambda _ctx: None)
    monkeypatch.setattr(mod, 'identify_bench_row', rec.stub('bench_row', [(1, Unit('爻光', star=1))]))
    monkeypatch.setattr(mod, 'identify_front_row', rec.stub('front_row', front_hits))
    monkeypatch.setattr(mod, 'identify_back_row', rec.stub('back_row', ([(7, Unit('佩佩', star=1))], back_slots)))
    def worn_stub(_ctx, _frame, _grays, prefix, count, **kwargs):
        rec.calls.append(('worn', (prefix, count), {}))
        return _worn_rows(_ctx, _frame, _grays, prefix, count, **kwargs)
    monkeypatch.setattr(mod, 'read_row_equipped', worn_stub)
    monkeypatch.setattr(mod, 'read_ore_sights', rec.stub('ores', []))
    monkeypatch.setattr(mod, '_row_occupied', rec.stub('occupied', frozenset({1})))
    monkeypatch.setattr(mod, 'read_armory_boxes', rec.stub('boxes', []))
    flushed: list = []
    monkeypatch.setattr(mod, 'write_equipped_logs', lambda logs: flushed.append(logs))
    monkeypatch.setattr(mod, 'after_bench_row_read', rec.stub('after_bench', BenchView()))
    monkeypatch.setattr(mod, 'after_deployed_row_read', rec.stub('after_deployed'))
    monkeypatch.setattr(mod, 'is_merge_effect_window', lambda *_a, **_k: False)
    monkeypatch.setattr(mod, 'read_front_aura_slot', rec.stub('aura', 3))
    monkeypatch.setattr(mod, 'read_synthesis_overlay', rec.stub('synthesis', SimpleNamespace(state=mod.STATE_ABSENT)))
    monkeypatch.setattr(mod, 'read_unknown_slots', rec.stub('unknown', mod.UnknownSlotReading()))
    monkeypatch.setattr(mod, '_area_rect', lambda *_a, **_k: SimpleNamespace(x1=0, y1=0, x2=10, y2=10))
    monkeypatch.setattr(mod, 'read_node_sequence', rec.stub('node', [{'idx': 0}]))
    monkeypatch.setattr(mod, 'find_giftbox_sight', lambda *_a: (3,))
    owned_cells = [
        cw_equipment.EquipCell(row=1, col=2, cx=1740, cy=210, name='和平手枪', score=0.50, slot=4,
                               grid_cx=1843, grid_cy=247),
        cw_equipment.EquipCell(row=2, col=2, cx=1700, cy=300, name='和平手枪', score=0.48, badge='欢愉', slot=5,
                               grid_cx=1843, grid_cy=322),
        cw_equipment.EquipCell(row=3, col=2, cx=1760, cy=350, name=cw_equipment.EQUIP_UNKNOWN, score=0.37,
                               badge='月牙', slot=6, grid_cx=1843, grid_cy=397),
    ]
    owned_hits = cw_equipment._hits(owned_cells)
    monkeypatch.setattr(mod, 'read_equip_cells_cached', rec.stub('owned', owned_cells))
    monkeypatch.setattr(mod, 'read_rail_shop', rec.stub('rail', {'present': False}))
    monkeypatch.setattr(mod, 'read_moon_game', rec.stub('moon', None))
    monkeypatch.setattr(mod, 'read_elation_banner', rec.stub('elation', {'present': True}))
    monkeypatch.setattr(mod, 'read_chimera_banner_cv', rec.stub(
        'chimera_cv', {'board_ok': True, 'slot_evidence_n': 4, 'slots': None, 'bar': None}))
    monkeypatch.setattr(mod, 'read_chimera_energy_text', rec.stub('chimera_text', {'n': 1, 'm': 4}))
    ctx = SimpleNamespace(template_loader=SimpleNamespace(
        get_template=lambda *_a, **_k: object()))
    frame = object()
    light = mod.PrepFrameLight(shop_open=False, event_overlay=None)
    asked: list[tuple[str, str]] = []

    def find_area(_screen, screen_name: str, area_name: str) -> bool:
        asked.append((screen_name, area_name))
        return False

    reading = mod.read_prep_frame(ctx, frame, session=session, find_area=find_area,
                                  light=light, parallel=False)

    names = [c[0] for c in rec.calls]
    for once in ('probe', 'front_row', 'front_extra', 'resolve', 'back_row', 'game_state', 'portraits',
                 'equip_grays', 'equip_sift', 'bench_row', 'ores', 'boxes', 'after_bench',
                 'after_deployed', 'aura', 'synthesis', 'unknown', 'node', 'owned', 'rail', 'moon', 'elation',
                 'chimera_cv', 'chimera_text'):
        assert names.count(once) == 1, once
    assert names.count('occupied') == 2, '前后排占用各读一次（轻段没读）'
    front_row = next(c for c in rec.calls if c[0] == 'front_row')
    assert front_row[2] == {'session': session, 'star_unread': reading.star_unread_front}, \
        '对局会话与没数到星的集合原样传给认前排'
    assert names.index('portraits') < names.index('front_row') < names.index('resolve') < names.index('back_row'),         '先取头像、认前排，再算后排格数，再认后排'
    assert rec.calls[names.index('front_extra') - 1][0] == 'front_row' and         rec.calls[names.index('front_extra')][1][0] is front_hits, '加项由刚才认出来的前排命中算出'
    assert next(c for c in rec.calls if c[0] == 'resolve')[2]['extra_slots'] == 1, '前排有饮月 → 后排格数 +1'
    game_state = next(c for c in rec.calls if c[0] == 'game_state')
    assert game_state[2]['gold_probe'] is probe, '金币探针要交给数字类读数'
    assert game_state[2]['screen_name'] == '货币战争-备战'
    after_deployed = next(c for c in rec.calls if c[0] == 'after_deployed')
    assert after_deployed[1][3] is layout, '认完以后的处理用的是第 2 步算的那份后排格数'
    assert after_deployed[1][4] == [(7, Unit('佩佩', star=1))] and after_deployed[1][5] is back_slots
    bench_row = next(c for c in rec.calls if c[0] == 'bench_row')
    assert bench_row[2] == {'session': session, 'star_unread': reading.star_unread_bench}, \
        '对局会话与没数到星的集合原样传给认角色'
    assert len(flushed) == 1, '穿戴装备的日志攒着，回到主线程写一次'
    assert [r.shot_name for r in flushed[0]] == ['前排-1', '后排7槽-1'], '日志按排的顺序攒（前排先）'
    assert names.index('after_bench') > names.index('boxes'), '认完以后的处理在并行段收完以后'
    assert reading.read_receipt is receipt
    assert reading.front_hits == front_hits, '主线程认的前排原样交给读数'
    assert reading.back_layout_slots == 7
    # 后排格数三处同源:认后排、认后排穿戴装备、交给写状态的格数,用的都是算出来的那一份。
    back_row = next(c for c in rec.calls if c[0] == 'back_row')
    assert back_row[1][3] is layout, '认后排用的是算出来的那一份'
    assert names.count('worn') == 2, '前后排穿戴装备各读一次'
    back_worn = next(c for c in rec.calls if c[0] == 'worn' and c[1][0] == layout['prefix'])
    assert back_worn[1] == (layout['prefix'], layout['n']), '认后排穿戴装备用的档和格数取自同一份'
    assert reading.back_layout_slots == layout['n'], '交给写状态的格数也取自同一份'
    # 右侧装备栏:名单和坐标是同一次识别的读数(同名两件按识别命中序);刷新原语用的
    # read_owned_equips_keys 走的是同一份派生(见下面「装备栏三键」的用例)。
    assert reading.owned_hits == owned_hits
    assert reading.owned_equip_xy == {'和平手枪': [(1740, 210), (1700, 300)]}
    # 对局状态的逐格伴随读数从同一份 EquipCell 派生:slot 与名义格心逐格对应(坐标是名义格心,
    # 不是读数的峰心);认不出的格名字在这一份是空串、在读数那份 owned_hits 里仍是 unknown
    # (unknown 换空串只发生在派生入口,这条断言就是那道护栏)。
    assert reading.owned_equip_cells == [
        {'slot': 4, 'name': '和平手枪', 'cx': 1843, 'cy': 247},
        {'slot': 5, 'name': '和平手枪', 'cx': 1843, 'cy': 322},
        {'slot': 6, 'name': '', 'cx': 1843, 'cy': 397},
    ]
    assert [c.name for c in reading.owned_cells if c.slot == 6] == [cw_equipment.EQUIP_UNKNOWN]
    assert reading.substate == {'node_seq': True, 'shop_cards': False}
    assert reading.light.front_occupied == frozenset({1}) and reading.light.back_occupied == frozenset({1})
    assert reading.aura_slot == 3 and reading.synthesis_overlay_state == mod.STATE_ABSENT
    assert reading.giftbox == ((3,) if with_session else ()), '惊喜盒没有对局上下文时不读'
    assert asked == [('货币战争-备战', '告警-备战席已满')], '重段只用 find_area 找备战席已满横幅'
    level_reads = [c for c in rec.calls if c[0] in ('phase', 'level')]
    resolve = next(c for c in rec.calls if c[0] == 'resolve')[2]
    if with_session:
        assert level_reads == [], '有对局上下文时不读画面上的等级'
        assert resolve['level'] is None
    else:
        assert [c[0] for c in level_reads] == ['phase', 'level'], '先读位面、轮次，再读等级'
        assert level_reads[1][1][2:] == (2, 5), '等级读不到时按画面上的位面、轮次估'
        assert resolve['level'] == 7
        assert resolve['level_trusted'] is None


def _worn_rows(_ctx, _frame, _grays, prefix: str, _count, *, deferred_logs: list, **_k) -> dict:
    """穿戴装备读法的桩：前排 1 号位一件，日志里攒一条记录。"""
    deferred_logs.append(EquippedLog(crop=None, shot_name=f'{prefix}-1', fields={}))
    return {1: ['随便骰子']}


def _stub_prep_read(monkeypatch: pytest.MonkeyPatch, *, portraits, extra: int = 0) -> _Stubs:
    """给「认一遍」打全套桩（认角色、算后排格数、认穿戴装备都记名）。

    :param portraits: 头像模板那一步的返回——``None`` = 头像模板没加载。
    :param extra: 「前排召唤物占格」那一步的返回值。
    """
    rec = _Recorder()
    worn_prefixes: list = []
    front_hits = [(3, Unit('丹恒·饮月', star=2))]
    layout = dict(_LAYOUT)
    back_slots = [(7, object())]

    def worn(_ctx, _frame, _grays, prefix, _count, **_k):
        worn_prefixes.append(prefix)
        return {1: ['随便骰子']}

    monkeypatch.setattr(mod, 'start_gold_probe', rec.stub('probe', object()))
    monkeypatch.setattr(mod, 'read_phase_round', rec.stub('phase', (1, 1)))
    monkeypatch.setattr(mod, 'read_level', rec.stub('level', 3))
    monkeypatch.setattr(mod, 'resolve_back_slots', rec.stub('resolve', layout))
    monkeypatch.setattr(mod, 'read_game_state', rec.stub('game_state', _receipt()))
    monkeypatch.setattr(mod, 'ensure_portrait_templates', rec.stub('portraits', portraits))
    monkeypatch.setattr(mod, 'ensure_equip_tm_templates', rec.stub('equip_grays', {'g': object()}))
    monkeypatch.setattr(mod, 'ensure_equip_sift_templates', rec.stub('equip_sift', {'s': object()}))
    monkeypatch.setattr(mod, 'ensure_worn_hack_templates', lambda _ctx: None)
    monkeypatch.setattr(mod, 'identify_bench_row', rec.stub('bench_row', []))
    monkeypatch.setattr(mod, 'identify_front_row', rec.stub('front_row', front_hits))
    monkeypatch.setattr(mod, 'front_summon_extra', rec.stub('front_extra', extra))
    monkeypatch.setattr(mod, 'identify_back_row', rec.stub('back_row', ([(7, Unit('佩佩', star=1))], back_slots)))
    monkeypatch.setattr(mod, 'read_row_equipped', worn)
    monkeypatch.setattr(mod, 'read_ore_sights', rec.stub('ores', []))
    monkeypatch.setattr(mod, '_row_occupied', rec.stub('occupied', frozenset()))
    monkeypatch.setattr(mod, 'read_armory_boxes', rec.stub('boxes', []))
    monkeypatch.setattr(mod, 'write_equipped_logs', lambda _logs: None)
    monkeypatch.setattr(mod, 'after_bench_row_read', lambda *_a, **_k: BenchView())
    monkeypatch.setattr(mod, 'after_deployed_row_read', rec.stub('after_deployed'))
    monkeypatch.setattr(mod, 'is_merge_effect_window', lambda *_a, **_k: False)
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
    monkeypatch.setattr(mod, 'read_unknown_slots', lambda *_a, **_k: mod.UnknownSlotReading())
    return _Stubs(rec=rec, worn_prefixes=worn_prefixes, front_hits=front_hits, layout=layout,
                  back_slots=back_slots)


class _Stubs(NamedTuple):
    """全套桩交出来的东西：调用记录、穿戴装备读到的前缀、几个桩的返回值（供断言「拿到的是同一份」）。"""
    rec: _Recorder
    worn_prefixes: list
    front_hits: list
    layout: dict
    back_slots: list


def test_read_prep_frame_without_portraits_still_resolves_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    """头像模板没加载：角色一个都不认（前排命中空表、召唤物占格按 0 算），但后排格数照常算——
    后排穿戴装备照常按算出来的档读、交给写状态的格数也有值。算后排格数只读团队规模上限和等级，
    不依赖头像模板；跟着头像模板一起跳过的话，后排穿戴装备会整个丢、状态里的后排格数也不更新。"""
    s = _stub_prep_read(monkeypatch, portraits=None, extra=0)

    reading = mod.read_prep_frame(SimpleNamespace(), object(), session=None, find_area=lambda *_a: False,
                                  light=mod.PrepFrameLight(), parallel=False)

    names = [c[0] for c in s.rec.calls]
    assert 'front_row' not in names and 'back_row' not in names, '没有头像模板就不认角色'
    assert s.rec.calls[names.index('front_extra')][1][0] == [], '头像模板没加载 → 前排命中空表'
    assert next(c for c in s.rec.calls if c[0] == 'resolve')[2]['extra_slots'] == 0, '公式不加项'
    assert reading.front_hits == [] and reading.back_hits == []
    assert reading.back_layout_slots == s.layout['n'], '后排格数照样算出来、交给写状态'
    assert sorted(s.worn_prefixes) == sorted(['前排', s.layout['prefix']]), '后排穿戴装备照常按算出来的档读'


@pytest.mark.parametrize('parallel', [False, True], ids=['顺着做', '并行'])
def test_new_order_holds_under_both_read_modes(monkeypatch: pytest.MonkeyPatch, parallel: bool) -> None:
    """新编排的先后与「一帧只算一次、三处同源」在顺着做和并行两种跑法下都成立。"""
    s = _stub_prep_read(monkeypatch, portraits={'t': object()}, extra=1)
    ctx = SimpleNamespace(template_loader=SimpleNamespace(get_template=lambda *_a, **_k: object()))

    reading = mod.read_prep_frame(ctx, object(), session=None, find_area=lambda *_a: False,
                                  light=mod.PrepFrameLight(), parallel=parallel)

    rec = s.rec
    names = [c[0] for c in rec.calls]
    assert names.count('front_row') == 1 and names.count('resolve') == 1 and names.count('back_row') == 1
    front_i, resolve_i, back_i = names.index('front_row'), names.index('resolve'), names.index('back_row')
    assert front_i < resolve_i < back_i, '先认前排、再算后排格数、再认后排'
    assert rec.calls[names.index('front_extra')][1][0] is s.front_hits, '加项由刚认出的前排命中算出'
    assert rec.calls[resolve_i][2]['extra_slots'] == 1
    assert reading.front_hits == s.front_hits
    # 三处同源:认后排、认完以后的处理拿的是同一份选档结果;后排穿戴装备和交给写状态的格数取自它。
    assert rec.calls[back_i][1][3] is s.layout \
        and rec.calls[back_i][2] == {'session': None, 'star_unread': reading.star_unread_back}
    after = next(c for c in rec.calls if c[0] == 'after_deployed')
    assert after[1][3] is s.layout and after[1][5] is s.back_slots
    assert sorted(s.worn_prefixes) == sorted(['前排', s.layout['prefix']])  # 顺序随跑法变,不锁
    assert reading.back_layout_slots == s.layout['n']


def test_read_prep_frame_skips_back_row_when_layout_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """后排格数没认出来（公式弃权、像素实测也不可判）：前排照常认，后排不认、也不采集后排穿戴装备；
    交给写状态的格数是空（没有档可交）。"""
    monkeypatch.setattr(mod, 'start_gold_probe', lambda *_a: None)
    monkeypatch.setattr(mod, 'read_phase_round', lambda *_a, **_k: (1, 1))
    monkeypatch.setattr(mod, 'read_level', lambda *_a, **_k: 3)
    monkeypatch.setattr(mod, 'resolve_back_slots', lambda *_a, **_k: {**_LAYOUT, 'n': None, 'prefix': '', 'unknown': True})
    monkeypatch.setattr(mod, 'read_game_state', lambda *_a, **_k: _receipt())
    monkeypatch.setattr(mod, 'ensure_portrait_templates', lambda _ctx: {'t': object()})
    monkeypatch.setattr(mod, 'ensure_equip_tm_templates', lambda _ctx: {'g': object()})
    monkeypatch.setattr(mod, 'ensure_equip_sift_templates', lambda _ctx: {'s': object()})
    monkeypatch.setattr(mod, 'ensure_worn_hack_templates', lambda _ctx: None)
    monkeypatch.setattr(mod, 'identify_bench_row', lambda *_a, **_k: [])
    monkeypatch.setattr(mod, 'identify_front_row', lambda *_a, **_k: [(2, Unit('万敌', star=1))])
    monkeypatch.setattr(mod, 'identify_back_row', lambda *_a, **_k: ([], None))
    monkeypatch.setattr(mod, 'front_summon_extra', lambda *_a, **_k: 0)
    worn: list = []
    monkeypatch.setattr(mod, 'read_row_equipped', lambda _ctx, _frame, _grays, prefix, _n, **_k: worn.append(prefix) or {})
    monkeypatch.setattr(mod, 'read_ore_sights', lambda *_a: [])
    monkeypatch.setattr(mod, '_row_occupied', lambda *_a: frozenset())
    monkeypatch.setattr(mod, 'read_armory_boxes', lambda *_a: [])
    monkeypatch.setattr(mod, 'write_equipped_logs', lambda _logs: None)
    monkeypatch.setattr(mod, 'after_bench_row_read', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'after_deployed_row_read', lambda *_a, **_k: None)
    monkeypatch.setattr(mod, 'is_merge_effect_window', lambda *_a, **_k: False)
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
    monkeypatch.setattr(mod, 'read_unknown_slots', lambda *_a, **_k: mod.UnknownSlotReading())
    ctx = SimpleNamespace()

    reading = mod.read_prep_frame(ctx, object(), session=None, find_area=lambda *_a: False,
                                  light=mod.PrepFrameLight(), parallel=False)

    assert reading.front_hits == [(2, Unit('万敌', star=1))] and reading.back_hits == []
    assert reading.back_layout_slots is None and worn == ['前排']
    assert reading.substate == {'node_seq': False, 'shop_cards': False}


def test_read_prep_frame_skips_occluded_reads_when_shop_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """商店开着时跳过被面板遮挡或压移的区域：不读前排/后排、前后排穿戴装备、右侧装备栏、后排格数、
    晶矿、前后排占用、节点行、光环光标、奇兽花园；只认备战席、武装箱、左侧横幅与开店阶段的数字读数。"""
    rec = _Recorder()
    receipt = _receipt()
    monkeypatch.setattr(mod, 'start_gold_probe', rec.stub('probe', object()))
    monkeypatch.setattr(mod, 'read_phase_round', rec.stub('phase', (1, 1)))
    monkeypatch.setattr(mod, 'read_level', rec.stub('level', 4))
    monkeypatch.setattr(mod, 'resolve_back_slots', rec.stub('resolve', dict(_LAYOUT)))
    monkeypatch.setattr(mod, 'read_game_state', rec.stub('game_state', receipt))
    monkeypatch.setattr(mod, 'ensure_portrait_templates', rec.stub('portraits', {'t': object()}))
    monkeypatch.setattr(mod, 'ensure_equip_tm_templates', rec.stub('equip_grays', {'g': object()}))
    monkeypatch.setattr(mod, 'identify_bench_row', rec.stub('bench_row', [(1, Unit('爻光', star=1))]))
    monkeypatch.setattr(mod, 'identify_front_row', rec.stub('front_row', []))
    monkeypatch.setattr(mod, 'identify_back_row', rec.stub('back_row', ([], None)))
    monkeypatch.setattr(mod, 'front_summon_extra', rec.stub('front_extra', 0))
    monkeypatch.setattr(mod, 'read_row_equipped', rec.stub('worn', {}))
    monkeypatch.setattr(mod, 'read_ore_sights', rec.stub('ores', []))
    monkeypatch.setattr(mod, '_row_occupied', rec.stub('occupied', frozenset({1})))
    monkeypatch.setattr(mod, 'read_armory_boxes', rec.stub('boxes', []))
    monkeypatch.setattr(mod, 'write_equipped_logs', rec.stub('write_logs'))
    monkeypatch.setattr(mod, 'after_bench_row_read', rec.stub('after_bench', BenchView()))
    monkeypatch.setattr(mod, 'after_deployed_row_read', rec.stub('after_deployed'))
    monkeypatch.setattr(mod, 'is_merge_effect_window', lambda *_a, **_k: False)
    monkeypatch.setattr(mod, 'read_front_aura_slot', rec.stub('aura', 1))
    monkeypatch.setattr(mod, 'read_owned_equips_cells', rec.stub('owned', []))
    monkeypatch.setattr(mod, 'read_node_sequence', rec.stub('node', []))
    monkeypatch.setattr(mod, 'read_rail_shop', rec.stub('rail', {'present': False}))
    monkeypatch.setattr(mod, 'read_moon_game', rec.stub('moon', None))
    monkeypatch.setattr(mod, 'read_elation_banner', rec.stub('elation', {'present': False}))
    monkeypatch.setattr(mod, 'read_chimera_banner_cv', rec.stub('chimera_cv', None))
    monkeypatch.setattr(mod, 'read_chimera_energy_text', rec.stub('chimera_text', None))
    monkeypatch.setattr(mod, 'read_unknown_slots', rec.stub('unknown', mod.UnknownSlotReading()))

    reading = mod.read_prep_frame(
        SimpleNamespace(), object(), session=None, find_area=lambda *_a: False,
        light=mod.PrepFrameLight(shop_open=True), parallel=False)

    names = [c[0] for c in rec.calls]
    for skipped in ('phase', 'level', 'resolve', 'equip_grays', 'front_row', 'front_extra',
                    'back_row', 'worn', 'ores', 'occupied', 'write_logs',
                    'after_deployed', 'aura', 'owned', 'node', 'chimera_cv',
                    'chimera_text'):
        assert skipped not in names, f'商店开着时不该调用 {skipped}'
    for kept in ('probe', 'game_state', 'portraits', 'bench_row', 'boxes',
                 'after_bench', 'rail', 'moon', 'elation'):
        assert names.count(kept) == 1, f'商店开着时仍应调用 {kept}'
    game_state_kwargs = next(c[2] for c in rec.calls if c[0] == 'game_state')
    assert game_state_kwargs['phase'] == mod.PHASE_PREP_SHOP_OPEN
    assert game_state_kwargs['screen_name'] == mod.SHOP_SCREEN_NAME
    assert reading.front_hits == [] and reading.back_hits == []
    assert reading.back_layout_slots is None
    assert reading.owned_hits is None and reading.occupied_equips is None
    assert reading.node_slots is None and reading.substate == {'node_seq': False, 'shop_cards': True}


def test_overflow_card_takes_unit_from_slot_hit(monkeypatch: pytest.MonkeyPatch) -> None:
    """「备战席已满」横幅在场时认溢出位角色：识别函数交回的是「（槽号, 角色）」对，角色取第二项；横幅不在场不认。"""
    monkeypatch.setattr(mod, '_area_rect', lambda *_a, **_k: object())
    monkeypatch.setattr(mod, 'ensure_portrait_templates', lambda _ctx: {'t': object()})
    monkeypatch.setattr(mod, 'identify_slots', lambda *_a, **_k: [(1, Unit('佩佩', star=1))])

    assert mod._read_overflow_card(SimpleNamespace(), object(), True) == '佩佩'
    assert mod._read_overflow_card(SimpleNamespace(), object(), False) == ''


# ===== 编排：主线程那一路和工作线程同时做 =====

def test_run_alongside_waits_for_threads_when_main_fails() -> None:
    """主线程那一路先出了错：也要等工作线程做完才往外抛（线程里的函数还拿着这一帧的上下文，不能扔下）。"""
    finished = threading.Event()

    def slow() -> None:
        time.sleep(0.05)
        finished.set()

    def main() -> None:
        raise ValueError('主线程出错')

    with pytest.raises(ValueError, match='主线程出错'):
        mod._run_alongside(main, (slow,), parallel=True)

    assert finished.is_set()


def test_run_alongside_raises_thread_error_after_main_done() -> None:
    """工作线程出了错：等主线程那一路做完，再把线程里的异常在调用线程里抛出来。"""
    main_done: list[int] = []

    def main() -> str:
        time.sleep(0.05)
        main_done.append(1)
        return '主线程的结果'

    def broken() -> None:
        raise KeyError('线程出错')

    with pytest.raises(KeyError, match='线程出错'):
        mod._run_alongside(main, (broken,), parallel=True)

    assert main_done == [1]


def test_run_alongside_waits_for_started_threads_when_start_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """工作线程启动到一半失败（比如系统开不出新线程）：已经启动的那个也要等它做完，主线程那一路不做，
    启动的异常照抛。"""
    finished = threading.Event()
    real_thread = threading.Thread

    def slow() -> None:
        time.sleep(0.05)
        finished.set()

    def fake_thread(*args, **kwargs):
        t = real_thread(*args, **kwargs)

        def fail() -> None:
            raise RuntimeError('开不出线程')

        if kwargs.get('name') == 'cw-prep-read-1':
            t.start = fail
        return t

    monkeypatch.setattr(mod.threading, 'Thread', fake_thread)
    main_called: list[int] = []

    def main() -> None:
        main_called.append(1)

    with pytest.raises(RuntimeError, match='开不出线程'):
        mod._run_alongside(main, (slow, lambda: None), parallel=True)

    assert finished.is_set(), '已经启动的线程要等它做完'
    assert main_called == [], '启动就失败了，主线程那一路不做'


# ===== 合成确认浮层 =====

@pytest.mark.parametrize('is_present', [True, False], ids=['浮层帧', '干净帧'])
def test_synthesis_overlay_read_on_frame(test_context: SrTestContext, is_present: bool) -> None:
    """浮层帧读出状态在场和读数（两件原料 + 产物预览 + 两个按钮的点击坐标）；干净帧 = 不在场、没有读数。"""
    equip_grays = mod.ensure_equip_tm_templates(test_context)
    if equip_grays is None:
        pytest.skip('装备模板未归档')
    screen_dir, state = (('货币战争-备战-合成确认', '合成确认浮层') if is_present
                         else ('货币战争-备战', 'deployed_2star'))
    if not test_context.has_screen(screen_dir, state):
        pytest.skip(f'存档截图缺失：screens/{screen_dir}/{state}')
    frame = test_context.load_screen(screen_dir, state)

    state_out, reading, raw = mod._read_synthesis_overlay(test_context, frame, equip_grays, False)

    assert state_out == (mod.STATE_PRESENT if is_present else mod.STATE_ABSENT)
    assert raw == state_out, '认得出的时候识别函数原样交回的状态和给出的状态相同'
    if not is_present:
        assert reading is None
        return
    assert set(reading) == {'ok_xy', 'cancel_xy', 'panel_rect', 'inputs', 'product'}
    assert len(reading['inputs']) == 2 and set(reading['product']) == {'name', 'conf', 'cx', 'cy'}


def test_synthesis_overlay_not_read_when_shop_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """商店开着时不读合成确认浮层（右侧装备栏被面板挡着）：识别函数没被调，状态给空。"""
    calls: list = []
    monkeypatch.setattr(mod, 'read_synthesis_overlay', lambda *_a, **_k: calls.append(1))

    assert mod._read_synthesis_overlay(SimpleNamespace(), object(), {'g': object()}, True) == (None, None, None)
    assert calls == []


@pytest.mark.parametrize('state', ['unpaired', 'ambiguous', 'raise'], ids=['配不成对', '有歧义', '入参缺失'])
def test_unreadable_synthesis_overlay_gives_nothing(
        monkeypatch: pytest.MonkeyPatch, state: str) -> None:
    """读不准的浮层：状态给空（不是「不在场」），拼结果时这个键不出现；读数不编。"""
    def fake(*_a, **_k):
        if state == 'raise':
            raise RuntimeError('按钮模板缺失')
        return SimpleNamespace(state=state, reading=None, candidates_detail=lambda: 'x')

    monkeypatch.setattr(mod, 'read_synthesis_overlay', fake)
    monkeypatch.setattr(mod, '_area_rect', lambda *_a, **_k: object())
    ctx = SimpleNamespace(template_loader=SimpleNamespace(get_template=lambda *_a, **_k: object()))

    assert mod._read_synthesis_overlay(ctx, object(), {'g': object()}, False) == (
        None, None, None if state == 'raise' else state)
    data = mod.prep_extras_of(_reading(synthesis_overlay_state=None), full_read=True)
    assert 'synthesis_overlay' not in data


# ===== 拼给 agent 看的结果 =====

def test_extras_keys_match_doc_and_follow_shop_state() -> None:
    """备战画面（商店关着）的键集 = 字段说明；开商店画面省掉被面板挡住的键；左侧面板两个状态都给；
    标量按键看回执的可读位：位面和轮次、连胜数这一帧没读到给 None（开商店画面没有连胜数这个键），血量读不到给 None。"""
    full = mod.prep_extras_of(_reading(), full_read=True)
    assert set(full) == set(mod.PREP_EXTRAS_DOC)
    assert full['front_line'] == [
        {'kind': 'unit', 'slot': 1, 'unit': {'char_id': '绯英', 'star': 2, 'equips': ['随便骰子'], 'uid': None, 'corner_equip': None}},
        {'kind': 'unit', 'slot': 2, 'unit': {'char_id': '星期日', 'star': 2, 'equips': [], 'uid': None, 'corner_equip': None}},
        {'kind': 'empty', 'slot': 3, 'unit': None}, {'kind': 'empty', 'slot': 4, 'unit': None}]
    assert [e['slot'] for e in full['back_line']] == list(range(1, 8))
    assert full['back_line'][6]['unit']['char_id'] == '佩佩' and full['back_line'][0]['unit']['equips'] == ['掩体生成枪']
    assert full['owned_equips'] == [{'slot': 1, 'name': '和平手枪', 'category': full['owned_equips'][0]['category'],
                                     'cx': 1740, 'cy': 210, 'inliers': 50, 'advanced': False, 'badge': '',
                                     'may_be': [],
                                     'basic_names': ['简易装备'], 'wear_only_by': [], 'wearable': True}]
    assert full['armory_boxes'] == [{'slot': 8, 'name': '特权武装箱', 'cx': 1312, 'cy': 912}]
    assert full['reward_ores'] == [{'color': 'gray', 'cx': 1316, 'cy': 284, 'r': 18}]
    assert full['bench']['slots'][1] == {'slot': 2, 'kind': 'supply_box', 'unit': None, 'item': '特权武装箱'}

    marked = mod.prep_extras_of(_reading(owned_hits=[
        ('和平手枪', (1740, 210), 50, '', ()), ('随便骰子', (1700, 300), 48, '欢愉', ()),
        ('随便骰子·特权', (1760, 400), 47, '白勾', ()), ('领航旗帜', (1845, 555), 86, '三瓣形', ()),
        ('翻飞之币', (1845, 631), 90, '', ()), ('数据拷贝仪', (1845, 707), 72, '月牙', ()),
        (cw_equipment.EQUIP_UNKNOWN, (1843, 783), 37, '月牙', ()),
        (cw_equipment.EQUIP_UNKNOWN, (1800, 860), 41, '', ('随便骰子', '随便骰子·特权'))]), full_read=True)['owned_equips']
    assert [(e['name'], e['category'], e['advanced'], e['badge'], e['basic_names'], e['wear_only_by'], e['wearable'])
            for e in marked] == [
        ('和平手枪', '简易装备', False, '', ['简易装备'], [], True),
        ('随便骰子', '进阶装备', True, '欢愉', ['进阶装备', '阿哈装备'], [], False),
        ('随便骰子·特权', '特权装备', True, '白勾', ['特权装备'], [], True),
        ('领航旗帜', '列车改件', False, '三瓣形', ['列车改件'], ['开拓银轨'], True),
        ('翻飞之币', '固有装备', False, '', ['固有装备'], ['赛飞儿'], True),
        ('数据拷贝仪', '骇客改件', False, '月牙', ['骇客改件'], ['银狼LV.999'], True),
        (cw_equipment.EQUIP_UNKNOWN, None, None, '月牙', ['骇客改件'], ['银狼LV.999'], True),
        (cw_equipment.EQUIP_UNKNOWN, None, None, '', None, [], None)], (
        'advanced 按类别算（进阶装备、特权装备），名字没认出时是 null；badge 是识别认出的角标；'
        'basic_names = 装备定义里的基础名称（这件装备的类别），认出角标时再加上角标标出的基础名称'
        '（欢愉 → 阿哈装备、三瓣形 → 列车改件、月牙 → 骇客改件；重复的只留一个），认不出名字的只有角标给的；'
        'wear_only_by / wearable 按这件装备叫得出的每个名字查穿戴规则表（装备名、类别、认出角标时的形态），'
        '登记了的限制每条都要满足：带面具的随便骰子多一条「阿哈装备 → 谁都不能穿」→ wearable False；'
        '认不出名字、只认出月牙的也按骇客改件查到限制；简易、进阶、特权装备登记了「谁都能穿」→ wearable True；'
        '什么名字都没有的 wearable 是 None（没查到，不是谁都能穿）；'
        '认不出名字的装备 category、advanced、basic_names 是 null、照样列出来')
    # 和另一件装备共用同一张图、分不出是哪一条的:名字 unknown、may_be 列出可能是哪几条;分得出的 may_be 是空列表
    assert [e['may_be'] for e in marked] == [[], [], [], [], [], [], [], ['随便骰子', '随便骰子·特权']]
    assert (full['gold'], full['phase'], full['hp'], full['streak'], full['deploy_count'], full['deploy_cap']) \
        == (73, (2, 5), 96, 4, 8, 8)
    assert full['team_size_over_cap'] is False and full['xp_progress'] == (0, 52)

    shop = mod.prep_extras_of(_reading(), full_read=False)
    assert set(shop) == set(mod.PREP_EXTRAS_DOC) - mod._SHOP_OPEN_OMIT_KEYS
    assert 'streak' not in shop, '开商店画面(开店阶段不读连胜数)没有 streak 这个键'
    assert shop['rail_shop'] == full['rail_shop'] and shop['moon_game'] == full['moon_game']
    assert shop['elation_banner'] == full['elation_banner']

    unreadable = mod.prep_extras_of(_reading(read_receipt=_receipt(streak=0, streak_on_screen=None,
                                                                   hp=None, hp_readable=False,
                                                                   deploy_count=9)),
                                    full_read=True)
    assert unreadable['streak'] is None and unreadable['hp'] is None
    assert unreadable['team_size_over_cap'] is True


@pytest.mark.parametrize('portraits_loaded', [True, False], ids=['认了角色', '头像模板没加载'])
def test_extras_board_follows_whether_rows_were_read(portraits_loaded: bool) -> None:
    """羁绊计数 = 这一帧上阵行（前排 + 后排）现算；前排空、后排有时照常算。没认角色（头像模板没加载）
    时计数和两排都是 None——和「前排读出来是空的」区分开。"""
    reading = _reading(
        portraits_loaded=portraits_loaded,
        front_hits=[], back_hits=[(1, Unit('托帕&账账', star=3))])
    data = mod.prep_extras_of(reading, full_read=True)
    if portraits_loaded:
        assert data['board'] == {'千星商会': 1, '追击': 1}
        assert all(e['kind'] == 'empty' for e in data['front_line'])
    else:
        assert data['board'] is None and data['front_line'] is None and data['back_line'] is None


def test_extras_shop_open_keys_come_from_receipt() -> None:
    """开商店画面多给的三个键取自数字类读数的回执：商店牌定长 5、概率条键是字符串、免费次数按按钮态。"""
    slots = [SimpleNamespace(kind='empty', card=None) for _ in range(5)]
    btn = SimpleNamespace(free=False, free_remaining=None)
    reading = _reading(light=mod.PrepFrameLight(shop_open=True),
                       read_receipt=_receipt(shop=slots, refresh_probs={1: 30.0, 2: 4.0}, refresh_btn=btn))
    extra = mod.shop_open_extras_of(reading)
    assert extra['shop_cards'] == [{'slot': i, 'kind': 'empty', 'card': None} for i in range(1, 6)]
    assert extra['refresh_probs'] == {'1': 30.0, '2': 4.0}
    assert extra['refresh_free_count'] == 0
    assert set(mod.SHOP_OPEN_EXTRAS_DOC) == set(extra)
    assert mod.shop_open_extras_of(_reading())['shop_cards'] is None, '商店关着读不到牌'


# ===== 装备栏三键（MCP 直调刷新原语的消费面）=====

def test_owned_keys_derived_from_one_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """同一次 read_equips_cached 派生三键：名单 + 坐标（同名两件两坐标，序 = 识别命中序）+ 逐格伴随读数。
    读数里的角标不进这三样（它只给 agent 看）；认不出名字的装备（只有角标）没有名字，
    不进名单和坐标，在逐格伴随读数里名字是空串、坐标 = 名义格心。"""
    monkeypatch.setattr(mod, 'ensure_equip_sift_templates', lambda _ctx: object())
    monkeypatch.setattr(mod, 'ensure_tool_band_templates', lambda _ctx: None)
    monkeypatch.setattr(mod, '_area_rect', lambda *_a, **_k: SimpleNamespace(x1=1620, y1=90, x2=1918, y2=710))
    reads: list = []
    cells = [
        cw_equipment.EquipCell(row=1, col=2, cx=1740, cy=210, name='量产型装甲', score=0.50, slot=4,
                               grid_cx=1843, grid_cy=247),
        cw_equipment.EquipCell(row=2, col=2, cx=1700, cy=300, name='量产型装甲', score=0.48, badge='欢愉', slot=5,
                               grid_cx=1843, grid_cy=322),
        cw_equipment.EquipCell(row=3, col=2, cx=1760, cy=350, name=cw_equipment.EQUIP_UNKNOWN, score=0.37, badge='月牙', slot=6,
                               grid_cx=1843, grid_cy=397),
        cw_equipment.EquipCell(row=4, col=2, cx=1760, cy=400, name='折叠小刀', score=0.47, slot=7,
                               grid_cx=1843, grid_cy=472),
    ]
    hits = cw_equipment._hits(cells)

    def fake_read(_ctx, _frame, _templates, _tool_templates):
        reads.append(1)
        return cells

    monkeypatch.setattr(mod, 'read_equip_cells_cached', fake_read)
    names, xy, cells_state = mod.read_owned_equips_keys(None, object())
    assert names == ['量产型装甲', '量产型装甲', '折叠小刀']
    assert xy == {'量产型装甲': [(1740, 210), (1700, 300)], '折叠小刀': [(1760, 400)]}
    assert cells_state == [
        {'slot': 4, 'name': '量产型装甲', 'cx': 1843, 'cy': 247},
        {'slot': 5, 'name': '量产型装甲', 'cx': 1843, 'cy': 322},
        {'slot': 6, 'name': '', 'cx': 1843, 'cy': 397},
        {'slot': 7, 'name': '折叠小刀', 'cx': 1843, 'cy': 472},
    ]
    assert mod.owned_names_of(hits) == names
    assert reads == [1]


@pytest.mark.parametrize('sift_ready', [True, False], ids=['画面档缺装备区', '模板库未加载'])
def test_owned_not_ready_gives_none(monkeypatch: pytest.MonkeyPatch, sift_ready: bool) -> None:
    """识别用的资源没就绪 → None（消费方按「不写保现值」处理），不读。"""
    monkeypatch.setattr(mod, 'ensure_equip_sift_templates', lambda _ctx: object() if sift_ready else None)
    monkeypatch.setattr(mod, '_area_rect', lambda *_a, **_k: None)
    calls: list = []
    monkeypatch.setattr(mod, 'read_equip_cells_cached', lambda *_a: calls.append(1))

    assert mod.read_owned_equips_keys(None, object()) is None
    assert calls == []


# ===== 真帧：并行和顺着做相同；归档帧上的期望值 =====

#: 两张真帧：佩佩帧（2-2、上限 7，后排 7 格 + 系统单位 + 满备战席）、特权箱帧（武装箱 + 奖励晶矿）。
_REAL_FRAMES: tuple[str, ...] = ('后排7槽-佩佩', 'bench_priv_box_slot8')


def _load_frame(test_context: SrTestContext, name: str) -> np.ndarray:
    if not test_context.has_screen('货币战争-备战', name):
        pytest.skip(f'存档截图缺失：screens/货币战争-备战/{name}.webp')
    return test_context.load_screen('货币战争-备战', name)


def _plain(obj):
    """读数转成能逐项比的形态：dataclass → dict，坐标点 → [x, y]（坐标点对象按身份比，两次读的不相等）。"""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return _plain(dataclasses.asdict(obj))
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [_plain(v) for v in obj]
    if hasattr(obj, 'x') and hasattr(obj, 'y') and not hasattr(obj, '__len__'):
        return [int(obj.x), int(obj.y)]
    return obj


#: (归档帧, 商店开着吗):商店展开的帧 / 普通备战帧。
_SHOP_OPEN_FRAMES: list[tuple[tuple[str, str], bool]] = [
    (('货币战争-备战-开商店', 'shop_open'), True),
    (('货币战争-备战', 'deployed_2star'), False),
]


@pytest.mark.parametrize('frame,shop_open', _SHOP_OPEN_FRAMES,
                         ids=['商店展开', '商店收起'])
def test_light_shop_open_follows_shop_screen_identity(
        test_context: SrTestContext, frame: tuple[str, str], shop_open: bool) -> None:
    """轻段的「商店开没开」= 框架认不认得出「货币战争-备战-开商店」画面(识别标志
    「收起」∧「备战阶段」全中),不是单看「收起」一块。

    期望表现:商店展开的帧 True;普通备战帧 False。"""
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')

    def judge(screen, screen_name: str) -> bool:
        return screen_utils.is_target_screen(test_context, screen, screen_name=screen_name)

    light = mod.read_prep_frame_light(test_context, test_context.load_screen(*frame),
                                      marks=False, is_screen=judge)
    assert light.shop_open is shop_open, light
    assert light.event_overlay is None, light


@pytest.mark.parametrize('name', _REAL_FRAMES, ids=['pepe', 'priv_box'])
def test_read_prep_frame_parallel_equals_serial(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """同一张帧，并行段开着和关着各读一遍，读数逐字段相同；商店关着的帧读商店牌只走快路。
    顺带锁两张帧给 agent 的结果：佩佩帧两排全槽显式数组，特权箱帧武装箱分型。"""
    import sr_od.application.currency_war.obs.cw_observation as obs_mod

    shop_calls: list = []
    real_shop = obs_mod.read_shop_cards

    def spy_shop(*args, **kwargs):
        shop_calls.append(kwargs.get('full_ocr', '〈没传〉'))
        return real_shop(*args, **kwargs)

    monkeypatch.setattr(obs_mod, 'read_shop_cards', spy_shop)
    frame = _load_frame(test_context, name)

    def find_area(screen, screen_name: str, area_name: str) -> bool:
        """按画面档直查（画面观察器给底层函数的就是这一种）。"""
        return screen_utils.find_area(test_context, screen, screen_name, area_name,
                                      crop_first=False) == FindAreaResultEnum.TRUE

    def is_screen(screen, screen_name: str) -> bool:
        """按画面档认画面（画面观察器给底层函数的就是这一种）。"""
        return screen_utils.is_target_screen(test_context, screen, screen_name=screen_name)

    light = mod.read_prep_frame_light(test_context, frame, marks=False, is_screen=is_screen)

    def read(parallel: bool) -> mod.PrepFrameReading:
        # 位面轮次的倒退保护、后排格数的未知计数是跨帧状态：两种跑法各从干净状态起。
        # 标成历史图：读数里的双帧门不睡、不截图，留证图不落盘（测试不往项目目录写文件）。
        reset_phase_round_cache()
        reset_layout_unknown_state()
        with offline_frame():
            return mod.read_prep_frame(test_context, frame, session=None, find_area=find_area,
                                       light=light, parallel=parallel)

    serial = read(False)
    parallel = read(True)

    assert _plain(parallel) == _plain(serial)
    assert parallel.light.shop_open is False
    assert shop_calls and all(c not in ('〈没传〉', None) for c in shop_calls), '商店关着也只走带整图文字识别结果的快路'
    assert parallel.light.ores_raw is not None and parallel.light.front_occupied is not None

    data = mod.prep_extras_of(parallel, full_read=True)
    if name == '后排7槽-佩佩':
        fl, bl = data['front_line'], data['back_line']
        assert [e['slot'] for e in fl] == [1, 2, 3, 4]
        assert [(e['kind'], e['unit']['char_id']) for e in fl[:3]] == [
            ('unit', '绯英'), ('unit', '星期日'), ('unit', '开拓者')]
        assert fl[3] == {'kind': 'empty', 'slot': 4, 'unit': None}
        assert [e['slot'] for e in bl] == [1, 2, 3, 4, 5, 6, 7]
        assert [(e['kind'], e['unit']['char_id']) for e in bl[:3]] == [
            ('unit', '火花'), ('unit', '真珠'), ('unit', '瓦尔特')]
        assert all(e['kind'] == 'empty' and e['unit'] is None for e in bl[3:6])
        assert bl[6]['kind'] == 'unit' and bl[6]['unit']['char_id'] == '佩佩'
    else:
        assert data['armory_boxes'] == [{'slot': 8, 'name': '特权武装箱', 'cx': 1312, 'cy': 912}]
