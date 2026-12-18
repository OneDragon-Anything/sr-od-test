"""候选名单认不出标记与判函数测试(镜像 src cw_game_state.py 的 candidate_* 一族)。

锁的设计约定(规范出处 = 候选名单逐格 unknown 写入设计 §4.4):

- 裸名单域(元素是名字字符串)的认不出格写标记 ``CANDIDATE_UNKNOWN``;全仓判认不出只走
  ``candidate_is_unknown``,不直接比字符串;
- ``candidate_unknown_slots`` 按载荷形状判:裸名单看标记、商店牌看 ``ShopSlot.kind``、
  专家邀请函看羁绊是不是 None、开拓商店看条目的 kind 键;离屏(None)与不认识的形状 = 空元组;
- ``candidate_default_reject_on`` = 手动局才拦(供给槽缺席 = 假 = 不拦);
- ``candidate_replaced_known`` 判「这一帧的认不出盖掉上一帧已知的名字」:卡位固定的画面按
  格号比,自由排布(格号按读到的顺序数,不能按格号比)按「已知名字集合缩水」比;
- ``supply_unreadable_slots`` = 补给动作侧自己的判据:一列三条同时成立(卡名行认不出、
  无角色名、无装备文字)才算,武装箱组合卡和有装备文字的列都不算。
"""
from __future__ import annotations

import sr_od.application.currency_war.kernel.cw_game_state as cw_game_state
from sr_od.application.currency_war.kernel.cw_events import SupplyOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
    ExpertInvitePayload,
    ShopPayload,
    ShopSlot,
    SupplyPayload,
    candidate_default_reject_on,
    candidate_is_unknown,
    candidate_replaced_known,
    candidate_unknown_slots,
    supply_unreadable_slots,
)


def test_candidate_is_unknown_only_matches_the_marker() -> None:
    """判函数只认标记值:标记为真;游戏内名字、空串、None、非字符串都为假。"""
    assert candidate_is_unknown(CANDIDATE_UNKNOWN) is True
    assert CANDIDATE_UNKNOWN == 'unknown'
    assert candidate_is_unknown('二手市场') is False
    assert candidate_is_unknown('') is False
    assert candidate_is_unknown(None) is False
    assert candidate_is_unknown(3) is False


def test_candidate_unknown_slots_by_payload_shape() -> None:
    """三种载荷形状各按自己的判法:裸名单看标记;商店牌看槽 kind;专家邀请函看羁绊 None。"""
    assert candidate_unknown_slots(['特权阶级', CANDIDATE_UNKNOWN, '过剩经费']) == (2,)
    assert candidate_unknown_slots(['特权阶级', '二手市场']) == ()
    assert candidate_unknown_slots(None) == ()
    assert candidate_unknown_slots(42) == ()

    shop = ShopPayload(cards=[ShopSlot(kind='content'), ShopSlot(kind='unknown'),
                              ShopSlot(kind='empty')])
    assert candidate_unknown_slots(shop) == (2,)

    invite = ExpertInvitePayload(card_bonds=['欢愉', None, '记忆', None])
    assert candidate_unknown_slots(invite) == (2, 4)


def test_candidate_unknown_slots_reads_dict_kind_entries() -> None:
    """裸名单形状里带 kind 键的 dict 条目(开拓商店条目形状):kind='unknown' 算认不出。"""
    payload = [{'kind': 'content'}, {'kind': 'unknown'}, '二手市场']
    assert candidate_unknown_slots(payload) == (2,)


def test_candidate_default_reject_on_only_in_manual_match(
        monkeypatch) -> None:
    """默认拒绝只在手动局生效:供给槽读到真 = 拦,读到假或缺席 = 不拦。"""
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: True)
    assert candidate_default_reject_on() is True
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', lambda: False)
    assert candidate_default_reject_on() is False
    monkeypatch.setattr(cw_game_state, '_MATCH_IS_MANUAL_PROVIDER', None)
    assert candidate_default_reject_on() is False


def test_replaced_known_by_slot() -> None:
    """卡位固定的画面按格号比:同一格上一帧已知、这一帧认不出 = 真;上一帧也是认不出、
    或认不出的格上一帧本来就是空表越界 = 假;这一帧没有认不出的格 = 假。"""
    assert candidate_replaced_known(
        ['a', 'b', 'c'], ['a', CANDIDATE_UNKNOWN, 'c'], by_slot=True) is True
    assert candidate_replaced_known(
        ['a', CANDIDATE_UNKNOWN, 'c'], ['a', CANDIDATE_UNKNOWN, 'c'],
        by_slot=True) is False
    assert candidate_replaced_known(
        None, [CANDIDATE_UNKNOWN], by_slot=True) is False
    assert candidate_replaced_known(
        ['a'], ['a', 'b'], by_slot=True) is False
    assert candidate_replaced_known(
        ['a', 'b'], ['a', 'b'], by_slot=True) is False


def test_replaced_known_by_name_set() -> None:
    """自由排布按已知名字集合比:上一帧的已知名字里有这一帧没有的、且这一帧有认不出的格 = 真
    (格号对不上时不能按格号比);上一帧同样认不出、集合没缩水 = 假。"""
    assert candidate_replaced_known(
        ['a', 'b', 'c'], ['a', CANDIDATE_UNKNOWN], by_slot=False) is True
    assert candidate_replaced_known(
        ['a', CANDIDATE_UNKNOWN], ['a', CANDIDATE_UNKNOWN], by_slot=False) is False
    assert candidate_replaced_known(
        ['a', 'b'], ['c', CANDIDATE_UNKNOWN], by_slot=False) is True
    assert candidate_replaced_known(
        ['a'], ['a'], by_slot=False) is False


def test_supply_unreadable_slots_requires_all_three_conditions() -> None:
    """补给判法:卡名行认不出 + 无角色名 + 无装备文字,三条同时成立才算——
    什么都没读出来的列算;武装箱组合卡(类型 supply_box,角色名空是规则值)不算;
    有装备文字(含附加装备)的列不算;认出角色或类型的列不算。"""
    assert supply_unreadable_slots(None) == ()
    assert supply_unreadable_slots(SupplyPayload(options=[])) == ()
    assert supply_unreadable_slots(SupplyPayload(options=[
        SupplyOption(slot=1, char='青雀', equip='蓄能帆'),
        SupplyOption(slot=2, kind='unknown', char='', equip='', anchor_text='?'),
    ])) == (2,)
    # 武装箱组合卡:类型认得出,角色名空是规则值,不算。
    assert supply_unreadable_slots(SupplyPayload(options=[
        SupplyOption(slot=1, kind='supply_box', char='', equip=''),
    ])) == ()
    # 有装备文字的不算:主装备位或附加装备位读到字都算有内容。
    assert supply_unreadable_slots(SupplyPayload(options=[
        SupplyOption(slot=1, kind='unknown', char='', equip='蓄能帆'),
        SupplyOption(slot=2, kind='unknown', char='', equip='',
                     extra_equips=('深海防线',)),
    ])) == ()
