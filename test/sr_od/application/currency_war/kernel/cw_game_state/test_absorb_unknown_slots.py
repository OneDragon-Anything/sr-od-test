"""未知格吸收测试(``GameState.observe`` 的 ``_absorb_unknown_slots``;规则出处 game-state.md §6)。

锁的设计约定(用户裁定:推算值里带着未知格时,它和观察对不上不算真失配,以观察到的事实为准,
只留证据):
- 推算值里没有、观察值里有未知格:用推算值同一格的内容填上以后相等 → 落 ``unknown_slot_masked``
  台账行、不调失配告警钩子,状态写的是带未知格的观察值;填上以后另有一格不同 → 照真失配走,
  钩子被调;
- 推算值里带未知格:和观察对不上只落 ``logic_with_unknown_mismatch`` 台账行,不调钩子——
  未知格旁边认出的角色换了人也一样(带未知格的字段这一次不做真失配比对);
- 观察值的未知格落在推算值的格数之外(后排扩档那一帧):推算值够不着这一格,同样只落
  ``unknown_slot_masked`` 台账行、不调钩子,旁边格子认出的角色换了人也一样。
失配告警钩子换成收集列表;缺陷行从进程级缓冲里取,用前用后清场。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.kernel import cw_mismatch_policy
from sr_od.application.currency_war.kernel.cw_gain_chain import gain_character
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    consume_defect_sink,
    unknown_unit,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

_SIG_LOGIC = ChannelSig(family='logic_action', actor='test')
_SIG_OBS = ChannelSig(family='obs', actor='test', screen='货币战争-备战',
                      mode='read')
_E = BenchSlot(kind='empty')
_UNK = BenchSlot(kind='unknown')


def _u(name: str) -> Unit:
    return Unit(char_id=name, star=1)


def _su(name: str) -> BenchSlot:
    """备战席一格角色。"""
    return BenchSlot(kind='unit', unit=_u(name))


def _bench(*cells: BenchSlot) -> BenchView:
    """备战席视图:给出的格子从第 1 槽起排,其余补空槽到 9 格。"""
    return BenchView(slots=list(cells) + [_E] * (9 - len(cells)), capacity=9)


def _dep(front: list, back: list) -> DeployedView:
    """上阵视图:前排补空槽到 4 格、后排补到 6 格。"""
    return DeployedView(front_slots=list(front) + [None] * (4 - len(front)),
                        back_slots=list(back) + [None] * (6 - len(back)))


@pytest.fixture
def andon(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict]]:
    """失配告警钩子换成收集列表;缺陷行缓冲用前取走残留、用后清空。"""
    rows: list[dict] = []
    monkeypatch.setattr(cw_mismatch_policy, '_ANDON_HOOK', rows.append)
    consume_defect_sink()
    yield rows
    consume_defect_sink()


def _gs_with_logic(gs: GameState, field: str, logic) -> GameState:
    """先观察写入、再按同一值做一次逻辑写:这个字段的现值来源是逻辑态。
    每次写入都换一帧字段引用,所以两次写入各取一次 ``gs.<字段>``。"""
    gs.observe(getattr(gs, field), logic, sig=_SIG_OBS)
    gs.write_logic(getattr(gs, field), logic, produced_by='test',
                   evidence='proj_test', sig=_SIG_LOGIC)
    consume_defect_sink()
    return gs


@pytest.mark.parametrize('field, logic, observed', [
    ('bench', _bench(_su('刃')), _bench(_UNK)),
    ('deployed', _dep([], [_u('刃')]), _dep([], [unknown_unit()])),
], ids=['bench', 'deployed-back'])
def test_unknown_in_observation_masked_when_logic_matches(
        andon: list[dict], field: str, logic, observed) -> None:
    """推算值刃、观察未知:失配告警钩子没被调,台账有 ``unknown_slot_masked`` 行,
    状态写的是带未知格的观察值(观察赢,不把未知格改成推算值)。"""
    gs = _gs_with_logic(GameState(schema_version=GAME_STATE_SCHEMA_VERSION),
                        field, logic)

    gs.observe(getattr(gs, field), observed, sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == ['unknown_slot_masked']
    assert andon == [], '带未知格、按推算值填上以后相等的差异不算真失配'
    # 写入会换一帧字段引用:观察以后重新取 gs.<字段> 现值
    assert getattr(gs, field).value == observed
    assert getattr(gs, field).source == 'observation'


@pytest.mark.parametrize('field, logic, observed', [
    ('bench', _bench(_su('刃'), _su('姬子')), _bench(_UNK, _su('灵砂'))),
    ('deployed', _dep([_u('刃'), _u('姬子')], []),
     _dep([unknown_unit(), _u('灵砂')], [])),
], ids=['bench', 'deployed-front'])
def test_unknown_in_observation_does_not_hide_other_differences(
        andon: list[dict], field: str, logic, observed) -> None:
    """观察里的未知格按推算值填上以后,另有一格也不同:照真失配走,失配告警钩子被调。"""
    gs = _gs_with_logic(GameState(schema_version=GAME_STATE_SCHEMA_VERSION),
                        field, logic)

    gs.observe(getattr(gs, field), observed, sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == [
        'observe_vs_logic_mismatch']
    assert len(andon) == 1, '未知格只盖住它自己那一格,盖不住别的格子的差异'
    assert getattr(gs, field).value == observed


def _gs_after_buy_with_unknown_in_bench() -> GameState:
    """三步的前两步:观察写入 [刃, 未知, 灵砂] → 同帧买一张牌。
    返回的对局状态里备战席来源是逻辑态、值是 [刃, 未知, 灵砂, 姬子]。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.bench, _bench(_su('刃'), _UNK, _su('灵砂')), sig=_SIG_OBS)
    # 未锚定时获得链的写入记随机态,不走失配比对;测试置位直接赋值
    gs.prep_anchored = True
    gain_character(gs, '姬子', 1, rand=False, sig=_SIG_LOGIC,
                   evidence='proj_buy_place', producer='test')
    consume_defect_sink()
    assert gs.bench.source == 'logic'
    assert gs.bench.value == _bench(_su('刃'), _UNK, _su('灵砂'), _su('姬子'))
    return gs


def test_unknown_in_logic_absorbed_when_observation_recovers(
        andon: list[dict]) -> None:
    """推算值带着未知格(观察写入 [刃, 未知, 灵砂] → 同帧买一张牌),下一帧观察写入认出来的阵容:
    失配告警钩子没被调,台账有 ``logic_with_unknown_mismatch`` 行。"""
    gs = _gs_after_buy_with_unknown_in_bench()

    gs.observe(gs.bench,
               _bench(_su('刃'), _su('银狼'), _su('灵砂'), _su('姬子')),
               sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == [
        'logic_with_unknown_mismatch']
    assert andon == [], '推算值是在信息不全的席位上算的,对不上不算真失配'
    assert gs.bench.source == 'observation', '每帧读屏仍把这个字段改回事实'


def test_unknown_in_logic_absorbs_other_differences_too(
        andon: list[dict]) -> None:
    """推算值带着未知格,下一帧观察里另有一格认出的角色也不同(灵砂那一格读成姬子):
    失配告警钩子没被调——带未知格的字段这一次不做真失配比对。"""
    gs = _gs_after_buy_with_unknown_in_bench()

    gs.observe(gs.bench,
               _bench(_su('刃'), _su('银狼'), _su('姬子'), _su('姬子')),
               sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == [
        'logic_with_unknown_mismatch']
    assert andon == []


@pytest.mark.parametrize('front', [
    [_u('刃'), None, None, None],
    [_u('灵砂'), None, None, None],
], ids=['other-slots-same', 'another-slot-differs'])
def test_unknown_slot_beyond_logic_row_length_is_absorbed(
        andon: list[dict], front: list) -> None:
    """推算值的后排是 6 格,观察值扩到 8 格、第 7 格是未知件(后排扩档那一帧):
    推算值够不着这一格,整个按吸收处理——失配告警钩子没被调,台账有 ``unknown_slot_masked`` 行,
    状态写的是 8 格的观察值;观察值里另有一格认出的角色不同,照样吸收。"""
    observed = DeployedView(front_slots=front,
                            back_slots=[_u('姬子')] + [None] * 5
                            + [unknown_unit(), None])
    gs = _gs_with_logic(GameState(schema_version=GAME_STATE_SCHEMA_VERSION),
                        'deployed', _dep([_u('刃')], [_u('姬子')]))

    gs.observe(gs.deployed, observed, sig=_SIG_OBS)

    assert [r['kind'] for r in consume_defect_sink()] == ['unknown_slot_masked']
    assert andon == [], '推算值够不着的格子没有推算意见可对,不算真失配'
    assert gs.deployed.value == observed
    assert gs.deployed.source == 'observation'
