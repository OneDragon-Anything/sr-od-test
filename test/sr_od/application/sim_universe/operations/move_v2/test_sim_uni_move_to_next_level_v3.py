"""MoveToNextLevelV3.turn_by_detect 的识别入口测试(节点级 mock)。

期望表现:靠 YOLO 找下层入口走检测器的 sim_uni_detect(经它按需建模型),
不直接拿模型对象;识别不到入口时按重试返回、状态为「识别不到下层入口」。
"""
from unittest.mock import MagicMock, Mock

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_round_result import OperationRoundResultEnum
from sr_od.application.sim_universe import sim_uni_screen_state
from sr_od.application.sim_universe.operations.move_v1.move_to_next_level import (
    MoveToNextLevel,
)
from sr_od.application.sim_universe.operations.move_v2.sim_uni_move_to_next_level_v3 import (
    MoveToNextLevelV3,
)
from sr_od.application.sim_universe.sim_uni_data import SimUniLevelTypeEnum
from sr_od.sr_map import mini_map_utils


def test_turn_by_detect_uses_detector_method() -> None:
    """turn_by_detect 调 sim_uni_detect 且传当前画面;空识别结果 → 重试、未找到入口。
    假检测器没有 sim_uni_yolo 属性:哪处还直接拿模型对象,这里就 AttributeError 红。"""
    ctx = MagicMock()
    fake_detector = Mock(spec=['sim_uni_detect'])
    ctx.yolo_detector = fake_detector
    frame = MagicMock()
    frame.results = []
    fake_detector.sim_uni_detect.return_value = frame

    op = MoveToNextLevelV3(ctx, level_type=SimUniLevelTypeEnum.COMBAT.value)
    screen = object()
    op.last_screenshot = screen

    result = op.turn_by_detect()

    fake_detector.sim_uni_detect.assert_called_once_with(screen)
    assert result.result == OperationRoundResultEnum.RETRY
    assert result.status == MoveToNextLevel.STATUS_ENTRY_NOT_FOUND


def test_release_forward_key_on_finish_and_pause(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """运行结束与暂停都要松开前进键。

    进入前就按住前进,让 op 走「YOLO 连续识别不到入口」的失败路到结束
    (锁的故障:运行结束时前进键还按着):结束后 is_moving 复假、记录里有
    唯一的「松开前进」(该失败路没有其他松键点,只能来自收尾
    after_operation_done);结束后再按住、调 handle_pause,同样断言松开。
    """
    if not test_context.has_screen('模拟宇宙', '区域-精英'):
        pytest.skip('存档截图缺失:screens/模拟宇宙/区域-精英.webp')

    ctrl = FixtureController(ctx=test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': ('模拟宇宙', '区域-精英')}])

    fake_detector = Mock(spec=['sim_uni_detect'])
    frame = MagicMock()
    frame.results = []  # 恒识别不到入口:turn_by_detect 重试耗尽 → move_when_detect_fail 计满失败
    fake_detector.sim_uni_detect.return_value = frame
    monkeypatch.setattr(test_context, 'yolo_detector', fake_detector)
    monkeypatch.setattr(sim_uni_screen_state, 'match_next_level_entry', lambda *args, **kwargs: [])
    monkeypatch.setattr(mini_map_utils, 'cut_mini_map', lambda *args, **kwargs: object())
    monkeypatch.setattr(mini_map_utils, 'analyse_angle', lambda *args, **kwargs: 90.0)
    monkeypatch.setattr(ctrl, 'turn_from_angle', lambda *args, **kwargs: None, raising=False)

    op = MoveToNextLevelV3(test_context, level_type=SimUniLevelTypeEnum.COMBAT.value, with_entry=False)

    ctrl.start_moving_forward()  # 进入前就按着前进:复现「结束时还按着」的现场

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert not result.success, f'识别不到入口的剧本应以失败结束:status={result.status}'
    assert ctrl.is_moving is False
    assert ctrl.recorded_moves.count(('松开前进',)) == 1
    assert ctrl.recorded_moves[-1] == ('松开前进',)

    ctrl.start_moving_forward()  # 结束后再按住,锁暂停这一路
    op.handle_pause()
    assert ctrl.is_moving is False
    assert ctrl.recorded_moves.count(('松开前进',)) == 2
