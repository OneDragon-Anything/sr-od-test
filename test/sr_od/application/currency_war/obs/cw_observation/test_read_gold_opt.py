"""备战读金币 ``read_gold_opt`` 测试:先找金币图标,再只读图标右边的数字。

锁的设计约定(契约正文 = ``cw_observation.read_gold_opt`` / ``_find_gold_icon`` / ``_gold_icon_template``
的说明;正本 = ``docs/develop/sr_od/application/currency_war/screens/prep.md`` 观察面「金币读数」一条):

- 图标没找到就是读不到(None),不换裁法补读、不退回整框读,文字识别一次都不调;
- 识别出的文字整串是数字、且在 ``GOLD_MIN..GOLD_MAX`` 之间才采(「+2」这种带杂字的 → None);
- 多个识别框按横坐标从左到右拼,不照识别结果给出的列表顺序拼(104 不能拼成 410);
- 搜索框、模板、数字块任一样取不到 → None,不报错,文字识别一次都不调。模板由框架的模板加载器读入
  (目录名、模板名 = ``_GOLD_ICON_TMPL_DIR`` / ``_GOLD_ICON_TMPL_ID``);目录不在、原图或掩码读不出来、两者尺寸不一致,都算取不到,记一条警告;
- 数字裁片的左边界 = 硬币本体右缘往右 2 个像素;本体右缘从 ``mask.png`` 读(最右边一列不是 0 的地方,加上掩码向内收的量);
- 真帧回归六张:金币 1(旧读法把细的「1」丢掉,现场那次事故)、96(旧读法把图标认成 7)、三位数 104、
  金币入账闪动时的 66(旧读法读成 6)、商店展开态深色底的 8、角色详情面板开着时的「+1」(旧读法读成 1)。
"""
from __future__ import annotations

import logging
import types
from pathlib import Path

import cv2
import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.screen.template_loader import TemplateLoader
from one_dragon.utils import cv2_utils
from sr_od.application.currency_war.kernel.cw_obs_core import SCREEN_NAME
from sr_od.application.currency_war.obs import cw_observation as mod
from sr_od.application.currency_war.obs.cw_observation import read_gold_opt

#: 逻辑测试用的假画面(72×97,和假搜索框一样大,空白)。
_BLANK: np.ndarray = np.zeros((72, 97, 3), dtype=np.uint8)
#: 逻辑测试用的假区域:搜索框「标识-金币图案」和数字块「文本-金币数」,坐标是随手取的小值(只求裁出来的图不空)。
_RECTS: dict[str, Rect] = {
    mod.A_GOLD_ICON: Rect(0, 0, 97, 72),
    mod.A_GOLD: Rect(57, 6, 137, 61),
}
#: 样本裁片的范围 = 搜索框和数字块合起来的那一块。
_SAMPLE_RECT: tuple[int, int, int, int] = (1553, 884, 1690, 956)


def _ctx(results: list[tuple[str, int]] | None, loader: types.SimpleNamespace) -> types.SimpleNamespace:
    """假 ctx:``loader`` 当模板加载器;``results`` 给了,文字识别就返回这些 (文字, 横坐标);没给,文字识别一被调用就报错。"""
    def get_ocr_result_list(image=None, **kwargs):
        if results is None:
            raise AssertionError('这一步不该调文字识别')
        return [types.SimpleNamespace(data=data, x=x) for data, x in results]

    return types.SimpleNamespace(ocr_service=types.SimpleNamespace(get_ocr_result_list=get_ocr_result_list),
                                 template_loader=loader)


def _no_loader() -> types.SimpleNamespace:
    """假的模板加载器:一被调用就报错。"""
    def get_template(sub_dir, template_id):
        raise AssertionError('这一步不该取模板')

    return types.SimpleNamespace(get_template=get_template)


def _loader_returning(template: types.SimpleNamespace | None) -> types.SimpleNamespace:
    """假的模板加载器:不管要什么模板,都返回 ``template``。"""
    return types.SimpleNamespace(get_template=lambda sub_dir, template_id: template)


def _area_rect_dropping(drop: str | None):
    """假的取区域函数:两个区域都在,只有 ``drop`` 那一个取不到。"""
    def area_rect(ctx, name, screen_name=SCREEN_NAME):
        return None if name == drop else _RECTS[name]

    return area_rect


def _paste(sample: np.ndarray) -> np.ndarray:
    """把样本裁片贴到一张空白的 1080p 画布的原位置上。"""
    x1, y1, x2, y2 = _SAMPLE_RECT
    canvas: np.ndarray = np.zeros((1080, 1920, 3), dtype=np.uint8)
    canvas[y1:y2, x1:x2] = sample
    return canvas


def test_read_gold_opt_icon_not_found_skips_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    """图标没找到 → None,文字识别一次都不调(不换裁法补读、不退回整框读)。"""
    monkeypatch.setattr(mod, '_find_gold_icon', lambda ctx, screen, **kwargs: None)
    monkeypatch.setattr(mod, '_area_rect', _area_rect_dropping(None))
    assert read_gold_opt(_ctx(None, _no_loader()), _BLANK) is None


def test_read_gold_opt_rejects_text_with_non_digit(monkeypatch: pytest.MonkeyPatch) -> None:
    """识别出「+2」这种带杂字的文字 → None:整串是数字才采。"""
    monkeypatch.setattr(mod, '_find_gold_icon', lambda ctx, screen, **kwargs: (0.96, 57))
    monkeypatch.setattr(mod, '_area_rect', _area_rect_dropping(None))
    assert read_gold_opt(_ctx([('+2', 0)], _no_loader()), _BLANK) is None


def test_read_gold_opt_joins_boxes_left_to_right(monkeypatch: pytest.MonkeyPatch) -> None:
    """两个识别框按横坐标从左到右拼:识别结果给的列表顺序是「4」在前、「10」在后,「10」的横坐标小。
    照列表顺序拼是 410(超出 0 到 400,读不到);按横坐标排过才是 104。"""
    monkeypatch.setattr(mod, '_find_gold_icon', lambda ctx, screen, **kwargs: (0.96, 57))
    monkeypatch.setattr(mod, '_area_rect', _area_rect_dropping(None))
    assert read_gold_opt(_ctx([('4', 30), ('10', 0)], _no_loader()), _BLANK) == 104


#: 一张和入库模板同尺寸的假原图、一块和它同尺寸的假掩码(给「模板文件坏了」的几种情形拼用)。
_RAW: np.ndarray = np.zeros((64, 64, 3), dtype=np.uint8)
_MASK: np.ndarray = np.zeros((64, 64), dtype=np.uint8)


@pytest.mark.parametrize(('drop', 'loader', 'icon_right_edge'), [
    pytest.param(mod.A_GOLD_ICON, _no_loader(), None, id='no-search-box'),
    pytest.param(None, TemplateLoader(), None, id='template-dir-missing'),
    pytest.param(None, _loader_returning(types.SimpleNamespace(raw=None, mask=_MASK)), None,
                 id='template-raw-missing'),
    pytest.param(None, _loader_returning(types.SimpleNamespace(raw=_RAW, mask=None)), None,
                 id='template-mask-missing'),
    pytest.param(mod.A_GOLD, _no_loader(), 57, id='no-gold-rect'),
])
def test_read_gold_opt_missing_parts_return_none(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    drop: str | None, loader: types.SimpleNamespace | TemplateLoader, icon_right_edge: int | None,
) -> None:
    """搜索框、模板、数字块任一样取不到 → None,不报错,文字识别一次都不调。

    ``drop`` = 取不到的那个区域。模板取不到分三种:框架真的加载器找不到目录(``template-dir-missing``,
    把模板名换成一个不存在的);假的加载器交回的模板原图读不出来、掩码读不出来。这三种各记一条警告;
    另外两种(搜索框、数字块取不到)还没走到取模板那一步,不记这条警告。
    搜索框取不到和数字块取不到这两种,加载器不该被调用(给的是一调用就报错的假加载器);
    数字块取不到那一种要图标找得到,所以找图标换成了假函数(``icon_right_edge`` 给了就是)。
    """
    if drop is None and isinstance(loader, TemplateLoader):
        monkeypatch.setattr(mod, '_GOLD_ICON_TMPL_ID', 'no_such_template')
    if icon_right_edge is not None:
        monkeypatch.setattr(mod, '_find_gold_icon', lambda ctx, screen, **kwargs: (0.96, icon_right_edge))
    monkeypatch.setattr(mod, '_area_rect', _area_rect_dropping(drop))
    ctx = _ctx(None, loader)

    with caplog.at_level(logging.WARNING, logger='OneDragon'):
        assert read_gold_opt(ctx, _BLANK) is None
    template_missing = drop is None and icon_right_edge is None
    assert len([r for r in caplog.records
                if r.levelno >= logging.WARNING and '金币图标模板读不到' in r.getMessage()]) == (1 if template_missing else 0)


def _sample_104(test_image_dir: Path) -> np.ndarray | None:
    """金币 104 的样本裁片,贴到空白 1080p 画布的原位置上;样本文件不在 → None。"""
    path = test_image_dir / 'fixtures' / 'gold_read_104_shop_closed.webp'
    return _paste(cv2_utils.read_image(str(path))) if path.is_file() else None


def test_find_gold_icon_digit_left_is_body_right_plus_gap(
    test_context: SrTestContext, test_image_dir: Path,
) -> None:
    """数字裁片的左边界 = 硬币本体右缘往右 2 个像素,本体右缘从入库的 mask.png 读(经框架的加载器)。
    用金币 104 那张样本(三位数的首位紧贴图标):整张画布的左缘落在第 1563 列;掩码最右边一列不是 0 的是画布第 58 列,
    加上向内收的 2 列,本体右缘在第 61 列;按 58/64 缩放到画面上是 55 像素,再加 2 → 裁片从第 1563 + 57 = 1620 列开始。"""
    screen = _sample_104(test_image_dir)
    if screen is None:
        pytest.skip('样本缺失:gold_read_104_shop_closed.webp')

    hit = mod._find_gold_icon(test_context, screen)

    assert hit is not None, '图标没找到'
    assert hit[1] == 1620, f'数字裁片的左边界:期望 1620,实际 {hit[1]}'


def test_find_gold_icon_rejects_mask_of_another_size(
    test_context: SrTestContext, test_image_dir: Path,
) -> None:
    """掩码和原图尺寸不一致的模板算「读不到」,不拿错位的掩码去匹配。
    假的加载器交回入库的原图 + 缩成 32×32 的入库掩码;画面上有金币 104 的图标,找图标也得是 None。"""
    screen = _sample_104(test_image_dir)
    if screen is None:
        pytest.skip('样本缺失:gold_read_104_shop_closed.webp')
    template = test_context.template_loader.get_template(mod._GOLD_ICON_TMPL_DIR, mod._GOLD_ICON_TMPL_ID)
    bad = types.SimpleNamespace(
        raw=template.raw,
        mask=cv2.resize(template.mask, (32, 32), interpolation=cv2.INTER_NEAREST))
    ctx = types.SimpleNamespace(screen_loader=test_context.screen_loader, template_loader=_loader_returning(bad))

    assert mod._find_gold_icon(ctx, screen) is None


#: 真帧样本的出处。来源帧 = 项目 MCP 服务端自己存的历史截图(``.debug/sr_od_mcp/screenshot/``,货币战争备战画面,
#: 不在版本控制里,只作出处);日期 = 来源帧的截图日期;样本 = 从来源帧裁出的一小块,范围见 ``_SAMPLE_RECT``。
#: 谁看的图:设计期设计者逐张看过裁片;实现期实现这条线的 agent 把每张裁片放大 6 倍又逐张看过,和期望一致。
#: 人工确认:人类老莫看过六张样本的总览图(每张放大 4 倍、旁边写着期望),答复「六张样本图 对」。
_REAL_FRAMES: list[tuple[str, str, str, str, int | None]] = [
    # 样本文件 | 来源帧文件 | 来源帧日期 | 画面上是什么 | 期望
    ('gold_read_1_shop_closed', 'screenshot_20261206_151601_172132.png', '2026-12-06 15:16',
     '商店收起、浅色底;金币图标右边是一位数「1」(现场那次事故:旧读法读不到,agent 拿到的金币是 0)', 1),
    ('gold_read_96_shop_closed', 'screenshot_20261118_033836_401282.png', '2026-11-18 03:38',
     '商店收起、浅色底;两位数「96」,数字离图标很近(旧读法把图标认成 7,读成 796)', 96),
    ('gold_read_104_shop_closed', 'screenshot_20261124_192227_925371.png', '2026-11-24 19:22',
     '商店收起、浅色底;三位数「104」,图标和数字整组比两位数再往左挪一档', 104),
    ('gold_read_credit_flash_66', 'screenshot_20261128_214913_256482.png', '2026-11-28 21:49',
     '金币刚入账:图标闪动、发黄光,数字「66」是橙色的(旧读法读成 6)', None),
    ('gold_read_8_shop_open', 'screenshot_20261117_002129_246732.png', '2026-11-17 00:21',
     '商店展开、深色底;金币图标右边是一位数「8」', 8),
    ('gold_read_detail_panel_plus1', 'screenshot_20261123_141411_446685.png', '2026-11-23 14:14',
     '角色详情面板开着,盖住了平常的金币显示;面板「出售」按钮上画着小金币和「+1」(旧读法读成 1)', None),
]


@pytest.mark.parametrize(('sample', 'frame', 'frame_date', 'what', 'expected'), [
    pytest.param(*row, id=row[0]) for row in _REAL_FRAMES
])
def test_read_gold_opt_real_frames(
    test_context: SrTestContext, test_image_dir: Path,
    sample: str, frame: str, frame_date: str, what: str, expected: int | None,
) -> None:
    """真帧回归:样本贴到空白画布的原位置上,走真的找图标、真的文字识别,读数 = 看过图确认的数。

    期望读不到的两张(入账闪动 66、详情面板遮挡 +1)还要在「找图标」一步就 None:它们的图标匹配分
    都低于采信线 ``_GOLD_ICON_TM_THR``,靠这道门拦住;这条锁的就是门在拦——采信线被调低时它变红
    (最终读数有文字门兜着,可能仍是 None,单靠读数断言盖不住调线这种改坏)。

    每个参数的出处见 :data:`_REAL_FRAMES`(来源帧 ``.debug/sr_od_mcp/screenshot/<frame>``、截图日期、画面上是什么)。
    样本文件不在就 skip。
    """
    path = test_image_dir / 'fixtures' / f'{sample}.webp'
    if not path.is_file():
        pytest.skip(f'样本缺失:{path}')
    patch = cv2_utils.read_image(str(path))
    screen = _paste(patch)

    got = read_gold_opt(test_context, screen)

    if expected is None:
        assert mod._find_gold_icon(test_context, screen) is None, f'{sample}:找图标不该认出金币图标'
    assert got == expected, (
        f'{sample}:来源帧 {frame}({frame_date}),画面上是:{what};期望 {expected},实际 {got}')
