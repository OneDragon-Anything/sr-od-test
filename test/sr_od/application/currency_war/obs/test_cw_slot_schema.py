"""cw_slot_schema 单元测试：锁 1 基 slot 校验与统一键名。"""

import pytest

from sr_od.application.currency_war.obs.cw_slot_schema import (
    indexed_item,
    indexed_point_item,
)


def test_indexed_item_valid():
    assert indexed_item(1, name='那刻夏', star=2) == {
        'slot': 1,
        'name': '那刻夏',
        'star': 2,
    }


@pytest.mark.parametrize('bad_slot', [0, -1, True, False, '1'])
def test_indexed_item_rejects_invalid_slot(bad_slot):
    with pytest.raises(ValueError, match='slot'):
        indexed_item(bad_slot, name='x')


def test_indexed_point_item_valid():
    assert indexed_point_item(3, 100, 200, text='选项三') == {
        'slot': 3,
        'text': '选项三',
        'cx': 100,
        'cy': 200,
    }


def test_indexed_point_item_rejects_zero_slot():
    with pytest.raises(ValueError, match='slot'):
        indexed_point_item(0, 100, 200)
