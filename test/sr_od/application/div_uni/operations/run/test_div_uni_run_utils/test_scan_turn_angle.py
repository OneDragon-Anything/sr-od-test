"""scan_turn_angle 扫描转镜序列的测试。"""

from __future__ import annotations

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    SCAN_STEP_ANGLE,
    scan_turn_angle,
)


def test_scan_turn_sequence_alternates_near_to_far() -> None:
    """扫描转镜序列:左右交替、由近及远(+30、-30、+60、-60……)。"""
    expected = [SCAN_STEP_ANGLE, -SCAN_STEP_ANGLE,
                2 * SCAN_STEP_ANGLE, -2 * SCAN_STEP_ANGLE]
    actual = [scan_turn_angle(step) for step in range(1, 5)]
    assert actual == expected, f'扫描序列应为左右交替由近及远:{actual}'
