"""货币战争 策划事件(银狼升星二选一)画面的读法测试(文件镜像 src cw_planner_obs.py)。

锁的设计约定:

- 左右两卡的文字:整帧文字识别一次,文字按中心点落在哪张卡的建档矩形里归到那张卡;两卡恒在,没读到字 = 空串;
- 任一张卡区域没建档:不读文字,记下缺的区域名(不拿兜底矩形静默降级);
- 点卡身的点 = 卡矩形中心 x、纵向按比例取并被「详情」按钮避让线压住;区域没建档 = None。

真帧上的文字识别只跑一次(模块级缓存)。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs.cw_planner_obs import (
    CARD_AREAS,
    DETAIL_MARGIN_RATIO,
    PLANNER_SCREEN,
    SELECT_Y_RATIO,
    PlannerFrameReading,
    planner_card_point,
    read_planner_frame,
)

_FRAME: tuple[str, str] = (PLANNER_SCREEN, '骇入二选一')
_READING: PlannerFrameReading | None = None


def _reading(test_context: SrTestContext) -> PlannerFrameReading:
    global _READING
    if _READING is None:
        if not test_context.has_screen(*_FRAME):
            pytest.skip(f'存档截图缺失:screens/{_FRAME[0]}/{_FRAME[1]}.webp')
        _READING = read_planner_frame(test_context, test_context.load_screen(*_FRAME))
    return _READING


def test_archive_frame_reads_both_cards(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """归档帧(亲自看图核对:左卡「敌人有概率变成扑满。扑满病毒」,右卡「提升费用至4费，变为1星银狼LV.999。银狼LV.999」):
    两项恒在、槽位 1 左 2 右,文字各归各卡。"""
    texts = [o.text for o in _reading(test_context).options]
    assert [o.slot for o in _reading(test_context).options] == [1, 2]
    assert '扑满病毒' in texts[0] and '提升费用至4费' in texts[1], texts
    assert '扑满病毒' not in texts[1] and '提升费用' not in texts[0], '两卡文字不能串'


def test_card_point_from_archived_rect(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点卡身的点由建档矩形推出:中心 x;纵向 = 顶部往下 71%(没碰到详情钮避让线时)。
    建档矩形 左 [560,180,1030,455] / 右 [1065,180,1545,455] → (795,375) / (1305,375);
    右卡区域没建档 → None。"""
    left = test_context.screen_loader.get_area(PLANNER_SCREEN, CARD_AREAS[0]).pc_rect
    y = left.y1 + int(left.height * SELECT_Y_RATIO)
    assert y < left.y2 - int(left.height * DETAIL_MARGIN_RATIO), '这个布局下点击点落在避让线上方'

    left_pt = planner_card_point(test_context, 1)
    right_pt = planner_card_point(test_context, 2)
    assert left_pt is not None and (left_pt.x, left_pt.y) == (795, 375)
    assert right_pt is not None and (right_pt.x, right_pt.y) == (1305, 375)

    import sr_od.application.currency_war.obs.cw_planner_obs as mod

    real = mod._area_rect
    monkeypatch.setattr(mod, '_area_rect',
                        lambda ctx, name, screen_name=None: None if name == CARD_AREAS[1]
                        else real(ctx, name, screen_name))
    assert planner_card_point(test_context, 2) is None
    r = read_planner_frame(test_context, test_context.load_screen(*_FRAME))
    assert r.missing_area == CARD_AREAS[1] and r.options == []
