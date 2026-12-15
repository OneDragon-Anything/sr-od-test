"""ChooseChallengeTimes「选次数」操作单元测试。

锁设计约定(出处 = src/sr_od/challenge_mission/choose_challenge_times.py 的类说明文字):

1. 点加减号从点搜索框固定中心改成 screen_utils.find_and_click_area 点模板
   匹配到的位置(每次点击前重新查找,找不到不点)——加减号搜索框放宽到
   y 790–950 后,固定中心 (…,870) 在面板行上移/未上移两种位置上都不落在
   按钮上。
2. _get_current_times 从单行识别取数改成整区识别后取以「挑战次数」开头
   那段文字后面的数,找不到这样的段返回 0——面板行上移后旧单行框读不到;
   饰品提取旧框在挪位面板上是空框、单行识别会吐假读数「1」。

真实链路用测试仓存档帧(screens/挑战副本/);加减号匹配中心 (1841,844) /
(1472,895) 与各读数为探针实测值(同一帧上模板匹配与 OCR 均为确定性结果)。
"""

import numpy as np
import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.screen.screen_utils import OcrClickResultEnum
from sr_od.challenge_mission import choose_challenge_times as choose_module
from sr_od.challenge_mission.choose_challenge_times import ChooseChallengeTimes

FRAME_CALYX_NOT_MOVED = '拟造花萼-金-面板行未上移'
FRAME_STIGMA_MOVED = '凝滞虚影-面板行上移'
FRAME_OE_MOVED = '饰品提取-面板行上移'
FRAME_OE_NOT_MOVED = '饰品提取-面板行未上移'


def _make_ctrl(test_context: SrTestContext) -> FixtureController:
    return FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )


class TestGetCurrentTimes:
    """整区识别读数(真实识别链,存档帧真值;一帧一条测试,帧内断言聚合)。"""

    def _read(self, test_context: SrTestContext, frame: str, mission_type: str) -> int:
        op = ChooseChallengeTimes(test_context, total_times=1, mission_type=mission_type)
        screen = test_context.load_screen('挑战副本', frame)
        return op._get_current_times(screen)

    def test_read_not_moved_standard_panel(self, test_context: SrTestContext) -> None:
        """标准面板没挪(拟造花萼金):「其他」框整区识别读出 1。"""
        assert self._read(test_context, FRAME_CALYX_NOT_MOVED, '其他') == 1

    def test_read_moved_standard_panel(self, test_context: SrTestContext) -> None:
        """标准面板挪了(凝滞虚影):同一「其他」框读出 1——旧单行框在上移位置读不到。"""
        assert self._read(test_context, FRAME_STIGMA_MOVED, '其他') == 1

    def test_read_oe_panel_moved(self, test_context: SrTestContext) -> None:
        """饰品提取面板挪了:「饰品提取」框读出「挑战次数1」→ 1(旧框此时是空框假读数)。"""
        assert self._read(test_context, FRAME_OE_MOVED, '饰品提取') == 1

    def test_read_oe_panel_not_moved_two_segments_takes_latter(
            self, test_context: SrTestContext) -> None:
        """饰品提取面板没挪:整区读出「快捷补充」「挑战次数3」两段,取后一段 → 3。"""
        assert self._read(test_context, FRAME_OE_NOT_MOVED, '饰品提取') == 3

    def test_read_no_challenge_times_segment_returns_zero(
            self, test_context: SrTestContext) -> None:
        """识别结果没有以「挑战次数」开头的段(「其他」框在饰品提取帧只读出「挑」)→ 0,走重试。"""
        assert self._read(test_context, FRAME_OE_NOT_MOVED, '其他') == 0


class TestClickPlusMinusFlow:
    """点加减号的真实链路(fixture 控制器按剧本给帧并记录点击坐标)。"""

    def _run_op(self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                ctrl: FixtureController, frame: str, total_times: int,
                mission_type: str):
        if not test_context.has_screen('挑战副本', frame):
            pytest.skip(f'存档截图缺失:screens/挑战副本/{frame}.webp')
        monkeypatch.setattr(test_context, 'controller', ctrl)
        ctrl.set_phases([{'frame': ('挑战副本', frame)}])
        op = ChooseChallengeTimes(test_context, total_times=total_times,
                                  mission_type=mission_type)
        enter_running_state(test_context)
        try:
            with fast_sleep(op):
                result = op.execute()
        finally:
            reset_running_state(test_context, op)
        return result

    def test_click_plus_lands_on_matched_position(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """加号在搜索框上半部(挪位面板):点击落在匹配位置 (1841,844),不是固定中心 (1850,870)。"""
        ctrl = _make_ctrl(test_context)
        result = self._run_op(test_context, monkeypatch, ctrl,
                              FRAME_STIGMA_MOVED, total_times=2, mission_type='其他')

        assert result.success, f'应点加号后成功返回,实际 {result.status}'
        assert [(p.x, p.y) for p in ctrl.recorded_clicks] == [(1841, 844)]

    def test_already_at_target_clicks_nothing(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """面板上的数已经是目标:成功返回且不点任何东西。"""
        ctrl = _make_ctrl(test_context)
        result = self._run_op(test_context, monkeypatch, ctrl,
                              FRAME_CALYX_NOT_MOVED, total_times=1, mission_type='其他')

        assert result.success, f'应直接成功返回,实际 {result.status}'
        assert ctrl.recorded_clicks == [], f'已是目标次数不应点击:{ctrl.recorded_clicks}'

    def test_unreadable_times_retries_without_clicking(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """读数框读不到(识别无「挑战次数」段):重试用尽按失败返回,全程不点击。"""
        ctrl = _make_ctrl(test_context)
        result = self._run_op(test_context, monkeypatch, ctrl,
                              FRAME_OE_NOT_MOVED, total_times=1, mission_type='其他')

        assert not result.success, '读不到次数应重试用尽后失败'
        assert ctrl.recorded_clicks == [], f'读不到次数不应盲点:{ctrl.recorded_clicks}'

    def test_minus_not_found_clicks_nothing(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """减号找不到(次数为 1 时减号置灰):直接返回不点,真实查找链路。"""
        if not test_context.has_screen('挑战副本', FRAME_CALYX_NOT_MOVED):
            pytest.skip(f'存档截图缺失:screens/挑战副本/{FRAME_CALYX_NOT_MOVED}.webp')
        ctrl = _make_ctrl(test_context)
        monkeypatch.setattr(test_context, 'controller', ctrl)
        screen = test_context.load_screen('挑战副本', FRAME_CALYX_NOT_MOVED)
        op = ChooseChallengeTimes(test_context, total_times=1, mission_type='其他')

        clicked = op._click_minus(screen, 1)

        assert clicked is False
        assert ctrl.recorded_clicks == [], f'找不到减号不应点击:{ctrl.recorded_clicks}'


class TestClickLoopStructure:
    """查找-点击循环结构(桩掉 find_and_click_area,锁调用次数契约)。"""

    def test_refind_before_each_click_and_abort_on_not_found(
            self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
        """每次点击前重新查找:点 2 次 = 查 2 次;某次找不到即返回,不再查找。"""
        calls: list[str] = []

        def _fake_hit(ctx, screen, screen_name, area_name, **kw):
            calls.append(area_name)
            return OcrClickResultEnum.OCR_CLICK_SUCCESS

        monkeypatch.setattr(choose_module, 'find_and_click_area', _fake_hit)
        op = ChooseChallengeTimes(test_context, total_times=3, mission_type='其他')
        screen = np.zeros((1080, 1920, 3), dtype=np.uint8)

        assert op._click_plus(screen, 2) is True
        assert calls == ['次数加-其他', '次数加-其他']

        calls.clear()

        def _fake_miss(ctx, screen, screen_name, area_name, **kw):
            calls.append(area_name)
            return OcrClickResultEnum.OCR_CLICK_NOT_FOUND

        monkeypatch.setattr(choose_module, 'find_and_click_area', _fake_miss)
        assert op._click_plus(screen, 3) is False
        assert calls == ['次数加-其他']
