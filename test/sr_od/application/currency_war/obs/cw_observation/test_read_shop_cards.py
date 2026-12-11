"""``read_shop_cards`` 金币充足槽留证日志 + 买不起压暗牌读数测试(文件镜像 src cw_observation.py)。

锁的设计约定(契约正文 = ``read_shop_cards`` docstring 与各 unknown/empty 分支的留证日志;
压暗牌读数设计出处 = 2026-12-11-cw-shop-card-none 迭代 design §2.2/§2.4/§2.5):

- ``gold`` > 0(金币充足):unknown 槽(偶发识别失败 = 取证目标)逐槽记一条
  info 留证日志,empty 槽(后槽未解锁等常态占位带)降 debug 防噪音;内容带
  槽号、判定值、亮度与 gold;判定结果本身不变;
- gold = 0 / None(金币不足或未读):两档都不留证(买不起的牌卡面压暗属游戏
  常态渲染,修后照常读出;留证只针对偶发识别失败,不再是金币 0 帧的常态);
- 买不起压暗的牌:名字条白字放行头像识别,名字、费用照常读出;每张内容牌
  另标买不买得起(粉红 = False,白 = 金币 ≥ 徽章读数,失读 = None);
  空槽照旧 empty,头像认成两个候选分不开的槽照旧 unknown(不猜)。

驱动方式:留证用真实 screen_info 的「商店牌-1..5」rect 上涂不同亮度带的合成帧,
覆盖 empty / 灰带 / SIFT-miss 三种日志形态(area 缺失分支仅一行日志、需删建档
rect 才触发,不入覆盖);压暗牌用真存档帧(同目录「买不起压暗-」前缀样本帧)。
收起识别标志桩掉;留证用例头像模板桩掉(与本断言无关),压暗牌用例用真模板;
离线帧语义(不睡、不回抓实时帧)由 ``offline_frame()`` 提供,终判稳定门在
离线帧下保首读、单次判读。
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

import numpy as np
import pytest

from one_dragon.base.screen import screen_utils
from one_dragon.utils import cv2_utils
from one_dragon.utils.file_utils import get_project_root
from sr_od.application.currency_war.kernel.cw_obs_core import SHOP_SCREEN_NAME
from sr_od.application.currency_war.obs import cw_observation as obs
from sr_od.context.frame_source import offline_frame

_LOG_MARK = '[cw][read_shop_cards]'

_FRAME_DIR = get_project_root() / 'sr-od-test' / 'screens' / '货币战争-备战-开商店'

#: 样本帧名 → (注入金币, 五槽期望 [(kind, 名字, 徽章读数, 买不买得起, 是否试用)]),
#: 断言元组逐槽对照(设计出处 = design §2.7 四帧逐槽表)。
DIMMED_FRAMES: dict[str, tuple[int, list[tuple]]] = {
    '买不起压暗-金币0-前3槽买空-两张试用压暗.webp': (0, [
        ('empty', None, None, None, None)] * 3 + [
        ('content', '景元', 1, False, True),
        ('content', '忘归人', 1, False, True)]),
    '买不起压暗-金币0-刚刷新-五张全买不起.webp': (0, [
        ('content', '刻律德菈', 1, False, True),
        ('content', '遐蝶', 3, False, False),
        ('content', '那刻夏', 1, False, True),
        ('content', '白露', 2, False, False),
        ('content', '那刻夏', 1, False, True)]),
    '买不起压暗-金币1-第1槽认不出.webp': (1, [
        ('unknown', None, None, None, None),
        ('content', '千冶·刃', 4, False, False),
        ('content', '星期日', 2, False, False),
        ('content', '忘归人', 1, True, True),
        ('content', '大黑塔', 2, False, True)]),
    '买不起压暗-金币0-两张认不出-第5槽空.webp': (0, [
        ('unknown', None, None, None, None),
        ('unknown', None, None, None, None),
        ('content', '长夜月', 1, False, False),
        ('content', '开拓者', 3, False, False),
        ('empty', None, None, None, None)]),
}

#: 样本帧名 → 帧图(模块内只读一次盘)。
_FRAME_CACHE: dict[str, np.ndarray] = {}


def _dimmed_frame(name: str) -> np.ndarray:
    img = _FRAME_CACHE.get(name)
    if img is None:
        img = cv2_utils.read_image(str(_FRAME_DIR / name))
        assert img is not None, f'fixture 缺失: {name}'
        assert img.shape[:2] == (1080, 1920), name
        _FRAME_CACHE[name] = img
    return img


@pytest.fixture()
def shop_open_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """收起识别标志恒命中(真帧上都命中;桩掉省一次全帧识别)。"""
    monkeypatch.setattr(screen_utils, 'find_area_in_screen',
                        lambda *a, **k: SimpleNamespace(value=1))


@pytest.fixture()
def shop_env(monkeypatch: pytest.MonkeyPatch):
    """桩掉与留证断言无关的门:收起识别标志恒命中、头像模板不加载。"""
    monkeypatch.setattr(screen_utils, 'find_area_in_screen',
                        lambda *a, **k: SimpleNamespace(value=1))
    monkeypatch.setattr(obs, 'ensure_portrait_templates', lambda ctx: None)


def _shop_canvas(ctx) -> np.ndarray:   # noqa: ANN001
    """合成开商店帧:牌1 涂空槽亮度带(30)、牌2 涂灰带(55)、牌3 涂内容亮度带(90)、
    牌4/5 留全黑(空槽带);返回 RGB 画布。"""
    si = ctx.screen_loader.get_screen(SHOP_SCREEN_NAME)
    rects = {int(a.area_name.split('-')[1]): a.pc_rect for a in si.area_list
             if a.area_name.startswith('商店牌-') and a.pc_rect is not None
             and len(a.area_name.split('-')) == 2}
    assert set(rects) == {1, 2, 3, 4, 5}, '画面档应有商店牌-1..5'
    canvas = np.zeros((1080, 1920, 3), dtype=np.uint8)
    for slot, value in ((1, 30), (2, 55), (3, 90)):
        r = rects[slot]
        canvas[r.y1:r.y2, r.x1:r.x2] = value
    return canvas


def _evidence_records(caplog) -> list:   # noqa: ANN001
    return [r for r in caplog.records if _LOG_MARK in r.getMessage()]


def test_gold_sufficient_logs_evidence_for_none_slots(
        shop_env, test_context, caplog) -> None:
    """金币充足:unknown 槽留证走 info、empty 槽(常态空槽)降 debug;
    内容带槽号+判定值+亮度+gold;判定结果不变。"""
    canvas = _shop_canvas(test_context)
    with caplog.at_level(logging.DEBUG), offline_frame():
        slots = obs.read_shop_cards(test_context, canvas, gold=7)
    assert [s.kind for s in slots] == ['empty', 'unknown', 'unknown', 'empty', 'empty'], \
        '留证日志不改变判定'
    records = _evidence_records(caplog)
    assert len(records) == 5, f'五个非内容槽各留一条,实际 {len(records)}'
    assert all(r.levelno == logging.INFO for r in records[1:3]), \
        'unknown 槽(取证目标)走 info'
    assert all(r.levelno == logging.DEBUG for r in records if r.levelno != logging.INFO), \
        'empty 槽(常态空槽)降 debug'
    m2, m3 = records[1].getMessage(), records[2].getMessage()
    assert '商店牌2 留证:判unknown-灰带无试用标' in m2 and '亮度55.0' in m2
    assert '商店牌3 留证:判unknown-SIFT未命中' in m3 and '试用=False' in m3
    debug_msgs = [r.getMessage() for r in records if r.levelno == logging.DEBUG]
    assert len(debug_msgs) == 3 and all(
        '留证:判empty' in m and 'gold=7' in m for m in debug_msgs), \
        f'牌1/4/5 空槽带留 debug(判定值+gold 齐全),实际 {debug_msgs}'


def test_gold_insufficient_or_unread_stays_silent(
        shop_env, test_context, caplog) -> None:
    """金币不足(0)或没读到(None):分支照旧、两档都零留证(灰带形态已销案,不刷日志)。"""
    canvas = _shop_canvas(test_context)
    for gold in (0, None):
        caplog.clear()
        with caplog.at_level(logging.DEBUG), offline_frame():
            slots = obs.read_shop_cards(test_context, canvas, gold=gold)
        assert [s.kind for s in slots] == ['empty', 'unknown', 'unknown', 'empty', 'empty'], \
            '不留证也不改变判定'
        assert _evidence_records(caplog) == [], f'gold={gold} 不应留证'


# ===== 买不起压暗牌:名字条白字放行、费用粉红照读、买不买得起另标(design §2.2/§2.4)=====

@pytest.mark.parametrize(('frame_name', 'gold_expected'),
                         sorted(DIMMED_FRAMES.items()))
def test_dimmed_cards_read_with_affordable(
        shop_open_flag, test_context, frame_name: str,
        gold_expected: tuple[int, list[tuple]]) -> None:
    """买不起压暗的牌:名字、费用照常读出,买不买得起另标(粉红 = False;
    白字且金币够 = True);空槽照旧 empty;头像认成两个候选分不开的槽照旧
    unknown(不猜)。四张真存档帧逐槽对照。"""
    gold, expected = gold_expected
    img = _dimmed_frame(frame_name)
    badges: dict[int, int | None] = {}
    affordable: dict[int, bool | None] = {}
    with offline_frame():
        slots = obs.read_shop_cards(test_context, img, badge_costs=badges,
                                    gold=gold, affordable=affordable)
    assert slots is not None
    got = [(s.kind, s.card.name if s.card else None,
            badges.get(i + 1), affordable.get(i + 1),
            bool(s.card.trial) if s.card else None)
           for i, s in enumerate(slots)]
    assert got == [tuple(e) for e in expected], f'{frame_name} 逐槽读数'


def test_affordable_three_states(
        shop_open_flag, test_context, monkeypatch: pytest.MonkeyPatch) -> None:
    """买不买得起三态:白字且金币够 = True;白字金币不够 = False;粉红 = False
    (数字没读出也是);白字而金币或徽章有一个没读到 = None;两种字形都不在 =
    None。不传 ``affordable`` 字典时不记,读牌照常。"""
    templates: dict = {'x': None}   # 非 None 即进头像识别;identify_character 另行打桩恒命中
    monkeypatch.setattr(obs, 'ensure_portrait_templates', lambda ctx: templates)
    monkeypatch.setattr(obs, 'identify_character', lambda *a, **k: ('x', 99))
    monkeypatch.setattr(obs, 'resolve_char_name', lambda _aid: '景元')
    img = np.full((1080, 1920, 3), 100, dtype=np.uint8)
    cases = [
        (('white', 2), 2, True), (('white', 2), 1, False),
        (('pink', 2), 9, False), (('pink', None), 9, False),
        (('pink', None), None, False),
        (('white', None), 9, None), (('white', 2), None, None),
        (('', None), 9, None),
    ]
    for (form, badge), gold_val, want in cases:
        monkeypatch.setattr(obs, 'read_shop_card_cost_form',
                            lambda ctx, scr, i, _f=form, _b=badge:
                            (_b, _f) if i == 1 else (None, ''))
        affordable: dict[int, bool | None] = {}
        with offline_frame():
            slots = obs.read_shop_cards(test_context, img, gold=gold_val,
                                        affordable=affordable)
        assert slots is not None and slots[0].kind == 'content'
        assert affordable == {1: want, 2: None, 3: None, 4: None, 5: None}, \
            f'形态={form} 徽章={badge} 金币={gold_val}'
    with offline_frame():
        slots = obs.read_shop_cards(test_context, img, gold=9)
    assert slots is not None and slots[0].kind == 'content', \
        '不传 affordable 字典:不记,读牌结果照常'


def test_evidence_log_carries_name_white_and_cost_pink(
        shop_open_flag, test_context, caplog) -> None:
    """留证行带「名字带白字」与「费用粉红」两个像素数(后续样本分流用):
    0936 帧(金币 1)槽 1 SIFT 未命中,行内容逐字段可分。"""
    img = _dimmed_frame('买不起压暗-金币1-第1槽认不出.webp')
    with caplog.at_level(logging.DEBUG), offline_frame():
        obs.read_shop_cards(test_context, img, gold=1)
    msgs = [r.getMessage() for r in caplog.records
            if _LOG_MARK in r.getMessage() and 'SIFT未命中' in r.getMessage()]
    assert len(msgs) == 1 and '商店牌1' in msgs[0]
    assert '名字带白字336px' in msgs[0] and '费用粉红214px' in msgs[0]
