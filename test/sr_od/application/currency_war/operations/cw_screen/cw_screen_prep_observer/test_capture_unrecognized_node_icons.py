"""``_capture_unrecognized_node_icons`` 的测试:未识别图标的采集钩子(镜像 cw_screen_prep_observer.py)。"""

from __future__ import annotations

import pytest

from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)

# ===== 未识别图标采集钩子 =====

def test_capture_unrecognized_node_icons_only_for_unmatched_upcoming_icons(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """采集钩子只采「未来格里、官方图标库对不上的」:库里对得上的图标(菱形)icon 非 None,不采;
    走过的格子不采;最右一格的首领头像本来就不是图标,不采。存盘函数换成记录器,零文件 IO。"""
    import numpy as np

    from sr_od.application.currency_war.kernel import cw_observe
    from sr_od.application.currency_war.obs.cw_node_reader import NodeSlot
    shots: list[str] = []
    monkeypatch.setattr(cw_observe, 'cw_shot_unique',
                        lambda img, tag: shots.append(tag) and None)
    monkeypatch.setattr(pmod, '_NODE_ICON_SHOT_TS', {})
    screen = np.zeros((130, 900, 3), dtype=np.uint8)
    slots = [
        NodeSlot(idx=0, cx=50, cy=60, state='current', node_type=None, icon_dist=None),
        NodeSlot(idx=1, cx=150, cy=60, state='upcoming', node_type=None, icon_dist=0.14, icon='diamond'),
        NodeSlot(idx=2, cx=250, cy=60, state='upcoming', node_type=None, icon_dist=0.6, icon=None),
        NodeSlot(idx=3, cx=350, cy=60, state='past', node_type=None, icon_dist=None),
        NodeSlot(idx=4, cx=450, cy=60, state='upcoming', node_type=None, icon_dist=0.5, icon=None),
    ]

    pmod._capture_unrecognized_node_icons(screen, slots, (0, 0, 900, 130))

    assert shots == ['node_unknown_2']
