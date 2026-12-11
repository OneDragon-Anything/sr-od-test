"""``read_shop_card_cost_form`` 费用徽章读数与字形形态测试(文件镜像 src cw_observation.py)。

锁的设计约定(契约正文 = ``read_shop_card_cost_form`` / ``read_shop_card_cost`` docstring,
设计出处 = 2026-12-11-cw-shop-card-none 迭代 design §2.3):

- 粉红数字(买不起的渲染,R−G ≥60 且 R ≥150)与白数字同走两级管线,读得出费用,
  形态 = COST_FORM_PINK;白数字照旧,形态 = COST_FORM_WHITE;
- 白字优先:白掩码里有合格字形时行为与修前逐字相同;
- 空槽两种字形都不在 → (None, ''),零 OCR 成本;
- 老取法 ``read_shop_card_cost`` 只返回费用,与 form 函数的费用一致。

样本帧(真存档帧,同目录「买不起压暗-」前缀)覆盖粉红数字 1/3/4、白数字 1、
空槽;0954 槽 1 的粉红「1」第一级模板差一点没过线,顺带锁第二级 OCR 慢路兜住。
上下文用 conftest 的 ``test_context``(真画面档 + 真识别引擎),离线帧不截屏。
"""
from __future__ import annotations

import numpy as np
import pytest

from one_dragon.utils import cv2_utils
from one_dragon.utils.file_utils import get_project_root
from sr_od.application.currency_war.obs import cw_observation as obs
from sr_od.context.frame_source import offline_frame

_FRAME_DIR = get_project_root() / 'sr-od-test' / 'screens' / '货币战争-备战-开商店'

#: 样本帧名 → 帧图(模块内只读一次盘)。
_FRAME_CACHE: dict[str, np.ndarray] = {}


def _frame(name: str) -> np.ndarray:
    img = _FRAME_CACHE.get(name)
    if img is None:
        img = cv2_utils.read_image(str(_FRAME_DIR / name))
        assert img is not None, f'fixture 缺失: {name}'
        assert img.shape[:2] == (1080, 1920), name
        _FRAME_CACHE[name] = img
    return img


@pytest.mark.parametrize(('frame_name', 'slot', 'want'), [
    ('买不起压暗-金币0-前3槽买空-两张试用压暗.webp', 5, (1, 'pink')),
    ('买不起压暗-金币0-刚刷新-五张全买不起.webp', 2, (3, 'pink')),
    ('买不起压暗-金币0-刚刷新-五张全买不起.webp', 1, (1, 'pink')),
    ('买不起压暗-金币1-第1槽认不出.webp', 2, (4, 'pink')),
    ('买不起压暗-金币1-第1槽认不出.webp', 4, (1, 'white')),
    ('买不起压暗-金币0-两张认不出-第5槽空.webp', 4, (3, 'pink')),
    ('买不起压暗-金币0-两张认不出-第5槽空.webp', 5, (None, '')),
])
def test_shop_card_cost_form_and_cost(
        test_context, frame_name: str, slot: int,
        want: tuple[int | None, str]) -> None:
    """费用读数带字形形态:粉红数字读得出(pink)、白数字照旧(white)、空槽 (None, '')。
    老函数 ``read_shop_card_cost`` 只返回费用,两边费用一致;粉红读数走同一两级管线。
    0954 槽 1:第一级模板 0.59 差一点没过线,走第二级 OCR 慢路读出「1」。"""
    img = _frame(frame_name)
    with offline_frame():
        assert obs.read_shop_card_cost_form(test_context, img, slot) == want
        assert obs.read_shop_card_cost(test_context, img, slot) == want[0]
