"""账实金对账生产者锁面(``cw_observation._reconcile_gold_against_container``)。

锁的设计约定(规范 skills/sr-od-dev-currency-war/references/game-state.md §4:开局阶段
预填值 = 随机态猜测值,观察覆盖差异预期内、不算对账失败;病灶 = 对局中途重建上下文后
账面还是开局种子 3 金,首帧实读 18 → gap 15 落告警,每次接局必响):

- 账面还是开局种子(evidence='seed:opening')+ 实读不同 → 静默跳过、不产 obs_conflict
  证据,与既有「账面 None = 无基线静默跳过」同出口;
- 账面换成非种子来源(观察值)后,同形态差异照常产 gold_delta 证据——豁免只对种子生效;
- 节点推进落账后开的金币边界收入窗口:第一个带金币读数的帧,实读多于账面、账面
  来源是观察或从观察沿用下来 → 差额落 boundary_income_credited 台账行,不落
  gold_delta、不告警;账面是逻辑 / 从逻辑沿用下来(连着沿用两帧也算)/ 实读少于
  账面 / 推进之后到取窗之间有动作上报 → 不吸收,照旧 gold_delta。

被测 = 纯对账生产者:obs_conflict 打桩捕获,不读图;走真实的上报函数与 carry。
"""
from __future__ import annotations

import pytest

import sr_od.application.currency_war.obs.cw_observation as mod
from sr_od.application.currency_war.kernel.cw_action_report.pick_aura import (
    report_action_pick_aura_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    advance_node_effective,
    consume_defect_sink,
    game_state_of,
    is_opening_seed,
    report_node_advance,
)
from sr_od.application.currency_war.kernel.cw_observe import (
    GOLD_DELTA_ALARM_GAP,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickAuraParam,
)

_OBS = ChannelSig(family='obs', actor='CwScreenPrep',
                  screen='货币战争-备战', mode='read')
_CARRY = ChannelSig(family='obs', actor='cw_observation',
                    screen='货币战争-备战', mode='carried')
_LOGIC = ChannelSig(family='logic_action', actor='test')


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


def _advance_open_window(gs, *, trigger: str = 'settle_confirm') -> None:
    """真实推进落账(窗口开着的唯一入口):生效序位观察锚定 → 上报推进。"""
    advance_node_effective(gs, (1, 2), actor='test', sig=_OBS,
                           source='observation')
    out = report_node_advance(gs, trigger=trigger)
    assert out.applied, '前提:推进落账'
    assert gs.gold_boundary_due, '前提:窗口已开'


def _income_read(book: int) -> int:
    """节点开头收入的实读数(差额现算,超告警线量级)。"""
    return book + GOLD_DELTA_ALARM_GAP + 6


def _row_names(calls: list[tuple[tuple, dict]]) -> list[str]:
    return [c[0][0] for c in calls]


def test_seed_ledger_skips_gold_reconcile_conflict(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """账面 None(本局尚无金读数)与开局种子(gold=3)实读不同都静默跳过零证据;
    账面换成观察值后,同形态差异照常产 gold_delta 证据(豁免只对种子生效;
    没有收尾上报的帧没有窗口,照旧证据行)。"""
    gs = game_state_of(_Sess())
    mod._reconcile_gold_against_container(gs, 18, 'f0', None)
    assert conflict_calls == [], '账面 None = 无基线静默跳过'

    assert is_opening_seed(gs.gold), '前提:新建容器的 gold 是开局种子'
    mod._reconcile_gold_against_container(gs, 18, 'f1', None)
    assert conflict_calls == []

    gs.observe(gs.gold, 5, sig=_OBS)   # 观察覆盖 → 账面非种子
    mod._reconcile_gold_against_container(gs, 18, 'f2', None)
    assert [c[0][:3] for c in conflict_calls] == [('gold_delta', 5, 18)]


def test_settle_confirm_income_absorbed_as_boundary_row(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """结算确认后第一个带金币读数的帧:实读多于账面(观察来源)→ 落
    boundary_income_credited 台账行,无 gold_delta 行;窗口已被入口取走。"""
    gs = game_state_of(_Sess())
    gs.observe(gs.gold, 43, sig=_OBS)
    _advance_open_window(gs)
    read = _income_read(43)

    mod._reconcile_gold_against_container(gs, read, 'p1-r3', None)

    assert [c[0][:3] for c in conflict_calls] == [
        ('boundary_income_credited', 43, read)]
    assert _row_names(conflict_calls) == ['boundary_income_credited']
    assert gs.take_boundary_income_due() is False, '窗口读一次即清'


def test_pick_supply_confirm_income_absorbed_as_boundary_row(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """补给选卡确认推进后第一个带金币读数的帧:同形态吸收,落台账行。"""
    gs = game_state_of(_Sess())
    gs.observe(gs.gold, 43, sig=_OBS)
    _advance_open_window(gs, trigger='pick_supply')
    read = _income_read(43)

    mod._reconcile_gold_against_container(gs, read, 'p1-r3', None)

    assert _row_names(conflict_calls) == ['boundary_income_credited']
    assert conflict_calls[0][0][:3] == ('boundary_income_credited', 43, read)


def test_read_below_book_not_absorbed(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """窗口开着但实读少于账面:不吸收,照旧 gold_delta 证据行。"""
    gs = game_state_of(_Sess())
    gs.observe(gs.gold, 59, sig=_OBS)
    _advance_open_window(gs)

    mod._reconcile_gold_against_container(gs, 43, 'p1-r3', None)

    assert _row_names(conflict_calls) == ['gold_delta']


def test_logic_book_not_absorbed(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """账面是逻辑来源:窗口不吸收,照旧 gold_delta 证据行。"""
    gs = game_state_of(_Sess())
    gs.observe(gs.gold, 43, sig=_OBS)   # 先观察收尾随机态种子,逻辑直写才落 logic
    gs.write_logic(gs.gold, 43, produced_by='test', sig=_LOGIC)
    assert gs.gold.source == 'logic'
    _advance_open_window(gs)
    read = _income_read(43)

    mod._reconcile_gold_against_container(gs, read, 'p1-r3', None)

    assert _row_names(conflict_calls) == ['gold_delta']


def test_logic_rand_book_not_absorbed(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """账面是逻辑随机来源:窗口不吸收,照旧 gold_delta 证据行。"""
    gs = game_state_of(_Sess())
    gs.write_logic_rand(gs.gold, 43, produced_by='test', sig=_LOGIC)
    _advance_open_window(gs)
    read = _income_read(43)

    mod._reconcile_gold_against_container(gs, read, 'p1-r3', None)

    assert _row_names(conflict_calls) == ['gold_delta']


def test_carried_from_logic_book_not_absorbed(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """账面从逻辑沿用下来(连着沿用两帧,原来源一路带下去):不吸收。"""
    gs = game_state_of(_Sess())
    gs.observe(gs.gold, 43, sig=_OBS)   # 先观察收尾随机态种子,逻辑直写才落 logic
    gs.write_logic(gs.gold, 43, produced_by='test', sig=_LOGIC)
    gs.carry(gs.gold, frame='p1-r3', sig=_CARRY)
    gs.carry(gs.gold, frame='p1-r4', sig=_CARRY)
    assert gs.gold.source == 'carried'
    _advance_open_window(gs)
    read = _income_read(43)

    mod._reconcile_gold_against_container(gs, read, 'p1-r5', None)

    assert _row_names(conflict_calls) == ['gold_delta']


def test_carried_from_observation_book_absorbed(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """账面从观察沿用下来:照常吸收,落台账行。"""
    gs = game_state_of(_Sess())
    gs.observe(gs.gold, 43, sig=_OBS)
    gs.carry(gs.gold, frame='p1-r3', sig=_CARRY)
    _advance_open_window(gs)
    read = _income_read(43)

    mod._reconcile_gold_against_container(gs, read, 'p1-r5', None)

    assert _row_names(conflict_calls) == ['boundary_income_credited']


def test_action_report_after_advance_invalidates_window(
        conflict_calls: list[tuple[tuple, dict]]) -> None:
    """推进之后、取窗之前有动作上报:窗口作废,第一个带金币读数的帧照旧
    gold_delta 证据行。"""
    gs = game_state_of(_Sess())
    gs.observe(gs.gold, 43, sig=_OBS)
    gs.observe(gs.aura_select_opts, ['千星商会'], sig=_OBS)
    _advance_open_window(gs)
    report_action_pick_aura_param(
        gs, CwActionPickAuraParam(aura_card_slot=1, row='back', slot=1),
        sig=_LOGIC)
    read = _income_read(43)

    mod._reconcile_gold_against_container(gs, read, 'p1-r3', None)

    assert _row_names(conflict_calls) == ['gold_delta']

