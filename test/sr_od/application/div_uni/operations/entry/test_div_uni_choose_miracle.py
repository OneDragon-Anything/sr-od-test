"""DivUniChooseMiracle(选差分宇宙奇迹)测试。

只锁构造守卫:slot 不在 1-3 时构造抛 ValueError。
流程测试不写:起点画面「差分宇宙-愿力满盈」及落点相关画面都未归档
样本图进测试仓,无法驱动(出处 operation-flow-12.md),由实机验证盯防。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.operations.entry.div_uni_choose_miracle import (
    DivUniChooseMiracle,
)


def test_construction_rejects_invalid_slot(test_context: SrTestContext) -> None:
    """slot 不在 1-3 时构造抛 ValueError(调用方改参即可过)。"""
    for bad in (0, 4, -1):
        with pytest.raises(ValueError, match='1-3'):
            DivUniChooseMiracle(test_context, slot=bad)
    op = DivUniChooseMiracle(test_context, slot=3)
    assert op.slot == 3
