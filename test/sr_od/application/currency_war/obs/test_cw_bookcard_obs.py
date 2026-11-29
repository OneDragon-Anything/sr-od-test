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
    (命中或拒判,禁野值);名单外的名字、空读都是失败 '',不猜。"""
    assert standardize_faction('仙舟舰队') == '仙舟舰队'
    assert standardize_faction(' 仙舟舰队 ') == '仙舟舰队'
    assert standardize_faction('完全不存在的阵营') == ''
    assert standardize_faction('') == ''


def test_unresolvable_card_fails_whole_frame(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡纠不回名单 / 两张卡归到同一个名字 = 整帧标准化失败(cards 空、points None),
    不带病产出——四选一互斥屏,点卡即选不可逆。"""
    import sr_od.application.currency_war.obs.cw_bookcard_obs as mod
    monkeypatch.setattr(mod, 'read_card_factions',
                        lambda ctx, screen: [('仙舟舰队', 593), ('不存在的', 882)])
    r = mod.read_bookcard_frame(test_context, object())
    assert r.standardize_failed is True and r.cards == [] and r.points is None

    monkeypatch.setattr(mod, 'read_card_factions',
                        lambda ctx, screen: [('仙舟舰队', 593), ('仙舟舰队', 882)])
    r2 = mod.read_bookcard_frame(test_context, object())
    assert r2.standardize_failed is True


def test_points_follow_nearest_archived_card(
        test_context: SrTestContext) -> None:
    """点击点按 x 近邻对卡:卡名 x 落在哪张「星徽卡-N」建档中心最近,就取那张卡的 y
    (x 用卡名自己的读数,不取建档中心);四张建档同高。"""
    pts = resolve_option_points(test_context, [('仙舟舰队', 593), ('能量', 1463)])
    assert pts == [(593, 248), (1463, 248)]
    # x 偏离建档中心也按近邻归卡,y 恒取建档中心
    pts2 = resolve_option_points(test_context, [('仙舟舰队', 600), ('能量', 1400)])
    assert pts2 == [(600, 248), (1400, 248)]
