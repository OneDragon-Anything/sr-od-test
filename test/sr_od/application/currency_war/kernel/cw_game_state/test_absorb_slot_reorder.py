"""行内纯重排吸收的重排键带左上角件测试(``GameState.observe`` 的 ``_absorb_slot_reorder``;
重排键 = ``_rows_unit_key``)。

锁的设计约定(kernel/cw_game_state.py;行内重排吸收此前无测试,本文件先锁左上角件一元):
- 同一排两个角色只换了位置、其中一个的左上角件不同 → 重排键不等 → 不算纯重排,
  落真失配分流(observe_vs_logic_mismatch + 停机钩子)——左上角件是角色身上的一部分,
  它的变化是事实变化不是排列抖动;
- 对照:同排换位、左上角件相同 → 多重集相等,照旧吸收(deploy_slot_reorder 台账行)。

失配告警钩子与缺陷行缓冲进程级共享,用前用后清场。
"""

from __future__ import annotations

import pytest

from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    consume_defect_sink,
)
from sr_od.application.currency_war.kernel.cw_mismatch_policy import (
    set_reconcile_andon_hook,
)

_SIG_LOGIC = ChannelSig(family='logic_action', actor='test')
_SIG_OBS = ChannelSig(family='obs', actor='test', screen='货币战争-备战',
                      mode='read')


def _seed_logic_deployed(front: list[Unit | None]) -> GameState:
    """deployed 现值来源是逻辑态、值 = front(补齐定长 4):之后观察到别的排列就走
    失配比对链。先观察再确定写:开局种子的 logic_rand 基座会把确定写升格随机态
    (污染继承),观察先翻基座,逻辑态基线才立得住。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    slots = list(front) + [None] * (4 - len(front))
    view = DeployedView(front_slots=slots, back_slots=[None] * 6)
    gs.observe(gs.deployed, view, sig=_SIG_OBS)
    gs.write_logic(gs.deployed, view,
                   produced_by='test', evidence='proj_test', sig=_SIG_LOGIC)
    consume_defect_sink()
    return gs


def _swapped(corner_blade: str | None,
             corner_jizi: str | None) -> DeployedView:
    """同一排两个角色换了位置(姬子上前、刃退后;两人左上角件按参数给)。"""
    return DeployedView(
        front_slots=[Unit(char_id='姬子', star=2, corner_equip=corner_jizi),
                     Unit(char_id='刃', star=2, corner_equip=corner_blade),
                     None, None],
        back_slots=[None] * 6)


@pytest.fixture(autouse=True)
def _clean_defect_board() -> None:
    consume_defect_sink()
    yield
    consume_defect_sink()


def test_corner_diff_on_swap_is_true_mismatch() -> None:
    """同排换位 + 其中一个的左上角件和账面不同(账面刃带病毒防火墙,读到刃换位后
    带着炫酷墨镜):重排键不等 → 不算纯重排,落真失配(observe_vs_logic_mismatch),
    停机钩子触发。"""
    gs = _seed_logic_deployed([Unit(char_id='刃', star=2,
                                    corner_equip='病毒防火墙'),
                               Unit(char_id='姬子', star=2),
                               None, None])
    andon: list[dict] = []
    set_reconcile_andon_hook(andon.append)
    try:
        gs.observe(gs.deployed, _swapped('炫酷墨镜', None), sig=_SIG_OBS)
        rows = consume_defect_sink()
        assert [r['kind'] for r in rows] == ['observe_vs_logic_mismatch'], rows
        assert len(andon) == 1, '真失配触发停机钩子'
    finally:
        set_reconcile_andon_hook(None)


def test_same_corner_pure_reorder_still_absorbed() -> None:
    """同排换位、左上角件相同(都空):多重集相等照旧吸收(deploy_slot_reorder
    台账行,不停机),覆盖采新。"""
    gs = _seed_logic_deployed([Unit(char_id='刃', star=2),
                               Unit(char_id='姬子', star=2),
                               None, None])
    andon: list[dict] = []
    set_reconcile_andon_hook(andon.append)
    try:
        gs.observe(gs.deployed, _swapped(None, None), sig=_SIG_OBS)
        assert [r['kind'] for r in consume_defect_sink()] == [
            'deploy_slot_reorder']
        assert andon == [], '纯重排不算真失配,不停机'
        front = gs.deployed.value.front_slots
        assert front[0].char_id == '姬子' and front[1].char_id == '刃', '覆盖采新'
    finally:
        set_reconcile_andon_hook(None)


def test_corner_follows_its_owner_in_reorder_absorbed() -> None:
    """同排换位、左上角件跟着各自角色走(键里带左上角件,两次都相等):吸收。"""
    gs = _seed_logic_deployed([Unit(char_id='刃', star=2,
                                    corner_equip='病毒防火墙'),
                               Unit(char_id='姬子', star=2,
                                    corner_equip='炫酷墨镜'),
                               None, None])
    gs.observe(gs.deployed,
               DeployedView(front_slots=[
                   Unit(char_id='姬子', star=2, corner_equip='炫酷墨镜'),
                   Unit(char_id='刃', star=2, corner_equip='病毒防火墙'),
                   None, None],
                   back_slots=[None] * 6), sig=_SIG_OBS)
    assert [r['kind'] for r in consume_defect_sink()] == ['deploy_slot_reorder']
