"""虚构叙事-荒腔走板弹窗识别器测试(desc 读数口径)。

锁:增益效果文本没读到是 null 不是空字符串;读到了照给。
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from test.conftest import SrTestContext

from sr_od.application.treasures_lightward.obs.recognizers.tl_pf_cacophony_recognizer import (
    SCREEN_NAME,
    TlPfCacophonyRecognizer,
)

#: 黑帧占位图:裁片切片要可索引数组,识别全靠 OCR 替身
_BLANK_IMAGE = np.zeros((1080, 1920, 3), dtype=np.uint8)


class _StubOcrService:
    """按调用序替身:第一次调用回全图 OCR 行,其余(名称行/角标行裁片)回空。"""

    def __init__(self, full_frame_lines: list[SimpleNamespace]) -> None:
        self._full = full_frame_lines
        self._calls = 0

    def get_ocr_result_list(self, **kwargs: object) -> list:
        self._calls += 1
        if self._calls == 1:
            return self._full
        return []


def test_unread_desc_maps_to_none() -> None:
    """整帧一无所读:三条增益的 desc 是 null,name 是 null,equipped 是 false。"""
    ctx = SimpleNamespace(ocr_service=_StubOcrService([]))
    view = TlPfCacophonyRecognizer().recognize(ctx, _BLANK_IMAGE, None)
    assert view['node_no'] is None
    assert [b['desc'] for b in view['buffs']] == [None, None, None]
    assert all(b['name'] is None and b['equipped'] is False for b in view['buffs'])


def test_read_desc_kept_unread_card_is_none() -> None:
    """卡内读到文本 desc 照给;没读到的卡 desc 是 null(同帧两种情形并存)。"""
    lines = [
        SimpleNamespace(data='节点1', x=100, y=60, w=60, h=30),
        SimpleNamespace(data='造成伤害提高50%', x=850, y=250, w=300, h=40),
    ]
    ctx = SimpleNamespace(ocr_service=_StubOcrService(lines))
    view = TlPfCacophonyRecognizer().recognize(ctx, _BLANK_IMAGE, None)
    assert view['node_no'] == 1
    assert view['buffs'][0]['desc'] == '造成伤害提高50%'
    assert view['buffs'][2]['desc'] is None


def test_real_frame_desc_not_empty_string(test_context: SrTestContext) -> None:
    """实机帧上读到的 desc 是字符串(映射不碰读到的值,不给 null)。"""
    state = '弹窗-节点一'
    if not test_context.has_screen(SCREEN_NAME, state):
        pytest.skip(f'存档截图缺失:screens/{SCREEN_NAME}/{state}.webp')
    view = TlPfCacophonyRecognizer().recognize(
        test_context, test_context.load_screen(SCREEN_NAME, state),
        test_context.screen_loader.screen_info_map[SCREEN_NAME],
    )
    for buff in view['buffs']:
        assert buff['desc'] is None or isinstance(buff['desc'], str) and buff['desc']
