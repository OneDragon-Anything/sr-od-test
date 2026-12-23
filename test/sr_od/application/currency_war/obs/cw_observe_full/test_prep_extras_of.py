"""把一帧读数拼成给 agent 看的结果 ``prep_extras_of``:金币读数 ``gold``、标量键的可读位、``bench`` 的键集,
以及空值两态(读了、确实没有 → 空列表/空字符串/false;没读到 → null,规范出处 architecture.md
「画面观察器」一节「给 agent 的读数不补默认值」)。

锁的设计约定(契约正文 = ``cw_observe_full.PREP_EXTRAS_DOC``;规范出处 flow/screen-op.md
「观察事实双面同集」里的「MCP 侧零推算」与「给 agent 的读数不补默认值」):标量读得到,给这一帧读到的值;
这一帧没读到,给 None,不拿默认值、上一次的值、估出来的值、别处的值顶。金币不补 0——0 是合法的金币数,
补了 0,agent 分不出「没钱」和「没读到」。

出过的事故:备战画面上金币是 1,金币图标没找到、这一帧没读到,给 agent 的 ``gold`` 却是 0,agent 以为自己没钱。
对局状态那一侧不受影响(没读到就沿用上一次的值),这里只管给 agent 的那一份。
备战席同理:这一帧判了、九格全空,给空格;没判,或者这一帧不可信(合成特效窗内),给 None,不拿空格顶。
"""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    ShopSlot,
    Unit,
)
from sr_od.application.currency_war.kernel.cw_vocab import ShopCard
from sr_od.application.currency_war.obs import cw_equipment
from sr_od.application.currency_war.obs import cw_observe_full as mod
from sr_od.application.currency_war.obs.cw_observation import GameStateReadReceipt


@pytest.mark.parametrize(('receipt', 'expected'), [
    pytest.param(GameStateReadReceipt(), None, id='unreadable'),
    pytest.param(GameStateReadReceipt(gold=73, gold_readable=True), 73, id='readable'),
])
def test_prep_extras_of_gold_follows_readable_flag(
    receipt: GameStateReadReceipt, expected: int | None,
) -> None:
    """回执是「金币没读到」(缺省回执:gold=0、gold_readable=False)→ None;回执读到了 73 → 73。
    商店关着(full_read 真)和开着(假)两种画面给的一样。"""
    reading = mod.PrepFrameReading(light=mod.PrepFrameLight(), read_receipt=receipt)

    for full_read in (True, False):
        got = mod.prep_extras_of(reading, full_read=full_read)['gold']
        assert got == expected, f'full_read={full_read}: 期望 {expected},实际 {got}'


def test_prep_extras_of_scalars_follow_readable_flags() -> None:
    """位面和轮次、连胜数、等级按键看回执的可读位(契约 = PREP_EXTRAS_DOC 的 phase/streak/level 条):
    回执缺省(phase_readable 假、streak_on_screen 空)→ 都是 None;给了位 → 读到的值;
    level_readable 假 → level 是 None;开商店画面(full_read 假)没有 streak 这个键。"""
    unreadable = mod.PrepFrameReading(
        light=mod.PrepFrameLight(),
        read_receipt=GameStateReadReceipt(plane=2, round_num=5, level=7, level_readable=False))
    data = mod.prep_extras_of(unreadable, full_read=True)
    assert data['phase'] is None and data['streak'] is None and data['level'] is None

    readable_receipt = GameStateReadReceipt(plane=2, round_num=5, phase_readable=True,
                                            streak_on_screen=4, level=7)
    got = mod.prep_extras_of(
        mod.PrepFrameReading(light=mod.PrepFrameLight(), read_receipt=readable_receipt),
        full_read=True)
    assert got['phase'] == (2, 5) and got['streak'] == 4 and got['level'] == 7

    shop_open = mod.prep_extras_of(
        mod.PrepFrameReading(light=mod.PrepFrameLight(shop_open=True),
                             read_receipt=readable_receipt),
        full_read=False)
    assert 'streak' not in shop_open


def test_prep_extras_of_bench_has_no_capacity() -> None:
    """给 agent 的 ``bench`` 里只有 ``slots`` 一个键,没有 ``capacity``(容量不在备战画面的识别范围里);
    格子照给。要知道备战席有几格,数 ``bench.slots`` 的长度。"""
    bv = BenchView(slots=[BenchSlot(kind='unit', unit=Unit('爻光', star=1)),
                          BenchSlot(kind='supply_box', item='特权武装箱')]
                   + [BenchSlot(kind='empty')] * 7, capacity=9)
    reading = mod.PrepFrameReading(light=mod.PrepFrameLight(),
                                   read_receipt=GameStateReadReceipt(), bench_view=bv)
    data = mod.prep_extras_of(reading, full_read=True)
    assert set(data['bench']) == {'slots'}, f'bench 只该有 slots,实际 {set(data["bench"])}'
    assert len(data['bench']['slots']) == 9
    assert data['bench']['slots'][0] == {'slot': 1, 'kind': 'unit',
                                         'unit': {'char_id': '爻光', 'star': 1, 'equips': [], 'uid': None, 'corner_equip': None},
                                         'item': None}
    assert data['bench']['slots'][1] == {'slot': 2, 'kind': 'supply_box', 'unit': None,
                                         'item': '特权武装箱'}


def test_prep_extras_of_star_follows_unread_sets() -> None:
    """没数到星的格子(集合里的格子号)和认不出是谁的格子,``unit.star`` 是 None;
    集合为空时是原来的星级;备战席同理(契约 = PREP_EXTRAS_DOC 的 front_line/back_line/bench 条)。"""

    def _reading(front_unread: frozenset[int] = frozenset(),
                 bench_unread: frozenset[int] = frozenset(),
                 front_unknown: frozenset[int] = frozenset()) -> mod.PrepFrameReading:
        return mod.PrepFrameReading(
            light=mod.PrepFrameLight(), read_receipt=GameStateReadReceipt(),
            portraits_loaded=True,
            front_hits=[(1, Unit('绯英', star=2)), (2, Unit('星期日', star=3))],
            bench_view=BenchView(slots=[BenchSlot(kind='unit', unit=Unit('爻光', star=1))]
                                 + [BenchSlot(kind='empty')] * 8, capacity=9),
            front_unknown=front_unknown,
            star_unread_front=front_unread, star_unread_bench=bench_unread)

    got = mod.prep_extras_of(_reading(front_unread=frozenset({1})), full_read=True)
    assert got['front_line'][0]['unit']['star'] is None, '没数到星的格子星级是 None'
    assert got['front_line'][1]['unit']['star'] == 3, '数到星的格子是原来的星级'

    clean = mod.prep_extras_of(_reading(), full_read=True)
    assert clean['front_line'][0]['unit']['star'] == 2

    unknown = mod.prep_extras_of(_reading(front_unknown=frozenset({3})), full_read=True)
    assert unknown['front_line'][2]['kind'] == 'unknown'
    assert unknown['front_line'][2]['unit']['star'] is None, '认不出是谁的格子星级也是 None'

    bench = mod.prep_extras_of(_reading(bench_unread=frozenset({1})), full_read=True)
    assert bench['bench']['slots'][0]['unit']['star'] is None
    bench_clean = mod.prep_extras_of(_reading(), full_read=True)
    assert bench_clean['bench']['slots'][0]['unit']['star'] == 1


def test_prep_extras_of_corner_equip_follows_this_frame_reading() -> None:
    """上阵行的 ``corner_equip`` 只给这一帧左上角读到的:认出的槽给名字、``equips`` 只剩
    卡片下面装备位里的装备;没认出的槽是 null,不拿对局状态里记着的值补;备战席恒 null
    (契约 = PREP_EXTRAS_DOC 的 front_line/back_line/bench 条)。
    board 的输入带上左上角件:左上角带欢愉卡带的银狼LV.999(出身已有「欢愉」),欢愉计 2。"""
    reading = mod.PrepFrameReading(
        light=mod.PrepFrameLight(), read_receipt=GameStateReadReceipt(),
        portraits_loaded=True,
        front_hits=[(3, Unit('银狼LV.999', star=1)), (4, Unit('绯英', star=2))],
        occupied_equips={('front', 3): ['随便骰子']},
        corner_equips={('front', 3): '数据拷贝仪'},
        back_layout_slots=6,
        bench_view=BenchView(slots=[BenchSlot(kind='unit', unit=Unit('爻光', star=1))]
                             + [BenchSlot(kind='empty')] * 8, capacity=9))
    data = mod.prep_extras_of(reading, full_read=True)
    unit3 = data['front_line'][2]['unit']
    assert unit3['corner_equip'] == '数据拷贝仪', '认出的槽给名字'
    assert unit3['equips'] == ['随便骰子'], 'equips 只剩卡下装备位里的装备,左上角件不混进来'
    assert data['front_line'][3]['unit']['corner_equip'] is None, '没认出的槽是 null'
    assert data['bench']['slots'][0]['unit']['corner_equip'] is None, '备战席恒 null'

    bond = mod.prep_extras_of(replace(
        reading, front_hits=[(3, Unit('银狼LV.999', star=1))],
        occupied_equips=None, corner_equips={('front', 3): '欢愉卡带'}), full_read=True)
    assert bond['board']['欢愉'] == 2, 'board 的输入带上左上角件:自身 1 + 卡带 1'


def test_prep_extras_of_shop_cards_cost_follows_badges() -> None:
    """商店牌只给徽章读数:cost = 回执 ``shop_badges`` 里那一槽的数(徽章没读到是 None);
    affordable = 回执 ``shop_affordable`` 里那一槽的买不买得起(没给时是 None);
    star、cost_source 两个键不返回(画面上没有这两样);
    回执没给 ``shop_badges``(这一帧没读商店牌)时每张牌的费用都是 None。"""

    def _card(slot: int, name: str, card_type: str = 'character') -> ShopCard:
        return ShopCard(x=100 * slot, slot=slot, faction='云上五骁', name=name,
                        cost=9, star=2, cost_source='roster', card_type=card_type)

    receipt = GameStateReadReceipt(
        shop=[ShopSlot(kind='content', card=_card(1, '景元')),
              ShopSlot(kind='content', card=_card(2, '刃')),
              ShopSlot(kind='content', card=_card(3, '?')),
              ShopSlot(kind='content', card=_card(5, '折叠小刀', card_type='aha_equip'))],
        shop_badges={1: 3, 2: None, 3: 9, 5: 4},
        shop_affordable={1: True, 2: False, 3: None, 5: False})
    reading = mod.PrepFrameReading(light=mod.PrepFrameLight(shop_open=True),
                                   read_receipt=receipt)
    data = mod.shop_open_extras_of(reading)['shop_cards']

    assert [c['card']['cost'] for c in data] == [3, None, 9, 4], '费用 = 各槽徽章读数'
    assert [c['card']['affordable'] for c in data] == [True, False, None, False], \
        '买不买得起 = 各槽回执值'
    for c in data:
        assert set(c['card']) == {'slot', 'cx', 'faction', 'name', 'cost',
                                  'affordable', 'trial', 'card_type'}, \
            'star、cost_source 两个键不返回;affordable 在键集里'

    no_badges = mod.shop_open_extras_of(mod.PrepFrameReading(
        light=mod.PrepFrameLight(shop_open=True),
        read_receipt=GameStateReadReceipt(shop=receipt.shop)))['shop_cards']
    assert [c['card']['cost'] for c in no_badges] == [None, None, None, None], \
        '没给 shop_badges(这一帧没读商店牌)时费用都是 None'
    assert [c['card']['affordable'] for c in no_badges] == [None, None, None, None], \
        '没给 shop_affordable 时买不买得起都是 None'


@pytest.mark.parametrize(('bench_view', 'all_empty', 'expected'), [
    pytest.param(None, BenchView(slots=[BenchSlot(kind='empty')] * 9), ['empty'] * 9,
                 id='判了全空'),
    pytest.param(None, None, None, id='没判'),
    pytest.param(BenchView(), None, None, id='零格的空视图'),
])
def test_prep_extras_of_bench_all_empty_only_when_judged(
        bench_view: BenchView | None, all_empty: BenchView | None,
        expected: list[str] | None) -> None:
    """给 agent 的 ``bench``:判了、逐格都是空 → 空格列表;没判 → None;手工造的零格空视图不当读数。
    商店关着(full_read 真)和开着(假)两种拼法给的一样。"""
    reading = mod.PrepFrameReading(
        light=mod.PrepFrameLight(), read_receipt=GameStateReadReceipt(),
        portraits_loaded=True, bench_view=bench_view, bench_all_empty=all_empty)
    for full_read in (True, False):
        data = mod.prep_extras_of(reading, full_read=full_read)['bench']
        assert (None if data is None else [s['kind'] for s in data['slots']]) == expected


# ===== 空值两态:读了、确实没有 → 空值;没读到 → null(契约 = PREP_EXTRAS_DOC / SHOP_OPEN_EXTRAS_DOC 各键条) =====

def test_prep_extras_of_equips_null_when_unread() -> None:
    """上阵行的 ``equips``:装备没读(``occupied_equips`` 是 None,装备模板未加载)是 null;
    读到了、没穿装备是 []。同一份读数载体,读数对象本身一个不动。"""
    reading = mod.PrepFrameReading(
        light=mod.PrepFrameLight(), read_receipt=GameStateReadReceipt(),
        portraits_loaded=True,
        front_hits=[(1, Unit('绯英', star=2))], back_hits=[], back_layout_slots=6)
    data = mod.prep_extras_of(reading, full_read=True)
    assert data['front_line'][0]['unit']['equips'] is None, '装备没读是 null'
    assert reading.occupied_equips is None, '读数载体不动'

    worn = replace(reading, occupied_equips={})
    assert mod.prep_extras_of(worn, full_read=True)['front_line'][0]['unit']['equips'] == [], \
        '读到了、没穿装备是 []'
    equipped = replace(reading, occupied_equips={('front', 1): ['随便骰子']})
    assert mod.prep_extras_of(equipped, full_read=True)['front_line'][0]['unit']['equips'] == ['随便骰子']


def test_prep_extras_of_owned_element_nulls_when_name_unrecognized() -> None:
    """``owned_equips`` 元素:名字没认出时 category、advanced 是 null,名字没认出、角标也没有时
    basic_names 是 null;认出的装备照给。badge 的空字符串照旧:这件装备真没有角标。"""
    reading = mod.PrepFrameReading(
        light=mod.PrepFrameLight(), read_receipt=GameStateReadReceipt(),
        owned_hits=[(cw_equipment.EQUIP_UNKNOWN, (1740, 210), 50, '', ()),
                    ('和平手枪', (1800, 300), 48, '', ())])
    got = mod.prep_extras_of(reading, full_read=True)['owned_equips']
    assert (got[0]['category'], got[0]['advanced'], got[0]['basic_names']) == (None, None, None), \
        '名字没认出(角标也没有):三样都是 null'
    assert got[1]['category'] == '简易装备' and got[1]['advanced'] is False, '认出的装备照给'


def test_prep_extras_of_reverse_empty_lists() -> None:
    """反向三处:装备栏、晶矿、武装箱「一个都没有」给空列表,不给 null。
    被挡的帧上空清单不算数,给 null;武装箱跟着备战席视图走,视图不在(这一排没读成、
    一格都没占着,两种分不开)也是 null。"""
    def _reading(**kw) -> mod.PrepFrameReading:
        fields = dict(light=mod.PrepFrameLight(), read_receipt=GameStateReadReceipt(),
                      owned_hits=[],
                      bench_view=BenchView(slots=[BenchSlot(kind='empty')] * 9))
        fields.update(kw)
        return mod.PrepFrameReading(**fields)

    clean = mod.prep_extras_of(_reading(), full_read=True)
    assert clean['owned_equips'] == [] and clean['reward_ores'] == [] and clean['armory_boxes'] == []

    blocked = mod.prep_extras_of(_reading(prep_block='upper:货币战争-角色详情', bench_view=None),
                                 full_read=True)
    assert blocked['owned_equips'] is None and blocked['reward_ores'] is None, '被挡的帧上空清单不算数'
    assert blocked['armory_boxes'] is None, '被挡的帧备战席没判,视图不在'

    no_bench = mod.prep_extras_of(_reading(bench_view=None), full_read=True)
    assert no_bench['armory_boxes'] is None, '视图不在:没读成或一格都没占着,分不开,给 null'
    assert no_bench['owned_equips'] == [] and no_bench['reward_ores'] == []

    found = mod.prep_extras_of(
        _reading(armory_boxes=[(8, SimpleNamespace(x=1312, y=912), '特权武装箱')],
                 light=mod.PrepFrameLight(ores_raw=[('gray', SimpleNamespace(x=1316, y=284), 18)])),
        full_read=True)
    assert found['armory_boxes'] == [{'slot': 8, 'name': '特权武装箱', 'cx': 1312, 'cy': 912}]
    assert found['reward_ores'] == [{'color': 'gray', 'cx': 1316, 'cy': 284, 'r': 18}]


def test_prep_extras_of_blocked_frame_gives_null_for_misses() -> None:
    """被挡的帧(prep_block 非空):横幅没找到、面板没匹配到的「在不在」量是 null;找到了的照给。
    干净帧上没找到就是 false。读数载体上的对象不动(写对局状态那一步读的是同一个)。"""
    miss = {'present': False, 'cx': None, 'cy': None}
    hit = {'present': True, 'cx': 400, 'cy': 372}
    reading = mod.PrepFrameReading(
        light=mod.PrepFrameLight(), read_receipt=GameStateReadReceipt(),
        bench_overflow=False, rail_shop=miss, moon_game=miss, elation_banner=hit,
        chimera_garden={'present': False, 'layout': 'known', 'capacity': 4},
        prep_block='upper:货币战争-角色详情')
    data = mod.prep_extras_of(reading, full_read=True)
    assert data['bench_overflow'] is None, '被挡的帧没找到横幅是 null'
    assert data['rail_shop']['present'] is None and data['moon_game']['present'] is None
    assert data['chimera_garden']['present'] is None
    assert data['elation_banner']['present'] is True, '找到了的照给'
    assert reading.rail_shop['present'] is False, '读数载体上的对象不动'

    clean = mod.prep_extras_of(replace(reading, prep_block=None), full_read=True)
    assert clean['bench_overflow'] is False and clean['rail_shop']['present'] is False, \
        '干净帧上没找到就是 false'
    full_hit = mod.prep_extras_of(replace(reading, bench_overflow=True), full_read=True)
    assert full_hit['bench_overflow'] is True, '被挡的帧上找到了的照给'


def test_prep_extras_of_shop_card_name_null_when_unread() -> None:
    """商店牌的名字:阿哈装备卡、特殊效果卡的名字没读到(空串)是 null;faction 空串是规则值
    (装备无阵营),不动。"""
    reading = mod.PrepFrameReading(
        light=mod.PrepFrameLight(shop_open=True),
        read_receipt=GameStateReadReceipt(shop=[ShopSlot(kind='content', card=ShopCard(
            x=100, slot=1, faction='', name='', cost=9, star=2, cost_source='roster',
            card_type='aha_equip'))]))
    got = mod.shop_open_extras_of(reading)['shop_cards'][0]['card']
    assert got['name'] is None, '名字没读到(空串)是 null'
    assert got['faction'] == ''
