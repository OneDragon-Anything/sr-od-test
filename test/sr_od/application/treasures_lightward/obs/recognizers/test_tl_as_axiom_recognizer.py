"""终焉公理弹窗识别器测试(fixture = screens/末日幻影-终焉公理/ 两期实机帧)。

增益名称随期轮换,按卡片位置读数;用例锁:节点号 / 首领名 / 三卡名称与装备态 / 卡片描述
(卡3 名称窗下浮、卡3 图标被误读成文字并入描述,两个实打坑在锁内)。
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import numpy as np
import pytest
from test.conftest import SrTestContext

from sr_od.application.treasures_lightward.obs.recognizers.tl_as_axiom_recognizer import (
    TlAsAxiomRecognizer,
)

_SCREEN = '末日幻影-终焉公理'

#: 黑帧占位图:裁片切片要可索引数组,识别全靠 OCR 替身
_BLANK_IMAGE = np.zeros((1080, 1920, 3), dtype=np.uint8)


@pytest.fixture(scope='module')
def views(test_context: SrTestContext) -> Callable[[str], dict]:
    """按帧缓存识别结果:每张帧只识别一次,结果给本文件各用例共用。"""
    cache: dict[str, dict] = {}

    def view(state: str) -> dict:
        if state not in cache:
            if not test_context.has_screen(_SCREEN, state):
                pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{state}.webp')
            cache[state] = TlAsAxiomRecognizer().recognize(
                test_context, test_context.load_screen(_SCREEN, state),
                test_context.screen_loader.screen_info_map[_SCREEN],
            )
        return cache[state]

    return view


def test_current_period_node1(views: Callable[[str], dict]) -> None:
    """领航冥茫节点一:节点号 / 首领名 / 三卡名称与装备态 / 卡3 描述全读对
    (卡3 描述开头不带图标误读字)。"""
    v = views('领航冥茫-节点一')
    assert v['node_no'] == 1
    assert v['boss_name'] == '含辛茹苦的列车长'
    assert [(b['name'], b['equipped']) for b in v['buffs']] == [
        ('魔法时间', True), ('金钱帝国', False), ('魔城陷落', False)]
    assert v['buffs'][2]['desc'] == (
        '我方全体角色造成的战技和终结技伤害提高50%，施放终结技时获得10个笑点。')


def test_current_period_node2(views: Callable[[str], dict]) -> None:
    """领航冥茫节点二:卡3 名称读得出(名称窗下浮形态),描述不含卡片名称。"""
    v = views('领航冥茫-节点二')
    assert v['node_no'] == 2
    assert v['boss_name'] == '枯茎朽骨的引路人'
    assert [(b['name'], b['equipped']) for b in v['buffs']] == [
        ('攻无不克', True), ('生机焕发', False), ('破竹之势', False)]
    assert '破竹之势' not in v['buffs'][2]['desc']
    assert v['buffs'][2]['desc'].startswith('角色施放终结技时')


def test_last_period_node1(views: Callable[[str], dict]) -> None:
    """上期帧:期轮换后仍按卡片位置读数(卡3 名称读得出、描述无图标误读)。"""
    v = views('弹窗-节点一')
    assert v['node_no'] == 1
    assert v['boss_name'] == '勾魂摄魄的支配者'
    assert [(b['name'], b['equipped']) for b in v['buffs']] == [
        ('魔法时间', True), ('望风瓦解', False), ('可乘之隙', False)]
    assert not v['buffs'][2]['desc'].startswith('田')


def test_blank_frame_desc_maps_to_none() -> None:
    """整帧一无所读:三条增益的 desc 是 null 不是空字符串,name 是 null、equipped 是 false。"""
    class _EmptyOcrService:
        def get_ocr_result_list(self, **kwargs: object) -> list:
            return []

    ctx = SimpleNamespace(ocr_service=_EmptyOcrService())
    v = TlAsAxiomRecognizer().recognize(ctx, _BLANK_IMAGE, None)
    assert v['node_no'] is None
    assert v['boss_name'] is None
    assert [b['desc'] for b in v['buffs']] == [None, None, None]
    assert all(b['name'] is None and b['equipped'] is False for b in v['buffs'])
