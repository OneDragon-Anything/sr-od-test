"""事件对话选项页识别器测试(fixture = screens/差分宇宙-事件对话选项/
像素世界-2个选项 帧)。

锁:识别器返回形态(event_name/options,每项 slot/title/selectable/click/
entry)、这一页判不出能不能选(selectable 恒 None)与点击点(行前箭头图标
中心往右 60 像素);识别器经包扫描自动发现,这条真实识别路径同时锁
read_embed_options 的接线。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.div_uni.obs.recognizers.div_uni_event_dialog_options_recognizer import (
    DivUniEventDialogOptionsRecognizer,
)

_SCREEN = '差分宇宙-事件对话选项'


def test_recognizer_returns_rows_without_selectable(
    test_context: SrTestContext,
) -> None:
    """「像素世界-2个选项」帧:事件名与画面一致,options 2 行、键齐全、
    selectable 恒 None;点击点 = 行前箭头图标中心 (1373, y) 往右 60 像素
    (第 1 行横坐标 1433、纵坐标 738 上下 3 像素,第 2 行纵坐标 817 上下
    3 像素);entry 是 None 或带 id/idx/desc 的字典(像素世界在不在事件表
    里以表为准)。"""
    if not test_context.has_screen(_SCREEN, '像素世界-2个选项'):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/像素世界-2个选项.webp')
    view = DivUniEventDialogOptionsRecognizer().recognize(
        test_context, test_context.load_screen(_SCREEN, '像素世界-2个选项'),
        test_context.screen_loader.screen_info_map[_SCREEN],
    )
    assert view is not None, '识别器应返回读数'
    assert view['event_name'] == '像素世界', view['event_name']
    options = view['options']
    assert options is not None and len(options) == 2, view
    for option in options:
        assert set(option.keys()) == {'slot', 'title', 'selectable', 'click', 'entry'}, option
        assert option['selectable'] is None, option
        assert option['entry'] is None or set(option['entry'].keys()) == {
            'id', 'idx', 'desc'}, option
    for option, y in zip(options, (738, 817), strict=True):
        assert option['click'] is not None, option
        assert abs(option['click']['x'] - 1433) <= 3, option['click']
        assert abs(option['click']['y'] - y) <= 3, option['click']
