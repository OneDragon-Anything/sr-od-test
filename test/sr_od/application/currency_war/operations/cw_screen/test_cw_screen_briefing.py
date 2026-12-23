"""简报画面 op 的观察节点测试(镜像 cw_screen_briefing.py)。

锁的设计约定:观察节点调底层函数一次,读数和写状态都在它里面;点词缀采效果排在读数之后,
点哪里取自读数里的位置、采集名用纠名后的规范名;首领名对不上名单时这一轮失败,一下都不点、
一个字不写;词缀名有纠不回名单的时,效果点采先照跑(采集名用原样名字,新词缀靠它进名单)、
然后这一轮失败交回重读。

演法 = 直调 observe 节点:画面门打桩放行,底层函数换成记录桩,点词缀采效果换成记录桩。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from one_dragon.base.geometry.point import Point
from sr_od.application.currency_war.kernel.cw_screen_report.briefing import (
    CwScreenBriefingObs,
)
from sr_od.application.currency_war.obs.cw_briefing_obs import BriefingFrameReading
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_briefing as op_mod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_briefing import (
    CwScreenBriefing,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_briefing_observer import (
    BriefingObservation,
)

#: 原样名是文字识别读错的形态(繁体「強」/近义「柔软」),规范名是纠回来的那一份。
_AFFIXES = [('随从強化', Point(787, 979)), ('柔软无力', Point(953, 980))]
_AFFIXES_CANONICAL = ['随从强化', '软弱无力']


@pytest.fixture
def op_env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """假控制器 + 画面门放行;返回记录桩的账本(先后顺序、点词缀采效果收到的位置、写回注册表的次数)。"""
    monkeypatch.setattr(test_context, 'controller', FixtureController(test_context))
    monkeypatch.setattr(CwScreenBriefing, 'round_by_find_area',
                        lambda self, *a, **k: SimpleNamespace(is_success=True))
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(op_mod, 'write_affix_effects', lambda updates: None)
    calls: list[tuple[str, object]] = []
    monkeypatch.setattr(CwScreenBriefing, '_collect_affix_effects',
                        lambda self, pos: calls.append(('采效果', pos)) or {})
    return SimpleNamespace(calls=calls)


def _install_bottom(monkeypatch: pytest.MonkeyPatch, env: SimpleNamespace,
                    **overrides) -> None:
    """把底层函数换成记录桩:记一笔「读」,交回一份读数(首领名/词缀名对不对得上名单由 ``overrides`` 定)。"""
    values = {'affixes_pos': list(_AFFIXES), 'affixes_canonical': list(_AFFIXES_CANONICAL),
              'bosses': ['火花网络传媒'],
              'bosses_canonical': ['火花网络传媒'], 'enemy_difficulty': 51}
    values.update(overrides)
    reading = BriefingFrameReading(**values)
    failed = ((bool(reading.bosses) and reading.bosses_canonical is None)
              or (bool(reading.affixes_pos) and reading.affixes_canonical is None))

    def fake(ctx, screen, *, session):
        env.calls.append(('读', session))
        return BriefingObservation(
            reading=reading,
            briefing=None if failed else CwScreenBriefingObs(
                on_screen=True, enemy_affixes=list(reading.affixes_canonical or [])))

    monkeypatch.setattr(op_mod, 'observe_briefing_screen', fake)


def test_observe_reads_then_collects_affix_effects(op_env: SimpleNamespace,
                                                   test_context: SrTestContext,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """先读、后点词缀采效果;点的是纠名后的规范名,位置就是读数里的位置。"""
    _install_bottom(monkeypatch, op_env)
    op = CwScreenBriefing(test_context)

    with fast_sleep(op):
        assert op.observe().is_success

    assert [name for name, _ in op_env.calls] == ['读', '采效果']
    assert op_env.calls[1][1] == dict(zip(_AFFIXES_CANONICAL, (p for _, p in _AFFIXES), strict=True))


def test_observe_unlisted_boss_fails_before_clicking(op_env: SimpleNamespace,
                                                     test_context: SrTestContext,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """首领名对不上名单(「赤月狩猎集团」不在名单里):这一轮失败,不点词缀采效果。"""
    _install_bottom(monkeypatch, op_env, bosses=['赤月狩猎集团'], bosses_canonical=None)
    op = CwScreenBriefing(test_context)

    with fast_sleep(op):
        result = op.observe()

    assert not result.is_success
    assert [name for name, _ in op_env.calls] == ['读']


def test_observe_unlisted_affix_collects_with_raw_names_then_fails(
        op_env: SimpleNamespace, test_context: SrTestContext,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """词缀有纠不回名单的:效果点采先照跑,采集名用原样名字(新词缀靠它进名单文件),
    然后这一轮失败交回重读。"""
    _install_bottom(monkeypatch, op_env, affixes_canonical=None)
    op = CwScreenBriefing(test_context)

    with fast_sleep(op):
        result = op.observe()

    assert not result.is_success
    assert [name for name, _ in op_env.calls] == ['读', '采效果']
    assert op_env.calls[1][1] == dict(_AFFIXES)
