"""货币战争 星徽秘典弹窗画面的读法测试(文件镜像 src cw_bookcard_obs.py)。

锁的设计约定:

- 四张卡按建档卡区对位逐格读:每条「X星徽」去后缀的文字按中心归给最近的星徽卡区,
  格号恒等于画面物理卡位(整格没读到字的卡位不再让后面的卡顶上来);
- 一个卡区分到几条文字时逐条归一取第一条过得去的,拼起来才过得去的算拼出来的名字,仍不中算认不出;
- 读到的卡名逐格归一成羁绊注册表(trait_by_name)里的规范名,每格一个结果:名单里的名字读错
  一个字照常归回原名;名单外的名字那一格认不出,其它格照写——一格失败不再连坐整份名单;
- 四选一是互斥屏,多格归到同一个名字按同名冲突降级(靠相似命中的降,都精确命中的一起降);
- 整格没读到字的卡位认不出、点击点的横向取卡区中心(读到字的格取文字中心);
- 「星徽卡-N」区没建档(配置问题)= 没有格可对位,读数为空。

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
from sr_od.application.currency_war.obs import cw_bookcard_obs as obs_mod
from sr_od.application.currency_war.obs.cw_bookcard_obs import (
    BOOKCARD_SCREEN,
    BookcardFrameReading,
    read_bookcard_frame,
    read_bookcard_slots,
    resolve_faction_name,
    standardize_faction,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext

_FRAME_READING: BookcardFrameReading | None = None


def _require_reading(test_context: SrTestContext) -> BookcardFrameReading:
    """加载秘典弹窗存档图、认一遍;读数模块级缓存共用;缺图 skip。"""
    global _FRAME_READING
    if _FRAME_READING is not None:
        return _FRAME_READING
    if not test_context.has_screen(BOOKCARD_SCREEN, '四选一'):
        pytest.skip(f'存档截图缺失:screens/{BOOKCARD_SCREEN}/四选一.webp')
    _FRAME_READING = read_bookcard_frame(
        test_context, test_context.load_screen(BOOKCARD_SCREEN, '四选一'))
    return _FRAME_READING


def _names_match(truth: list[str], read: list[str]) -> bool:
    """读到的名字和游戏里的真名逐个对(按位置),每个都要像。"""
    return len(truth) == len(read) and all(
        find_by_lcs(t, r, percent=0.8) for t, r in zip(truth, read, strict=True))


def test_archive_frame_reads_four_slots_by_area(
        test_context: SrTestContext) -> None:
    """归档帧:四张卡按卡区对位逐格读出来,格号恒等于物理卡位;归档帧上四卡读得一字不差,
    逐格归一全部精确命中,没有一格认不出;点击点横向 = 文字中心,落在各自卡区附近;
    不缺档、不算没读到。"""
    reading = _require_reading(test_context)

    assert _names_match(['仙舟舰队', '持续伤害', '梦境交织', '能量'],
                        [r.raw for r in reading.resolved])
    assert [(r.canon, r.tier) for r in reading.resolved] == [
        ('仙舟舰队', SLOT_EXACT), ('持续伤害', SLOT_EXACT),
        ('梦境交织', SLOT_EXACT), ('能量', SLOT_EXACT)]
    assert all(abs(x - cx) < 60
               for x, cx in zip(reading.click_x, (592, 883, 1173, 1463), strict=True)), \
        '读到字的格点击点横向 = 文字中心,落在各自卡区附近'
    assert reading.cards_unread is False and reading.areas_missing is False
    assert reading.unknown_slots == ()


def test_standardize_two_stage_conversion() -> None:
    """归一两段转换:名单里的名字原样通过;空白剥离后精确命中;读错一个字走相似门
    (四字名缺一字 3/4 = 0.75 恰过阈 → 归回原名,禁野值);名单外的名字、空读都是失败 '',不猜。"""
    assert standardize_faction('仙舟舰队') == '仙舟舰队'
    assert standardize_faction(' 仙舟舰队 ') == '仙舟舰队'
    assert standardize_faction('仙舟舰') == '仙舟舰队'
    assert standardize_faction('完全不存在的阵营') == ''
    assert standardize_faction('') == ''


def test_standardize_lcs_gate_hits_and_rejects() -> None:
    """相似门(第二段)在真实注册表上的两头:四字名缺一字 3/4 = 0.75 恰过阈 → 归回原名;
    「X击」对「连击」「追击」各 1/2 同分且不过阈 → 失败 ''(禁野值、禁取最高分)。
    歧义拒判(过阈但同分)的语义本身由 lcs_resolve_strict 自己的测试锁(test_cw_obs_core)。"""
    assert standardize_faction('仙舟舰') == '仙舟舰队'
    assert standardize_faction('梦境交') == '梦境交织'
    assert standardize_faction('X击') == ''


def test_resolve_faction_name_tiers() -> None:
    """一条阵营名过归一门的逐格结果:名单里的名字原样通过(exact);读错一个字归回原名(approx);
    名单外的名字认不出,原文留原样,不猜。"""
    r = resolve_faction_name('仙舟舰队')
    assert (r.canon, r.tier, r.raw) == ('仙舟舰队', SLOT_EXACT, '仙舟舰队')
    r = resolve_faction_name('仙舟舰')
    assert (r.canon, r.tier) == ('仙舟舰队', SLOT_APPROX)
    r = resolve_faction_name('完全不存在的阵营')
    assert (r.canon, r.tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)
    assert r.raw == '完全不存在的阵营'


def test_duplicate_conflict_demotes_to_unknown(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """同名冲突(互斥屏,四张卡互不相同):第 1 格精确命中、第 3 格读错归到同一个名字——
    精确命中的留一格,相似命中的降成认不出;两格都精确命中同一个名字时(原文一模一样)
    分不出谁读错,一起降。"""
    monkeypatch.setattr(obs_mod, 'read_card_factions',
                        lambda ctx, screen: [('仙舟舰队', 592), ('仙舟舰', 1173)])

    reading = read_bookcard_frame(test_context, object())

    assert (reading.resolved[0].canon, reading.resolved[0].tier) == ('仙舟舰队', SLOT_EXACT)
    assert (reading.resolved[2].canon, reading.resolved[2].tier) == \
        (CANDIDATE_UNKNOWN, SLOT_UNKNOWN), '相似命中降成认不出'
    assert reading.resolved[2].raw == '仙舟舰'

    monkeypatch.setattr(obs_mod, 'read_card_factions',
                        lambda ctx, screen: [('仙舟舰队', 592), ('仙舟舰队', 1173)])
    reading2 = read_bookcard_frame(test_context, object())
    assert (reading2.resolved[0].canon, reading2.resolved[2].canon) == \
        (CANDIDATE_UNKNOWN, CANDIDATE_UNKNOWN), \
        '两格都精确命中同一个名字,分不出谁读错,一起降'


def test_read_bookcard_slots_places_texts_by_area_and_falls_back_to_area_center(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """按卡区对位(打桩全屏 OCR):每条文字归给中心离它最近的卡区;整格没读到字的卡位
    认不出、原文空串,点击点横向取卡区中心;读到字的格取第一条文字的中心。"""
    monkeypatch.setattr(obs_mod, 'read_card_factions',
                        lambda ctx, screen: [('仙舟舰队', 593), ('能量', 1463)])

    slots = read_bookcard_slots(test_context, object())

    assert len(slots) == 4
    (r1, x1), (r2, x2), (r3, x3), (r4, x4) = slots
    assert (r1.canon, r1.tier) == ('仙舟舰队', SLOT_EXACT) and x1 == 593
    assert (r2.canon, r2.tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN) and r2.raw == ''
    assert (r3.canon, r3.tier) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN) and r3.raw == ''
    assert x2 == 883 and x3 == 1173, '整格没读到字的卡位,点击点横向取卡区中心'
    assert (r4.canon, r4.tier) == ('能量', SLOT_EXACT) and x4 == 1463


def test_read_bookcard_slots_joins_split_texts_and_takes_first_passing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一个卡区分到几条文字(卡名常被读成两截):逐条都过不去、拼起来过得去 = 拼出来的名字;
    逐条都过得去 = 取第一条;点击点横向 = 第一条文字的中心。"""
    monkeypatch.setattr(obs_mod, 'read_card_factions',
                        lambda ctx, screen: [('持续', 875), ('伤害', 891)])

    slots = read_bookcard_slots(test_context, object())
    (_r1, x1), (r2, x2), (_r3, x3), (_r4, x4) = slots
    assert (r2.canon, r2.tier, r2.raw) == ('持续伤害', SLOT_EXACT, '持续伤害') and x2 == 875, \
        '「持续」「伤害」单独都过不去,拼起来才命中;点击点取第一条的中心'
    assert x1 == 592 and x3 == 1173 and x4 == 1463, '其余三格没分到文字,点击点取卡区中心'

    monkeypatch.setattr(obs_mod, 'read_card_factions',
                        lambda ctx, screen: [('梦境交织', 875), ('能量', 891)])
    (_r1, x1), (r2, x2), (_r3, _x3), (_r4, _x4) = read_bookcard_slots(
        test_context, object())
    assert (r2.canon, r2.tier) == ('梦境交织', SLOT_EXACT) and x2 == 875, \
        '两条文字都各自命中名单,取第一条'


def test_all_slots_unread_writes_all_unknown_with_area_center_click_x(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡名都没读到(全屏 OCR 没找到「X星徽」):画面已认出,卡就一定在——四个卡位
    全部认不出、原文空串,点击点横向取各自卡区中心;cards_unread 为真。"""
    monkeypatch.setattr(obs_mod, 'read_card_factions', lambda ctx, screen: [])

    reading = read_bookcard_frame(test_context, object())

    assert [(r.canon, r.tier, r.raw) for r in reading.resolved] == [
        (CANDIDATE_UNKNOWN, SLOT_UNKNOWN, '')] * 4
    assert reading.click_x == [592, 883, 1173, 1463], '整格没读到字,横向取卡区中心'
    assert reading.cards_unread is True and reading.areas_missing is False
    assert reading.unknown_slots == (1, 2, 3, 4)


def test_missing_card_areas_reads_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """「星徽卡-N」区没建档(配置问题):没有格可对位,读数为空(areas_missing),
    调用方按缺档处理不写名单。"""
    monkeypatch.setattr(obs_mod, '_area_rect',
                        lambda ctx, name, screen_name=None: None)

    reading = read_bookcard_frame(test_context, object())

    assert reading.resolved == [] and reading.click_x == []
    assert reading.areas_missing is True and reading.cards_unread is False
