"""货币战争 祈愿试炼画面的读法 + 观察函数 + 画面观察器测试
(镜像 obs/cw_wish_trial_obs.py 与 cw_screen_wish_trial_observer.py)。

锁的设计约定:

- 各卡目标文字从全屏 OCR 读,文字按 x 近邻分到各卡桶、桶内按读出顺序空格拼接;归档帧三桶
  「金币 累计刷新10次」/ 空 / 「命运圣杯星徽 进行一场难度3及以上的遭遇节点战斗」;
- 纵向只收名称行 + 说明行范围内的文字(数量角标那一行不收);离最近卡太远的文字不收;
- 点击点 = (卡 x 中心, 卡身 y) 固定几何,与文字同序等长;
- 这个画面没有观察失败态:空桶照样上报,有对局上下文就写;没有对局上下文 / 历史图不写、读数照样给。

真帧上的文字识别只跑一次(模块级缓存)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_wish_trial_obs import (
    CARD_XS,
    CARD_Y,
    WISH_TRIAL_SCREEN,
    WishTrialFrameReading,
    read_wish_trial_frame,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_wish_trial_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_wish_trial_observer import (
    WishTrialObserver,
    wish_trial_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 归档帧真值(三桶,中桶空)。
_FRAME_TRUTH: list[str] = [
    '金币 累计刷新10次', '', '命运圣杯星徽 进行一场难度3及以上的遭遇节点战斗']
_POINTS = [(x, CARD_Y) for x in CARD_XS]
_READING: WishTrialFrameReading | None = None


def _require_reading(test_context: SrTestContext) -> WishTrialFrameReading:
    global _READING
    if _READING is not None:
        return _READING
    if not test_context.has_screen(WISH_TRIAL_SCREEN, '祈愿试炼'):
        pytest.skip(f'存档截图缺失:screens/{WISH_TRIAL_SCREEN}/祈愿试炼.webp')
    _READING = read_wish_trial_frame(
        test_context, test_context.load_screen(WISH_TRIAL_SCREEN, '祈愿试炼'))
    return _READING


def _fake_ctx(monkeypatch: pytest.MonkeyPatch, items: list) -> SimpleNamespace:
    """一个只带 OCR 服务的假上下文:``items`` = [(文字, cx, cy)] 直接当 OCR 结果。"""
    ctx = SimpleNamespace()
    ctx.ocr_service = SimpleNamespace(
        get_ocr_result_list=lambda screen, crop_first=False: [
            SimpleNamespace(data=t, x=cx - 10, w=20, y=cy - 5, h=10) for t, cx, cy in items])
    return ctx


def test_archive_frame_reads_three_buckets(test_context: SrTestContext) -> None:
    """归档帧:三桶目标文字 = 真值(中桶空——中间没卡);点击点 = (卡 x 中心, 卡身 y)。"""
    r = _require_reading(test_context)
    assert r.options == _FRAME_TRUTH
    assert r.points == _POINTS


def test_bucket_filters_by_y_range_and_x_distance(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """分桶只收纵向在 [300, 400] 内的文字(数量角标 y≈280 不收);离最近卡 ≥ 160 的文字不收;
    同桶多条按读出顺序空格拼接。"""
    from sr_od.application.currency_war.obs.cw_wish_trial_obs import read_objectives
    ctx = _fake_ctx(monkeypatch, [
        ('×4', 660, 280),                 # 数量角标:y 不在范围,不收
        ('累计刷新', 650, 325),           # 左卡名称行
        ('10次', 670, 397),               # 左卡说明行 → 同桶拼接
        ('无关文字', 1800, 350),          # 离最近卡(1260)540,不收
        ('获得20金币', 1260, 325),        # 右卡
    ])
    assert read_objectives(ctx, object()) == ['累计刷新 10次', '', '获得20金币']


def test_observe_writes_both_domains_and_extras_match(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;目标文字与点击点同门写进状态容器;给 agent 的结果同源同帧。
    空桶照样写(没有观察失败态)。"""
    _require_reading(test_context)
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_wish_trial_frame',
                        lambda ctx, screen: reads.append(screen) or _READING)

    receipt = WishTrialObserver().observe(test_context, object(), None)

    assert len(reads) == 1
    assert match.gs.wish_trial_opts.value == _FRAME_TRUTH
    assert match.gs.wish_trial_opts_xy.value == _POINTS
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['extras'] == {'options': _FRAME_TRUTH, 'option_points': _POINTS}
    assert set(receipt['extras']) == set(WishTrialObserver.extras_doc)


def test_observer_without_match_or_on_history_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文 / 传图片路径读的历史图:都不写,回执原因写明,读数照样给 agent。"""
    _require_reading(test_context)
    monkeypatch.setattr(omod, 'read_wish_trial_frame', lambda ctx, screen: _READING)
    monkeypatch.setattr(omod, 'report_screen_wish_trial_obs',
                        lambda gs, obs: pytest.fail('不该写状态'))

    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    r1 = WishTrialObserver().observe(test_context, object(), None)
    assert r1['written'] is False and r1['reason'] == NO_MANUAL_MATCH_REASON
    assert r1['extras'] == wish_trial_extras_of(_READING)

    session = SimpleNamespace()
    monkeypatch.setattr(test_context, 'cw_match',
                        SimpleNamespace(session=session, gs=game_state_of(session)), raising=False)
    with offline_frame():
        r2 = WishTrialObserver().observe(test_context, object(), None)
    assert r2['written'] is False and r2['reason'] == OFFLINE_FRAME_REASON
    assert r2['extras'] == wish_trial_extras_of(_READING)
