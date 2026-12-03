"""遭遇敌人信息与敌人信息浮层画面观察器测试(镜像 cw_screen_enemy_info_observer.py)。

锁的设计约定:

- ``EncounterEnemyInfoObserver`` 与 ``EnemyInfoObserver`` 各调一次读数层,不写对局状态,
  回执说「没写」并带本模块原因;
- 两个观察器返回的 extras 键集分别与各自的 extras_doc 一致,且能直接转成 JSON;
- 没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,读数照样给。
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_enemy_info_obs import (
    ENCOUNTER_ENEMY_INFO_SCREEN,
    ENEMY_INFO_SCREEN,
    EncounterTab,
    EnemyInfoFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_enemy_info_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_enemy_info_observer import (
    NOT_IN_STATE_REASON,
    EncounterEnemyInfoObserver,
    EnemyInfoObserver,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame


def _enc_reading() -> EnemyInfoFrameReading:
    return EnemyInfoFrameReading(
        tabs=[
            EncounterTab(label='遭遇其二', active=True, x=770, y=121),
            EncounterTab(label='遭遇其三', active=False, x=1148, y=120),
        ],
        enemy_difficulty=38,
        enemy_difficulty_bonus=19,
        affixes=['侵蚀·第三位面强化', '时间刺客'],
        selected_enemy='天谴先锋',
    )


def _plain_reading() -> EnemyInfoFrameReading:
    return EnemyInfoFrameReading(
        enemy_difficulty=108,
        enemy_difficulty_bonus=None,
        affixes=['第三位面强化'],
        selected_enemy='鸣雷造物',
    )


def test_encounter_observer_reads_once_writes_nothing(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """遭遇敌人信息观察器:读一次、不写状态、extras 含 tabs 且与 extras_doc 一致。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    calls: list[str] = []
    monkeypatch.setattr(
        omod, 'read_enemy_info_frame',
        lambda ctx, screen, screen_name=ENCOUNTER_ENEMY_INFO_SCREEN:
            calls.append(screen_name) or _enc_reading(),
    )
    writes_before = match.gs.write_seq

    receipt = EncounterEnemyInfoObserver().observe(test_context, object(), None)

    assert calls == [ENCOUNTER_ENEMY_INFO_SCREEN]
    assert receipt['written'] is False and receipt['reason'] == NOT_IN_STATE_REASON
    assert match.gs.write_seq == writes_before
    json.dumps(receipt['extras'])
    assert set(receipt['extras']) == set(EncounterEnemyInfoObserver.extras_doc)
    assert receipt['extras']['tabs'][0] == {'slot': 1, 'label': '遭遇其二', 'active': True, 'cx': 770, 'cy': 121}


def test_plain_enemy_info_observer_and_generic_reasons(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """非遭遇敌人信息观察器:不含 tabs 键;无对局上下文与历史图走通用原因,读数照给。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    calls: list[str] = []
    monkeypatch.setattr(
        omod, 'read_enemy_info_frame',
        lambda ctx, screen, screen_name=ENCOUNTER_ENEMY_INFO_SCREEN:
            calls.append(screen_name) or _plain_reading(),
    )

    receipt = EnemyInfoObserver().observe(test_context, object(), None)
    with offline_frame():
        historical = EnemyInfoObserver().observe(test_context, object(), None)

    assert calls == [ENEMY_INFO_SCREEN, ENEMY_INFO_SCREEN]
    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == historical['extras']
    assert 'tabs' not in receipt['extras']
    assert set(receipt['extras']) == set(EnemyInfoObserver.extras_doc)
