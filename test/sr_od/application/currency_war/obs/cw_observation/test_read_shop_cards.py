"""``read_shop_cards`` 金币充足槽留证日志测试(文件镜像 src cw_observation.py)。

锁的设计约定(契约正文 = ``read_shop_cards`` docstring 与各 unknown/empty 分支的留证日志):

- ``gold`` > 0(金币充足):unknown/empty 槽逐槽记一条信息级留证日志(偶发
  card=None 取证),内容带槽号、判定值、亮度与 gold;判定结果本身不变;
- gold = 0 / None(金币不足或未读):不留证(金币 0 全 None 是灰带形态,已销案)。

驱动方式:真实 screen_info 的「商店牌-1..5」rect 上涂不同亮度带的合成帧,
收起识别标志与头像模板桩掉(与本断言无关);离线帧语义(不睡、不回抓实时帧)
由 ``offline_frame()`` 提供,终判稳定门在离线帧下保首读、单次判读。
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

import numpy as np
import pytest

import sr_od.application.currency_war.obs.cw_observation as obs
from one_dragon.base.screen import screen_utils
from sr_od.application.currency_war.kernel.cw_obs_core import SHOP_SCREEN_NAME
from sr_od.context.frame_source import offline_frame

_LOG_MARK = '[cw][read_shop_cards]'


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


def _evidence_msgs(caplog) -> list[str]:   # noqa: ANN001
    return [r.getMessage() for r in caplog.records if _LOG_MARK in r.getMessage()]


def test_gold_sufficient_logs_evidence_for_none_slots(
        shop_env, test_context, caplog) -> None:
    """金币充足:unknown/empty 槽逐槽留证(槽号+判定值+亮度+gold);判定结果不变。"""
    canvas = _shop_canvas(test_context)
    with caplog.at_level(logging.INFO), offline_frame():
        slots = obs.read_shop_cards(test_context, canvas, gold=7)
    assert [s.kind for s in slots] == ['empty', 'unknown', 'unknown', 'empty', 'empty'], \
        '留证日志不改变判定'
    msgs = _evidence_msgs(caplog)
    assert len(msgs) == 5, f'五个非内容槽各留一条,实际 {msgs}'
    assert '商店牌1 留证:判empty' in msgs[0] and '亮度30.0' in msgs[0] and 'gold=7' in msgs[0]
    assert '商店牌2 留证:判unknown-灰带无试用标' in msgs[1] and '亮度55.0' in msgs[1]
    assert '商店牌3 留证:判unknown-SIFT未命中' in msgs[2] and '试用=False' in msgs[2]
    assert all('商店牌4' in m or '商店牌5' in m for m in msgs[3:]), \
        f'牌4/5 空槽带也留证,实际 {msgs[3:]}'


def test_gold_insufficient_or_unread_stays_silent(
        shop_env, test_context, caplog) -> None:
    """金币不足(0)或没读到(None):分支照旧、零留证(灰带形态已销案,不刷日志)。"""
    canvas = _shop_canvas(test_context)
    for gold in (0, None):
        caplog.clear()
        with caplog.at_level(logging.INFO), offline_frame():
            slots = obs.read_shop_cards(test_context, canvas, gold=gold)
        assert [s.kind for s in slots] == ['empty', 'unknown', 'unknown', 'empty', 'empty'], \
            '不留证也不改变判定'
        assert _evidence_msgs(caplog) == [], f'gold={gold} 不应留证'
