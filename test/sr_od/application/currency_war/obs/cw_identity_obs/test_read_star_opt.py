"""数星(``read_star_opt``)按排布验证的 fixture 回归(文件镜像 src cw_identity_obs.read_star_opt)。

锁的设计约定(算法语义见 src cw_identity_obs.py ``read_star_opt`` / ``_score_star_layout``
docstring,门槛与星行比例的标定依据见该模块数星常量区注释):
- 按排布验证:按排星行窄带内做无掩码灰度模板匹配,对 1..3 颗星的居中对称排布打分,
  过线(``_STAR_SCORE_MIN``)的最大颗数即读数,无一过线返 None;
- 金色星与冰蓝色星同一张灰度模板全覆盖(灰度上同为暗底白色四角星);
- 排标识 ``row`` 选按排星行比例:误用别的排的比例会读错(后排卡按备战席比例,
  ``2星冰蓝-后排-海瑟音星行偏高`` 读空、``2星金-后排-三月七锁后排下界`` 多读成 3),
  未登记取值抛 ``ValueError``;
- 缺模板:告警一次、不把 None 缓存死、返回 None 不抛异常(模板读不到连累整个函数 =
  所有卡变「没数到星」且不报错,后果最重);
- 退化输入(空图 / 非三通道 / 小于模板尺寸)返回 None 不抛异常。

fixture(同目录 fixtures/):14 张目标场景槽位裁片,按画面档槽位矩形从整帧上裁,
真值按放大裁片人工确认;历史独特裁片在 screens/star_slots/(去重留下的 5 张,
图片文件保持原位不动、测试直读)。缺裁片 → skip。
"""
from __future__ import annotations

from functools import cache
from pathlib import Path

import numpy as np
import pytest

from one_dragon.base.screen.template_loader import TemplateLoader
from one_dragon.utils import cv2_utils
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod

_FIXTURES_DIR = Path(__file__).parent / 'fixtures'


def _screens_star_slots_dir() -> Path:
    """向上定位中央归档库 ``screens/star_slots/``。"""
    p = Path(__file__)
    while p != p.parent:
        cand = p / 'screens' / 'star_slots'
        if cand.is_dir() and any(cand.glob('*.webp')):
            return cand
        p = p.parent
    raise RuntimeError('未找到 screens/star_slots/ 归档库')


@cache
def _load_crop(path: Path) -> np.ndarray | None:
    """读裁片 fixture(RGB 口径);缺失 → None。"""
    return None if not path.is_file() else cv2_utils.read_image(str(path))


#: (文件名, 排标识, 期望读数)。期望严格相等:「无星」必须读 None,其余按真值颗数。
#: 各张锁的性质写在行尾。
_NEW_CASES: list[tuple[str, str, int | None]] = [
    ('1星金-备战-卡芙卡旧多读', '', 1),           # 底边金条不误数成 2 星
    ('1星金-前排-阿格莱雅金黄卡面', 'front', 1),  # 金黄卡面淹没星仍读出
    ('1星金-前排-星行偏高', 'front', 1),          # 星行偏高(靠搜索带上扩 18 像素读到)
    ('1星金-后排-黄泉星行偏高', 'back', 1),       # 星行偏高 + 后排 0.76 比例
    ('2星金-备战-藿藿旧漏读', '', 2),             # 备战席 2 星金
    ('2星金-后排-真珠两星挨近', 'back', 2),       # 相邻亮星光晕粘连仍分出两颗
    ('2星金-后排-三月七锁后排下界', 'back', 2),   # 锁后排比例下界(误用备战席 0.80 多读成 3)
    ('2星冰蓝-前排-绯英旧漏读', 'front', 2),      # 冰蓝星;门槛上沿紧边界(过线分 0.740)
    ('2星冰蓝-后排-海瑟音星行偏高', 'back', 2),   # 冰蓝星行偏高;锁后排比例上界(误用 0.80 读空)
    ('3星金-备战-忘归人', '', 3),                 # 备战席 3 星金
    ('3星冰蓝-后排-开拓者', 'back', 3),           # 后排 3 星冰蓝,锁不过读
    ('无星-前排-星神阿哈', 'front', None),        # 无星卡不误捡
    ('无星-后排-杨叔', 'back', None),             # 无星卡门槛下沿紧边界(最高分 0.518)
    ('无星-备战-星神阿哈', '', None),             # 备战席无星卡不误捡
]


@pytest.mark.parametrize('name, row, expected', _NEW_CASES, ids=[c[0] for c in _NEW_CASES])
def test_read_star_fixture_crops(name: str, row: str, expected: int | None) -> None:
    """14 张目标场景裁片读数严格等于人工确认的真值(各张锁的性质见 ``_NEW_CASES`` 行尾)。"""
    crop = _load_crop(_FIXTURES_DIR / f'{name}.webp')
    if crop is None:
        pytest.skip(f'裁片缺失:fixtures/{name}.webp')
    assert identity_mod.read_star_opt(crop, row) == expected


#: screens/star_slots/ 去重留下的 5 张独特历史裁片:(文件名, 排标识, 期望读数)。
_HISTORY_CASES: list[tuple[str, str, int | None]] = [
    ('光环持有者1星-前排', 'front', 1),          # 唯一 1 星冰蓝(光环持有者)样本
    ('光环持有者3星-前排', 'front', 3),          # 唯一前排 3 星冰蓝样本
    ('普通卡2星-前排', 'front', 2),              # 唯一前排 2 星金样本
    ('普通卡3星-前排', 'front', 3),              # 唯一前排 3 星金样本
    ('非卡内容四峰居中行-后排', 'back', None),   # 非角色卡(结算大字)居中四亮块干扰,严格读 None
]


@pytest.mark.parametrize('name, row, expected', _HISTORY_CASES, ids=[c[0] for c in _HISTORY_CASES])
def test_read_star_history_star_slots_crops(name: str, row: str, expected: int | None) -> None:
    """历史独特裁片读数严格等于真值;另锁两处不传 ``row`` 的单参调用向后兼容。"""
    crop = _load_crop(_screens_star_slots_dir() / f'{name}.webp')
    if crop is None:
        pytest.skip(f'裁片缺失:screens/star_slots/{name}.webp')
    assert identity_mod.read_star_opt(crop, row) == expected
    if name == '光环持有者1星-前排':
        assert identity_mod.read_star_opt(crop) == 1
    elif name == '普通卡3星-前排':
        assert identity_mod.read_star_opt(crop) == 3


def test_read_star_row_ratio_and_invalid_row_rejected() -> None:
    """按排星行比例生效与非法 ``row`` 拒绝:两张后排卡误用备战席比例分别读空 / 多读成 3,
    未登记取值(含空裁片)一律抛 ``ValueError``。"""
    hai = _load_crop(_FIXTURES_DIR / '2星冰蓝-后排-海瑟音星行偏高.webp')
    mar = _load_crop(_FIXTURES_DIR / '2星金-后排-三月七锁后排下界.webp')
    if hai is None or mar is None:
        pytest.skip('裁片缺失:fixtures(按排比例用例)')
    assert identity_mod.read_star_opt(hai, 'back') == 2
    assert identity_mod.read_star_opt(hai, '') is None
    assert identity_mod.read_star_opt(mar, 'back') == 2
    assert identity_mod.read_star_opt(mar, '') == 3
    with pytest.raises(ValueError):
        identity_mod.read_star_opt(hai, 'invalid')
    with pytest.raises(ValueError):
        identity_mod.read_star_opt(hai, '后排')
    with pytest.raises(ValueError):
        identity_mod.read_star_opt(np.zeros((0, 0, 3), dtype=np.uint8), 'invalid')


def test_read_star_missing_tmpl_warns_once_and_never_caches(monkeypatch: pytest.MonkeyPatch) -> None:
    """模板真读不到(替换 ``TemplateLoader.get_template``,不桩 ``_load_star_tmpl`` 本身):
    两次调用都返 None 不抛异常,不把 None 缓存死,告警恰好一次。"""
    warns: list[str] = []

    class _WarnStub:
        def warning(self, msg: str) -> None:
            warns.append(msg)

    monkeypatch.setattr(identity_mod, '_STAR_TMPL_CACHE', None)
    monkeypatch.setattr(identity_mod, '_star_tmpl_warned', False)
    monkeypatch.setattr(identity_mod, 'log', _WarnStub())
    monkeypatch.setattr(TemplateLoader, 'get_template',
                        lambda self, sub_dir, template_id: None)
    crop = _load_crop(_FIXTURES_DIR / '1星金-备战-卡芙卡旧多读.webp')
    if crop is None:
        pytest.skip('裁片缺失:fixtures/1星金-备战-卡芙卡旧多读.webp')
    assert identity_mod.read_star_opt(crop) is None
    assert identity_mod.read_star_opt(crop) is None
    assert identity_mod._STAR_TMPL_CACHE is None
    assert identity_mod._star_tmpl_warned is True
    assert len(warns) == 1


def test_read_star_degenerate_inputs_return_none() -> None:
    """退化输入(None / 空数组 / 二维灰度 / 四通道 / 小于模板尺寸)一律返回 None 不抛异常。"""
    assert identity_mod.read_star_opt(None) is None
    assert identity_mod.read_star_opt(np.zeros((0, 0, 3), dtype=np.uint8)) is None
    assert identity_mod.read_star_opt(np.zeros((134, 112), dtype=np.uint8)) is None
    assert identity_mod.read_star_opt(np.zeros((134, 112, 4), dtype=np.uint8)) is None
    assert identity_mod.read_star_opt(np.zeros((10, 10, 3), dtype=np.uint8)) is None
