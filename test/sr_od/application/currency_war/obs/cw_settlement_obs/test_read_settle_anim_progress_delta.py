"""结算演出页「挑战进度」变化值读法测试(镜像 cw_settlement_obs.py 的
``read_settle_anim_progress_delta``;本文件按被测方法拆目录——cw_settlement_obs.py
的其余读法在 ``obs/test_cw_settlement_obs.py``)。

锁的设计约定(契约正文 = src ``read_settle_anim_progress_delta`` docstring):

- 心形宝石右边的读区优先:红字过滤、绿字过滤各识别一次,只有一边读到纯数字
  (字高折算回原尺寸后 ≥ 门槛)就是它,红字是负数、绿字是正数;
- 红绿两边都读到时不取任何一边,退到不限颜色识别一次、只认自带正负号的词;
- 1 倍读不到按放大档(2 倍)再试一遍;字高先折算回原尺寸再比门槛;
- 右边各档都没有,再看心形宝石下面的读区(不限颜色,只认自带正负号的词,不限字高);
- 读区没建档给空值(记告警)。

打桩用例(T3)的识别服务按「(读区, 档位, 颜色) → 词与框高」的剧本应答,不读真图;
真帧用例(T4)读 ``screens/货币战争-结算-演出/`` 的存档帧走真识别——演出页建档前
读区不在档,这四条红;写档后转绿。
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.base.geometry.rectangle import Rect
from sr_od.application.currency_war.obs import cw_settlement_obs as mod
from sr_od.application.currency_war.obs.cw_settlement_obs import (
    A_SETTLE_ANIM_DELTA_SIDE,
    A_SETTLE_ANIM_DELTA_UNDER,
    SETTLEMENT_ANIM_SCREEN,
    read_settle_anim_progress_delta,
)

#: 读区的建档坐标(与画面档 §建画面节一致;打桩用例按它们认「这次识别裁的是哪个读区」)。
_SIDE_RECT: Rect = Rect(1040, 455, 1210, 585)
_UNDER_RECT: Rect = Rect(860, 680, 1080, 800)
_FRAME: np.ndarray = np.zeros((1080, 1920, 3), dtype=np.uint8)


def _area(area_name: str, rect: Rect) -> SimpleNamespace:
    """画面档里的一个读区(``_area_rect`` 只用 ``area_name`` 和 ``pc_rect``)。"""
    return SimpleNamespace(area_name=area_name, pc_rect=rect)


def _loader(screen_registered: bool) -> SimpleNamespace:
    """``_area_rect`` 用的画面档替身:``screen_registered`` = 演出页在不在档。"""
    areas = [_area(A_SETTLE_ANIM_DELTA_SIDE, _SIDE_RECT),
             _area(A_SETTLE_ANIM_DELTA_UNDER, _UNDER_RECT)] \
        if screen_registered else []
    screen = SimpleNamespace(area_list=areas)
    return SimpleNamespace(
        screen_info_map={SETTLEMENT_ANIM_SCREEN: screen} if screen_registered else {},
        get_screen=lambda name: screen)


def _fake_ctx(script: dict, screen_registered: bool = True) -> SimpleNamespace:
    """识别服务替身:按剧本应答。剧本键 = (读区, 档位, 颜色),值 = [(词, 框高), ...];
    缺键 = 这次识别什么都没读到。档位靠图尺寸认(放大档的裁片放大了一倍)。"""
    def answer(image, color_range=None, rect=None, crop_first=True):
        if rect is _SIDE_RECT:
            area, scale = 'side', 1
        elif rect is _UNDER_RECT:
            area, scale = 'under', 1
        elif image.shape[:2] == (130 * 2, 170 * 2):
            area, scale = 'side', 2
        else:
            area, scale = 'under', 2
        if color_range is None:
            color = 'none'
        elif color_range is mod._SETTLE_ANIM_RED_RANGE:
            color = 'red'
        else:
            color = 'green'
        hits = script.get((area, scale, color), [])
        return [SimpleNamespace(data=text, h=h) for text, h in hits]

    return SimpleNamespace(
        ocr_service=SimpleNamespace(get_ocr_result_list=answer),
        screen_loader=_loader(screen_registered))


#: 放大档上字高 58 像素的识别框,折算回原图 29 像素,不到门槛 40。
_DEBRIS_H_AT_SCALE2: int = 58


@pytest.mark.parametrize('script,expected', [
    pytest.param(
        {('side', 1, 'red'): [('10', 55)]}, -10, id='红字读到10给-10'),
    pytest.param(
        {('side', 1, 'green'): [('2', 55)]}, 2, id='绿字读到2给2'),
    pytest.param(
        {('side', 2, 'red'): [('5', 100)]}, -5, id='1倍读不到2倍读到红字5给-5'),
    pytest.param(
        {('side', 1, 'red'): [('10', 55)], ('side', 1, 'green'): [('8', 55)],
         ('side', 1, 'none'): [('-6', 55)]}, -6,
        id='红绿两边都读到时取不限颜色那次的带号数'),
    pytest.param(
        {('side', 2, 'red'): [('7', _DEBRIS_H_AT_SCALE2)]}, None,
        id='2倍档字高58折算回29不到门槛不算'),
    pytest.param(
        {('side', 1, 'none'): [('46', 55)], ('under', 1, 'none'): [('83', 55)]},
        None, id='右边只有不带号的数下面也没有带号的数给空值'),
    pytest.param(
        {('side', 1, 'red'): [('8', 30)]}, None, id='字高不够的不算'),
    pytest.param(
        {('side', 1, 'red'): [('-18', 86)]}, -18, id='红路读到自带负号的词照取、符号弃用'),
    pytest.param(
        {('under', 1, 'none'): [('-41', 60)]}, -41, id='右边没有下面读到-41给-41'),
])
def test_read_rules_on_stubbed_ocr(script: dict, expected: int | None) -> None:
    """读法规则(识别打桩):颜色定正负号、两边都读到不取任何一边、放大档字高折算、
    下面读区兜底、读不到给空值。"""
    assert read_settle_anim_progress_delta(_fake_ctx(script), _FRAME) == expected


def test_missing_areas_read_nothing(
        caplog: pytest.LogCaptureFixture) -> None:
    """读区没建档:记一条告警、给空值,不发识别。"""
    called = []

    def answer(image, **kwargs):
        called.append(kwargs)
        return []

    ctx = SimpleNamespace(
        ocr_service=SimpleNamespace(get_ocr_result_list=answer),
        screen_loader=_loader(screen_registered=False))

    with caplog.at_level(logging.WARNING, logger='OneDragon'):
        assert read_settle_anim_progress_delta(ctx, _FRAME) is None
    assert called == [], '读区没建档不该发识别'
    assert any('读区没建档' in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize(('state', 'expected'), [
    ('进度加2', 2),
    ('进度减18', -18),
    ('打赢后演出中', None),
    ('轮败-点击空白加速', None),
], ids=['进度加2读2', '进度减18读-18', '打赢后演出中无带号数', '轮败演出中帧无带号数'])
def test_read_on_real_frames(test_context: SrTestContext, state: str,
                             expected: int | None) -> None:
    """存档帧走真识别:画面上带号的数读到真值,画面上没有带号的数给空值。"""
    if not test_context.has_screen(SETTLEMENT_ANIM_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{SETTLEMENT_ANIM_SCREEN}/{state}.webp')
    img = test_context.load_screen(SETTLEMENT_ANIM_SCREEN, state)

    assert read_settle_anim_progress_delta(test_context, img) == expected
