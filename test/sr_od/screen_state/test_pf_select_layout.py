"""虚构叙事选关屏两种布局的纸鹤区域覆盖测试(任务 5.15)。

实机 2026-12-09:三星通关后选关屏右侧多出「星启模式」面板,三面旗标整体左移出
建档区域(reports/live-result.md 5.5 第 6 条)。修法选了 (b) 整页子态单独建档
「虚构叙事-选关-通关后」:两布局的旗标簇相距 160-260px,放宽成一个区域后并集
中心落在两簇之间的空档上(证据图裁片目检:01 中心 (795,610)、02 中心 (995,395)、
03 中心 (1140,792) 在通关后布局都落在空白背景),点纸鹤中心进不了对应关卡。

锁两件事(量测口径 = 证据图离线 HSV 紫色掩码取旗标紧致框,1920x1080):
1. 两种布局下,三个纸鹤区域都各自罩住对应旗标(未通关布局 = 「虚构叙事-选关」
   现有区域;通关后布局 = 新屏区域);
2. 两个布局下各区域中心都落在「旗标 + 关卡号/状态文字」簇内 —— 点纸鹤中心
   落在可点内容上(未通关布局的中心实机点过,进对应关卡;通关后布局同簇同款
   控件,实机验证另排)。
"""
from __future__ import annotations

import pytest

from test.conftest import SrTestContext

_SELECT_SCREEN = '虚构叙事-选关'
_CLEARED_SCREEN = '虚构叙事-选关-通关后'

# 旗标紧致框(离线量测,x1,y1,x2,y2):
# 未通关布局取自 01_2051_选关屏.png(2026-12-09 20:51,三旗标在各自区域框内);
# 通关后布局取自 13/14 两张通关后截图(21:21/21:22,两帧量测一致)。
_FLAGS_BEFORE: dict[str, tuple[int, int, int, int]] = {
    '纸鹤-关卡01': (800, 574, 846, 651),
    '纸鹤-关卡02': (1110, 339, 1156, 416),
    '纸鹤-关卡03': (1262, 714, 1306, 791),
}
_FLAGS_CLEARED: dict[str, tuple[int, int, int, int]] = {
    '纸鹤-关卡01': (625, 535, 659, 602),
    '纸鹤-关卡02': (735, 341, 774, 408),
    '纸鹤-关卡03': (877, 781, 911, 848),
}
# 可点簇框 = 旗标 + 右侧关卡号/星级/状态文字(离线量测;点区域中心须落在簇内)
_CLICK_ZONES: dict[str, dict[str, tuple[int, int, int, int]]] = {
    _SELECT_SCREEN: {
        '纸鹤-关卡01': (796, 560, 960, 680),
        '纸鹤-关卡02': (1106, 330, 1270, 450),
        '纸鹤-关卡03': (1258, 705, 1425, 830),
    },
    _CLEARED_SCREEN: {
        '纸鹤-关卡01': (620, 520, 755, 640),
        '纸鹤-关卡02': (730, 330, 855, 450),
        '纸鹤-关卡03': (872, 770, 1015, 880),
    },
}


def _rect_of(test_context: SrTestContext, screen_name: str, area_name: str):
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'{screen_name}.{area_name} 未建档'
    return area.rect


@pytest.mark.parametrize(
    'screen_name,flags,zones',
    [
        (_SELECT_SCREEN, _FLAGS_BEFORE, _CLICK_ZONES[_SELECT_SCREEN]),
        (_CLEARED_SCREEN, _FLAGS_CLEARED, _CLICK_ZONES[_CLEARED_SCREEN]),
    ],
    ids=['未通关布局', '通关后布局'],
)
def test_crane_areas_cover_flags_both_layouts(
    test_context: SrTestContext,
    screen_name: str,
    flags: dict[str, tuple[int, int, int, int]],
    zones: dict[str, tuple[int, int, int, int]],
) -> None:
    """两种布局下:旗标框 ⊆ 纸鹤区域,且区域中心落在可点簇内。"""
    for crane, flag in flags.items():
        rect = _rect_of(test_context, screen_name, crane)
        assert (
            rect.x1 <= flag[0] and rect.y1 <= flag[1]
            and flag[2] <= rect.x2 and flag[3] <= rect.y2
        ), (
            f'{screen_name}.{crane} 区域 {rect} 没罩住旗标 {flag}'
            f'(布局改版?重新量测并更新本文件的量测值)'
        )
        center = ((rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2)
        zone = zones[crane]
        assert (
            zone[0] <= center[0] <= zone[2] and zone[1] <= center[1] <= zone[3]
        ), (
            f'{screen_name}.{crane} 中心 {center} 落在可点簇 {zone} 外'
            f'(点纸鹤中心进不了对应关卡的风险)'
        )
