"""货币战争 梦境交织共舞弹窗的读法测试(文件镜像 src cw_dream_dance_obs.py)。

锁的设计约定(标定 = 探索报告 explore.md §3 四帧,证据帧已进 ``screens/`` fixture):

- 候选卡位随候选数重排 → 候选定位 = 「候选卡带」内纵向三子带文字识别:名字子带出候选
  (单字符记号「J/V」与「详情」不算名字,拆成多段的名字并回一簇),两卡 2 个 / 三卡 3 个;
- 「已选择」标记按「标记 x + 固定偏移」与候选名字中心 x 就近归属(110 像素门内唯一):
  initial 全假 / selected1 仅花火 / selected2 花火+长夜月 / 三卡 花火+长夜月(黑天鹅假);
- 可点性 = 红提示条不在场(selected2 真,其余假);详情钮计数 = 详情子带「详情」数;
- 纯函数单测:并簇、三带筛选、110 像素归属门、矛盾三码。

真帧上的文字识别每张图只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.obs.cw_dream_dance_obs import (
    DREAM_DANCE_SCREEN,
    DreamDanceFrameReading,
    cluster_dream_names,
    read_dream_dance_frame,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext


_READINGS: dict[str, DreamDanceFrameReading] = {}


def _require_frame(test_context: SrTestContext, state: str) -> DreamDanceFrameReading:
    """加载一张梦境交织共舞存档图、认一遍;读数模块级缓存共用;缺图 skip。"""
    global _READINGS
    if state in _READINGS:
        return _READINGS[state]
    if not test_context.has_screen(DREAM_DANCE_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{DREAM_DANCE_SCREEN}/{state}.webp')
    _READINGS[state] = read_dream_dance_frame(
        test_context, test_context.load_screen(DREAM_DANCE_SCREEN, state))
    return _READINGS[state]


def test_cluster_and_band_filter() -> None:
    """并簇与三带筛选:「J/V」单字符与「详情」剔出名字带;拆段名字并回一簇(簇中心 = 均值)。"""
    # 名字筛选由簇结果间接锁:单字符不成簇、「详情」被剔;拆两段的名字簇中心 x = (820+850)/2 = 835。
    got = cluster_dream_names([('花', 820, 357), ('火', 850, 357), ('长夜月', 1164, 357)])
    assert got == [('花火', 835, 357), ('长夜月', 1164, 357)], got


def test_two_card_initial(test_context: SrTestContext) -> None:
    """两卡未选帧(initial):候选 2、全假、红条在场(ready 假)、详情钮 2、孤儿标记 0。"""
    r = _require_frame(test_context, 'initial')
    assert [c.name for c in r.candidates] == ['花火', '长夜月'], \
        [c.name for c in r.candidates]
    assert all(not c.selected for c in r.candidates)
    assert r.ready is False
    assert r.detail_count == 2
    assert r.orphan_marks == 0
    assert r.contradiction == ''
    # 点击点落在卡面名字行(纵向两卡一致):y 在名字带画面区间 [325, 390]。
    assert all(c.xy is not None and 325 <= c.xy[1] <= 390 for c in r.candidates)


def test_two_card_selected_progression(test_context: SrTestContext) -> None:
    """已选进程:selected1 仅花火真;selected2 花火+长夜月真、红条消失(ready 真)。"""
    s1 = _require_frame(test_context, 'selected1')
    assert [c.selected for c in s1.candidates] == [True, False], s1.candidates
    assert s1.ready is False
    assert s1.detail_count == 2 and s1.orphan_marks == 0
    assert s1.contradiction == ''
    s2 = _require_frame(test_context, 'selected2')
    assert [c.selected for c in s2.candidates] == [True, True], s2.candidates
    assert s2.ready is True, '选满 2 名红条消失,确认可点'
    assert s2.detail_count == 2 and s2.orphan_marks == 0
    # 红条为准:已选满 + 标记齐 = 无矛盾。
    assert s2.contradiction == ''


def test_three_card_form(test_context: SrTestContext) -> None:
    """三卡形态:候选 3(花火/长夜月/黑天鹅,卡位重排仍由子带定位)、前二已选、黑天鹅假;
    已选满 2 名 → 红条不在场、确认可点(ready 真,confirm-only 入口)。"""
    r = _require_frame(test_context, '三卡形态')
    assert [c.name for c in r.candidates] == ['花火', '长夜月', '黑天鹅'], \
        [c.name for c in r.candidates]
    assert [c.selected for c in r.candidates] == [True, True, False], r.candidates
    assert r.ready is True, '已选满 2 名,红提示条不在场'
    assert r.detail_count == 3 and r.orphan_marks == 0
    assert r.contradiction == ''
    # 卡位重排:三卡候选点击点 x 各自不同且横向递增(动态定位,不依赖固定卡位)。
    xs = [c.xy[0] for c in r.candidates]
    assert xs == sorted(xs) and len(set(xs)) == 3, xs


def test_m49_live_frames(test_context: SrTestContext) -> None:
    """bot 自动局两帧(局 49,均为两卡形态):候选名原文与看图一致、未选、红条在场;
    实机采集帧回归(动态定位 + 红条判可点性在真局帧上成立)。"""
    a = _require_frame(test_context, 'm49-未建档')
    b = _require_frame(test_context, 'm49-再现')
    assert [(c.name, c.selected) for c in a.candidates] == [('黑天鹅', False), ('长夜月', False)]
    assert [(c.name, c.selected) for c in b.candidates] == [('长夜月', False), ('花火', False)]
    for r in (a, b):
        assert r.ready is False and r.detail_count == 2 and r.orphan_marks == 0
        assert r.contradiction == ''


def test_contradiction_codes() -> None:
    """矛盾三码各一例:红条为准('')/ marks-without-ready / detail-count-exceeds-candidates。"""
    from sr_od.application.currency_war.obs.cw_dream_dance_obs import DreamDanceCandidate
    # 红条消失但标记漏读(只读到 1)→ 红条为准,无矛盾。
    r = DreamDanceFrameReading(
        candidates=[DreamDanceCandidate(name='花火', xy=(1, 1), selected=True),
                    DreamDanceCandidate(name='长夜月', xy=(2, 2))],
        ready=True, detail_count=2)
    assert r.contradiction == ''
    # 标记说选满、红条说没满 → 帧自相矛盾。
    r = DreamDanceFrameReading(
        candidates=[DreamDanceCandidate(name='花火', xy=(1, 1), selected=True),
                    DreamDanceCandidate(name='长夜月', xy=(2, 2), selected=True)],
        ready=False, detail_count=2)
    assert r.contradiction == 'marks-without-ready'
    # 详情钮多于候选 → 名字漏读。
    r = DreamDanceFrameReading(
        candidates=[DreamDanceCandidate(name='花火', xy=(1, 1))],
        ready=False, detail_count=3)
    assert r.contradiction == 'detail-count-exceeds-candidates'
