"""投资环境识别器 extras 端到端测试(文件镜像 src recognizers/invest_env_recognizer.py)。

归档帧(``screens/货币战争-投资环境/default``)端到端锁契约:

- ``env_names`` = 三个候选环境名,按**画面左→右卡位序**(读区-环境名横带
  area OCR + center.x 排序;期望值 = 归档帧实测,非拍脑袋);
- ``refresh_left`` = 整组刷新剩余次数(复用 read_invest_refresh_counts,
  屏上「剩余次数:N」直读);
- extras_doc 键集与输出同步(extras 契约面,同 test_screen_recognizer_scan
  键集口径);字段名避开 game state 现役字段(invest_env_opts /
  env_refresh_left / active_env 被占用,本 extras 是独立命名空间)。

OCR 读数只跑一次(模块级缓存),两条断言共用。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.obs.recognizers.invest_env_recognizer import (
    INVEST_ENV_SCREEN,
    InvestEnvRecognizer,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext


def _require_invest_env_frame(test_context: SrTestContext) -> dict:
    """加载投资环境归档帧并跑一次识别(extras 结果模块级缓存共用);缺帧 skip。"""
    global _EXTRAS_CACHE
    if _EXTRAS_CACHE is not None:
        return _EXTRAS_CACHE
    if not test_context.has_screen('货币战争-投资环境', 'default'):
        pytest.skip('存档截图缺失:screens/货币战争-投资环境/default.webp')
    frame = test_context.load_screen('货币战争-投资环境', 'default')
    screen_info = test_context.screen_loader.get_screen(INVEST_ENV_SCREEN)
    _EXTRAS_CACHE = InvestEnvRecognizer().recognize(
        test_context, frame, screen_info)
    return _EXTRAS_CACHE


_EXTRAS_CACHE: dict | None = None


def test_env_names_left_to_right(test_context: SrTestContext) -> None:
    """归档帧读三个候选环境名,按画面左→右卡位序。"""
    extras = _require_invest_env_frame(test_context)
    assert extras['env_names'] == ['昼之半神概念股', '特邀专家：银狼', '列车同行概念股']


def test_refresh_left_from_archive(test_context: SrTestContext) -> None:
    """归档帧读整组刷新剩余次数(屏上「剩余次数:1」→ 1)。"""
    extras = _require_invest_env_frame(test_context)
    assert extras['refresh_left'] == 1


def test_extras_doc_keys_contract() -> None:
    """extras_doc 键集与输出同步;命名避开 game state 现役字段。"""
    assert set(InvestEnvRecognizer.extras_doc) == {'env_names', 'refresh_left'}
    occupied = {'invest_env_opts', 'env_refresh_left', 'active_env'}
    assert not (set(InvestEnvRecognizer.extras_doc) & occupied)
