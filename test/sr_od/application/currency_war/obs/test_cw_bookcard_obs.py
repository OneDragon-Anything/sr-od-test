"""货币战争 星徽秘典弹窗画面的读法测试(文件镜像 src cw_bookcard_obs.py)。

锁的设计约定:

- 四张卡的阵营名从全屏 OCR「X星徽」读,去后缀后各自归一成羁绊注册表(trait_by_name)里的规范名;
  归档帧上四卡读得一字不差,归一走精确命中;
- 任一张对不上名单 / 多张归到同一个名字(互斥屏)= 整帧标准化失败(cards 置空、standardize_failed);
- 点击点 = (OCR x 中心, x 最近那张「星徽卡-N」的建档中心 y),与卡同序等长;
- 名字对不上名单、读空都是失败 '',不猜。

真帧上的文字识别只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs.cw_bookcard_obs import (
    BOOKCARD_SCREEN,
    BookcardFrameReading,
    read_bookcard_frame,
    resolve_option_points,
    standardize_faction,
)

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


def test_archive_frame_reads_four_cards_and_points(
        test_context: SrTestContext) -> None:
    """归档帧:四张卡的阵营名读出来且归一就是原样(精确命中),左 → 右;
    点击点 = (卡名 x 中心, 该卡建档中心 y),四卡同高、与卡同序等长。"""
    reading = _require_reading(test_context)

    assert reading.raw_cards == [('仙舟舰队', 593), ('持续伤害', 882),
                                 ('梦境交织', 1173), ('能量', 1463)]
    assert reading.cards == reading.raw_cards
    assert reading.points == [(593, 248), (882, 248), (1173, 248), (1463, 248)]
    assert reading.standardize_failed is False and reading.cards_missing is False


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


def test_unresolvable_card_fails_whole_frame(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡纠不回名单 / 两张卡归到同一个名字 = 整帧标准化失败(cards 空、points 空表——
    不与缺档混淆,cards_missing 为假),不带病产出——四选一互斥屏,点卡即选不可逆。"""
    import sr_od.application.currency_war.obs.cw_bookcard_obs as mod
    monkeypatch.setattr(mod, 'read_card_factions',
                        lambda ctx, screen: [('仙舟舰队', 593), ('不存在的', 882)])
    r = mod.read_bookcard_frame(test_context, object())
    assert r.standardize_failed is True and r.cards == [] and r.points == []
    assert r.cards_missing is False

    monkeypatch.setattr(mod, 'read_card_factions',
                        lambda ctx, screen: [('仙舟舰队', 593), ('仙舟舰队', 882)])
    r2 = mod.read_bookcard_frame(test_context, object())
    assert r2.standardize_failed is True


def test_no_cards_read_yields_empty_points_unless_cards_unarchived(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡都没读到:星徽卡建档齐全 → points 空表(不是缺档失败);星徽卡缺档 → points None
    (cards_missing 为真,缺档诊断不因这一帧恰好没读到卡而丢失——缺档是持久配置态)。"""
    import sr_od.application.currency_war.obs.cw_bookcard_obs as mod
    monkeypatch.setattr(mod, 'read_card_factions', lambda ctx, screen: [])
    r = mod.read_bookcard_frame(test_context, object())
    assert r.raw_cards == [] and r.cards_missing is False and r.points == []

    monkeypatch.setattr(mod, '_area_rect', lambda ctx, name, screen_name=None: None)
    r2 = mod.read_bookcard_frame(test_context, object())
    assert r2.raw_cards == [] and r2.cards_missing is True and r2.points is None


def test_points_follow_nearest_archived_card(
        test_context: SrTestContext) -> None:
    """点击点按 x 近邻对卡:卡名 x 落在哪张「星徽卡-N」建档中心最近,就取那张卡的 y
    (x 用卡名自己的读数,不取建档中心);四张建档同高。"""
    pts = resolve_option_points(test_context, [('仙舟舰队', 593), ('能量', 1463)])
    assert pts == [(593, 248), (1463, 248)]
    # x 偏离建档中心也按近邻归卡,y 恒取建档中心
    pts2 = resolve_option_points(test_context, [('仙舟舰队', 600), ('能量', 1400)])
    assert pts2 == [(600, 248), (1400, 248)]
