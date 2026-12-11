"""茶歇对话画面的读法测试(镜像 obs/cw_adventure_dialog_obs.py)。

锁的设计约定:

- 子态规则:对话页(箭头在场)只读伙伴名、不读选项卡;选项卡页(箭头不在场)只读选项卡、不读伙伴名;
- 选项卡读法的两道过滤:卡上确认钮的「确认」不算选项内容;对话气泡的长句不算选项卡;
- 卡上确认钮的中心 = 识别域内含「确认」的文字框中心;确认钮不在场 = None;
- 画面身份判别力(选项步缺口修复的锁):选项步档两帧按分发清单认出新画面
  ``货币战争-茶歇对话-选项``、旧对话页档(箭头锚)对它们不命中 = 接线前不可达的根因;
  对话页/幕后茶歇/备战等原帧识别原样,选项档对它们零假阳。

三张存档帧(对话页 / 选择卡页 / 选择卡确认页,2026-11-21 入库)与选项步档两帧(2026-12-11 入库)
跑真识别。期望文字是游戏里真实的内容,读到的按最长公共子序列比,不逐字比——文字识别会把个别字读成
另一种写法(繁体读成简体)。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from one_dragon.base.screen import screen_utils
from one_dragon.utils import str_utils
from sr_od.application.currency_war.kernel.cw_dispatch_tables import (
    CW_DISPATCH_SCREENS,
)
from sr_od.application.currency_war.obs import cw_adventure_dialog_obs as omod

_SCREEN: str = '货币战争-茶歇对话'
_OPTIONS_SCREEN: str = '货币战争-茶歇对话-选项'
_F_DIALOG: tuple[str, str] = (_SCREEN, 'default')
_F_CARD: tuple[str, str] = (_SCREEN, '选择卡')
_F_CARD_CONFIRM: tuple[str, str] = (_SCREEN, '选择卡确认')
#: 选项步档两帧(姬奇猫事件,与旧档选择卡*.webp 同源)。
_F_OPT: tuple[str, str] = (_OPTIONS_SCREEN, '选项卡')
_F_OPT_CONFIRM: tuple[str, str] = (_OPTIONS_SCREEN, '选中确认')
#: 原帧识别原样的对照帧(幕后茶歇两态 + 备战)。
_F_TEA_HOME: tuple[str, str] = ('货币战争-幕后茶歇', '首页双卡')
_F_TEA_BRANCH: tuple[str, str] = ('货币战争-幕后茶歇', '分支选项')
_F_PREP: tuple[str, str] = ('货币战争-备战', 'deployed_2star')

#: 伙伴名(画面原文)。
_PARTNER: str = '姬奇猫'
#: 选择卡页三张卡的文字(标题行 + 说明行,画面原文)。
_CARD_TEXTS: tuple[str, ...] = (
    '螺丝钉咖啡获得随机进阶装备，失去4生命值。',
    '无名氏咖啡获得？？？，失去？生命值。（最多降低至1）',
    '返回',
)


def _alike(truth: str, read: str | None, percent: float = 0.8) -> bool:
    return read is not None and bool(str_utils.find_by_lcs(truth, read, percent=percent))


def _require_frames(test_context: SrTestContext) -> None:
    for frame in (_F_DIALOG, _F_CARD, _F_CARD_CONFIRM):
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def test_substates_and_card_filters_on_archived_frames(test_context: SrTestContext) -> None:
    """三张存档帧:对话页只读伙伴名;卡页读出三张卡、确认钮的词面不混进选项;确认页读得到卡上确认钮。"""
    _require_frames(test_context)
    r_dialog = omod.read_adventure_dialog_frame(test_context, test_context.load_screen(*_F_DIALOG))
    r_card = omod.read_adventure_dialog_frame(test_context, test_context.load_screen(*_F_CARD))
    r_confirm = omod.read_adventure_dialog_frame(test_context, test_context.load_screen(*_F_CARD_CONFIRM))

    assert r_dialog.arrow_on_screen is True and r_dialog.card_options == []
    assert _alike(_PARTNER, r_dialog.partner_name, percent=0.5), r_dialog.partner_name
    assert r_dialog.advance_point == (1492, 967)

    assert r_card.arrow_on_screen is False and r_card.partner_name is None
    texts = [text for text, _box in r_card.card_options]
    assert len(texts) == len(_CARD_TEXTS), texts
    assert all(_alike(truth, read) for truth, read in zip(_CARD_TEXTS, texts, strict=True)), texts
    boxes = [box for _text, box in r_card.card_options]
    assert all(b[0] >= 1125 and b[2] <= 1860 and b[1] >= 430 and b[3] <= 865 for b in boxes), boxes

    assert omod.read_card_confirm_point(test_context, test_context.load_screen(*_F_CARD)) is None
    confirm_pt = omod.read_card_confirm_point(test_context, test_context.load_screen(*_F_CARD_CONFIRM))
    assert confirm_pt is not None and (confirm_pt.x, confirm_pt.y) == (1760, 519)
    # 确认页:选中卡展开了确认钮,三张卡照样读得出(确认钮的词面没有混成第四张卡,也没拼进选中卡的文字)
    assert r_confirm.arrow_on_screen is False
    confirm_texts = [text for text, _box in r_confirm.card_options]
    assert all(_alike(truth, read) for truth, read in zip(_CARD_TEXTS, confirm_texts, strict=True)), confirm_texts


def test_options_screen_identity_dispatch_reachable(
        test_context: SrTestContext) -> None:
    """画面身份判别力(判别力 = 接线前选项页不可达、接线后可达):
    选项步档两帧按分发清单认出新画面(主循环据此分发进茶歇对话 op),
    旧对话页档对它们不命中(箭头锚缺席 = 接线前不可达的根因)。"""
    for frame in (_F_OPT, _F_OPT_CONFIRM):
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    img = test_context.load_screen(*_F_OPT)

    matched = screen_utils.get_match_screen_name(
        test_context, img, screen_name_list=list(CW_DISPATCH_SCREENS),
        crop_first=False)
    assert matched == _OPTIONS_SCREEN, \
        f'选项步帧应按分发清单认出新画面,实际 {matched!r}'
    assert not screen_utils.is_target_screen(
        test_context, img, screen_name=_SCREEN), \
        '旧对话页档(箭头锚)对选项步帧不应命中(接线前不可达的根因)'

    confirm_img = test_context.load_screen(*_F_OPT_CONFIRM)
    matched = screen_utils.get_match_screen_name(
        test_context, confirm_img, screen_name_list=list(CW_DISPATCH_SCREENS),
        crop_first=False)
    assert matched == _OPTIONS_SCREEN, \
        f'选中确认帧应按分发清单认出新画面,实际 {matched!r}'


def test_original_frames_identity_unchanged_and_no_options_false_positive(
        test_context: SrTestContext) -> None:
    """原帧识别原样:对话页/幕后茶歇两态/备战的归档帧仍认自家画面;
    选项步档对它们零假阳(头像∧选项返回双锚不在场)。"""
    for frame in (_F_DIALOG, _F_TEA_HOME, _F_TEA_BRANCH, _F_PREP):
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')

    dialog_img = test_context.load_screen(*_F_DIALOG)
    assert screen_utils.is_target_screen(
        test_context, dialog_img, screen_name=_SCREEN), \
        '对话页帧识别原样(旧档箭头锚)'
    assert not screen_utils.is_target_screen(
        test_context, dialog_img, screen_name=_OPTIONS_SCREEN), \
        '对话页帧(伙伴先开口,头像不在场)不被选项档命中'

    for frame, own_screen in ((_F_TEA_HOME, '货币战争-幕后茶歇'),
                              (_F_TEA_BRANCH, '货币战争-幕后茶歇'),
                              (_F_PREP, '货币战争-备战')):
        img = test_context.load_screen(*frame)
        assert screen_utils.is_target_screen(
            test_context, img, screen_name=own_screen), \
            f'{frame} 识别原样'
        assert not screen_utils.is_target_screen(
            test_context, img, screen_name=_OPTIONS_SCREEN), \
            f'{frame} 不被选项档命中(零假阳)'
