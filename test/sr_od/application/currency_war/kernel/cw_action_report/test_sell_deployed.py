"""卖上阵角色遇到未知格的记账守卫(``report_action_sell_deployed_param``;规则出处 flow/action-op.md「带强制参数的拒绝」)。

锁的设计约定:目标格是未知格(有东西但认不出)时,记账这一道是最后一道守卫——
- 参数没带 ``force_unknown``:拒单,原因以 ``target_unknown:`` 开头,零写;
- 带了:照常记账,那一格置空;卖出收入要知道角色是谁才记得上,不记(金币不动),
  条目名下记着的装备退回装备栏。
"""

from __future__ import annotations

from sr_od.application.currency_war.kernel.cw_action_report.sell_deployed import (
    report_action_sell_deployed_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    consume_defect_sink,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionSellDeployedParam,
)

_SIG = ChannelSig(family='logic_action', actor='test')
_OBS = ChannelSig(family='obs', actor='test')


def _gs_with_unknown_at_front2() -> GameState:
    """前排第 2 格是未知格,名下带着一件强制穿上的装备;金币 50,装备栏里有一件小刀。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.equips, ['折叠小刀'], sig=_OBS)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[None, Unit(char_id='', star=1, equips=['蓄能帆']),
                     None, None],
        back_slots=[None] * 6), sig=_OBS)
    gs.observe(gs.gold, 50, sig=_OBS)
    consume_defect_sink()
    return gs


def test_unknown_unit_rejects_unless_forced() -> None:
    """没带 ``force_unknown``:拒单 ``target_unknown:`` 开头、零写;
    带了:前排第 2 格置空、金币没动(卖出收入不记),名下那件装备退回装备栏。"""
    gs = _gs_with_unknown_at_front2()
    outcome = report_action_sell_deployed_param(
        gs, CwActionSellDeployedParam(row='front', slot=2), _SIG)
    assert outcome.applied is False
    assert outcome.reason.startswith('target_unknown:')
    assert gs.deployed.value.front_slots[1] == Unit(
        char_id='', star=1, equips=['蓄能帆'])
    assert gs.gold.value == 50 and gs.equips.value == ['折叠小刀']

    outcome = report_action_sell_deployed_param(
        gs, CwActionSellDeployedParam(row='front', slot=2, force_unknown=True),
        _SIG)
    assert outcome.applied is True and outcome.income is None
    assert 'forced_unknown:income_skipped' in outcome.reason
    assert gs.deployed.value.front_slots[1] is None, '未知条目当没有身份的条目离席'
    assert gs.gold.value == 50, '卖出收入算不出,不记'
    assert gs.equips.value == ['折叠小刀', '蓄能帆'], '名下记着的装备退回装备栏'


def test_sell_deployed_keeps_corner_equip_out_of_inventory() -> None:
    """卖场上带着左上角件的她:装备回收只收卡片下面的装备位,``corner_equip``
    随角色消失、不进装备库存。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.equips, [], sig=_OBS)
    gs.observe(gs.deployed, DeployedView(
        front_slots=[Unit(char_id='罗刹', star=2, equips=['折叠小刀'],
                          corner_equip='数据拷贝仪'),
                     None, None, None],
        back_slots=[None] * 6), sig=_OBS)
    gs.observe(gs.gold, 50, sig=_OBS)
    consume_defect_sink()

    outcome = report_action_sell_deployed_param(
        gs, CwActionSellDeployedParam(row='front', slot=1), _SIG)

    assert outcome.applied is True
    assert gs.deployed.value.front_slots[0] is None, '角色离席(左上角件随角色消失)'
    assert gs.equips.value == ['折叠小刀'], '库存只多出下面的装备,左上角件不进库存'
