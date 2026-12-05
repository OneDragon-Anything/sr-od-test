"""白厄「可转化」标记识别(``marker_score`` 亮紫占比 + ``read_convert_marker`` 定位 +
``resolve_marker_seen`` 复看规则)回归。

锁的设计约定(标定依据见 src cw_convert_marker.py 的常量注释):
- 在场判定:白厄卡片区域顶部的小范围里,亮紫像素占比过门槛 0.15 = 标记在
  (有标记的归档帧 0.37);
- 分离度:白厄在场、没有标记的归档帧里,前后排每一格的读数都不到门槛
  (白厄的卡片是其中一格);
- 搜索范围窄:卡片别处的紫色元素(下半部)不进统计;卡片区域出了画面按纯黑算;
- 定位:白厄在前排用画面档「前排-N」的区域,在后排用后排槽位表;
  不在上阵的前后排、区域取不到 → None;
- 复看规则:单帧看到 → 在;没看到、本节点已确认过不在 → 不在;否则复看,
  看到一次 → 在,连续 3 次没看到 → 不在;没有复看手段按单帧判。

fixture(画面名, 状态名):convert_marker_on_back4(标记在,白厄在后排第 4 格;出战钮是「选择主角」形态,
所以归在 货币战争-备战-选择主角/)、convert_marker_off_phainon_deployed(白厄在场、标记不在;
货币战争-备战/)。缺帧 → skip。
"""
from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np
import pytest

from one_dragon.base.geometry.rectangle import Rect
from sr_od.application.currency_war.kernel.cw_game_state import Unit
from sr_od.application.currency_war.obs import cw_convert_marker as mod

if TYPE_CHECKING:
    from cv2.typing import MatLike

#: 白厄在标记帧里的卡片区域(画面档「后排-4」pc_rect)。
_PHAINON_RECT = Rect(967, 600, 1097, 739)
#: 前排 4 格加后排前 6 格的卡片区域(画面档「前排-N」「后排-N」pc_rect)。
_SLOT_RECTS = [
    Rect(677, 329, 810, 467), Rect(823, 329, 951, 467), Rect(969, 329, 1097, 467),
    Rect(1109, 329, 1241, 467),
    Rect(534, 600, 675, 739), Rect(679, 600, 814, 739), Rect(823, 600, 953, 739),
    Rect(967, 600, 1097, 739), Rect(1111, 600, 1241, 739), Rect(1255, 600, 1385, 739),
]
_FRAME_ON = ('货币战争-备战-选择主角', 'convert_marker_on_back4')
_FRAME_OFF = ('货币战争-备战', 'convert_marker_off_phainon_deployed')


def _screens_dir() -> Path:
    """向上定位中央归档库 ``screens/``(同 test_cw_aura_cursor 手法)。"""
    p = Path(__file__)
    while p != p.parent:
        cand = p / 'screens'
        if cand.is_dir() and any(cand.glob('*/*.webp')):
            return cand
        p = p.parent
    raise RuntimeError('未找到 screens/ 归档库')


@cache
def _load_frame(frame: tuple[str, str]) -> MatLike:
    """读归档帧(RGB 口径,``frame`` = (画面名, 状态名));缺帧 skip。一张帧只读一次,供全部断言共用。"""
    f = _screens_dir() / frame[0] / f'{frame[1]}.webp'
    if not f.is_file():
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


@cache
def _score(frame: tuple[str, str], rect_idx: int) -> float | None:
    return mod.marker_score(_load_frame(frame), _SLOT_RECTS[rect_idx])


def _reading(seen: bool) -> mod.ConvertMarkerReading:
    return mod.ConvertMarkerReading(row='back', slot=4, rect=_PHAINON_RECT, score=0.0, seen=seen)


def test_marker_frame_scores_above_threshold() -> None:
    """有标记的帧:白厄卡片区域的读数过门槛,无损 webp 归档后仍在 0.30 以上。"""
    score = _score(_FRAME_ON, 7)
    assert score >= mod.THRESHOLD and score >= 0.30, f'有标记帧读数 {score}'


def test_frame_without_marker_stays_below_threshold() -> None:
    """白厄在场、没有标记的帧:前后排每一格的读数都不到门槛(白厄的卡片是其中一格)。"""
    scores = [_score(_FRAME_OFF, i) for i in range(len(_SLOT_RECTS))]
    assert max(scores) < mod.THRESHOLD, f'无标记帧各格读数 {scores}'


def test_search_window_ignores_purple_elsewhere_in_card() -> None:
    """纯函数:卡片下半部的紫色不算;标记位置的紫色圆盘才算;出了画面按纯黑;空图 → None。"""
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    frame[670:690, 967:1097] = (181, 131, 255)   # 卡片顶边下方 70 到 90 像素的一整条亮紫
    assert mod.marker_score(frame, _PHAINON_RECT) < mod.THRESHOLD
    cv2.circle(frame, (1032, 638), 18, (181, 131, 255), thickness=-1)   # 标记位置的亮紫圆盘
    assert mod.marker_score(frame, _PHAINON_RECT) >= mod.THRESHOLD
    off_screen = mod.marker_score(frame, Rect(967, 2000, 1097, 2139))
    assert off_screen == 0.0
    assert mod.marker_score(np.zeros((0, 0, 3), dtype=np.uint8), _PHAINON_RECT) is None


def test_read_convert_marker_locates_phainon(monkeypatch: pytest.MonkeyPatch) -> None:
    """定位:前排用画面档「前排-N」,后排用后排槽位表;白厄不在上阵的前后排、区域取不到 → None。"""
    asked: list[str] = []

    def fake_area_rect(_ctx, name: str, _screen_name: str) -> Rect | None:
        asked.append(name)
        return Rect(823, 329, 951, 467) if name == '前排-2' else None

    monkeypatch.setattr(mod, '_area_rect', fake_area_rect)
    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    phainon = Unit('白厄', star=1)
    table = [(4, _PHAINON_RECT)]

    front = mod.read_convert_marker(None, frame, [(2, phainon)], [], table)
    assert (front.row, front.slot, front.rect) == ('front', 2, Rect(823, 329, 951, 467))
    assert asked == ['前排-2']

    back = mod.read_convert_marker(None, frame, [], [(4, phainon)], table)
    assert (back.row, back.slot, back.rect) == ('back', 4, _PHAINON_RECT)
    assert mod.read_convert_marker(None, frame, [], [(4, phainon)], None) is None, '后排槽位表没有 → None'
    assert mod.read_convert_marker(None, frame, [(1, Unit('知更鸟', star=2))], [], table) is None, '白厄不上阵 → None'
    assert mod.read_convert_marker(None, frame, [(3, phainon)], [], table) is None, '卡片区域取不到 → None'


def test_reread_seen_reads_same_card_region() -> None:
    """复看:在白厄原先那块卡片区域里读;有标记帧 → 在,无标记帧 → 不在,空帧 → None。"""
    reading = _reading(False)
    assert mod.reread_seen(_load_frame(_FRAME_ON), reading) is True
    assert mod.reread_seen(_load_frame(_FRAME_OFF), reading) is False
    assert mod.reread_seen(None, reading) is None


@pytest.mark.parametrize('seen, prior, node, results, expected, calls', [
    (True, (None, None), 'p1-r3', [], True, 0),                  # 单帧看到 → 在,不复看
    (False, (False, 'convert#p1-r3'), 'p1-r3', [], False, 0),    # 本节点已确认过不在 → 不复看
    (False, (False, 'convert#p1-r2'), 'p1-r3', [False, False, False], False, 3),   # 换了节点 → 要复看
    (False, (True, 'convert#p1-r3'), 'p1-r3', [False, True], True, 2),             # 闪暗:复看到一次就算在
    (False, (True, 'convert#p1-r3'), 'p1-r3', [None, None, None], False, 3),       # 复看帧都读不到 → 不在
    (False, (None, None), 'p1-r3', [False, False, False], False, 3),               # 第一次读 → 复看满 3 次
])
def test_resolve_marker_seen_policy(seen: bool, prior: tuple[bool | None, str | None], node: str,
                                    results: list[bool | None], expected: bool, calls: int) -> None:
    """复看规则:看到就判在;没看到时只有「本节点已确认过不在」才免复看,其余复看到一次在就判在、
    连续 3 次没看到才判不在。"""
    got: list[bool | None] = list(results)
    used: list[int] = []

    def reread() -> bool | None:
        used.append(1)
        return got.pop(0) if got else False

    out = mod.resolve_marker_seen(_reading(seen), reread, node, prior)
    assert out.seen is expected
    assert len(used) == calls and not got


def test_resolve_marker_seen_without_reread_follows_single_frame() -> None:
    """没有复看手段:按单帧判。"""
    assert mod.resolve_marker_seen(_reading(False), None, 'p1-r3', (True, 'convert#p1-r3')).seen is False
