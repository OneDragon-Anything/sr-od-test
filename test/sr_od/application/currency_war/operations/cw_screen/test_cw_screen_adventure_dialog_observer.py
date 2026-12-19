"""茶歇对话画面的观察函数与画面观察器测试(镜像 cw_screen_adventure_dialog_observer.py)。

锁的设计约定:

- ``observe_adventure_dialog_screen``:对话页帧 → 伙伴名写进 ``adventure_partner_name``;选择卡页帧 → 选项和点写进
  ``adventure_card_opts`` / ``adventure_card_opts_xy``(同序等长),伙伴名不写;
- 两个子态都不是的帧(箭头不在、选项卡读不出)→ 什么都不写,回执「没写」带本画面的原因;读数照样给;
- 没有对局上下文、传图片路径读的历史图:都不写;读数照样有;
- 茶歇对话画面只认得出有箭头的对话页,给 agent 的读数里没有 ``card_options`` 这个键(范围外,键不出现);
- 选项步档(``货币战争-茶歇对话-选项``,同一对话屏选项卡子态独立画面档)挂同一观察器的子类,
  读链/回执继承,extras 比对话页多 ``card_options``(选项卡页在这里是识别范围本身)。

上报走真函数;两张茶歇对话存档帧(2026-11-21 入库)与选项步档两帧(2026-12-11 入库)跑真识别。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from one_dragon.utils import str_utils
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.operations.cw_screen.cw_screen_adventure_dialog_observer import (
    ADVENTURE_DIALOG_EXTRAS_DOC,
    ADVENTURE_DIALOG_OPTIONS_EXTRAS_DOC,
    NOTHING_READ_REASON,
    AdventureDialogObserver,
    AdventureDialogOptionsObserver,
    observe_adventure_dialog_screen,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

_SCREEN: str = '货币战争-茶歇对话'
_OPTIONS_SCREEN: str = '货币战争-茶歇对话-选项'
_F_DIALOG: tuple[str, str] = (_SCREEN, 'default')
_F_CARD: tuple[str, str] = (_SCREEN, '选择卡')
#: 选项步档两帧(姬奇猫事件,与旧档选择卡*.webp 同源)。
_F_OPT: tuple[str, str] = (_OPTIONS_SCREEN, '选项卡')
_F_OPT_CONFIRM: tuple[str, str] = (_OPTIONS_SCREEN, '选中确认')
#: 选项卡文字真值(画面原文,标题行 + 说明行)。
_OPT_CARD_HEADS: tuple[str, ...] = ('螺丝钉咖啡', '无名氏咖啡', '返回')
_ADVANCE_POINT: tuple[int, int] = (1492, 967)
#: 画面档「标识-对话箭头」的矩形 [x1, y1, x2, y2](抹掉它 = 箭头不在场)。
_ARROW_RECT: tuple[int, int, int, int] = (1461, 936, 1523, 998)


def _require_frames(test_context: SrTestContext) -> None:
    for frame in (_F_DIALOG, _F_CARD):
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(session + 状态容器同一实例)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def test_dialog_page_writes_partner_and_card_page_writes_options(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """对话页帧:只写伙伴名,回执可用,给 agent 的结果标「对话页」;选择卡页帧:只写选项和点,标「选择卡页」。"""
    _require_frames(test_context)
    match = _match(test_context, monkeypatch)
    dialog_frame = test_context.load_screen(*_F_DIALOG)
    card_frame = test_context.load_screen(*_F_CARD)

    obs = observe_adventure_dialog_screen(test_context, dialog_frame, session=match.session)
    receipt = AdventureDialogObserver().observe(test_context, dialog_frame, None)

    assert obs.dialog.partner_name is not None
    assert match.gs.adventure_partner_name.value == obs.dialog.partner_name
    assert match.gs.adventure_card_opts.value in (None, []) and match.gs.adventure_card_opts_xy.value in (None, [])
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['extras'] == {
        'substate': 'dialog', 'partner_name': obs.dialog.partner_name,
        'advance_point': _ADVANCE_POINT}
    assert set(receipt['extras']) == set(ADVENTURE_DIALOG_EXTRAS_DOC), \
        '茶歇对话画面只认得出有箭头的对话页,选项卡选项这个键怎么读都读不到、不出现'

    card_receipt = AdventureDialogObserver().observe(test_context, card_frame, None)

    opts = list(match.gs.adventure_card_opts.value or [])
    pts = list(match.gs.adventure_card_opts_xy.value or [])
    assert len(opts) == 3 and len(pts) == 3, (opts, pts)
    extras = card_receipt['extras']
    assert extras['substate'] == 'card' and extras['advance_point'] is None
    assert [o['slot'] for o in extras['card_options']] == [1, 2, 3]
    assert [o['text'] for o in extras['card_options']] == opts
    assert [(o['cx'], o['cy']) for o in extras['card_options']] == [tuple(p) for p in pts], \
        '给 agent 的点卡坐标和写进状态容器的坐标是同一组'
    assert card_receipt['written'] is True and card_receipt['reason'] is None


def test_transition_frame_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """箭头不在、选项卡也读不出的帧(对话页帧抹掉箭头:选项区只剩长句气泡,不算选项卡):什么都不写,
    回执「没写」带本画面的原因,结果标「两个都不是」。"""
    _require_frames(test_context)
    match = _match(test_context, monkeypatch)
    frame = test_context.load_screen(*_F_DIALOG).copy()
    x1, y1, x2, y2 = _ARROW_RECT
    frame[y1:y2, x1:x2] = 0

    receipt = AdventureDialogObserver().observe(test_context, frame, None)

    assert match.gs.adventure_partner_name.value is None
    assert match.gs.adventure_card_opts.value in (None, []) and match.gs.adventure_card_opts_xy.value in (None, [])
    assert receipt['written'] is False and receipt['reason'] == NOTHING_READ_REASON
    assert receipt['extras']['substate'] == 'other' and 'card_options' not in receipt['extras']


def test_without_match_context_or_on_historical_image_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:都不写;对话页的伙伴名照样读得到。"""
    _require_frames(test_context)
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    dialog_frame = test_context.load_screen(*_F_DIALOG)

    no_match = AdventureDialogObserver().observe(test_context, dialog_frame, None)

    match = _match(test_context, monkeypatch)   # 挂上对局上下文以后再按历史图读
    with offline_frame():
        historical = AdventureDialogObserver().observe(test_context, dialog_frame, None)

    assert no_match['written'] is False and no_match['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert no_match['extras'] == historical['extras']
    assert no_match['extras']['substate'] == 'dialog' and no_match['extras']['partner_name'] is not None
    assert match.gs.adventure_partner_name.value is None


def test_options_screen_observer_writes_card_options(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """选项步档:观察器子类挂 ``货币战争-茶歇对话-选项``,两帧(选项卡/选中确认)
    照样写卡选项进状态容器;给 agent 的读数键集 = 选项步说明(比对话页多 ``card_options``,
    选项卡页在这里是识别范围本身),advance_point 读不到给 null。"""
    for frame in (_F_OPT, _F_OPT_CONFIRM):
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    match = _match(test_context, monkeypatch)

    assert AdventureDialogOptionsObserver.screen_name == _OPTIONS_SCREEN
    assert AdventureDialogOptionsObserver.extras_doc is ADVENTURE_DIALOG_OPTIONS_EXTRAS_DOC

    for frame in (_F_OPT, _F_OPT_CONFIRM):
        img = test_context.load_screen(*frame)
        receipt = AdventureDialogOptionsObserver().observe(test_context, img, None)

        assert receipt['written'] is True and receipt['reason'] is None, \
            f'{frame}:选项档帧应写状态(有对局上下文 + 实时帧),实际 {receipt["reason"]!r}'
        extras = receipt['extras']
        assert set(extras) == set(ADVENTURE_DIALOG_OPTIONS_EXTRAS_DOC), \
            '给 agent 的读数键集应与观察器声明一致(选项步比对话页多 card_options)'
        assert extras['substate'] == 'card' and extras['advance_point'] is None, \
            f'{frame}:选项档无箭头,子态应为 card、推进点应为 null'
        opts = list(match.gs.adventure_card_opts.value or [])
        pts = list(match.gs.adventure_card_opts_xy.value or [])
        assert len(opts) == 3 and len(pts) == len(opts), \
            f'{frame}:选项档帧应读出三卡(同序等长)写进状态容器,实际 {opts!r}'
        assert all(
            str_utils.find_by_lcs(truth, text, percent=0.5)
            for truth, text in zip(_OPT_CARD_HEADS, opts, strict=True)), opts
        assert [(o['cx'], o['cy']) for o in extras['card_options']] \
            == [tuple(p) for p in pts], \
            '给 agent 的点卡坐标和写进状态容器的坐标是同一组'
