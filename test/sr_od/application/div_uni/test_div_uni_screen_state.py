"""div_uni_screen_state 认画面的真帧测试。

拿测试仓 ``screens/`` 的存档截图逐张断言,走真实识别链(画面档 + OCR,
无 mock):每一种状态至少一张真帧;对局探索的多张帧都回 EXPLORE——锁
设计约定「get_div_uni_screen_state 先认先停,对局探索排在大世界之前,
探索帧不会认成大世界」;战斗画面在无状态条的帧(轮到方行动的两行字不在)
上也回 BATTLE_AFTER——按画面档全程都在的标志认,不靠行动标识文字;
结算页按左上大字分通关与中途被结算两种;
没有操作单元接手的页面(挑战结束、人才管理阶段)按设计回 UNKNOWN。
"""

import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext

from sr_od.application.div_uni.div_uni_screen_state import (
    DivUniScreenState,
    DivUniSettleState,
    get_div_uni_screen_state,
    get_div_uni_settle_state,
)


def _load_sample(test_context: SrTestContext, screen_name: str, state: str) -> MatLike:
    """读中央存档的一张截图;缺帧 skip 不 error,采到后自动恢复。"""
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    return test_context.load_screen(screen_name, state)


# 结算页样本(帧名 → 应认出的状态):通关一张;中途被结算按模式与站数
# 各一张(常规演算 1/13、周期演算 0/13、常规演算 0/13);非结算页一张
_SETTLE_SAMPLES: list[tuple[str, str, DivUniSettleState]] = [
    ('差分宇宙-结算', 'settle-success', DivUniSettleState.CLEARED),
    ('差分宇宙-结算', '探索中断', DivUniSettleState.INTERRUPTED),
    ('差分宇宙-结算', 'settle-1of13', DivUniSettleState.INTERRUPTED),
    ('差分宇宙-结算', 'settle-periodic-0of13', DivUniSettleState.INTERRUPTED),
    ('差分宇宙-结算', 'settle-star4-0of13', DivUniSettleState.INTERRUPTED),
    ('差分宇宙-探索', '默认', DivUniSettleState.NONE),
]


@pytest.mark.parametrize('screen_name, state, expected', _SETTLE_SAMPLES)
def test_settle_state_on_real_frames(
        test_context: SrTestContext, screen_name: str, state: str,
        expected: DivUniSettleState) -> None:
    """get_div_uni_settle_state 的存档帧逐张断言:「探索成功」大字的帧回
    CLEARED,「探索中断」大字的帧回 INTERRUPTED(两种大字在同一个框位,
    靠认出哪个字分通关与中断);不是结算页的帧回 NONE。"""
    frame = _load_sample(test_context, screen_name, state)
    assert get_div_uni_settle_state(test_context, frame) == expected, (
        f'{screen_name}/{state} 应认出 {expected.name}')


# 画面状态样本(帧名 → 应认出的状态),覆盖全部 17 个状态;每张帧离线
# 预核过实认结果。说明弹窗归档帧(获得站点卡)不在此表:它的内容与
# 「差分宇宙-获得站点卡」的识别标志相同,按先认先停的顺序回 TRANSIT,
# NOTICE 状态用挑战说明弹窗与获得祝福的帧锁。
_SCREEN_STATE_SAMPLES: list[tuple[str, str, DivUniScreenState]] = [
    ('差分宇宙-结算', 'settle-success', DivUniScreenState.SETTLE_CLEARED),
    ('差分宇宙-结算', '探索中断', DivUniScreenState.SETTLE_INTERRUPTED),
    ('差分宇宙-暂停菜单', '默认', DivUniScreenState.PAUSE_MENU),
    ('大世界-战斗失败', '战斗失败', DivUniScreenState.BATTLE_FAILED),
    ('差分宇宙-面具升级', '面具已升级', DivUniScreenState.TRANSIT),
    ('差分宇宙-选择站点卡', '指定区域附加信标', DivUniScreenState.TRANSIT),
    ('差分宇宙-信标已部署', '默认', DivUniScreenState.TRANSIT),
    ('差分宇宙-站点卡升级', '默认', DivUniScreenState.TRANSIT),
    ('差分宇宙-获得站点卡', 'wealth-lv1', DivUniScreenState.TRANSIT),
    ('差分宇宙-失去站点卡', '失去数量1', DivUniScreenState.TRANSIT),
    ('差分宇宙-战斗', '自动战斗中', DivUniScreenState.BATTLE_AFTER),
    ('差分宇宙-战斗', '事件战斗中-无状态条', DivUniScreenState.BATTLE_AFTER),
    ('差分宇宙-选择祝福', '战后-未选', DivUniScreenState.BATTLE_AFTER),
    ('差分宇宙-选择奇物', '未选', DivUniScreenState.BATTLE_AFTER),
    ('差分宇宙-欢愉假面', '未选面具', DivUniScreenState.MASK),
    ('差分宇宙-愿力满盈', '未选', DivUniScreenState.WILL_POWER),
    ('差分宇宙-选择方程', '默认', DivUniScreenState.EQUATION),
    ('差分宇宙-挑战说明弹窗', '敲罐子挑战', DivUniScreenState.NOTICE),
    ('差分宇宙-获得祝福', '默认', DivUniScreenState.NOTICE),
    # 对局探索排在大世界之前:探索帧一律回 EXPLORE,不认成大世界
    ('差分宇宙-探索', '默认', DivUniScreenState.EXPLORE),
    ('差分宇宙-探索', '战后', DivUniScreenState.EXPLORE),
    ('差分宇宙-探索', '挑战倒计时', DivUniScreenState.EXPLORE),
    ('差分宇宙-探索', '事件站', DivUniScreenState.EXPLORE),
    ('差分宇宙-选择下一站', '未选', DivUniScreenState.NEXT_STATION),
    ('差分宇宙', '入口', DivUniScreenState.ENTRY),
    ('差分宇宙-模式选择', '默认', DivUniScreenState.MODE_SELECT),
    ('差分宇宙-常规演算', '默认', DivUniScreenState.REGULAR_CALC),
    ('大世界', '普通', DivUniScreenState.WORLD),
    # 没有操作单元接手的页面,起步认不出就如实失败
    ('差分宇宙-挑战结束', '击破0未达成', DivUniScreenState.UNKNOWN),
    ('差分宇宙-人才管理阶段', 'recruit-3cards', DivUniScreenState.UNKNOWN),
]


@pytest.mark.parametrize('screen_name, state, expected', _SCREEN_STATE_SAMPLES)
def test_screen_state_on_real_frames(
        test_context: SrTestContext, screen_name: str, state: str,
        expected: DivUniScreenState) -> None:
    """get_div_uni_screen_state 的存档帧逐张断言:每种状态至少一张真帧;
    对局探索的四张帧(默认 / 战后 / 挑战倒计时 / 事件站)都回 EXPLORE,
    不认成大世界。"""
    frame = _load_sample(test_context, screen_name, state)
    assert get_div_uni_screen_state(test_context, frame) == expected, (
        f'{screen_name}/{state} 应认出 {expected.name}')
