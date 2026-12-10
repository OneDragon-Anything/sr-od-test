"""``read_shop_cards`` 金币充足槽留证日志测试(文件镜像 src cw_observation.py)。

锁的设计约定(契约正文 = ``read_shop_cards`` docstring 与各 unknown/empty 分支的留证日志):

- ``gold`` > 0(金币充足):unknown 槽(偶发识别失败 = 取证目标)逐槽记一条
  info 留证日志,empty 槽(后槽未解锁等常态占位带)降 debug 防噪音;内容带
  槽号、判定值、亮度与 gold;判定结果本身不变;
- gold = 0 / None(金币不足或未读):两档都不留证(金币 0 全 None 是灰带形态,
  已销案)。

驱动方式:真实 screen_info 的「商店牌-1..5」rect 上涂不同亮度带的合成帧,
覆盖 empty / 灰带 / SIFT-miss 三种日志形态(area 缺失分支仅一行日志、需删建档
rect 才触发,不入覆盖);收起识别标志与头像模板桩掉(与本断言无关);离线帧
语义(不睡、不回抓实时帧)由 ``offline_frame()`` 提供,终判稳定门在离线帧下
保首读、单次判读。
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
