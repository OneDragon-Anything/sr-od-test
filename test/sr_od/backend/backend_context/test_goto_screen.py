"""``SrBackendContext.goto_screen`` 认不出画面时短重试的单元测试。

锁的设计约定(契约正文 = design 2026-12-10-cw-aura-select-2 §2.2,
方法 docstring = ``backend_context.py::goto_screen``):

- 一步内认不出画面(多为转场动画帧)时隔 ``GOTO_SCREEN_UNKNOWN_RETRY_WAIT`` 秒重采一次,
  最多重采 ``GOTO_SCREEN_UNKNOWN_RETRIES`` 次;重采途中认出按原流程走;
- 重试不占 ``max_steps``(它数的是点击次数),重试期间不发任何点击;
- 次数用完仍认不出才中断:原因文案不变,current_screen 为空。

ctx 用 MagicMock,搭法同 ``test_backend_context.py::test_goto_screen_stop_interrupted_returns_scene``;
等待用 harness 的 ``_NoSleepTimeProxy`` 记录,不真睡。
"""
from __future__ import annotations

import time as time_module
from unittest.mock import MagicMock

import pytest
from test.harness.fixture_controller import _NoSleepTimeProxy

import sr_od.backend.backend_context as bc
from sr_od.backend.backend_context import (
    GOTO_SCREEN_UNKNOWN_RETRIES,
    GOTO_SCREEN_UNKNOWN_RETRY_WAIT,
    SrBackendContext,
)

#: 导航目标画面名(ctx 的 screen_info_list 里登记了它,识别桩认出它即到达)。
GOTO_TARGET: str = '邮件'


def _goto_backend() -> tuple[SrBackendContext, MagicMock]:
    """就绪的 MagicMock ctx + 真图截图桩(认画面另由各用例打桩),搭法同既有 goto_screen 用例。"""
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.controller.is_game_window_ready = True
    ctx.controller.get_screenshot.return_value = MagicMock(name='image')
    ctx.screen_loader.screen_info_list = [MagicMock(screen_name=GOTO_TARGET)]
    return SrBackendContext(ctx), ctx


def _patch_match(monkeypatch: pytest.MonkeyPatch,
                 results: list[str | None]) -> dict[str, int]:
    """把认画面桩成按 ``results`` 顺序出结果(用尽后重复最后一个),返回调用计数。"""
    calls = {'n': 0}

    def fake_match(ctx: object, image: object, screen_name_list: list[str] | None = None,
                   crop_first: bool = False) -> str | None:
        calls['n'] += 1
        return results[min(calls['n'], len(results)) - 1]

    monkeypatch.setattr('sr_od.backend.backend_context.screen_utils',
                        MagicMock(get_match_screen_name=fake_match))
    return calls


def _patch_no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """把 backend_context 的 ``time`` 换成记录桩:只记 sleep 时长,不真睡;返回跳过的等待列表。"""
    skipped: list[float] = []
    monkeypatch.setattr(bc, 'time', _NoSleepTimeProxy(time_module, skipped))
    return skipped


def test_unknown_frame_retries_then_arrives(monkeypatch: pytest.MonkeyPatch) -> None:
    """首帧认不出,重采 RETRIES 次内认出目标画面 → 到达。

    max_steps=1 锁住「重试不占步数」:重试耗的是等待不是步数,同一步内认出即到达;
    认画面调 1 + RETRIES 次,跳过的等待 = RETRY_WAIT 重复 RETRIES 次,全程零点击。
    """
    backend, ctx = _goto_backend()
    calls = _patch_match(monkeypatch, [None] * GOTO_SCREEN_UNKNOWN_RETRIES + [GOTO_TARGET])
    skipped = _patch_no_sleep(monkeypatch)

    result = backend.goto_screen(GOTO_TARGET, max_steps=1)

    assert result.arrived is True
    assert result.current_screen == GOTO_TARGET
    assert calls['n'] == 1 + GOTO_SCREEN_UNKNOWN_RETRIES
    assert skipped == [GOTO_SCREEN_UNKNOWN_RETRY_WAIT] * GOTO_SCREEN_UNKNOWN_RETRIES
    ctx.controller.click.assert_not_called()


def test_unknown_persists_until_retries_exhausted(monkeypatch: pytest.MonkeyPatch) -> None:
    """一直认不出:重采用完才中断,arrived=False、current_screen 为空、steps 为空,
    原因文案含「当前画面无法识别」;认画面调用次数与跳过的等待同上一条,零点击。"""
    backend, ctx = _goto_backend()
    calls = _patch_match(monkeypatch, [None])
    skipped = _patch_no_sleep(monkeypatch)

    result = backend.goto_screen(GOTO_TARGET, max_steps=1)

    assert result.arrived is False
    assert result.current_screen is None
    assert result.steps == []
    assert result.reason is not None and '当前画面无法识别' in result.reason
    assert calls['n'] == 1 + GOTO_SCREEN_UNKNOWN_RETRIES
    assert skipped == [GOTO_SCREEN_UNKNOWN_RETRY_WAIT] * GOTO_SCREEN_UNKNOWN_RETRIES
    ctx.controller.click.assert_not_called()
