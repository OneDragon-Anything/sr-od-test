"""CwScreenPrepLockedReturn 备战暗色锁定返回 op 行为测试(harness 剧本)。

锁的设计约定(operations/cw_screen/cw_screen_prep_locked_return.py):一份 op 类服务整个
锁定族,构造传入 (画面档, 该档的返回按钮识别标志);进来先认返回钮在不在,在就点一下,
下一帧返回钮不在了 = 已离开本画面,成功结束,只点一次。

每种锁定的帧 = 测试仓 screens/ 对应画面档目录;点击后的帧 = 干净备战画面(返回钮不在)。
本表独立写死(画面档 → 返回按钮识别标志),和主循环对照表对不上时这里先红。
"""
import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.currency_war.operations.cw_screen.cw_screen_prep_locked_return import (
    CwScreenPrepLockedReturn,
)

#: (锁定画面档, 存档帧名, 该档的返回按钮识别标志)。
_LOCK_FRAMES: list[tuple[str, str, str]] = [
    ('货币战争-备战-补给锁定', '补给节点', '按钮-返回补给阶段'),
    ('货币战争-备战-遭遇锁定', '锁定态', '按钮-返回遭遇选择'),
    ('货币战争-备战-茶歇锁定', '返回备战子态', '按钮-返回幕后茶歇'),
]
_LOCK_IDS: list[str] = [screen for screen, _state, _area in _LOCK_FRAMES]

#: 返回钮不在的帧(点击后离开锁定画面)。
_PLAIN_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_2star')


class _WatchedLockReturn(WatchdogOperationMixin, CwScreenPrepLockedReturn):
    """带看门狗的 op(流程测试防无限轮)。"""


def _run_op(test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch,
            screen_name: str, area_name: str,
            phases: list[dict]) -> tuple[FixtureController, OperationResult]:
    """装假控制器 + 跑完整 execute(),返回(控制器, 结果)供断言。"""
    for frame in _LOCK_FRAMES:
        if not test_context.has_screen(frame[0], frame[1]):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    if not test_context.has_screen(*_PLAIN_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_PLAIN_FRAME[0]}/{_PLAIN_FRAME[1]}.webp')
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases(phases)
    op = _WatchedLockReturn(test_context, screen_name, area_name)
    op._init_watchdog()  # type: ignore[attr-defined]
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)
    return ctrl, result


@pytest.mark.parametrize(('screen_name', 'state', 'area_name'),
                         _LOCK_FRAMES, ids=_LOCK_IDS)
def test_click_return_once_then_left_succeeds(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        screen_name: str, state: str, area_name: str) -> None:
    """返回钮在 → 点一下 → 下一帧返回钮不在 → 成功,累计只点一次。

    期望表现:画面档和返回按钮识别标志这一对要能真的点到钮——按钮名写错或该档没建
    这个区域,锁定态就卡在原地。"""
    phases = [
        {'frame': (screen_name, state),
         'exit': ('on_click_in', screen_name, area_name)},
        {'frame': _PLAIN_FRAME},
    ]
    ctrl, result = _run_op(test_context, monkeypatch, screen_name, area_name, phases)

    assert result.success, f'点返回钮离开锁定画面后应成功,实际 {result.status}'
    assert len(ctrl.recorded_clicks) == 1, f'应只点一次返回钮,实际 {ctrl.recorded_clicks}'
    assert ctrl.phase_idx == 1
