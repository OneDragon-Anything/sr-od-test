"""cw_screen_state 对局中画面判定测试(白名单钉死)。

白名单契约:带 ``货币战争-`` 前缀的新建档屏默认进对局中判定集
(``in_match_screen_names`` 按前缀自动收录);入口链可达的非对局屏漏排除
= 各消费方(``CurrencyWarApp._in_match`` 第①层 / ``BackToNormalWorldPlus``
对局中委托 / ``CwLoop`` stop_at_prep 停机位)误判「已在对局中」跳过入口导航。
本测试把白名单全集钉死,新增建档屏漏加白名单时在此红。
"""
from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.cw_screen_state import (
    LOBBY_STATE_SCREENS,
    PREP_DIRECT_EXIT_SCREENS,
    in_match_screen_names,
)


def _si(screen_name: str):
    """够用的 screen_info 假件(in_match_screen_names 只消费 screen_name)。"""
    return SimpleNamespace(screen_name=screen_name)


class TestInMatchScreenNames:

    def test_whitelist_screens_excluded(self) -> None:
        """白名单全集屏不入对局中判定(含挂起对局入口两屏)。"""
        names = in_match_screen_names(
            [_si(n) for n in sorted(LOBBY_STATE_SCREENS)])
        assert names == [], f'白名单屏漏排除:{names}'

    def test_new_pending_entry_screens_excluded(self) -> None:
        """挂起对局入口两屏(模式选择-进行中/结束结算确认)必须显式排除。

        两屏是入口链可达画面(CwEntryStart 点开始后落地、CwEntryExit route
        ④b 显式点名处置),漏排除会被误判「已在对局中」跳过入口导航。
        """
        names = in_match_screen_names([
            _si('货币战争-模式选择-进行中'),
            _si('货币战争-模式选择-结束结算确认'),
            _si('货币战争-备战'),
        ])
        assert names == ['货币战争-备战'], f'挂起入口两屏漏排除:{names}'

    def test_aura_codex_excluded(self) -> None:
        """主角光环图鉴(对局前图鉴查询页)必须在白名单内。

        建档屏 currency_war_aura_codex 带前缀,与数据银行/装备图鉴同族;
        漏排除会被前缀自动收进对局中判定集,入口链路过该页即误判
        「已在对局中」跳过入口导航。
        """
        assert '货币战争-主角光环图鉴' in LOBBY_STATE_SCREENS

    def test_prep_variants_direct_exit(self) -> None:
        """可点门形图标退出的备战屏(免战 / 茶歇预告两个出战钮形态变体,和
        无出战钮的茶歇锁定)必须在 A 类名单内。

        变体画面的「出战」识别标志被「跳过」/「幕后茶歇」替换,茶歇锁定态干脆
        没有出战钮;建档后不入名单 → 退出路由不把它当可点门形图标退出的备战态
        (落默认委托),委托的对局循环停机位共用本常量、同样不按它交还——退局链
        认不出这个可退出态。入表依据(归档帧门形图标同位同一)见常量注释。
        """
        assert {'货币战争-备战', '货币战争-备战-免战',
                '货币战争-备战-茶歇预告',
                '货币战争-备战-茶歇锁定'} <= PREP_DIRECT_EXIT_SCREENS

    def test_prefixed_unlisted_screen_auto_included(self) -> None:
        """带前缀且不在白名单的建档屏自动进判定集(新画面零登记生效)。"""
        names = in_match_screen_names([_si('货币战争-某新画面')])
        assert names == ['货币战争-某新画面']


class TestIsExitSafePrepFrame:
    """可安全交还退出调度的备战态:屏名在 A 类名单里,且合成确认浮层不在场。

    浮层在场的备战帧备战的识别标志照样全中,只看屏名会把它当成可交还态去点门形
    图标——那一下会被浮层吞掉。这里用真样本帧走真识别。
    """

    @pytest.mark.parametrize(
        ('frame', 'expected'),
        [
            (('货币战争-备战', 'deployed_2star'), True),
            (('货币战争-备战-免战', '跳过态'), True),
            (('货币战争-备战-茶歇锁定', '返回备战子态'), True),
            (('货币战争-备战', 'rail_badge_absent_r2'), False),
            (('货币战争-备战-开商店', 'shop_open'), False),
        ],
        ids=['干净备战', '免战变体', '茶歇锁定(无出战钮)', '合成确认浮层在场',
             '商店面板展开'],
    )
    def test_judgement_follows_screen_and_overlay(self, test_context, frame,
                                                  expected: bool) -> None:
        from sr_od.application.currency_war.cw_screen_state import (
            is_exit_safe_prep_frame,
        )
        assert is_exit_safe_prep_frame(test_context, test_context.load_screen(*frame)) is expected
