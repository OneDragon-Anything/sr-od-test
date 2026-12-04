"""敌人难度读数的回归测试(``read_enemy_difficulty``)。

锁的真实故障:数字发灰的备战帧里,读区内旗子外面的背景被二值化归成一根黑竖条,
文字识别把它读成数字前面的「1」(真值 63 读成 163),对账失配停机。
存档帧 = 测试仓 ``screens/货币战争-备战/``。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs.cw_observation import read_enemy_difficulty

_PREP = '货币战争-备战'


@pytest.mark.parametrize(('state', 'expected'), [
    ('difficulty_grey_63', 63),
    ('equipped_back_one', 36),
])
def test_read_enemy_difficulty_on_grey_digit_frames(
    test_context: SrTestContext, state: str, expected: int,
) -> None:
    """数字发灰、旗外背景在数字带里成整列黑竖条的帧,读数不带多余的「1」。"""
    if not test_context.has_screen(_PREP, state):
        pytest.skip(f'存档截图缺失:screens/{_PREP}/{state}.webp')
    screen = test_context.load_screen(_PREP, state).copy()
    assert read_enemy_difficulty(test_context, screen) == expected
