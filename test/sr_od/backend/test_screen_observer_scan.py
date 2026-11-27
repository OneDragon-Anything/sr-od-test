"""screen_observer_scan 扫描器单元测试(镜像 test_screen_recognizer_scan 的测法)。

被测的是真实扫描链路:import 模块 → 挑 ScreenObserver 子类 → 无参实例化 → 注册 → 缓存。
前两条把扫描范围用 ``_iter_py_modules`` 的替身收窄到本测试模块(断言的是扫描器自己的
行为:登记、取用、容错,不随真包里观察器的增减变);ctx 用 conftest 的 ``mock_ctx``
(扫描纯反射,ctx 仅占位)。最后一条对真实代码包扫,断言观察器登记的画面集合。
"""
import importlib
from unittest.mock import MagicMock

import pytest

import sr_od.backend.screen_observer_scan as _scan
from one_dragon.base.screen.screen_observer import ScreenObserver
from sr_od.application.currency_war.kernel.cw_obs_core import PREP_FAMILY_SCREENS
from sr_od.backend import screen_recognizer_scan as _recognizer_scan
from sr_od.backend.screen_observer_scan import (
    get_observer,
    scan_observers,
)

#: 拿一个真实存在的子模块名制造 import 失败。
_BROKEN_MODULE: str = 'sr_od.application.currency_war.data.cw_synthesis'


class _ScanTargetObserver(ScreenObserver):
    """给扫描器发现的测试观察器。

    定义在模块顶层:扫描器的 ``__module__`` 守卫只认「定义在被扫模块里」的类。
    """

    screen_name: str = '测试观察画面'

    def observe(self, ctx, image, screen_info) -> dict | None:  # noqa: ANN001
        return {'written': True}


def _narrow_scan_to(monkeypatch: pytest.MonkeyPatch, modules: list[str]) -> None:
    """把扫描范围收窄成给定模块列表,并把缓存复位成「还没扫过」。

    替身扫出来的结果不能留给别的测试:两处改动测试结束都由 monkeypatch 还原。
    """
    monkeypatch.setattr(_scan, '_CACHE', None)
    monkeypatch.setattr(
        _scan, '_iter_py_modules',
        lambda pkg: iter(modules if pkg == _scan._SCAN_ROOTS[0] else []))


def test_scan_registers_and_get_observer_hits_and_misses(
        mock_ctx: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    """真实扫描链路把观察器登记进注册表,get_observer 取得到;没登记的画面名返回 None。

    期望表现(画面观察器的扫描与注册):登记后取得到、未登记返回空;
    首次取用时才扫(惰性),扫过之后走缓存。"""
    _narrow_scan_to(monkeypatch, [__name__])

    observer = get_observer(mock_ctx, '测试观察画面')      # 惰性首扫
    assert type(observer) is _ScanTargetObserver
    assert get_observer(mock_ctx, '不存在的画面') is None
    assert _scan._CACHE is scan_observers(mock_ctx)         # 之后复用同一份缓存


def test_scan_import_failure_goes_to_failures_without_raising(
        mock_ctx: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    """单个模块 import 失败不中断扫描:记进 failures、不抛,排在它后面的模块照样登记。

    期望表现(画面观察器的扫描与注册):扫描异常进 failures、不抛。"""
    real_import = importlib.import_module

    def flaky_import(name: str):  # noqa: ANN202
        if name == _BROKEN_MODULE:
            raise RuntimeError('模拟 import 失败')
        return real_import(name)

    monkeypatch.setattr(_scan.importlib, 'import_module', flaky_import)
    # 坏模块排在测试模块前面:断言「坏模块之后的模块仍被处理」才有判别力。
    _narrow_scan_to(monkeypatch, [_BROKEN_MODULE, __name__])

    result = scan_observers(mock_ctx, refresh=True)

    assert any(_BROKEN_MODULE in f for f in result.failures)
    assert type(result.registry.get('测试观察画面')) is _ScanTargetObserver


def test_observer_keys_equal_prep_family_inside_recognizer_keys(
        mock_ctx: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    """对真实代码包扫:观察器登记的画面集合 = 备战家族画面名,且都在识别器登记的画面
    集合里。

    期望表现(画面观察器的扫描与注册;备战家族画面):识别器给哪个画面备战全量读数,
    观察器就在哪个画面写状态——两面覆盖的画面集合一致。识别器注册表是全项目共用的
    (别的玩法、货币战争别的画面也有识别器),所以只断言「是它的一部分」,不断言相等。
    两个扫描器的缓存都换成本用例扫出来的(测完还原,不留给别的用例)。"""
    monkeypatch.setattr(_scan, '_CACHE', None)
    monkeypatch.setattr(_recognizer_scan, '_CACHE', None)

    observer_keys = set(scan_observers(mock_ctx).registry.screen_names())
    recognizer_keys = set(
        _recognizer_scan.scan_recognizers(mock_ctx).registry.screen_names())

    assert observer_keys == set(PREP_FAMILY_SCREENS)
    assert observer_keys <= recognizer_keys
