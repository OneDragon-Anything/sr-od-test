"""数星(``read_star_opt``)瘦星判据的 fixture 回归(文件镜像 src cw_identity_obs.read_star_opt)。

锁的设计约定(标定依据见 src cw_identity_obs.py 数星常量块注释):
- 瘦星:游戏把星画成两种样子,细十字的「瘦星」轮廓面积整段落在旧面积下限之下,
  改靠「外接框短边 ≥ 12 且外观分 ≥ 0.60」收进来(旧门槛把这类格读成空 / 少读一颗);
- 金色饰物与小块不收:搜索带只有物品图标金饰时不读出星;真星和立绘金剑柄同时在
  一张卡上时外观分不串位,剑柄不计成第二颗;
- 星外观模板(``cw_others/star_look``)读不到时退回旧门槛:瘦星照旧读空、胖星照读,
  全程不抛异常(模板读不到连累整个函数 = 所有卡变「没数到星」且不报错,后果最重)。

fixture(同目录 fixtures/):5 张槽位裁片,按画面档槽位矩形从整帧上裁,每张锁的规则见
``_LOOK_CASES`` 行尾。缺裁片 → skip。
"""
from __future__ import annotations

from functools import cache
from pathlib import Path

import numpy as np
import pytest

from one_dragon.utils import cv2_utils
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod

_FIXTURES_DIR = Path(__file__).parent / 'fixtures'


def _screens_star_slots_dir() -> Path:
    """向上定位中央归档库 ``screens/``(同 test_identity_obs 手法)。"""
    p = Path(__file__)
    while p != p.parent:
        cand = p / 'screens' / 'star_slots'
        if cand.is_dir() and any(cand.glob('*.webp')):
            return cand
        p = p.parent
    raise RuntimeError('未找到 screens/star_slots/ 归档库')


@cache
def _load_crop(name: str) -> np.ndarray | None:
    """读裁片 fixture(RGB 口径);缺失 → None。"""
    f = _FIXTURES_DIR / f'{name}.webp'
    return None if not f.is_file() else cv2_utils.read_image(str(f))


#: (裁片名, 期望读数)。期望严格相等:「期望 1」必须读出 1,「期望 None」必须没数到星。
#: 各张锁的规则写在行尾。
_LOOK_CASES: list[tuple[str, int | None]] = [
    ('瘦星-最瘦-备战', 1),         # 面积 61.5 的瘦星读 1(旧门槛读空;面积也低于诊断方案 A 的下限 70)
    ('瘦星2星第二颗-备战', 2),     # 一胖一瘦的两星卡读 2(旧门槛第二颗被面积门吃掉,读 1)
    ('瘦星-外观分最低-后排', 1),   # 外观分最低(0.780)、短边最小(13)的真瘦星读 1(两个新下线再往下调它就变红)
    ('物品图标金饰-后排', None),   # 搜索带只有物品图标的金饰(二值模板分 0.699,全部饰物里最高)时不读出星
    ('金剑柄饰物加真星-备战', 1),  # 真星 + 立绘左侧金剑柄(二值模板分 0.572)读 1,剑柄不计成第二颗
]


@pytest.mark.parametrize('name, expected', _LOOK_CASES, ids=[c[0] for c in _LOOK_CASES])
def test_read_star_thin_star_cases(name: str, expected: int | None) -> None:
    """5 张裁片读数严格等于期望:瘦星读得出、饰物读不出。"""
    crop = _load_crop(name)
    if crop is None:
        pytest.skip(f'裁片缺失:fixtures/{name}.webp')
    assert identity_mod.read_star_opt(crop) == expected


def test_read_star_falls_back_when_look_tmpl_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """星外观模板读不到:退回旧门槛——瘦星照旧读空、胖星照读,全程不抛异常。"""
    monkeypatch.setattr(identity_mod, '_load_star_look_tmpl', lambda: None)
    thin = _load_crop('瘦星-最瘦-备战')
    fat = cv2_utils.read_image(str(_screens_star_slots_dir() / '普通卡1星-备战.webp'))
    if thin is None:
        pytest.skip('裁片缺失:fixtures/瘦星-最瘦-备战.webp')
    assert identity_mod.read_star_opt(thin) is None
    if fat is None:
        pytest.skip('裁片缺失:screens/star_slots/普通卡1星-备战.webp')
    assert identity_mod.read_star_opt(fat) == 1
