"""卡片左上角骇客改件读数（``cw_identity_obs.read_row_corner_equips``）。

锁的设计约定（契约正文 = ``read_row_corner_equips`` docstring；拆分出处 = 设计
「货币战争-左上角改件独立属性」§2.4/§3 段 2）：穿着状态的骇客改件画在卡片左上角，
由本函数单独一份读数，与卡下装备（``read_row_equipped``）各管各的位置——

- 带模板的样例帧：认出的槽位映射 ``{3: 件名}``（前排 3 号位），后排不认出
  （两张模板在不相关的卡角上不命中，见设计 §8「读错模板」条的负样本结论）；
- ``read_row_equipped`` 的名单里没有它：名单与左上角各一份，同帧同配置互不混
  （名单侧的断言在 ``obs/test_cw_equipment.py`` 的骇客改件用例里）。

真值来源：两张实机对局备战帧，逐槽看图核对。模板 / 样本缺失 → skip。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from one_dragon.utils import cv2_utils
from one_dragon.utils.file_utils import get_project_root
from sr_od.application.currency_war.obs import cw_equipment as ce
from sr_od.application.currency_war.obs.cw_identity_obs import read_row_corner_equips

_SCREEN_DIR = '货币战争-备战'

#: 样本 → 认出的左上角件（逐槽看图核对；只认出前排 3 号位）。
_EXPECT: dict[str, str] = {
    '骇客改件-银狼带数据拷贝仪卡下三件': '数据拷贝仪',
    '骇客改件-银狼带炫酷墨镜': '炫酷墨镜',
}


def _load(name: str):
    for suffix in ('.webp', '.png'):
        f = get_project_root() / 'sr-od-test' / 'screens' / _SCREEN_DIR / f'{name}{suffix}'
        if f.is_file():
            return cv2_utils.read_image(str(f))
    return None


@pytest.fixture(scope='module')
def hack_grays(test_context: SrTestContext):
    grays = ce.ensure_worn_hack_templates(test_context)
    if grays is None:
        pytest.skip('穿着状态骇客改件模板缺失')
    return grays


@pytest.mark.parametrize('sample', sorted(_EXPECT))
def test_corner_equips_slot_mapping(test_context: SrTestContext,
                                    hack_grays, sample: str) -> None:
    """带模板读样例帧：左上角那份是 ``{3: 件名}``（只认出的前排 3 号位）；后排不认出。"""
    img = _load(sample)
    if img is None:
        pytest.skip(f'样本缺失 {sample}')
    assert read_row_corner_equips(test_context, img, hack_grays, '前排', 4) == {3: _EXPECT[sample]}, \
        sample
    assert read_row_corner_equips(test_context, img, hack_grays, '后排7槽', 7) == {}, \
        '后排不认出骇客改件'
