"""MandateV1Strategy 入口测试:合成确认浮层处置、带未知格的备战决策冒烟。

锁的设计约定:
- 浮层在场(状态容器字段是读数结构):返回确认动作,坐标 = 字段里的 ✓ 中心。
  框架直接确认,不看两件原料与产物预览(合成是已经发起的动作,浮层只是收尾)。
  入口不依赖帧的新旧标记——裸状态容器上照样可用;
- 字段不是读数结构时被调用 = 观察层失约(画面 op 只在本次访问观察到浮层时才调
  这个入口),显式抛 AssertionError,不猜坐标;
- 备战席、前排、后排里有未知格时(``unit_is_unknown`` / ``bench_slot_is_unknown``),
  完整决策入口照常走到部署或出战,动作不以未知格为目标。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel.cw_decision_ctx import (
    reset_decision_tag,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    unknown_unit,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionMoveUnitParam,
    CwActionSellBenchParam,
    CwActionSellDeployedParam,
    CwActionSynthesisConfirmParam,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1 import (
    session_scope,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1.bridge import (
    MandateV1Strategy,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1.mandate_state import (
    state_of,
)

_OVERLAY = {
    'ok_xy': (1821, 402),
    'cancel_xy': (1707, 402),
    'panel_rect': [1597, 299, 1872, 436],
    'inputs': [
        {'name': '轮滑鞋', 'conf': 0.901, 'cx': 1632, 'cy': 328},
        {'name': '折叠小刀', 'conf': 0.867, 'cx': 1731, 'cy': 328},
    ],
    'product': {'name': '火力风暴潮', 'conf': 0.636, 'cx': 1838, 'cy': 325},
}

#: 冒烟用对局里三个未知格的位置:(域, 1 基物理槽号)。
_UNKNOWN_SLOTS: frozenset[tuple[str, int]] = frozenset({
    ('bench', 9), ('front', 2), ('back', 3)})
_BENCH_NAMES: tuple[str, ...] = (
    '流萤', '阮·梅', '灵砂', '刻律德菈', '托帕&账账', '姬子', '藿藿', '停云')


def _strategy_with(value: object) -> MandateV1Strategy:
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    if value is not None:
        gs.observe(gs.synthesis_overlay, value,
                   sig=ChannelSig(family='obs', actor='test'))
    return MandateV1Strategy(gs, SimpleNamespace())  # type: ignore[arg-type]


def test_decide_synthesis_overlay_confirms_at_field_point() -> None:
    """浮层在场:返回确认动作,坐标取字段里的 ✓ 中心(不看合成内容)。"""
    reset_decision_tag()
    try:
        action = _strategy_with(_OVERLAY).decide_synthesis_overlay()

        assert isinstance(action, CwActionSynthesisConfirmParam)
        assert (action.cx, action.cy) == _OVERLAY['ok_xy']
    finally:
        reset_decision_tag()


@pytest.mark.parametrize('value', ['none', None], ids=['确认无浮层', '从未观察'])
def test_decide_synthesis_overlay_without_overlay_is_observation_fault(value: object) -> None:
    """字段不是读数结构时被调用 = 观察层失约:显式抛错,不猜坐标。"""
    with pytest.raises(AssertionError, match='观察层失约'):
        _strategy_with(value).decide_synthesis_overlay()


def _gs_with_unknown_slots(gold: int) -> GameState:
    """备战席第 9 格、前排第 2 格、后排第 3 格是未知格,其余位置和各项读数照常。"""
    sig = ChannelSig(family='obs', actor='test')

    def _unit(name: str) -> Unit:
        return Unit(char_id=name, star=1)

    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[_unit('流萤'), unknown_unit(), _unit('灵砂'), _unit('刻律德菈')],
        back_slots=[_unit('托帕&账账'), _unit('姬子'), unknown_unit(), None, None, None]),
        sig=sig)
    gs.observe(gs.bench, BenchView(slots=[
        BenchSlot(kind='unit', unit=_unit(n)) for n in _BENCH_NAMES]
        + [BenchSlot(kind='unknown')]), sig=sig)
    for field_name, value in (('gold', gold), ('level', 6), ('deploy_cap', 6),
                              ('back_layout', 6), ('hp', 60)):
        gs.observe(getattr(gs, field_name), value, sig=sig)
    gs.observe(gs.node_pos, (1, 1), sig=sig)
    return gs


def _slot_targets_of(action: object) -> tuple[tuple[str, int], ...]:
    """动作参数指向的格子 (域, 1 基物理槽号);不指向格子的动作返回空元组。"""
    if isinstance(action, CwActionMoveUnitParam):
        return ((action.src_domain, action.src_slot),
                (action.dst_domain, action.dst_slot))
    if isinstance(action, CwActionSellDeployedParam):
        return ((action.row, action.slot),)
    if isinstance(action, CwActionSellBenchParam):
        return (('bench', action.slot),)
    return ()


def test_decide_prep_screen_with_unknown_slots_reaches_deploy_or_battle() -> None:
    """备战席、前排、后排各有一格未知时,完整决策入口连调 6 帧:走到了部署差分或出战,
    没有停在开店那两步,动作不以未知格为目标,全程不抛异常。"""
    reset_decision_tag()
    try:
        gold = 40
        gs = _gs_with_unknown_slots(gold)
        strategy = MandateV1Strategy(gs, SimpleNamespace())  # type: ignore[arg-type]
        state = state_of(gs)
        pos = session_scope.effective_node_pos(gs)
        state.gold_ledger = gold
        state.node_boundary_last_pos = pos
        state.shop_handled = pos

        tags: set[str] = set()
        for _ in range(6):
            action = strategy.decide_prep_screen()
            tags.add(action.route_tag)
            assert not set(_slot_targets_of(action)) & _UNKNOWN_SLOTS

        assert tags & {'step6_deploy_diff', 'battle'}
        assert not tags & {'shop_gold_read', 'step4_shop_session'}
    finally:
        reset_decision_tag()
