"""货币战争 机心巧匠改装弹窗的读法测试(文件镜像 src cw_machinist_module_obs.py)。

锁的设计约定(标定 = 证据帧实测,证据帧已进 ``screens/`` fixture):

- 候选卡位随候选数重排(三卡间距 397 / 四卡 298)→ 候选定位 = 「候选卡带」内子带文字
  并簇:三卡 3 个 / 四卡 4 个;单字符价格角标与「Q」类噪声不成簇;
- 右侧元素(价格角标)按「卡名中心 ≤ x 里最靠右」归属;效果行按最近卡名中心归属
  (短行中心左偏时右侧规则会误归,最近规则等价于相邻卡名中心中点分界);
- 选中态无文字徽标 → 卡底白描边几何:已选帧 selected_slot = 卡 1 槽位 1,未选帧 None,
  border_orphan 全 False;
- 可点性 = 红提示条不在场(已选帧真,其余假);详情钮计数 = 候选数;
- 价格角标 OCR 不稳(漏读视 None 不伪造 0),测试只锁「读到的为真值」,不锁读取率。

真帧上的文字识别每张图只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

import types
from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.obs.cw_machinist_module_obs import (
    MACHINIST_MODULE_SCREEN,
    MachinistModuleCandidate,
    MachinistModuleFrameReading,
    _cost_int_of,
    _owner_nearest,
    _owner_right,
    cluster_machinist_names,
    read_machinist_module_frame,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext


_READINGS: dict[str, MachinistModuleFrameReading] = {}


def _require_frame(test_context: SrTestContext, state: str
                   ) -> MachinistModuleFrameReading:
    """加载一张机心巧匠改装存档图、认一遍;读数模块级缓存共用;缺图 skip。"""
    global _READINGS
    if state in _READINGS:
        return _READINGS[state]
    if not test_context.has_screen(MACHINIST_MODULE_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{MACHINIST_MODULE_SCREEN}/{state}.webp')
    _READINGS[state] = read_machinist_module_frame(
        test_context, test_context.load_screen(MACHINIST_MODULE_SCREEN, state))
    return _READINGS[state]


def test_cluster_and_cost_normalize() -> None:
    """并簇与价格角标归一:拆段卡名并回一簇(簇中心 = 均值);O/o/D 异体读作 0;
    多字符与零段不算价格。"""
    got = cluster_machinist_names([('反击', 500, 374), ('模组', 526, 374),
                                   ('导弹模组', 910, 374)])
    assert got == [('反击模组', 513, 374), ('导弹模组', 910, 374)], got
    assert _cost_int_of('O') == 0 and _cost_int_of('D') == 0
    assert _cost_int_of('1') == 1
    assert _cost_int_of('详情') is None and _cost_int_of('') is None


def test_owner_rules() -> None:
    """归属规则两例:右侧元素按「卡名中心 ≤ x 里最靠右」(三卡/四卡坐标各一套);
    效果行按最近卡名中心(短行中心左偏仍归本卡,中点分界)。"""
    cxs_3 = [513, 910, 1306]
    cxs_4 = [512, 810, 1107, 1406]
    # 三卡:角标 814 → 卡 0;详情 657 → 卡 0;比首卡名心还左 → None。
    assert _owner_right(cxs_3, 814) == 0
    assert _owner_right(cxs_3, 657) == 0
    assert _owner_right(cxs_3, 500) is None
    # 四卡:角标 1022 → 卡 1;比首卡名心还左 → None。
    assert _owner_right(cxs_4, 1022) == 1
    assert _owner_right(cxs_4, 100) is None
    # 效果行:行首 = 卡左 + 5 的短行,中心可落到本卡卡名中心左侧 → 最近规则仍归本卡;
    # 中点分界:两卡名心中点 (512+810)/2=661 以左归左卡,并列取左。
    assert _owner_nearest(cxs_4, 661) == 0
    assert _owner_nearest(cxs_4, 665) == 1
    assert _owner_nearest(cxs_4, 655) == 0
    assert _owner_nearest(cxs_4, 512) == 0


def test_three_cards_unselected(test_context: SrTestContext) -> None:
    """三卡未选帧(商店展开):候选 3、名原文、红条在场(ready 假)、未选、详情钮 3、
    孤儿描边 0;价格只读到卡 1 的 0(其余漏读 None,不伪造)。"""
    r = _require_frame(test_context, '三卡-商店展开')
    assert [c.name for c in r.candidates] == ['反击模组', '导弹模组', '响指模组'], \
        [c.name for c in r.candidates]
    assert r.ready is False
    assert r.selected_slot is None
    assert r.border_orphan is False
    assert r.detail_count == 3
    assert r.contradiction == ''
    assert [c.cost for c in r.candidates] == [0, None, None], \
        [c.cost for c in r.candidates]
    # 效果行归属:每卡 desc 非空且按最近规则归到本卡(卡 1 首行以效果开头)。
    assert all(c.desc for c in r.candidates)
    assert '反击' in r.candidates[0].desc
    assert '导弹' in r.candidates[1].desc and '响指' not in r.candidates[1].desc
    # 点击点落在卡面名字行(纵向两形态一致):y 在名字带画面区间 [355, 395]。
    assert all(355 <= c.cy <= 395 for c in r.candidates)


def test_four_cards_unselected(test_context: SrTestContext) -> None:
    """四卡未选帧:候选 4、卡位重排仍由子带定位、未选、ready 假、详情钮 4、
    孤儿描边 0;价格卡 2/3 = 0、其余漏读 None;卡 1 的 desc 以「对精英」开头。"""
    r = _require_frame(test_context, '四卡-未选')
    assert [c.name for c in r.candidates] == \
        ['精英杀手', '导弹模组', '响指模组', '战备升级'], \
        [c.name for c in r.candidates]
    assert r.ready is False and r.selected_slot is None
    assert r.border_orphan is False and r.detail_count == 4
    assert r.contradiction == ''
    assert [c.cost for c in r.candidates] == [None, 0, 0, None], \
        [c.cost for c in r.candidates]
    assert r.candidates[0].desc.startswith('对精英'), r.candidates[0].desc
    xs = [c.cx for c in r.candidates]
    assert xs == sorted(xs) and len(set(xs)) == 4, xs


def test_four_cards_selected(test_context: SrTestContext) -> None:
    """四卡已选帧(卡 1 已选):红条消失(ready 真)、selected_slot = 卡 1 槽位 1、
    孤儿描边 0、无矛盾——卡底白描边几何判定在真帧上成立(1 基换算唯一落点)。"""
    r = _require_frame(test_context, '四卡-卡1已选')
    assert r.ready is True, '选中后红提示条消失,确认可点'
    assert r.selected_slot == 1, r.selected_slot
    assert r.border_orphan is False
    assert r.detail_count == 4
    assert r.contradiction == ''


def test_cost_multiple_rows_take_max_x(monkeypatch: pytest.MonkeyPatch) -> None:
    """同候选多条价格行取 x 最大者(角标被拆读成两段时以更靠右的为准,非后者覆盖)。"""
    import one_dragon.base.screen.screen_utils as screen_utils
    import sr_od.application.currency_war.obs.cw_machinist_module_obs as mod
    from one_dragon.base.geometry.rectangle import Rect

    rows = [('反击模组', 513, 374), ('0', 800, 374), ('1', 814, 374)]
    monkeypatch.setattr(screen_utils, 'find_area',
                        lambda *a, **k: screen_utils.FindAreaResultEnum.FALSE)
    monkeypatch.setattr(mod, '_area_rect',
                        lambda ctx, name, screen: Rect(440, 150, 1660, 470))
    monkeypatch.setattr(mod, '_ocr', lambda ctx, screen, rect, **k: [
        types.SimpleNamespace(data=t, center=types.SimpleNamespace(x=x, y=y))
        for t, x, y in rows])
    import numpy as np

    r = mod.read_machinist_module_frame(object(), np.zeros((1080, 1920, 3), dtype=np.uint8))
    assert [c.cost for c in r.candidates] == [1], \
        [c.cost for c in r.candidates]


def test_contradiction_codes() -> None:
    """矛盾码各一例:红条为准('')/ border-without-ready /
    detail-count-exceeds-candidates。"""
    # 红条消失但描边漏检(selected_slot None)→ 红条为准,无矛盾。
    r = MachinistModuleFrameReading(
        candidates=[MachinistModuleCandidate(name='反击模组', cx=1, cy=1)],
        ready=True, detail_count=1)
    assert r.contradiction == ''
    # 描边说选了、红条说没选 → 两边都不可信。
    r = MachinistModuleFrameReading(
        candidates=[MachinistModuleCandidate(name='反击模组', cx=1, cy=1)],
        ready=False, selected_slot=1, detail_count=1)
    assert r.contradiction == 'border-without-ready'
    # 详情钮多于候选 → 名字漏读。
    r = MachinistModuleFrameReading(
        candidates=[MachinistModuleCandidate(name='反击模组', cx=1, cy=1)],
        ready=False, detail_count=3)
    assert r.contradiction == 'detail-count-exceeds-candidates'

