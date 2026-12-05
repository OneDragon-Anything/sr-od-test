"""角色识别的两遍比对(``currency_war_char_id.identify_character``)回归,文件镜像 src 同名文件。

锁的设计约定(门槛取值依据见 src ``_UPSCALE_FACTOR`` / ``_UPSCALE_MIN_INLIERS`` 注释):
- 原尺寸认不出的备战席小卡,放大重比后认得出:入画奇航赛季实机帧(标准博弈 3-7,备战席满席),
  刃在备战栏-6——原尺寸 12 个内点、和第二名 9 个分不开,放大后 40 个;
- 放大重比只多认得出真身,物品槽、空槽仍读不出角色:特权武装箱帧,备战栏-8 是特权武装箱、-9 是空槽;
- 放大重比只对小裁片开:尺寸门上限落在画面档的两档裁片之间(小裁片 = 备战席、溢出角色槽、
  主角光环中央主角槽;大裁片 = 商店牌、开拓商店商品卡,上面的角色原尺寸就认得出)。

真值 = 逐格看图人工核对。fixture 在 货币战争-备战/,缺帧 / 缺模板 → skip。
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs.currency_war_char_id import (
    _UPSCALE_MAX_SHORT_SIDE,
    identify_character,
    load_avatar_templates,
)
from sr_od.application.currency_war.obs.cw_identity_obs import _ctx_slots

_SCREEN = '货币战争-备战'

#: (画面, 槽位名前缀)。小裁片:原尺寸会认不出刃的那一档;大裁片:角色原尺寸就认得出的那一档。
_SMALL_SLOT_SOURCES = (
    ('货币战争-备战', '备战栏-'),
    ('货币战争-备战', '区域-溢出角色'),
    ('货币战争-主角光环选择', '槽-中央主角槽'),
)
_LARGE_SLOT_SOURCES = (
    ('货币战争-备战-开商店', '商店牌-'),
    ('货币战争-备战-开拓商店', '商品卡-'),
)


def _templates_dir() -> Path:
    from one_dragon.utils.file_utils import get_project_root
    return get_project_root() / 'assets' / 'template' / 'cw_character_avatar'


@pytest.fixture(scope='module')
def avatar_templates() -> dict:
    """全库 SIFT 模板(贵加载,本模块只算一次)。"""
    return load_avatar_templates(_templates_dir())


def _load_frame(test_context: SrTestContext, name: str) -> MatLike:
    if not test_context.has_screen(_SCREEN, name):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{name}.webp')
    return test_context.load_screen(_SCREEN, name)


def _bench_reader(test_context: SrTestContext, frame: MatLike, templates: dict) -> Callable[[int], str | None]:
    """返回「读这一帧备战栏第几格」的函数;槽位矩形取自画面档。"""
    rects = dict(_ctx_slots(test_context, '备战栏', 9))

    def read(slot: int) -> str | None:
        rect = rects[slot]
        return identify_character(frame[rect.y1:rect.y2, rect.x1:rect.x2], templates)[0]
    return read


@pytest.mark.skipif(not any(_templates_dir().glob('*/raw.png')), reason='角色立绘模板库未归档')
def test_weak_bench_card_reads_after_upscale(test_context: SrTestContext, avatar_templates: dict) -> None:
    """原尺寸认不出的刃(备战栏-6)放大重比后读出;去掉放大重比这一遍就读不出。"""
    read = _bench_reader(test_context, _load_frame(test_context, 'bench_blade_slot6'), avatar_templates)
    assert read(6) == '刃'


@pytest.mark.skipif(not any(_templates_dir().glob('*/raw.png')), reason='角色立绘模板库未归档')
def test_item_and_empty_bench_slots_stay_unknown(test_context: SrTestContext, avatar_templates: dict) -> None:
    """特权武装箱槽(备战栏-8)与空槽(备战栏-9)不因放大重比被认成角色。"""
    read = _bench_reader(test_context, _load_frame(test_context, 'bench_priv_box_slot8'), avatar_templates)
    assert read(8) is None
    assert read(9) is None


def _crop_short_sides(test_context: SrTestContext, sources: tuple) -> list[int]:
    """画面档里这些槽位裁片的短边(像素)。"""
    out: list[int] = []
    for screen_name, prefix in sources:
        for area in test_context.screen_loader.get_screen(screen_name).area_list:
            tail = area.area_name[len(prefix):] if area.area_name.startswith(prefix) else ''
            if tail.isdigit():
                out.append(min(area.rect.width, area.rect.height))
    return out


def test_upscale_gate_sits_between_small_and_large_slot_crops(test_context: SrTestContext) -> None:
    """放大重比的尺寸门落在画面档两档裁片之间:小裁片的短边都不到上限(它们要走放大重比),
    大裁片的短边都不低于上限(上面的角色原尺寸就认得出,不走)。"""
    small = _crop_short_sides(test_context, _SMALL_SLOT_SOURCES)
    large = _crop_short_sides(test_context, _LARGE_SLOT_SOURCES)
    assert max(small) < _UPSCALE_MAX_SHORT_SIDE
    assert min(large) >= _UPSCALE_MAX_SHORT_SIDE
