"""备战读金币 ``read_gold_opt`` 测试:先找金币图标,再只读图标右边的数字。

锁的设计约定(契约正文 = ``cw_observation.read_gold_opt`` / ``_find_gold_icon`` / ``_load_gold_icon_template``
的说明;正本 = ``docs/develop/sr_od/application/currency_war/screens/prep.md`` 观察面「金币读数」一条):

- 图标没找到就是读不到(None),不换裁法补读、不退回整框读,文字识别一次都不调;
- 识别出的文字整串是数字、且在 ``GOLD_MIN..GOLD_MAX`` 之间才采(「+2」这种带杂字的 → None);
- 多个识别框按横坐标从左到右拼,不照识别结果给出的列表顺序拼(104 不能拼成 410);
- 搜索框、模板(文件不在 / 图读不出来 / 图没有透明通道)、数字块任一样取不到 → None,不报错,文字识别一次都不调;
  模板做不出来的结果也缓存,连读两次只做一次模板;
- 真帧回归六张:金币 1(旧读法把细的「1」丢掉,现场那次事故)、96(旧读法把图标认成 7)、三位数 104、
  金币入账闪动时的 66(旧读法读成 6)、商店展开态深色底的 8、角色详情面板开着时的「+1」(旧读法读成 1)。
"""
from __future__ import annotations

import types
from pathlib import Path

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.base.geometry.rectangle import Rect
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


def _ocr_ctx(results: list[tuple[str, int]] | None) -> types.SimpleNamespace:
    """假 ctx:``results`` 给了,文字识别就返回这些 (文字, 横坐标);没给,文字识别一被调用就报错。"""
    def get_ocr_result_list(image=None, **kwargs):
        if results is None:
            raise AssertionError('这一步不该调文字识别')
        return [types.SimpleNamespace(data=data, x=x) for data, x in results]

    return types.SimpleNamespace(ocr_service=types.SimpleNamespace(get_ocr_result_list=get_ocr_result_list))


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
    monkeypatch.setattr(mod, '_find_gold_icon', lambda ctx, screen: None)
    monkeypatch.setattr(mod, '_area_rect', _area_rect_dropping(None))
    assert read_gold_opt(_ocr_ctx(None), _BLANK) is None


def test_read_gold_opt_rejects_text_with_non_digit(monkeypatch: pytest.MonkeyPatch) -> None:
    """识别出「+2」这种带杂字的文字 → None:整串是数字才采。"""
    monkeypatch.setattr(mod, '_find_gold_icon', lambda ctx, screen: (0.96, 57))
    monkeypatch.setattr(mod, '_area_rect', _area_rect_dropping(None))
    assert read_gold_opt(_ocr_ctx([('+2', 0)]), _BLANK) is None


def test_read_gold_opt_joins_boxes_left_to_right(monkeypatch: pytest.MonkeyPatch) -> None:
    """两个识别框按横坐标从左到右拼:识别结果给的列表顺序是「4」在前、「10」在后,「10」的横坐标小。
    照列表顺序拼是 410(超出 0 到 400,读不到);按横坐标排过才是 104。"""
    monkeypatch.setattr(mod, '_find_gold_icon', lambda ctx, screen: (0.96, 57))
    monkeypatch.setattr(mod, '_area_rect', _area_rect_dropping(None))
    assert read_gold_opt(_ocr_ctx([('4', 30), ('10', 0)]), _BLANK) == 104


@pytest.fixture
def fresh_tmpl_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """模板加载缓存换成空字典(测试结束还原):换了模板文件的位置就重新加载,别的测试留下的条目不干扰。"""
    monkeypatch.setattr(mod, '_GOLD_ICON_TMPL_CACHE', {})


@pytest.mark.parametrize(('drop', 'template_breaks', 'icon_right_edge', 'template_is_built'), [
    pytest.param(mod.A_GOLD_ICON, None, None, False, id='no-search-box'),
    pytest.param(None, 'missing', None, True, id='template-file-missing'),
    pytest.param(None, 'not_image', None, True, id='template-not-image'),
    pytest.param(None, 'no_alpha', None, True, id='template-no-alpha'),
    pytest.param(mod.A_GOLD, None, 57, False, id='no-gold-rect'),
])
def test_read_gold_opt_missing_parts_return_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fresh_tmpl_cache: None,
    drop: str | None, template_breaks: str | None, icon_right_edge: int | None,
    template_is_built: bool,
) -> None:
    """搜索框、模板、数字块任一样取不到 → None,不报错,文字识别一次都不调。

    ``drop`` = 取不到的那个区域;``template_breaks`` = 模板怎么坏(文件不在 / 内容不是图 / 图没有透明通道),
    这三种走加载函数里真实的分支,只换掉「模板文件在哪」这个函数;``icon_right_edge`` 给了 = 找图标换成假函数
    (数字块取不到那一种要图标找得到)。做不出来的模板也缓存:连读两次只做一次模板(警告只报一次)。
    """
    if template_breaks is not None:
        path = tmp_path / f'{template_breaks}.png'
        if template_breaks == 'not_image':
            path.write_bytes(b'this file is not an image')
        elif template_breaks == 'no_alpha':
            cv2_utils.save_image(np.zeros((8, 8, 3), dtype=np.uint8), str(path))
        monkeypatch.setattr(mod, '_gold_icon_tmpl_path', lambda: str(path))
    if icon_right_edge is not None:
        monkeypatch.setattr(mod, '_find_gold_icon', lambda ctx, screen: (0.96, icon_right_edge))
    monkeypatch.setattr(mod, '_area_rect', _area_rect_dropping(drop))
    builds: list[str] = []
    real_build = mod._build_gold_icon_template
    monkeypatch.setattr(mod, '_build_gold_icon_template',
                        lambda path: (builds.append(path), real_build(path))[1])
    ctx = _ocr_ctx(None)

    assert read_gold_opt(ctx, _BLANK) is None
    assert read_gold_opt(ctx, _BLANK) is None
    if template_is_built:
        assert len(builds) == 1, '做不出来的模板要缓存:连读两次只做一次模板'


#: 真帧样本的出处。来源帧 = 项目 MCP 服务端自己存的历史截图(``.debug/sr_od_mcp/screenshot/``,货币战争备战画面,
#: 不在版本控制里,只作出处);日期 = 来源帧的截图日期;样本 = 从来源帧裁出的一小块,范围见 ``_SAMPLE_RECT``。
#: 谁看的图:设计期设计者逐张看过裁片;实现期实现这条线的 agent 把每张裁片放大 6 倍又逐张看过,和期望一致。
#: 没有人工看过。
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

    每个参数的出处见 :data:`_REAL_FRAMES`(来源帧 ``.debug/sr_od_mcp/screenshot/<frame>``、截图日期、画面上是什么)。
    样本文件不在就 skip。
    """
    path = test_image_dir / 'fixtures' / f'{sample}.webp'
    if not path.is_file():
        pytest.skip(f'样本缺失:{path}')
    patch = cv2_utils.read_image(str(path))

    got = read_gold_opt(test_context, _paste(patch))

    assert got == expected, (
        f'{sample}:来源帧 {frame}({frame_date}),画面上是:{what};期望 {expected},实际 {got}')
