"""等待 1-1 备战 op 的就绪判据测试(CwScreenWaitOneOne;存档帧,真识别)。

就绪 = 框架认出备战画面。锁三条:
- 1-1 到达帧(干净的备战画面)就绪;
- 压着「奇遇介绍」浮层的 1-1 备战帧同样就绪——这个浮层进 1-1 备战时自动弹出、
  要点空白才关,它出现时开局动画已经结束;若把它判成未就绪,op 会干等到超时。
  以上两条都断言 op 成功交回且零点击(纯等待 op)。
- 一直认不出备战画面(非备战帧):到上界 → 存图留证 + 失败交回(假时钟跨过超时线)。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import (
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.operations.cw_screen.cw_flow_const import (
    ONE_ONE_MAX_WAIT_S,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_wait_one_one import (
    CwScreenWaitOneOne,
)

#: (归档帧画面目录, 帧) → 就绪。最后一项 = 备战上面压着「奇遇介绍」浮层。
_READY_FRAMES: list[tuple[str, str]] = [
    ('货币战争-备战', '阶段杂散小记号-1-1'),
    ('货币战争-备战-奇遇介绍', '介绍浮层'),
]
#: 认不出备战画面的帧(投资环境 3 选 1 画面)。
_NOT_PREP_FRAME: tuple[str, str] = ('货币战争-投资环境', 'default')
_TIMEOUT_STATUS = '等待 1-1 备战超时(未认出备战画面,已留证)'


def _run(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
         frame: tuple[str, str]) -> tuple[object, CwFixtureController]:
    """在给定存档帧上跑一遍 op,返回(执行结果, 假控制器)。"""
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])
    op = CwScreenWaitOneOne(test_context)

    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute(), ctrl
    finally:
        reset_running_state(test_context, op)


@pytest.mark.parametrize('frame', _READY_FRAMES, ids=['1-1 到达帧', '压着奇遇介绍浮层'])
def test_ready_when_prep_screen_recognized(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        frame: tuple[str, str]) -> None:
    screen_name, state = frame
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    result, ctrl = _run(test_context, monkeypatch, frame)

    assert result.success, f'认出备战画面应判就绪并成功,实际 {result.status!r}'
    assert result.status == '1-1 备战就绪'
    assert ctrl.recorded_clicks == [], f'纯等待 op 不应点击,实际点击 {ctrl.recorded_clicks}'


def test_timeout_when_prep_screen_not_recognized(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """非备战帧上到上界:存图留证一次 + 失败交回。假时钟第 k 次调用返回
    k × 上界——每轮首调设基、次调跨过超时线(与主循环链形测试同款)。"""
    screen_name, state = _NOT_PREP_FRAME
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    clock: list[float] = []

    def _fake_clock() -> float:
        now = len(clock) * ONE_ONE_MAX_WAIT_S
        clock.append(now)
        return now

    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_screen.'
        'cw_screen_wait_one_one._monotonic', _fake_clock)
    saved: list[str] = []
    monkeypatch.setattr(
        CwScreenWaitOneOne, 'save_screenshot',
        lambda self, *args, **kwargs: saved.append(kwargs.get('prefix', '')) or '')

    result, ctrl = _run(test_context, monkeypatch, _NOT_PREP_FRAME)

    assert not result.success, f'认不出备战画面到上界应失败,实际 {result.status!r}'
    assert result.status == _TIMEOUT_STATUS
    assert saved == ['wait_one_one_timeout'], f'应存图留证恰一次,实际 {saved}'
    assert ctrl.recorded_clicks == [], f'超时也不应点击,实际点击 {ctrl.recorded_clicks}'
