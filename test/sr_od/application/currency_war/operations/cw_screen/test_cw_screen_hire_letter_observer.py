"""聘用书选择画面的观察函数与画面观察器测试(镜像 cw_screen_hire_letter_observer.py)。

锁的设计约定:

- ``observe_hire_letter_screen``:认一遍只做一次;给 agent 的结果 = 费用档 + 候选卡,
  已经是能直接转成 JSON 的形状;键集和字段说明一致;
- 这个画面不写对局状态:有对局上下文时回执也说「没写」并带这个画面的原因;
- 没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,读数照样给。

读法打桩(读法自己的真帧用例在 ``obs/test_cw_hire_letter_obs.py``),这里只锁编排、回执和拼结果。
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_hire_letter_obs import (
    HireLetterCard,
    HireLetterFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_hire_letter_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_hire_letter_observer import (
    NOT_IN_STATE_REASON,
    HireLetterObserver,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 手造的读数样本(不是真帧读数;真帧上的读数由 ``obs/test_cw_hire_letter_obs.py`` 锁)。
#: 第 3 张卡羁绊一个字都没读到:卡上恒有羁绊,给 agent 的 traits 是 null,不是空列表。
_CARDS_JSON = [
    {'slot': 1, 'name': '卡芙卡', 'traits': ['持续伤害', '星核猎手'], 'trial': False,
     'cx': 619, 'cy': 275},
    {'slot': 2, 'name': '白厄', 'traits': ['盗火行者', '黄金大饭店'], 'trial': True,
     'cx': 891, 'cy': 275},
    {'slot': 3, 'name': '流萤', 'traits': None, 'trial': False,
     'cx': 1163, 'cy': 275},
]
_EXTRAS = {'cost_tier': 5, 'cards': _CARDS_JSON}


def _reading() -> HireLetterFrameReading:
    return HireLetterFrameReading(
        cost_tier=5,
        cards=[HireLetterCard(idx=1, name='卡芙卡', traits=['持续伤害', '星核猎手'], trial=False,
                              x=619, y=275),
               HireLetterCard(idx=2, name='白厄', traits=['盗火行者', '黄金大饭店'], trial=True,
                              x=891, y=275),
               HireLetterCard(idx=3, name='流萤', traits=[], trial=False,
                              x=1163, y=275)])


def _install_reading(monkeypatch: pytest.MonkeyPatch, reading: HireLetterFrameReading,
                     ledger: list[str]) -> None:
    """把认一遍换成记录桩:记一笔,交回给定的读数。"""
    monkeypatch.setattr(omod, 'read_hire_letter_frame',
                        lambda ctx, screen: ledger.append('读') or reading)


def test_observe_reads_once_gives_extras_and_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;这个画面没有东西要写,回执说「没写」并带这个画面的原因,
    状态容器一步不动;给 agent 的结果就是读数,键集和字段说明一致。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    ledger: list[str] = []
    _install_reading(monkeypatch, _reading(), ledger)
    writes_before = match.gs.write_seq

    receipt = HireLetterObserver().observe(test_context, object(), None)

    assert ledger == ['读']
    assert receipt['written'] is False and receipt['reason'] == NOT_IN_STATE_REASON
    assert match.gs.write_seq == writes_before
    assert receipt['extras'] == _EXTRAS
    json.dumps(receipt['extras'])
    assert set(receipt['extras']) == set(HireLetterObserver.extras_doc)


def test_nothing_read_gives_nulls(test_context: SrTestContext,
                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """什么都没读到:费用档 null、候选卡空表(键本身不在改值清单里,读不到照给空表)。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _install_reading(monkeypatch, HireLetterFrameReading(), [])

    receipt = HireLetterObserver().observe(test_context, object(), None)

    assert receipt['extras'] == {'cost_tier': None, 'cards': []}


def test_observer_without_match_or_on_historical_image_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:回执原因是通用那两句(排在这个画面的原因前面),读数照样给。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _install_reading(monkeypatch, _reading(), [])

    receipt = HireLetterObserver().observe(test_context, object(), None)
    with offline_frame():
        historical = HireLetterObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == historical['extras'] == _EXTRAS
