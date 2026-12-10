"""TlAaQuadrantRecognizer 读数测试(fixture = screens/异相仲裁-裁决象限/ 实机帧,任务 6.7)。

锁设计约定(`docs/develop/sr_od/application/treasures_lightward/design.md` 第 11 章):
- 「三选一」帧:三个增益按从上到下,名字依次是无上喜悦、终结之吻、锤砧战术,
  三段描述都读得出(None = 没读到,不是空字符串)。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.treasures_lightward.obs.recognizers.tl_aa_quadrant_recognizer import (
    SCREEN_NAME,
    TlAaQuadrantRecognizer,
)

_QUAD_STATE = '三选一'
_EXPECTED_NAMES = ['无上喜悦', '终结之吻', '锤砧战术']


@pytest.fixture(scope='module')
def quad_view(test_context: SrTestContext) -> dict:
    """裁决象限「三选一」帧的整体读数,一张帧只读一次,本文件各用例共用。"""
    if not test_context.has_screen(SCREEN_NAME, _QUAD_STATE):
        pytest.skip(f'存档截图缺失:screens/{SCREEN_NAME}/{_QUAD_STATE}.webp')
    return TlAaQuadrantRecognizer().recognize(
        test_context, test_context.load_screen(SCREEN_NAME, _QUAD_STATE),
        test_context.screen_loader.screen_info_map[SCREEN_NAME],
    )


def test_three_buffs_with_slots(quad_view: dict) -> None:
    """三个增益按从上到下,slot 是 1、2、3。"""
    buffs = quad_view['buffs']
    assert len(buffs) == 3, f'应读到三张增益卡:{buffs}'
    assert [buff['slot'] for buff in buffs] == [1, 2, 3]


def test_buff_names_in_order(quad_view: dict) -> None:
    """增益名依次是无上喜悦、终结之吻、锤砧战术(名称随期变,这期按实帧锁)。"""
    names = [buff['name'] for buff in quad_view['buffs']]
    assert names == _EXPECTED_NAMES, f'增益名读数:{names!r}'


def test_buff_descs_present(quad_view: dict) -> None:
    """三段描述都读得出;没读到应是 None 而不是空字符串。"""
    descs = [buff['desc'] for buff in quad_view['buffs']]
    assert all(desc is not None and desc != '' for desc in descs), (
        f'三段描述都应有内容:{descs!r}')
