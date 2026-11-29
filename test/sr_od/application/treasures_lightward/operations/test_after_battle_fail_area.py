"""逐光捡金画面「战斗失败」两个判定区的真帧输入锁。

判定区 = 画面「逐光捡金」的 ``FH_AFTER_BATTLE_FAIL``（忘却之庭的战斗流程在找）、
``PF_AFTER_BATTLE_FAIL``（虚构叙事的战斗流程在找），目标文字都是「战斗失败」。
两个流程都是先找成功标志、找不到再找失败区，找到就按「战斗失败」收尾。

拦的故障：打赢后的结算画面上，标题下面有一行「战斗耗时00分钟XX秒」，正好落在这两个
建档框里。判定区把这一行当成「战斗失败」，流程就把打赢判成打输。文字识别把这一行读对时，
和「战斗失败」相同的字有 2 个（「战」「斗」）；相似度阈值定在 0.3 等于 2 个字相同就算命中。
所以建档里的阈值不能松于 0.75（4 个字至少对上 3 个）——本文件红了先查
``assets/game_data/screen_info/treasures_light.yml`` 里这两个区域的 ``lcs_percent``。

另一头同时锁住：大世界战斗失败的截图上，标题就是「战斗失败」，``FH_AFTER_BATTLE_FAIL``
必须认得出。阈值被调得过高、或者框画错的时候这一头会红。忘却之庭、虚构叙事自己的失败
画面没有存档截图，这里拿大世界的这一张做正向旁证。

判定入口和业务代码的 ``round_by_find_area`` 是同一个（``screen_utils.find_area``，
``crop_first`` 用默认值：先识别整张图、再保留落在建档框里的结果）。
"""

from __future__ import annotations

from pathlib import Path

from test import conftest as test_conftest
from test.conftest import SrTestContext

from one_dragon.base.screen.screen_utils import FindAreaResultEnum, find_area
from one_dragon.utils import cv2_utils

_SCREEN_NAME = '逐光捡金'
#: 忘却之庭的战斗流程找的失败区
_FH_AFTER_BATTLE_FAIL = 'FH_AFTER_BATTLE_FAIL'
#: 虚构叙事的战斗流程找的失败区
_PF_AFTER_BATTLE_FAIL = 'PF_AFTER_BATTLE_FAIL'

# 别的玩法打赢后的结算截图（中央存档 ``screens/<画面名>/<状态>.webp``），画面上都有一行「战斗耗时」：
# 第 1 张这一行落在 ``FH_AFTER_BATTLE_FAIL`` 的建档框里，其余 5 张落在 ``PF_AFTER_BATTLE_FAIL`` 的建档框里。
# 两个判定区在每一张上都要查——版面稍有不同，这一行落进的是哪一个框会变。
_VICTORY_SETTLEMENTS: tuple[tuple[str, str], ...] = (
    ('侵蚀隧洞', '成功结算'),
    ('凝滞虚影', '成功结算'),
    ('拟造花萼-赤', '成功结算-连打前'),
    ('拟造花萼-赤', '成功结算'),
    ('拟造花萼-金', '成功结算'),
    ('战斗画面', '挑战成功'),
)

# 大世界战斗失败的截图（别的测试目录自带的真帧），标题一行是「战斗失败」
_BATTLE_FAIL_PNG = Path('test') / 'sr_od' / 'screen_state' / 'test_batttle_screen_state' / 'normal_world_battle_fail.png'


def test_after_battle_fail_area_ignores_victory_settlement_and_hits_battle_fail(test_context: SrTestContext) -> None:
    """胜利结算截图上两个判定区都不命中；战斗失败截图上 ``FH_AFTER_BATTLE_FAIL`` 命中。

    每张截图只读一次。同一张图上两个判定区先后找，整张图的文字识别只做一次
    （识别服务按图片对象缓存结果，第二个判定区复用），两头断言共用这一份识别结果。
    """
    test_repo = Path(test_conftest.__file__).resolve().parent.parent

    found_on_victory: list[str] = []
    for screen_name, state in _VICTORY_SETTLEMENTS:
        img = cv2_utils.read_image(str(test_repo / 'screens' / screen_name / f'{state}.webp'))
        assert img is not None, f'读图失败: screens/{screen_name}/{state}.webp'
        for area_name in (_FH_AFTER_BATTLE_FAIL, _PF_AFTER_BATTLE_FAIL):
            result = find_area(ctx=test_context, screen=img, screen_name=_SCREEN_NAME, area_name=area_name)
            assert result != FindAreaResultEnum.AREA_NO_CONFIG, f'区域未配置: {_SCREEN_NAME}.{area_name}'
            if result == FindAreaResultEnum.TRUE:
                found_on_victory.append(f'screens/{screen_name}/{state}.webp 上 {area_name}')

    img = cv2_utils.read_image(str(test_repo / _BATTLE_FAIL_PNG))
    assert img is not None, f'读图失败: {_BATTLE_FAIL_PNG}'
    result = find_area(ctx=test_context, screen=img, screen_name=_SCREEN_NAME, area_name=_FH_AFTER_BATTLE_FAIL)

    assert found_on_victory == [], (
        '打赢的结算画面上「战斗失败」判定区命中了，流程会把打赢判成打输'
        f'（先查两个区域的 lcs_percent 是不是松于 0.75）: {found_on_victory}'
    )
    assert result == FindAreaResultEnum.TRUE, (
        f'战斗失败的截图上 {_FH_AFTER_BATTLE_FAIL} 没命中'
        '（先查 lcs_percent 是不是定得过高、建档框有没有罩住标题「战斗失败」）'
    )
