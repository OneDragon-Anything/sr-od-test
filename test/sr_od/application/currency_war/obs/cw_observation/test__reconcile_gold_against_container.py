"""账实金对账生产者种子基线豁免锁面(``cw_observation._reconcile_gold_against_container``)。

锁的设计约定(规范 skills/sr-od-dev-currency-war/references/game-state.md §4:开局阶段
预填值 = 随机态猜测值,观察覆盖差异预期内、不算对账失败;病灶 = 对局中途重建上下文后
账面还是开局种子 3 金,首帧实读 18 → gap 15 落告警,每次接局必响):

- 账面还是开局种子(evidence='seed:opening')+ 实读不同 → 静默跳过、不产 obs_conflict
  证据,与既有「账面 None = 无基线静默跳过」同出口;
- 账面换成非种子来源(观察值)后,同形态差异照常产 gold_delta 证据——豁免只对种子生效。

被测 = 纯对账生产者:obs_conflict 打桩捕获,不读图。
"""
from __future__ import annotations

import pytest

import sr_od.application.currency_war.obs.cw_observation as mod
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    consume_defect_sink,
    game_state_of,
    is_opening_seed,
)

_OBS = ChannelSig(family='obs', actor='CwScreenPrep',
                  screen='货币战争-备战', mode='read')


class _Sess:
    """局身份(普通类实例,可弱引用 → game_state_of 走弱引用键旁表)。"""


@pytest.fixture(autouse=True)
def _clean_defect_board() -> None:
    """缺陷行缓冲进程级共享:用前取走残留、用后清空,防跨测试串染。"""
    consume_defect_sink()
    yield
    consume_defect_sink()


@pytest.fixture
def conflict_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[tuple, dict]]:
    """``obs_conflict`` 捕手 + 同帧去重键复位(模块全局,防跨测试串染)。"""
    calls: list[tuple[tuple, dict]] = []
    monkeypatch.setattr(mod, 'obs_conflict',
                        lambda *a, **k: calls.append((a, k)))
    monkeypatch.setattr(mod, '_last_gold_reconcile_key', None)
    return calls


def test_seed_ledger_skips_gold_reconcile_conflict(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """账面 = 开局种子(gold=3)+ 实读不同 → 静默跳过零证据;账面换成观察值后,
    同形态差异照常产 gold_delta 证据(豁免只对种子生效)。"""
    gs = game_state_of(_Sess())
    assert is_opening_seed(gs.gold), '前提:新建容器的 gold 是开局种子'
    mod._reconcile_gold_against_container(gs, 18, 'f1', None)
    assert conflict_calls == []

    gs.observe(gs.gold, 5, sig=_OBS)   # 观察覆盖 → 账面非种子
    mod._reconcile_gold_against_container(gs, 18, 'f2', None)
    assert [c[0][:3] for c in conflict_calls] == [('gold_delta', 5, 18)]
