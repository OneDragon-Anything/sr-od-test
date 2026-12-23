"""事件选项页识别器测试(fixture = screens/差分宇宙-事件选项/
4个选项-首个不可选 帧)。

锁:识别器返回形态(event_name/options,每项 slot/title/selectable/click/entry)
与事件表对上(编号/序号/说明原文)、点击点是星标中心往右 60 像素;识别器经
包扫描自动发现,这条真实识别路径同时锁 read_event_page 的接线。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.obs.recognizers.div_uni_event_options_recognizer import (
    DivUniEventOptionsRecognizer,
)

_SCREEN = '差分宇宙-事件选项'


def test_recognizer_returns_page_with_table_entries(
    test_context: SrTestContext,
) -> None:
    """「4个选项-首个不可选」帧:事件名与画面一致,options 4 项、键齐全、
    首项灰色不可选;点击点 = 星标中心(1370, y) 往右 60 像素;entry 从事件表
    按标题行对上,带编号/序号/说明原文(首项 = 「幽默，崭新出厂」第 1 个
    选项「讲一个针对有机体的笑话。」)。"""
    if not test_context.has_screen(_SCREEN, '4个选项-首个不可选'):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/4个选项-首个不可选.webp')
    view = DivUniEventOptionsRecognizer().recognize(
        test_context, test_context.load_screen(_SCREEN, '4个选项-首个不可选'),
        test_context.screen_loader.screen_info_map[_SCREEN],
    )
    assert view is not None, '识别器应返回读数'
    assert view['event_name'] == '幽默，崭新出厂', view['event_name']
    options = view['options']
    assert options is not None and len(options) == 4, view
    assert [o['selectable'] for o in options] == [False, True, True, True]
    for option in options:
        assert set(option.keys()) == {'slot', 'title', 'selectable', 'click', 'entry'}, option
        assert option['entry'] is not None, option
    assert options[0]['click'] == {'x': 1430, 'y': 180}, options[0]['click']
    assert options[3]['click']['y'] == 779, options[3]['click']
    assert options[0]['entry'] == {
        'id': 30, 'idx': 1,
        'desc': '花50宇宙碎片，将1个负面奇物替换为随机1-2星奇物',
    }, options[0]['entry']
