"""货币战争 备战-武装箱选择画面的读法测试(文件镜像 src cw_box_pick_obs.py)。

锁的设计约定:

- 四张卡按建档卡区对位逐格读:每条文字归给中心离它最近的装备卡区,格号恒等于画面物理卡位
  (整格没读到字的卡位不再让后面的卡顶上来);
- 一个卡区分到几条文字时逐条归一取第一条过得去的,拼起来才过得去的算拼出来的名字,仍不中算认不出;
- 读到的卡名逐格归一成装备注册表(EQUIPMENT_ROSTER)里的规范名,每格一个结果:名单里的名字读错
  一个字照常归回原名;名单外的名字那一格认不出,其它格照写——一格失败不再连坐整份名单;
- 重复名合法(同装备多张),多格归到同一个名字不做同名冲突降级;
- 整格没读到字的卡位认不出、点击点的横向取卡区中心(读到字的格取文字中心);
- 画面档缺卡名行或装备卡区(配置问题)= 没有格可对位,读数为空。

真帧上的文字识别每张图只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from one_dragon.utils.str_utils import find_by_lcs
from sr_od.application.currency_war.kernel.cw_game_state import CANDIDATE_UNKNOWN
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SLOT_APPROX,
    SLOT_EXACT,
    SLOT_UNKNOWN,
)
from sr_od.application.currency_war.obs import cw_box_pick_obs as obs_mod
from sr_od.application.currency_war.obs.cw_box_pick_obs import (
    BOX_PICK_SCREEN,
    BoxPickFrameReading,
    EQUIP_ROSTER_LIST,
    read_box_pick_frame,
    read_box_slots,
    resolve_box_equip_name,
    standardize_equip_name,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext

_READINGS: dict[str, BoxPickFrameReading] = {}


def _reading(test_context: SrTestContext, state: str) -> BoxPickFrameReading:
    """加载武装箱选择某张存档图、认一遍(模块级缓存共用,识别每张图只跑一次);缺图 skip。"""
    if state not in _READINGS:
        if not test_context.has_screen(BOX_PICK_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{BOX_PICK_SCREEN}/{state}.webp')
        _READINGS[state] = read_box_pick_frame(
            test_context, test_context.load_screen(BOX_PICK_SCREEN, state))
    return _READINGS[state]


def _names_match(truth: list[str], read: list[str]) -> bool:
    """读到的名字和游戏里的真名逐个对(按位置),每个都要像。"""
    return len(truth) == len(read) and all(
        find_by_lcs(t, r, percent=0.8) for t, r in zip(truth, read, strict=True))


def _ocr_hit(text: str, x: int, y: int = 337) -> SimpleNamespace:
    """一条识别结果桩(读数只取 ``data`` 和 ``center.x``)。"""
    return SimpleNamespace(data=text, center=SimpleNamespace(x=x, y=y))


def test_archive_frames_read_four_slots_by_area(
        test_context: SrTestContext) -> None:
    """三张归档帧(进阶箱/阿哈箱/特权箱):四张卡按卡区对位逐格读出来,格号恒等于物理卡位;
    归档帧上四卡读得一字不差,逐格归一全部精确命中,没有一格认不出;
    点击点横向 = 文字中心,落在各自卡区附近;不缺档、不算没读到。"""
    adv = _reading(test_context, 'adv_choice')
    assert [(r.canon, r.tier) for r in adv.resolved] == [
        ('行星钻地弹', SLOT_EXACT), ('生命之环', SLOT_EXACT),
        ('电磁弹射器', SLOT_EXACT), ('很硬的甲', SLOT_EXACT)]
    assert _names_match(['行星钻地弹', '生命之环', '电磁弹射器', '很硬的甲'],
                        [r.raw for r in adv.resolved])
    assert all(abs(x - cx) < 60
               for x, cx in zip(adv.click_x, (591, 883, 1173, 1462), strict=True)), \
        '读到字的格点击点横向 = 文字中心,落在各自卡区附近'
    assert adv.cards_unread is False and adv.areas_missing is False
    assert adv.unknown_slots == ()

    aha = _reading(test_context, 'aha_choice')
    assert [(r.canon, r.tier) for r in aha.resolved] == [
        ('幸运星', SLOT_EXACT), ('量产型装甲', SLOT_EXACT),
        ('以太钻头', SLOT_EXACT), ('光能电池', SLOT_EXACT)]

    priv = _reading(test_context, 'priv_choice')
    assert [(r.canon, r.tier) for r in priv.resolved] == [
        ('胜利之旗·特权', SLOT_EXACT), ('电磁弹射器·特权', SLOT_EXACT),
        ('痛觉阻断芯片·特权', SLOT_EXACT), ('永动机·特权', SLOT_EXACT)]


def test_nine_char_privileged_name_survives_read_gate(
        test_context: SrTestContext) -> None:
    """读数闸上限由注册表最长名派生:9 字特权名「痛觉阻断芯片·特权」真读得到、没被静默丢弃
    (手抄上限会把四选一缩成三选一,策略在残缺候选集上照常选卡)。"""
    priv = _reading(test_context, 'priv_choice')
    assert '痛觉阻断芯片·特权' in [r.canon for r in priv.resolved]
    assert len(priv.resolved) == 4, '四个卡位都要有读数,不能被读数闸丢掉'


def test_resolve_box_equip_name_tiers() -> None:
    """一条装备卡名过归一门的逐格结果:注册表里的名字原样通过(exact);归一吃不掉的错字走
    相似门归回原名(approx);名单外的名字、空读认不出,不猜。"""
    r = resolve_box_equip_name('电磁弹射器')
    assert (r.canon, r.tier, r.raw) == ('电磁弹射器', SLOT_EXACT, '电磁弹射器')
    r = resolve_box_equip_name('行星钻地但')
    assert (r.canon, r.tier) == ('行星钻地弹', SLOT_EXACT), '归一第一段吃掉错字 = 精确命中'
    assert '电磁弹射器' in EQUIP_ROSTER_LIST
    for text in ('完全不存在的装备', ''):
        r = resolve_box_equip_name(text)
        assert (r.canon, r.tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)
        assert r.raw == text


def test_standardize_two_stages_as_they_really_behave() -> None:
    """归一两段的真实分工(锁现状,不是锁理想):
    第一段(注册表分层归一)自己就能吃掉多数误读——错一字 / 缺尾字都归回原名,到不了第二段;
    第二段(LCS 相似,阈值 0.75)只兜第一段归不回的:三字名错一字 2/3 = 0.67 不过阈 → 失败 ''
    (不猜)。"""
    assert standardize_equip_name('电磁弹射器') == '电磁弹射器'
    assert standardize_equip_name('电滋弹射器') == '电磁弹射器'      # 第一段吃掉错字
    assert standardize_equip_name('永动几') == ''                  # 第二段:三字名错一字不过阈
    assert standardize_equip_name('完全不存在的装备') == ''


def test_duplicate_names_stay_known_no_conflict_demote(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """重复名合法(同一件装备出多张):两格归到同一个名字各自照写,不做同名冲突降级
    (武装箱和互斥屏不同,两张同名卡都是真的)。"""
    monkeypatch.setattr(obs_mod, '_ocr', lambda ctx, screen, rect: [
        _ocr_hit('电磁弹射器', 591), _ocr_hit('电磁弹射器', 1173)])

    slots = read_box_slots(test_context, object())

    assert (slots[0][0].canon, slots[0][0].tier) == ('电磁弹射器', SLOT_EXACT)
    assert (slots[2][0].canon, slots[2][0].tier) == ('电磁弹射器', SLOT_EXACT), \
        '同名两格各自照写,重复名合法不降级(互斥屏的同名冲突降级不适用于本画面)'


def test_read_box_slots_places_texts_by_area_and_falls_back_to_area_center(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """按卡区对位(打桩文字识别):每条文字归给中心离它最近的卡区;整格没读到字的卡位
    认不出、原文空串,点击点横向取卡区中心;读到字的格取第一条文字的中心。"""
    monkeypatch.setattr(obs_mod, '_ocr', lambda ctx, screen, rect: [
        _ocr_hit('行星钻地弹', 591), _ocr_hit('很硬的甲', 1462)])

    slots = read_box_slots(test_context, object())

    assert len(slots) == 4
    (r1, x1), (r2, x2), (r3, x3), (r4, x4) = slots
    assert (r1.canon, r1.tier) == ('行星钻地弹', SLOT_EXACT) and x1 == 591
    assert (r2.canon, r2.tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN) and r2.raw == ''
    assert (r3.canon, r3.tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN) and r3.raw == ''
    assert x2 == 883 and x3 == 1173, '整格没读到字的卡位,点击点横向取卡区中心'
    assert (r4.canon, r4.tier) == ('很硬的甲', SLOT_EXACT) and x4 == 1462


def test_read_box_slots_joins_split_texts_and_takes_first_passing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一个卡区分到几条文字(卡面徽章常被读成两截):逐条都过不去、拼起来过得去 = 拼出来的名字;
    逐条都过得去 = 取第一条;点击点横向 = 第一条文字的中心。"""
    monkeypatch.setattr(obs_mod, '_ocr', lambda ctx, screen, rect: [
        _ocr_hit('行星钻', 583), _ocr_hit('地弹', 599)])

    slots = read_box_slots(test_context, object())
    (r1, x1), (_r2, x2), (_r3, x3), (_r4, x4) = slots
    assert (r1.canon, r1.tier, r1.raw) == ('行星钻地弹', SLOT_EXACT, '行星钻地弹') and x1 == 583, \
        '「行星钻」「地弹」单独都过不去,拼起来才命中;点击点取第一条的中心'
    assert x2 == 883 and x3 == 1173 and x4 == 1463, '其余三格没分到文字,点击点取卡区中心'

    monkeypatch.setattr(obs_mod, '_ocr', lambda ctx, screen, rect: [
        _ocr_hit('生命之环', 583), _ocr_hit('电磁弹射器', 599)])
    (r1, x1), (_r2, _x2), (_r3, _x3), (_r4, _x4) = read_box_slots(
        test_context, object())
    assert (r1.canon, r1.tier) == ('生命之环', SLOT_EXACT) and x1 == 583, \
        '两条文字都各自命中名单,取第一条'


def test_all_slots_unread_writes_all_unknown_with_area_center_click_x(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡名都没读到(变体字型 / 动画帧):画面已认出,卡就一定在——四个卡位全部认不出、
    原文空串,点击点横向取各自卡区中心;cards_unread 为真。"""
    monkeypatch.setattr(obs_mod, '_ocr', lambda ctx, screen, rect: [])

    reading = read_box_pick_frame(test_context, object())

    assert [(r.canon, r.tier, r.raw) for r in reading.resolved] == [
        (CANDIDATE_UNKNOWN, SLOT_UNKNOWN, '')] * 4
    assert reading.click_x == [592, 883, 1173, 1463], '整格没读到字,横向取卡区中心'
    assert reading.cards_unread is True and reading.areas_missing is False
    assert reading.unknown_slots == (1, 2, 3, 4)


def test_missing_areas_reads_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """画面档缺装备卡区(配置问题):没有格可对位,读数为空(areas_missing),
    调用方按缺档处理不写名单。"""
    monkeypatch.setattr(obs_mod, '_area_rect',
                        lambda ctx, name, screen_name=None: None)

    reading = read_box_pick_frame(test_context, object())

    assert reading.resolved == [] and reading.click_x == []
    assert reading.areas_missing is True and reading.cards_unread is False
