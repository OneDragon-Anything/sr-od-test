"""补给节点画面的观察函数与画面观察器测试(镜像 cw_screen_supply_node_observer.py)。

锁的设计约定:

- ``observe_supply_node_screen``:认一遍只做一次;选项与「剩余次数」同门一并写进状态容器;
  顶部节点条读出 (位面, 轮次) 就做一次节点条锚定,锚定和选项读没读到无关;
- 选项读缺 → 选项不上报,载荷照样交回(选项为空——画面 op 靠它走零点击结束);
- 给 agent 的结果:点卡点与选项同序等长,刷新点 = 文字中心左移固定偏移,节点条 = [位面, 轮次];
- 没有对局上下文、传图片路径读的历史图:都不写、不锚定,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_node_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from one_dragon.base.geometry.point import Point
from sr_od.application.currency_war.kernel.cw_events import SupplyOption
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_node_obs import SupplyFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_supply_node_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_supply_node_observer import (
    OPTIONS_UNREAD_REASON,
    SUPPLY_NODE_EXTRAS_DOC,
    SupplyNodeObserver,
)
from sr_od.context.frame_source import offline_frame

#: 读数样例(两列、第一列带第二行装备、剩余 1 次、备战阶段 1-5)。
_READING = SupplyFrameReading(
    options=[(SupplyOption(slot=1, char='灵砂', equip='和平手枪', extra_equips=('折叠小刀',),
                           anchor_text='灵砂'), Point(256, 550)),
             (SupplyOption(slot=2, char='万敌', equip='轮滑鞋', anchor_text='万敌'), Point(1673, 550))],
    refresh_left=1,
    refresh_point=(1415, 982),
    node_pos=(1, 5),
)
_EXTRAS = {
    'options': [
        {'slot': 1, 'char': '灵砂', 'equip': '和平手枪', 'has_diamond': False,
         'extra_equips': ['折叠小刀'], 'kind': 'char', 'anchor_text': '灵砂', 'cx': 256, 'cy': 550},
        {'slot': 2, 'char': '万敌', 'equip': '轮滑鞋', 'has_diamond': False,
         'extra_equips': [], 'kind': 'char', 'anchor_text': '万敌', 'cx': 1673, 'cy': 550}],
    'refresh_left': 1,
    'refresh_point': (1315, 982),
    'node_pos': [1, 5],
}


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _stub_chain(monkeypatch: pytest.MonkeyPatch, reading: SupplyFrameReading,
                anchor_token: str = 'advance') -> tuple[list, list, list]:
    """读法 / 锚定 / 上报三处换成记录桩,返回三个记录表(帧、锚定参数、上报载荷)。"""
    reads: list = []
    anchors: list = []
    reports: list = []
    monkeypatch.setattr(omod, 'read_supply_frame',
                        lambda ctx, screen, seqs: reads.append((screen, seqs)) or reading)
    monkeypatch.setattr(omod, 'observe_node_anchor',
                        lambda gs, pos, **kw: anchors.append((gs, pos, kw)) or anchor_token)
    monkeypatch.setattr(omod, 'report_screen_supply_node_obs',
                        lambda gs, obs: reports.append((gs, obs)))
    return reads, anchors, reports


def test_observe_reads_frame_once_anchors_and_writes_both_domains(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;节点条读出就锚定一次(位面、轮次原样传,触发画面 = 补给);
    选项写 ``supply``、剩余写 ``supply_refresh_left``;锚定交回的处置标记放进观察载体。"""
    match = _match(test_context, monkeypatch)
    reads, anchors, reports = _stub_chain(monkeypatch, _READING)

    obs = omod.observe_supply_node_screen(test_context, object(), session=match.session)
    assert len(reads) == 1 and reads[0][1] is match.gs.node_seq_by_plane.value, \
        '轮次上限取自同一个状态容器'
    assert [(a[1], a[2]['trigger_screen'], a[2]['actor']) for a in anchors] == [
        ((1, 5), '货币战争-补给', 'CwScreenSupplyNode')]
    assert all(a[0] is match.gs for a in anchors)
    assert obs.anchor_token == 'advance' and obs.options_unread is False
    assert len(reports) == 1 and reports[0][0] is match.gs, '上报一次,写进同一个状态容器'
    assert [o.char for o in reports[0][1].options] == ['灵砂', '万敌']
    assert reports[0][1].refresh_left == 1 and reports[0][1].in_node is True

    receipt = SupplyNodeObserver().observe(test_context, object(), None)

    assert len(reads) == 2, '观察器调的是同一个底层函数,一次调用只认一遍'
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['extras'] == _EXTRAS
    assert set(receipt['extras']) == set(SUPPLY_NODE_EXTRAS_DOC)


def test_options_unread_skips_report_but_anchor_still_runs(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """选项读缺、节点条读得出:锚定照做,选项不上报,状态容器的 supply 不动;
    回执「没写」带原因;载荷照样交回(选项为空),读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    _reads, anchors, reports = _stub_chain(
        monkeypatch, SupplyFrameReading(refresh_left=2, refresh_point=(1415, 982), node_pos=(2, 3)),
        anchor_token='reanchor')

    obs = omod.observe_supply_node_screen(test_context, object(), session=match.session)
    receipt = SupplyNodeObserver().observe(test_context, object(), None)

    assert len(anchors) == 2 and reports == [], '每次调用锚定一次;选项读缺从不上报'
    assert obs.options_unread is True and obs.supply.options == [] and obs.anchor_token == 'reanchor'
    assert receipt['written'] is False and receipt['reason'] == OPTIONS_UNREAD_REASON
    assert receipt['extras']['options'] is None and receipt['extras']['refresh_left'] == 2, \
        '一列都没读到是 null,不是空列表'


def test_node_bar_unread_skips_anchor(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """节点条没读到:不锚定(处置标记 None),选项照常上报。"""
    match = _match(test_context, monkeypatch)
    _reads, anchors, reports = _stub_chain(
        monkeypatch, SupplyFrameReading(options=_READING.options, refresh_left=None,
                                        refresh_point=None, node_pos=None))

    obs = omod.observe_supply_node_screen(test_context, object(), session=match.session)

    assert anchors == [] and len(reports) == 1
    assert obs.anchor_token is None
    assert reports[0][1].refresh_left is None, '「剩余次数」读缺时载荷里就是 None'


def test_without_match_context_or_on_historical_image_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不写、不锚定;读数照样有。"""
    _reads, anchors, reports = _stub_chain(monkeypatch, _READING)

    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    no_match = SupplyNodeObserver().observe(test_context, object(), None)
    _match(test_context, monkeypatch)   # 挂上对局上下文以后再按历史图读
    with offline_frame():
        historical = SupplyNodeObserver().observe(test_context, object(), None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert historical['extras'] == no_match['extras'] == _EXTRAS
    assert anchors == [] and reports == []


def test_extras_maps_four_column_shapes() -> None:
    """拼读数那一层的四种列形态(读数载体不动,只改给 agent 的那一份):

    - 孤儿列(只认出了装备、卡名行没读到;读数载体的 kind 兜底成 char):kind、char、anchor_text 都是 null;
    - 卡名行没认成角色名的列(kind 是 unknown):char 是 null;
    - 武装箱组合卡:char 照旧是空字符串(卡上没有角色,规则值);
    - 装备没读到的列:equip、extra_equips、has_diamond 都是 null。"""
    reading = SupplyFrameReading(options=[
        (SupplyOption(slot=1, char='', equip='和平手枪', has_diamond=True,
                      extra_equips=('折叠小刀',), kind='char', anchor_text=''), Point(256, 550)),
        (SupplyOption(slot=2, char='', equip='轮滑鞋', kind='unknown', anchor_text='神秘文字'),
         Point(608, 550)),
        (SupplyOption(slot=3, char='', equip='简易武装箱', kind='supply_box',
                      anchor_text='简易武装箱'), Point(960, 550)),
        (SupplyOption(slot=4, char='灵砂', equip='', has_diamond=False,
                      extra_equips=(), kind='char', anchor_text='灵砂'), Point(1312, 550)),
    ])
    obs = omod.SupplyNodeObservation(reading=reading, supply=None)
    cols = omod.supply_node_extras_of(obs)['options']
    assert (
        cols[0]['kind'] is None and cols[0]['char'] is None and cols[0]['anchor_text'] is None
    ), '孤儿列:三样都是 null(读数载体的 kind 兜底成 char,拼装层凭卡名行原文是空串认出)'
    assert (cols[0]['equip'] == '和平手枪'
            and cols[0]['extra_equips'] == ['折叠小刀']
            and cols[0]['has_diamond'] is True), '装备读到了照给'
    assert cols[1]['kind'] == 'unknown' and cols[1]['char'] is None, '卡名行没认成角色名:char 是 null'
    assert cols[2]['char'] == '', '武装箱组合卡:char 空字符串是规则值'
    assert (
        (cols[3]['equip'], cols[3]['extra_equips'], cols[3]['has_diamond']) == (None, None, None)
    ), '装备没读到:三样都是 null'
