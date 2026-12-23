"""``_store_unknown_slot_evidence`` 的测试:认不出的格子经汇点留证(镜像 cw_screen_prep_observer.py)。

锁的设计约定(认不出的格子如实上报,flow/guards.md「留证与建档」):认不出的格子每格留一张裁片和
一张整帧,落在留证目录;裁片就是画面档里那一格的矩形,每边不加余量;同一格隔一段时间才再留。
「认一遍」里的识别全打成桩(``harness._stub_frame_recognition``),只留判未知格、留证走真的,
按实时帧跑:环境见 ``conftest.py`` 的 ``manual_env``。
"""

from __future__ import annotations

import types

import numpy as np
import pytest
from test.sr_od.application.currency_war.operations.cw_screen.cw_screen_prep_observer.harness import (
    _UNKNOWN,
    _slot_rects,
    _stub_frame_recognition,
)

from one_dragon.utils import cv2_utils
from sr_od.application.currency_war.obs import cw_observe_full as full_mod
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)

# ===== 认不出的格子与过门:留证 =====

#: 留证文件名里对这三个格子的叫法(按设计定死:``unknown_slot_<排名><槽号>__<内容哈希>.png``、
#: ``unknown_slot_frame_<排名><槽号>.png``,建档的人按这个名字找文件),和取样色(三个域各一种)。
_EVIDENCE_WHERE: dict[str, str] = {'bench': '备战席6', 'front': '前排2', 'back': '后排3'}
_PAINT: dict[str, tuple[int, int, int]] = {
    'bench': (200, 30, 40), 'front': (30, 200, 40), 'back': (30, 40, 200)}


def test_unknown_slot_evidence_saved_once_per_interval(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """留证:认不出的格子(备战席第 6 格、前排第 2 格、后排第 3 格)每格留一张裁片和一张整帧,落在留证目录;
    裁片就是画面档里那一格的矩形,每边不加余量。同一格马上再读一次不新增文件。

    期望表现(认不出的格子如实上报,flow/guards.md「留证与建档」):同一格两次留证之间至少隔
    ``UNKNOWN_SLOT_EVIDENCE_INTERVAL`` 秒,间隔由读链算——不然一张整局认不出的卡,每读一屏就多存一套。"""
    frame = _stub_frame_recognition(manual_env, monkeypatch, paint=_PAINT)
    session = manual_env.match.session

    def read() -> full_mod.PrepFrameReading:
        return pmod.observe_prep_screen(manual_env.ctx, frame, heavy=True, session=session,
                                        find_area=lambda *_a: False)[0].reading

    first = read()
    names = sorted(p.name for p in manual_env.shots.iterdir())
    second = read()

    assert first.unknown_evidence == (('bench', 6), ('front', 2), ('back', 3))
    assert second.unknown_evidence == (), '同一格的留证间隔没到,这一帧不留'
    assert sorted(p.name for p in manual_env.shots.iterdir()) == names, '同一格马上再读不新增'
    assert [n for n in names if n.startswith('unknown_slot_frame_')] == sorted(
        f'unknown_slot_frame_{where}.png' for where in _EVIDENCE_WHERE.values())
    assert len(names) == 2 * len(_EVIDENCE_WHERE)
    rects = _slot_rects(manual_env.ctx)
    for domain, where in _EVIDENCE_WHERE.items():
        r = rects[domain][_UNKNOWN[domain]]
        crop = cv2_utils.read_image(str(manual_env.shots / next(
            n for n in names if n.startswith(f'unknown_slot_{where}__'))))
        assert crop is not None and crop.shape == (r.height, r.width, 3), \
            f'{where}: 裁片 = 画面档里这一格的矩形'
        assert (crop == np.array(_PAINT[domain], dtype=np.uint8)).all(), \
            f'{where}: 裁片里只有这一格的画面'
