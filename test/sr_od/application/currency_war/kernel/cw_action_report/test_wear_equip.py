"""report_action_wear_equip_param 记账路径(坐标反查)测试。

锁的设计约定(记账路径总契约首例;契约正文 = action-op.md「记账路径
总契约」条款):
- 记账键 = 上报坐标(src_cx/src_cy),内容 = 坐标伴随域反查产物;
  反查不到 = wear_item_xy_unresolved 拒单零写(名称校验
  wear_item_not_owned 已退役);
- 名称零消费:同一坐标 × 任意 item_name/char_name → 记账结果逐位相同
  (宪法③对齐锁面);
- 反查命中但名单缺条目 = 禁消费窗口违反 → 记账拒单 ``wear_not_in_inventory``
  零写、就地返回(域写/次数笔/摘除都不落;拒单回执代替抛异常——异常会让
  框架把节点从头重跑、每遍重新拖);
- 目标定位 = 纯槽位反查(row/slot → 槽现任单位;char_name 身份核对已
  退役),越界/空槽 = wear_target_unit_missing 拒单;
- 穿着即合成链回归:合成输入改反查产物后行为不变;
- 目标格是未知格(有东西但认不出)时的记账守卫(规则出处 action-op.md「带强制
  参数的拒绝」):没带 ``force_unknown`` = 拒单 ``target_unknown:`` 开头零写;
  带了 = 照常,那件穿到未知条目名下。
"""

import pytest

from sr_od.application.currency_war.kernel.cw_action_report.wear_equip import (
    report_action_wear_equip_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    unit_is_unknown,
    unknown_unit,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionWearEquipParam,
)

_SIG = ChannelSig(family='logic_action', actor='test')


def _seed_gs(owned: list[str], xy: dict | None,
             front_units: list[Unit | None]) -> GameState:
    """测试种子(与观察链同写入口 gs.observe):deployed 前排补齐定长 4。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    sig = ChannelSig(family='obs', actor='test')
    gs.observe(gs.equips, list(owned), sig=sig)
    if xy is not None:
        gs.observe(gs.owned_equip_xy, xy, sig=sig)
    slots = list(front_units) + [None] * (4 - len(front_units))
    gs.observe(gs.deployed,
               DeployedView(front_slots=slots, back_slots=[None] * 6),
               sig=sig)
    return gs


def _wear_param(item_name: str = '量产型装甲',
                char_name: str = '银狼', *,
                force_unknown: bool = False) -> CwActionWearEquipParam:
    return CwActionWearEquipParam(src_cx=1740, src_cy=210, row='front',
                                  slot=1, item_name=item_name,
                                  char_name=char_name,
                                  force_unknown=force_unknown)


def test_resolve_hit_and_accounting() -> None:
    """反查命中:记账消费反查产物(owned −1 + 槽位单位 equips +1)。"""
    unit = Unit(char_id='银狼', star=2, equips=[])
    gs = _seed_gs(owned=['量产型装甲', '折叠小刀'],
                  xy={'量产型装甲': [(1740, 210)]},
                  front_units=[unit])
    outcome = report_action_wear_equip_param(gs, _wear_param(), _SIG)
    assert outcome.applied is True
    assert gs.equips.value == ['折叠小刀']
    assert gs.deployed.value.front_slots[0].equips == ['量产型装甲']


def test_resolve_miss_rejects_zero_write() -> None:
    """反查不到(坐标不在表/伴随域未就绪)→ 拒单零写。"""
    unit = Unit(char_id='银狼', star=2, equips=[])
    # 坐标不在表
    gs = _seed_gs(owned=['量产型装甲'], xy={'量产型装甲': [(1, 1)]},
                  front_units=[unit])
    outcome = report_action_wear_equip_param(gs, _wear_param(), _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'wear_item_xy_unresolved'
    assert gs.equips.value == ['量产型装甲']
    assert gs.deployed.value.front_slots[0].equips == []
    # 伴随域未就绪(None,字段不写)
    gs2 = _seed_gs(owned=['量产型装甲'], xy=None, front_units=[unit])
    outcome2 = report_action_wear_equip_param(gs2, _wear_param(), _SIG)
    assert outcome2.applied is False
    assert outcome2.reason == 'wear_item_xy_unresolved'
    assert gs2.equips.value == ['量产型装甲']


def test_name_fields_zero_consumption() -> None:
    """名称零消费锁测:同坐标 × 名称三变体 → 记账结果逐位相同。"""
    variants = [
        _wear_param(item_name='', char_name=''),
        _wear_param(item_name='折叠小刀', char_name='刃'),
        _wear_param(item_name='量产型装甲', char_name='银狼'),
    ]
    snapshots = []
    for param in variants:
        unit = Unit(char_id='银狼', star=2, equips=[])
        gs = _seed_gs(owned=['量产型装甲', '折叠小刀'],
                      xy={'量产型装甲': [(1740, 210)]},
                      front_units=[unit])
        outcome = report_action_wear_equip_param(gs, param, _SIG)
        assert outcome.applied is True
        snapshots.append((list(gs.equips.value),
                          list(gs.deployed.value.front_slots[0].equips)))
    assert snapshots == [(['折叠小刀'], ['量产型装甲'])] * 3


def test_stale_window_missing_rejects() -> None:
    """禁消费窗口违反:反查命中但名单缺条目 → 记账拒单 ``wear_not_in_inventory``
    零写(拒单回执代替异常:异常会让框架把节点从头重跑、每遍重新拖)。"""
    unit = Unit(char_id='银狼', star=2, equips=[])
    gs = _seed_gs(owned=[], xy={'量产型装甲': [(1740, 210)]},
                  front_units=[unit])
    outcome = report_action_wear_equip_param(gs, _wear_param(), _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'wear_not_in_inventory'
    assert gs.equips.value == []   # 零写:库存不变
    assert gs.deployed.value.front_slots[0].equips == []   # 零写:没穿上


def test_hacker_mod_inventory_missing_rejects() -> None:
    """禁消费窗口违反(骇客改件分支):改件反查得到、名单缺条目 → 记账拒单
    ``wear_not_in_inventory`` 零写:``corner_equip`` 没被写入、库存不变。"""
    unit = Unit(char_id='银狼LV.999', star=1, equips=['和平手枪'],
                corner_equip='病毒防火墙')
    gs = _seed_gs(owned=[], xy={'炫酷墨镜': [(1740, 210)]},
                  front_units=[unit])
    outcome = report_action_wear_equip_param(
        gs, _wear_param(item_name='炫酷墨镜'), _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'wear_not_in_inventory'
    assert gs.equips.value == []   # 零写:库存不变
    u = gs.deployed.value.front_slots[0]
    assert u.corner_equip == '病毒防火墙', '零写:左上角件没被顶替'
    assert u.equips == ['和平手枪'], '零写:下面的装备位不动'


def test_slot_target_missing_rejects() -> None:
    """槽位定位收窄:越界/空槽 → wear_target_unit_missing 拒单零写;
    char_name 任意值不再影响定位(身份核对删除回归)。"""
    unit = Unit(char_id='银狼', star=2, equips=[])
    gs = _seed_gs(owned=['量产型装甲'], xy={'量产型装甲': [(1740, 210)]},
                  front_units=[unit])
    # slot 越界(前排定长 4)
    bad_slot = CwActionWearEquipParam(src_cx=1740, src_cy=210, row='front',
                                      slot=9, item_name='量产型装甲',
                                      char_name='银狼')
    outcome = report_action_wear_equip_param(gs, bad_slot, _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'wear_target_unit_missing'
    # 空槽(slot=2,槽位无人)+ char_name 与现值不同(任意值不影响定位判定)
    empty_slot = CwActionWearEquipParam(src_cx=1740, src_cy=210, row='front',
                                        slot=2, item_name='量产型装甲',
                                        char_name='刃')
    outcome2 = report_action_wear_equip_param(gs, empty_slot, _SIG)
    assert outcome2.applied is False
    assert outcome2.reason == 'wear_target_unit_missing'
    assert gs.equips.value == ['量产型装甲']


def test_wear_synthesis_regression() -> None:
    """穿着即合成链回归:合成输入改反查产物后行为不变(两件合成进阶;
    期望产物从合成器单一源现算,不手抄常量)。"""
    from sr_od.application.currency_war.data.cw_synthesis import (
        synthesize_target,
    )
    unit = Unit(char_id='银狼', star=2, equips=['折叠小刀'])
    gs = _seed_gs(owned=['量产型装甲'],
                  xy={'量产型装甲': [(1740, 210)]},
                  front_units=[unit])
    outcome = report_action_wear_equip_param(gs, _wear_param(), _SIG)
    expected_merged = synthesize_target('折叠小刀', '量产型装甲')
    assert expected_merged is not None
    assert outcome.applied is True
    assert gs.equips.value == []
    assert gs.deployed.value.front_slots[0].equips == [expected_merged]


def test_unknown_target_rejects_unless_forced() -> None:
    """目标格是未知格:没带 ``force_unknown`` → 拒单 ``target_unknown:`` 开头、零写;
    带了 → 照常:未知条目名下多了这一件、装备栏少了这一件。"""

    def _gs() -> GameState:
        return _seed_gs(owned=['量产型装甲', '折叠小刀'],
                        xy={'量产型装甲': [(1740, 210)]},
                        front_units=[unknown_unit()])

    gs = _gs()
    outcome = report_action_wear_equip_param(
        gs, _wear_param(char_name=''), _SIG)
    assert outcome.applied is False
    assert outcome.reason.startswith('target_unknown:')
    assert gs.equips.value == ['量产型装甲', '折叠小刀']
    assert gs.deployed.value.front_slots[0].equips == []

    outcome = report_action_wear_equip_param(
        gs, _wear_param(char_name='', force_unknown=True), _SIG)
    assert outcome.applied is True
    assert gs.equips.value == ['折叠小刀'], '装备栏少了这一件'
    worn = gs.deployed.value.front_slots[0]
    assert unit_is_unknown(worn) and worn.equips == ['量产型装甲'], \
        '那一件穿到未知条目名下'


@pytest.mark.parametrize('corner, worn, incoming, applied', [
    ('数据拷贝仪', ['和平手枪', '光能盾牌'], '幻月游戏星徽', True),
    (None, ['和平手枪', '光能盾牌', '幻月游戏星徽'], '斩首行动', False),
], ids=['左上角改件不计上限', '全普通件仍拒单'])
def test_wear_cap_ignores_hacker_mods(corner: str | None, worn: list[str],
                                      incoming: str, applied: bool) -> None:
    """穿戴上限只数卡片下面的装备位:左上角带着骇客改件(``corner_equip``,不占下面的
    装备位)时,下面 2 件再穿 1 件普通装备记账成功、左上角件原位不动;下面 3 件全是
    普通装备时再穿,仍拒单 ``wear_over_cap_rejected``、零写。
    (用例的件组互不可合成,合成链不掺入。)"""
    unit = Unit(char_id='银狼', star=2, equips=list(worn), corner_equip=corner)
    gs = _seed_gs(owned=[incoming], xy={incoming: [(1740, 210)]}, front_units=[unit])

    outcome = report_action_wear_equip_param(gs, _wear_param(item_name=incoming), _SIG)

    assert outcome.applied is applied
    if applied:
        u = gs.deployed.value.front_slots[0]
        assert u.equips == worn + [incoming], '下面的装备位变 3 件'
        assert u.corner_equip == '数据拷贝仪', '左上角件原位不动'
        assert gs.equips.value == [], '库存少一件'
    else:
        assert outcome.reason == 'wear_over_cap_rejected'
        assert gs.equips.value == [incoming], '拒单零写:库存不变'
        assert gs.deployed.value.front_slots[0].equips == worn, '拒单零写:角色名单不变'


def test_wear_hacker_mod_writes_corner_equip() -> None:
    """第一次穿:库存里的病毒防火墙拖给前排 1 的银狼LV.999 → 她的 ``equips`` 不变、
    ``corner_equip`` 是它、库存少一件(骇客改件显示在卡片左上角,不占下面的装备位,
    不进穿着即合成、不数上限)。"""
    unit = Unit(char_id='银狼LV.999', star=1, equips=['和平手枪'])
    gs = _seed_gs(owned=['病毒防火墙'],
                  xy={'病毒防火墙': [(1740, 210)]},
                  front_units=[unit])
    outcome = report_action_wear_equip_param(
        gs, _wear_param(item_name='病毒防火墙', char_name='银狼LV.999'), _SIG)
    assert outcome.applied is True
    assert gs.equips.value == [], '库存少一件'
    u = gs.deployed.value.front_slots[0]
    assert u.equips == ['和平手枪'], '下面的装备位不动'
    assert u.corner_equip == '病毒防火墙', '写到卡片左上角'


def test_wear_hacker_mod_replaces_existing_corner() -> None:
    """已有再穿(手动拖;顶替规则没有实机样本,按顶替记):她左上角已有病毒防火墙、
    下面 3 件已满,再拖炫酷墨镜 → 左上角换成炫酷墨镜、库存少一件、下面 3 件不变。"""
    unit = Unit(char_id='银狼LV.999', star=1,
                equips=['和平手枪', '光能盾牌', '幻月游戏星徽'],
                corner_equip='病毒防火墙')
    gs = _seed_gs(owned=['炫酷墨镜'],
                  xy={'炫酷墨镜': [(1740, 210)]},
                  front_units=[unit])
    outcome = report_action_wear_equip_param(
        gs, _wear_param(item_name='炫酷墨镜'), _SIG)
    assert outcome.applied is True
    assert gs.equips.value == [], '库存少一件'
    u = gs.deployed.value.front_slots[0]
    assert u.equips == ['和平手枪', '光能盾牌', '幻月游戏星徽'], '下面的装备位不动'
    assert u.corner_equip == '炫酷墨镜', '左上角件按顶替记'


def test_wear_normal_when_only_corner_held_not_rejected() -> None:
    """她只带左上角件、下面 0 件:再穿普通装备不拒(左上角件不占下面的装备位,
    上限按下面已穿 0 件算);穿戴分配给她的容量同口径按 0 件已穿算
    (分配面判定单源 = ``equip_allocation``,见 test_cw_comps)。"""
    unit = Unit(char_id='银狼LV.999', star=1, equips=[], corner_equip='病毒防火墙')
    gs = _seed_gs(owned=['幻月游戏星徽'],
                  xy={'幻月游戏星徽': [(1740, 210)]},
                  front_units=[unit])
    outcome = report_action_wear_equip_param(
        gs, _wear_param(item_name='幻月游戏星徽'), _SIG)
    assert outcome.applied is True
    u = gs.deployed.value.front_slots[0]
    assert u.equips == ['幻月游戏星徽']
    assert u.corner_equip == '病毒防火墙', '左上角件原位不动'
