"""备战家族画面的观察器(``BattlePrepObserverBase`` 和它的子类)的测试(镜像 cw_screen_prep_observer.py)。

锁的设计约定:
- 观察器调 ``observe_prep_screen`` 一次(完整读、对局会话原样传),从读数拼出给 agent 看的结果;
  备战、免战、选择主角、茶歇预告四个画面都写状态,认不出的格子记成未知格,给 agent 看的读数里是
  ``kind=unknown``,和状态里的格子对得上(规则出处 flow/guards.md「认不出的格子如实上报」);
- 没有对局上下文、传的是历史图:不写,回执原因写明,给 agent 看的读数照样有,回执里三个域都是 None;
- 开商店画面的观察器:结果省掉被面板挡住的键,多给商店牌、刷新概率、刷新钮免费次数三个键,
  并把自己的画面名传给底层函数(轻段重判翻转时以入口精准命中为准);
- 三个变体画面多给一句 ``state_note``;模拟后端下不产生回执。

真识别链的用例(归档帧各读一次)每张帧读一遍。它们锁的是编排(读几次、写哪些字段),不锁认装备读得对不对,
所以整帧读数用的装备模板库换成缩小的子集(``conftest.py`` 的 ``_small_frame_libraries``);认装备在全库下
读得对,由识别类测试锁。头像模板库保持全库:认不出的角色会让整帧回执变成不可用。同目录共用的辅助函数在
``harness.py``,环境见 ``conftest.py`` 的 ``manual_env``。
"""

from __future__ import annotations

import types

import pytest
from test.conftest import SrTestContext
from test.sr_od.application.currency_war.operations.cw_screen.cw_screen_prep_observer.harness import (
    _CLEAN_FRAME,
    _NO_SLOTS,
    _SELECT_FRAME,
    _SKIP_FRAME,
    _TEA_FRAME,
    _assert_unknown_slots_agree,
    _fake_reading,
    _fields_written,
    _live_frame,
    _rows_written_by,
)

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_prep_actions import PrepObservation
from sr_od.application.currency_war.obs import cw_observe_full as full_mod
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_observer as obase,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.context.frame_source import offline_frame


def _count_observe_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """给 observe_prep_screen 包一层记录(真函数照跑),返回每次调用收到的关键字参数。"""
    calls: list[dict] = []
    real = pmod.observe_prep_screen

    def counting(*args, **kwargs):  # noqa: ANN001, ANN002
        calls.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(pmod, 'observe_prep_screen', counting)
    return calls


# ===== 有对局上下文:调一次、写状态 =====


def _assert_usable(receipt: dict, *, shop_open: bool = False) -> None:
    assert (receipt['written'], receipt['reason']) == (True, None)
    assert set(receipt['unknown_slots']) == {'bench', 'front', 'back'}
    expected = set(full_mod.PREP_EXTRAS_DOC) if not shop_open else set(full_mod.SHOP_OPEN_EXTRAS_DOC)
    assert expected <= set(receipt['extras'])


def test_clean_prep_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """干净的备战帧(本赛季的画面,每个占着的槽都认得出):观察器调一次完整读,对局会话原样传,
    备战席和上场阵容写进了状态容器,回执可用并带全部读数。"""
    image = _live_frame(manual_env, monkeypatch, _CLEAN_FRAME)
    calls = _count_observe_calls(monkeypatch)
    receipts: list[dict] = []

    rows = _rows_written_by(
        manual_env,
        lambda: receipts.append(pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)))

    assert len(calls) == 1
    assert calls[0]['heavy'] is True and calls[0]['session'] is manual_env.match.session
    assert calls[0]['prev_spheres_raw'] is None and calls[0]['gold_reread'] is None
    _assert_usable(receipts[0])
    assert set(receipts[0]['extras']) == set(full_mod.PREP_EXTRAS_DOC)
    assert {'bench', 'deployed'} <= _fields_written(rows)


def test_clean_skip_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """免战帧:免战画面的观察器同样调一次、写状态;帧上认不出的槽位写进状态的是未知格。

    期望表现(画面观察器在备战家族画面上写状态;认不出的格子如实上报,flow/guards.md「认不出的格子如实上报」):
    只给普通备战画面配观察器的话,这种帧上状态就断了。这张归档帧是上赛季的画面,备战席第 1、3 格和前排第 1 格
    放的是同一张粉发角色卡,头像模板认不出(真值逐格看图核对过:三格都有卡)——占着却认不出的格子
    记成未知格(占位、不算角色),给 agent 看的读数和状态里的格子对得上。"""
    image = _live_frame(manual_env, monkeypatch, _SKIP_FRAME)
    calls = _count_observe_calls(monkeypatch)
    receipts: list[dict] = []

    rows = _rows_written_by(
        manual_env,
        lambda: receipts.append(pmod.BattlePrepSkipObserver().observe(manual_env.ctx, image, None)))

    assert len(calls) == 1
    assert {'bench', 'deployed'} <= _fields_written(rows)
    receipt = receipts[0]
    assert (receipt['written'], receipt['reason']) == (True, None)
    assert set(full_mod.PREP_EXTRAS_DOC) <= set(receipt['extras'])
    # 有未知格的帧回执照常可用:written 为真,unknown_slots 三个键都在,列表里的就是上面那三格
    assert receipt['unknown_slots'] == {'bench': [1, 3], 'front': [1], 'back': []}
    assert _assert_unknown_slots_agree(game_state_of(manual_env.match.session),
                                       receipt['extras']) == {
        'bench': {1, 3}, 'front': {1}, 'back': set()}


def test_clean_tea_notice_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """茶歇预告帧:茶歇预告画面的观察器同样写一次,回执可用。"""
    image = _live_frame(manual_env, monkeypatch, _TEA_FRAME)
    calls = _count_observe_calls(monkeypatch)
    receipts: list[dict] = []

    _rows_written_by(
        manual_env,
        lambda: receipts.append(
            pmod.BattlePrepTeaNoticeObserver().observe(manual_env.ctx, image, None)))

    assert len(calls) == 1
    _assert_usable(receipts[0])


def test_clean_select_hero_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """选择主角帧:选择主角画面的观察器同样调一次、写状态,回执可用。"""
    image = _live_frame(manual_env, monkeypatch, _SELECT_FRAME)
    calls = _count_observe_calls(monkeypatch)
    receipts: list[dict] = []

    _rows_written_by(
        manual_env,
        lambda: receipts.append(
            pmod.BattlePrepSelectHeroObserver().observe(manual_env.ctx, image, None)))

    assert len(calls) == 1
    _assert_usable(receipts[0])


# ===== 没有对局上下文 =====

@pytest.mark.parametrize('match', [
    None,
    types.SimpleNamespace(session=None),
    types.SimpleNamespace(),
], ids=['no-match', 'match-without-session', 'match-without-session-field'])
def test_without_match_context_receipt_says_so_and_extras_still_there(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        match: object) -> None:
    """没有对局容器 / 容器没有会话:照样调一次完整读(会话传空,底层函数自己不写状态),
    回执原因写「没有对局上下文」,给 agent 看的读数照样有;回执里三个域都是没写(None)。"""
    monkeypatch.setattr(test_context, 'cw_match', match)
    reading = _fake_reading()
    monkeypatch.setattr(pmod, 'observe_prep_screen',
                        lambda *args, **kwargs: (PrepObservation(reading=reading), []))

    receipt = pmod.BattlePrepObserver().observe(test_context, object(), None)

    assert (receipt['written'], receipt['reason'], receipt['unknown_slots']) == (
        False, obase.NO_MANUAL_MATCH_REASON, _NO_SLOTS)
    assert receipt['extras'] == full_mod.prep_extras_of(reading, full_read=True)


# ===== 历史图(调用方传图片路径读的图) =====

def test_observer_on_historical_image_reads_without_writing(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """观察器收历史图:有对局上下文也不写,回执写明原因;给 agent 看的读数照样有;回执里三个域都是没写(None)。"""
    reading = _fake_reading()
    monkeypatch.setattr(pmod, 'observe_prep_screen',
                        lambda *args, **kwargs: (PrepObservation(reading=reading), []))
    ctx = types.SimpleNamespace(cw_match=types.SimpleNamespace(session=object()))

    with offline_frame():
        receipt = pmod.BattlePrepObserver().observe(ctx, object(), None)

    assert (receipt['written'], receipt['reason'], receipt['unknown_slots']) == (
        False, obase.OFFLINE_FRAME_REASON, _NO_SLOTS)
    assert receipt['extras'] == full_mod.prep_extras_of(reading, full_read=True)


# ===== 开商店画面与变体画面的观察器 =====

def test_shop_open_observer_gives_shop_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """开商店画面的观察器:调的是同一个底层函数;结果省掉被面板挡住的键,多给商店牌、刷新概率、
    刷新钮免费次数;字段说明和结果的键集一致。"""
    reading = _fake_reading(shop_open=True)
    seen: list[dict] = []

    def fake_observe(*args, **kwargs):  # noqa: ANN001, ANN002
        seen.append(kwargs)
        return PrepObservation(reading=reading), []

    monkeypatch.setattr(pmod, 'observe_prep_screen', fake_observe)
    observer = pmod.BattlePrepShopOpenObserver()
    ctx = types.SimpleNamespace(cw_match=types.SimpleNamespace(session=object()))

    receipt = observer.observe(ctx, object(), None)

    assert observer.screen_name == '货币战争-备战-开商店' and seen[0]['heavy'] is True
    assert seen[0]['entry_screen_name'] == '货币战争-备战-开商店', \
        '入口画面名传给底层函数:轻段重判翻转时以入口精准命中为准'
    assert (receipt['written'], receipt['reason']) == (True, None)
    assert receipt['unknown_slots'] == _NO_SLOTS
    extras = receipt['extras']
    assert set(observer.extras_doc) == set(extras) | {'state_note'}
    assert '不识别前排' in observer.extras_doc['state_note']
    assert set(extras) == (set(full_mod.PREP_EXTRAS_DOC) - full_mod._SHOP_OPEN_OMIT_KEYS
                           | {'shop_cards', 'refresh_probs', 'refresh_free_count'})
    assert len(extras['shop_cards']) == 5 and extras['refresh_probs'] == {'1': 30.0}
    assert extras['refresh_free_count'] == 2


@pytest.mark.parametrize(('observer_type', 'screen_name'), [
    (pmod.BattlePrepSkipObserver, '货币战争-备战-免战'),
    (pmod.BattlePrepSelectHeroObserver, '货币战争-备战-选择主角'),
    (pmod.BattlePrepTeaNoticeObserver, '货币战争-备战-茶歇预告'),
], ids=['免战', '选择主角', '茶歇预告'])
def test_variant_observers_add_state_note(observer_type: type, screen_name: str) -> None:
    """三个变体画面的观察器:给的是备战全量读数的字段说明,多一句说明这个画面的出战钮形态。"""
    observer = observer_type()
    assert observer.screen_name == screen_name
    assert set(observer.extras_doc) == set(full_mod.PREP_EXTRAS_DOC) | {'state_note'}
    assert observer.extras_doc['state_note'] == full_mod.PREP_VARIANT_STATE_NOTES[screen_name]


# ===== 模拟后端 =====

def test_sim_backend_yields_no_receipt(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """装了模拟后端:观察器不产生回执、不跑实机读链(停光标由 analyze_screen 管,观察器不管)。"""
    monkeypatch.setattr(cw_sim_ports, '_BACKEND', object())
    monkeypatch.setattr(pmod, 'observe_prep_screen',
                        lambda *args, **kwargs: pytest.fail('模拟后端下不该跑实机读链'))

    assert pmod.BattlePrepObserver().observe(test_context, object(), None) is None
