"""货币战争 备战-武装箱选择画面的读法测试(文件镜像 src cw_box_pick_obs.py)。

锁的设计约定:

- 四张卡的装备名从「区域-卡名行」OCR 读,各自归一成装备注册表(EQUIPMENT_ROSTER)里的规范名;
  归档帧上四卡读得一字不差,归一走精确命中;重复名合法(同装备多张);
- 读数闸:字数下限 2 滤单字噪声、上限 = 注册表最长名(9 字特权名可达,不被静默丢弃);
- 任一张对不上名单 = 整帧标准化失败(cards 置空、standardize_failed);
- 点击点 = (卡名 x 中心, 卡名带下方固定 y),与卡同序等长。

真帧上的文字识别每帧只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs.cw_box_pick_obs import (
    BOX_PICK_SCREEN,
    BoxPickFrameReading,
    CARD_Y,
    EQUIP_ROSTER_LIST,
    read_box_pick_frame,
    standardize_equip_name,
)

_READINGS: dict[str, BoxPickFrameReading] = {}


def _reading(test_context: SrTestContext, state: str) -> BoxPickFrameReading:
    """加载武装箱选择某张存档图、认一遍(模块级缓存共用,识别每帧只跑一次);缺图 skip。"""
    if state not in _READINGS:
        if not test_context.has_screen(BOX_PICK_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{BOX_PICK_SCREEN}/{state}.webp')
        _READINGS[state] = read_box_pick_frame(
            test_context, test_context.load_screen(BOX_PICK_SCREEN, state))
    return _READINGS[state]


def test_archive_frames_read_four_cards_and_points(
        test_context: SrTestContext) -> None:
    """三张归档帧(进阶箱/阿哈箱/特权箱):四张卡的装备名读出来且归一就是原样(精确命中),
    左 → 右;点击点 = (卡名 x 中心, CARD_Y),与卡同序等长。"""
    adv = _reading(test_context, 'adv_choice')
    assert adv.cards == [('行星钻地弹', 591), ('生命之环', 883),
                         ('电磁弹射器', 1173), ('很硬的甲', 1462)]
    assert adv.points == [(591, CARD_Y), (883, CARD_Y), (1173, CARD_Y), (1462, CARD_Y)]
    assert adv.cards_unread is False and adv.standardize_failed is False

    aha = _reading(test_context, 'aha_choice')
    assert [c[0] for c in aha.cards] == ['幸运星', '量产型装甲', '以太钻头', '光能电池']

    priv = _reading(test_context, 'priv_choice')
    assert [c[0] for c in priv.cards] == ['胜利之旗·特权', '电磁弹射器·特权',
                                          '痛觉阻断芯片·特权', '永动机·特权']


def test_nine_char_privileged_name_survives_read_gate(
        test_context: SrTestContext) -> None:
    """读数闸上限由注册表最长名派生:9 字特权名「痛觉阻断芯片·特权」真读得到、没被静默丢弃
    (手抄上限会把四选一缩成三选一,策略在残缺候选集上照常选卡)。"""
    priv = _reading(test_context, 'priv_choice')
    assert '痛觉阻断芯片·特权' in [c[0] for c in priv.cards]
    assert len(priv.cards) == 4, '四张卡都要读到,不能被读数闸丢掉'


def test_standardize_two_stages_as_they_really_behave() -> None:
    """归一两段的真实分工(锁现状,不是锁理想):
    第一段(注册表分层归一)自己就能吃掉多数误读——错一字 / 缺尾字都归回原名,到不了第二段;
    第二段(LCS 相似,阈值 0.75)只兜第一段归不回的:三字名错一字 2/3 = 0.67 不过阈 → 失败 ''
    (不猜);名单外、空读同样 ''。"""
    assert standardize_equip_name('电磁弹射器') == '电磁弹射器'
    assert standardize_equip_name('电滋弹射器') == '电磁弹射器'      # 第一段吃掉错字
    assert standardize_equip_name('行星钻地但') == '行星钻地弹'      # 第一段吃掉错字
    assert standardize_equip_name('永动几') == ''                  # 第二段:三字名错一字不过阈
    assert standardize_equip_name('完全不存在的装备') == ''
    assert standardize_equip_name('') == ''
    assert '电磁弹射器' in EQUIP_ROSTER_LIST


def test_unresolvable_card_fails_whole_frame(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡纠不回名单 = 整帧标准化失败(cards 空、points 空),不带病产出——选卡即终结不可逆。
    读到但没纠回 ≠ 没读到(cards_unread 为假、standardize_failed 为真),调用方据此给不同原因。"""
    import sr_od.application.currency_war.obs.cw_box_pick_obs as mod
    monkeypatch.setattr(mod, 'read_card_names',
                        lambda ctx, screen: [('电磁弹射器', 591), ('不存在的', 883)])
    r = mod.read_box_pick_frame(test_context, object())
    assert r.standardize_failed is True and r.cards == [] and r.points == []
    assert r.cards_unread is False

    monkeypatch.setattr(mod, 'read_card_names', lambda ctx, screen: [])
    r2 = mod.read_box_pick_frame(test_context, object())
    assert r2.cards_unread is True and r2.standardize_failed is False
