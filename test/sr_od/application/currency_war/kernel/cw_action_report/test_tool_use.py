"""工具原子七类记账路径(源坐标反查 + equip 目标槽位号取格)测试。

锁的设计约定(记账路径总契约第二适用者;契约正文 = action-op.md「记账
路径总契约」条款;被测单一源 = kernel/cw_action_report/tool_use):
- 记账键 = 上报键(源 = tool_cx/tool_cy 坐标反查七类通用;equip 目标 =
  装备栏槽位号,从 owned_equip_cells 按格取名字),内容 = 反查产物;反查
  不到 = tool_xy_unresolved / tool_target_slot_unresolved 拒单零写(名称
  在库检查 furnace_target_missing / privilege_target_missing 已退役);
- 名称参数零存在:七类参数面无 item_name/char_name 字段,名字 = 反查产物
  (op 日志与记账同源);
- 反查产物移除 = 严格摘除(命中但名单缺条目 = 记账拒单零写、就地返回
  禁接第二笔:工具 = tool_not_in_inventory,equip 目标键 =
  tool_target_slot_unresolved);状态推导名(炉 char 分支穿戴件)维持
  _remove_one 容错(混合语义锁面,防两族语义搅浑);
- equip 目标判序(冶金炉/特权卡同构):名单观察 → 目标格未知格 → 源键反查
  → 目标格缺元素 → 严格摘除;「认不出」必须排在「没有元素」前(倒过来
  认不出的格会报成 tool_target_slot_unresolved),源键先于目标键;
- tool_target_unit_missing 升格拒单(applied=False,与穿装批同形统一);
- 精密扳手 consume=False 源反查豁免:不拒单,evidence 注记
  tool_xy_unresolved 形态(无消耗笔可拒,拒单 = 物理卸装无账);
- 冶金炉采样与后果采证钩子回归:行为不变(仅键源换反查产物);
- 目标格是未知格(有东西但认不出)时的记账守卫(规则出处 action-op.md「带强制参数的
  拒绝」):没带 ``force_unknown`` = 拒单 ``target_unknown:`` 开头零写;带了 = 扳手照常,
  投影仪复制角色算不出、整笔零写 ``applied=True``;冶金炉/特权卡 equip 目标整笔不记
  (消耗与效果同笔禁拆两笔,原因 forced_unknown:mutate_skipped/transform_skipped)。

冶金炉作用域白名单 ``tool_use.FURNACE_MUTATE_CATEGORIES`` 跟着注册表的类别名走(依据写在它的注释里),
测试不打补丁;「名单外的类别 → fail-closed 零写」用固有装备(名单外)锁定;卡片左上角的骇客改件
(``corner_equip``)不在穿戴件辖域,炉与扳手都不动它。
"""

import random

from sr_od.application.currency_war.kernel.cw_action_report.tool_use import (
    report_action_furnace_use_param,
    report_action_lucky_token_use_param,
    report_action_perfect_projector_use_param,
    report_action_precision_wrench_use_param,
    report_action_privilege_card_use_param,
    report_action_staff_projector_use_param,
    report_action_wrench_use_param,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    BenchSlot,
    BenchView,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionFurnaceUseParam,
    CwActionLuckyTokenUseParam,
    CwActionPerfectProjectorUseParam,
    CwActionPrecisionWrenchUseParam,
    CwActionPrivilegeCardUseParam,
    CwActionStaffProjectorUseParam,
    CwActionWrenchUseParam,
)

_SIG = ChannelSig(family='logic_action', actor='test')
_OBS = ChannelSig(family='obs', actor='test')

_TOOL_XY = (1660, 120)
_TGT_SLOT = 7
_TGT_CENTER = (1843, 472)   # 装备栏第 7 格的名义格心(右列第 4 格)


def _cell(slot: int, name: str, cx: int, cy: int) -> dict:
    """对局状态逐格读数元素(名字空串 = 认不出的格)。"""
    return {'slot': slot, 'name': name, 'cx': cx, 'cy': cy}


def _seed_gs(owned: list[str], xy: dict | None,
             front_units: list[Unit | None],
             bench_slots: list[BenchSlot] | None = None,
             cells: list[dict] | None = None) -> GameState:
    """测试种子(与观察链同写入口 gs.observe;deployed 前排补齐定长 4)。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.equips, list(owned), sig=_OBS)
    if xy is not None:
        gs.observe(gs.owned_equip_xy, xy, sig=_OBS)
    if cells is not None:
        gs.observe(gs.owned_equip_cells, list(cells), sig=_OBS)
    slots = list(front_units) + [None] * (4 - len(front_units))
    gs.observe(gs.deployed,
               DeployedView(front_slots=slots, back_slots=[None] * 6),
               sig=_OBS)
    if bench_slots is not None:
        gs.observe(gs.bench, BenchView(slots=bench_slots, capacity=9),
                   sig=_OBS)
    return gs


def _furnace_equip(slot: int = _TGT_SLOT,
                   tool_xy: tuple[int, int] = _TOOL_XY,
                   **kw) -> CwActionFurnaceUseParam:
    return CwActionFurnaceUseParam(
        target_kind='equip', tool_cx=tool_xy[0], tool_cy=tool_xy[1],
        slot=slot, **kw)


def _furnace_char(row: str = 'front', slot: int = 1,
                  tool_xy: tuple[int, int] = _TOOL_XY,
                  ) -> CwActionFurnaceUseParam:
    return CwActionFurnaceUseParam(
        target_kind='char', tool_cx=tool_xy[0], tool_cy=tool_xy[1],
        row=row, slot=slot)


def _priv_equip(slot: int = _TGT_SLOT,
                tool_xy: tuple[int, int] = _TOOL_XY,
                **kw) -> CwActionPrivilegeCardUseParam:
    return CwActionPrivilegeCardUseParam(
        target_kind='equip', tool_cx=tool_xy[0], tool_cy=tool_xy[1],
        slot=slot, **kw)


def test_furnace_equip_hit_accounts_by_resolution() -> None:
    """反查命中(冶金炉 equip):源坐标反查工具 + 目标按槽位号取格记账——owned
    严格移除工具与目标件、追加同类别池采样替换件,evidence 含反查产物名。"""
    gs = _seed_gs(owned=['冶金炉', '量产型装甲'],
                  xy={'冶金炉': [_TOOL_XY], '量产型装甲': [_TGT_CENTER]},
                  front_units=[Unit(char_id='罗刹', star=2, equips=[])],
                  cells=[_cell(_TGT_SLOT, '量产型装甲', *_TGT_CENTER)])
    outcome = report_action_furnace_use_param(
        gs, _furnace_equip(), _SIG, rng=random.Random(7))
    assert outcome.applied is True
    from sr_od.application.currency_war.kernel.cw_action_report.tool_use import (
        furnace_mutate_pool,
    )
    new_inv = gs.equips.value
    assert len(new_inv) == 1   # 2 − 工具 − 目标件 + 采样替换件
    assert '冶金炉' not in new_inv and '量产型装甲' not in new_inv
    assert new_inv[0] in furnace_mutate_pool('量产型装甲')
    assert f'量产型装甲>{new_inv[0]}' in (gs.equips.evidence or '')


def test_furnace_equip_pool_unavailable_fails_closed() -> None:
    """池不可用(目标件的类别不在冶金炉白名单)→ fail-closed
    零写(applied=True 保留,bug 面失败安全语义不变)。"""
    gs = _seed_gs(owned=['冶金炉', '数据拷贝仪'],
                  xy={'冶金炉': [_TOOL_XY], '数据拷贝仪': [_TGT_CENTER]},
                  front_units=[Unit(char_id='罗刹', star=2, equips=[])],
                  cells=[_cell(_TGT_SLOT, '数据拷贝仪', *_TGT_CENTER)])
    outcome = report_action_furnace_use_param(
        gs, _furnace_equip(), _SIG, rng=random.Random(7))
    assert outcome.applied is True
    assert outcome.reason == 'furnace_pool_unavailable'
    assert gs.equips.value == ['冶金炉', '数据拷贝仪']   # 零写


def test_furnace_equip_resolve_miss_rejects_zero_write() -> None:
    """反查不到:源键(坐标不在表/伴随域 None)→ tool_xy_unresolved 拒单;
    目标键(那一格没有元素)→ tool_target_slot_unresolved 拒单;均零写。"""
    unit = Unit(char_id='罗刹', star=2, equips=[])
    # 源坐标不在表
    gs = _seed_gs(owned=['冶金炉', '量产型装甲'],
                  xy={'冶金炉': [(1, 1)], '量产型装甲': [_TGT_CENTER]},
                  front_units=[unit],
                  cells=[_cell(_TGT_SLOT, '量产型装甲', *_TGT_CENTER)])
    outcome = report_action_furnace_use_param(
        gs, _furnace_equip(tool_xy=(9, 9)), _SIG, rng=random.Random(7))
    assert outcome.applied is False
    assert outcome.reason == 'tool_xy_unresolved'
    assert gs.equips.value == ['冶金炉', '量产型装甲']
    # 伴随域未就绪(None)
    gs2 = _seed_gs(owned=['冶金炉', '量产型装甲'], xy=None,
                   front_units=[unit],
                   cells=[_cell(_TGT_SLOT, '量产型装甲', *_TGT_CENTER)])
    outcome2 = report_action_furnace_use_param(
        gs2, _furnace_equip(), _SIG, rng=random.Random(7))
    assert outcome2.applied is False
    assert outcome2.reason == 'tool_xy_unresolved'
    assert gs2.equips.value == ['冶金炉', '量产型装甲']
    # 目标格没有元素(逐格读数里没有第 7 格)
    gs3 = _seed_gs(owned=['冶金炉', '量产型装甲'],
                   xy={'冶金炉': [_TOOL_XY], '量产型装甲': [_TGT_CENTER]},
                   front_units=[unit],
                   cells=[_cell(4, '量产型装甲', 1843, 247)])
    outcome3 = report_action_furnace_use_param(
        gs3, _furnace_equip(slot=7), _SIG, rng=random.Random(7))
    assert outcome3.applied is False
    assert outcome3.reason == 'tool_target_slot_unresolved'
    assert gs3.equips.value == ['冶金炉', '量产型装甲']


def test_furnace_equip_unknown_cell_ordering() -> None:
    """判序锁(认不出先于缺格、源键先于目标键缺格):目标格认不出且没带强制
    → ``target_unknown:equip7`` 拒单零写;目标格认不出且源键也反查不到 → 仍报
    target_unknown(认不出那一道在最前);目标格没有元素且源键也反查不到 →
    报源键 tool_xy_unresolved(源键 = 七类通用主键,先于目标键缺格)。"""
    # 认不出 → target_unknown:equip7
    gs = _seed_gs(owned=['冶金炉', '量产型装甲'],
                  xy={'冶金炉': [_TOOL_XY], '量产型装甲': [_TGT_CENTER]},
                  front_units=[Unit(char_id='罗刹', star=2, equips=[])],
                  cells=[_cell(_TGT_SLOT, '', *_TGT_CENTER)])
    outcome = report_action_furnace_use_param(
        gs, _furnace_equip(), _SIG, rng=random.Random(7))
    assert outcome.applied is False
    assert outcome.reason == 'target_unknown:equip7'
    assert gs.equips.value == ['冶金炉', '量产型装甲']
    # 认不出 ∧ 源键反查不到:认不出那一道仍在最前
    gs2 = _seed_gs(owned=['冶金炉', '量产型装甲'],
                   xy={'冶金炉': [(1, 1)], '量产型装甲': [_TGT_CENTER]},
                   front_units=[Unit(char_id='罗刹', star=2, equips=[])],
                   cells=[_cell(_TGT_SLOT, '', *_TGT_CENTER)])
    outcome2 = report_action_furnace_use_param(
        gs2, _furnace_equip(tool_xy=(9, 9)), _SIG, rng=random.Random(7))
    assert outcome2.applied is False
    assert outcome2.reason == 'target_unknown:equip7'
    # 缺格 ∧ 源键反查不到:报源键(源键先于目标键)
    gs3 = _seed_gs(owned=['冶金炉', '量产型装甲'],
                   xy={'冶金炉': [(1, 1)], '量产型装甲': [_TGT_CENTER]},
                   front_units=[Unit(char_id='罗刹', star=2, equips=[])],
                   cells=[_cell(4, '量产型装甲', 1843, 247)])
    outcome3 = report_action_furnace_use_param(
        gs3, _furnace_equip(tool_xy=(9, 9)), _SIG, rng=random.Random(7))
    assert outcome3.applied is False
    assert outcome3.reason == 'tool_xy_unresolved'


def test_furnace_equip_stale_window_missing_rejects() -> None:
    """禁消费窗口违反:目标格元素有名字、名单缺目标件反查产物 → 记账拒单
    ``tool_target_slot_unresolved`` 零写(拒单回执代替异常:异常会让框架把
    节点从头重跑、每遍重新拖)。"""
    unit = Unit(char_id='罗刹', star=2, equips=[])
    gs = _seed_gs(owned=['冶金炉'],
                  xy={'冶金炉': [_TOOL_XY], '量产型装甲': [_TGT_CENTER]},
                  front_units=[unit],
                  cells=[_cell(_TGT_SLOT, '量产型装甲', *_TGT_CENTER)])
    outcome = report_action_furnace_use_param(
        gs, _furnace_equip(), _SIG, rng=random.Random(7))
    assert outcome.applied is False
    assert outcome.reason == 'tool_target_slot_unresolved'
    assert gs.equips.value == ['冶金炉']   # 零写


def test_furnace_char_mixed_semantics_lock() -> None:
    """混合语义锁测(§3.3 两族边界):工具端(反查产物)缺席名单 →
    拒单 ``tool_not_in_inventory`` 就地返回(行域清空第二笔不写);穿戴件
    端(状态推导名)缺席名单 → _remove_one 容错零移除不抛。"""
    # 工具端缺席(owned 无冶金炉)→ 拒单,零写,行域清空不写
    gs = _seed_gs(owned=['折叠小刀'],
                  xy={'冶金炉': [_TOOL_XY]},
                  front_units=[Unit(char_id='罗刹', star=2,
                                    equips=['量产型装甲'])])
    outcome = report_action_furnace_use_param(
        gs, _furnace_char(), _SIG, rng=random.Random(7))
    assert outcome.applied is False
    assert outcome.reason == 'tool_not_in_inventory'
    assert gs.equips.value == ['折叠小刀']   # 零写
    assert gs.deployed.value.front_slots[0].equips == ['量产型装甲']
    # 穿戴件端缺席(owned 有工具、无穿戴件名)→ 容错零移除不抛
    gs2 = _seed_gs(owned=['冶金炉'],
                   xy={'冶金炉': [_TOOL_XY]},
                   front_units=[Unit(char_id='罗刹', star=2,
                                     equips=['折叠小刀'])])
    outcome = report_action_furnace_use_param(
        gs2, _furnace_char(), _SIG, rng=random.Random(7))
    assert outcome.applied is True
    new_inv = gs2.equips.value
    assert '冶金炉' not in new_inv and '折叠小刀' not in new_inv
    assert len(new_inv) == 1   # 穿戴件采样替换件(名单原缺该名 = 容错跳移除)
    # 行域穿戴清空照写
    assert gs2.deployed.value.front_slots[0].equips == []


def test_wrench_consume_removes_resolved_tool() -> None:
    """拆装扳手(consume=True)反查命中:移除反查产物 + 追加穿戴件 +
    行域清空(两笔 logic)。"""
    unit = Unit(char_id='罗刹', star=2, equips=['折叠小刀', '量产型装甲'])
    gs = _seed_gs(owned=['拆装扳手'],
                  xy={'拆装扳手': [_TOOL_XY]},
                  front_units=[unit])
    param = CwActionWrenchUseParam(tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1],
                                   row='front', slot=1)
    outcome = report_action_wrench_use_param(gs, param, _SIG)
    assert outcome.applied is True
    assert gs.equips.value == ['折叠小刀', '量产型装甲']   # 工具已移除
    assert gs.deployed.value.front_slots[0].equips == []   # 行域清空


def test_precision_wrench_keeps_tool_and_exempt_from_reject() -> None:
    """精密扳手(consume=False):不移除工具;源键反查不到不拒单——穿戴件
    追加与行域清空照写,evidence 含 tool_xy_unresolved 形态注记(豁免
    语义锁测)。"""
    unit = Unit(char_id='罗刹', star=2, equips=['折叠小刀'])
    gs = _seed_gs(owned=['量产型装甲'],
                  xy={'冶金炉': [(1, 1)]},   # 精密扳手坐标不在表 → 反查不到
                  front_units=[unit])
    param = CwActionPrecisionWrenchUseParam(
        tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1], row='front', slot=1)
    outcome = report_action_precision_wrench_use_param(gs, param, _SIG)
    assert outcome.applied is True   # 豁免不拒单
    assert gs.equips.value == ['量产型装甲', '折叠小刀']   # 工具不动,穿戴件回区
    assert gs.equips.evidence is not None
    assert 'tool_xy_unresolved' in gs.equips.evidence
    assert gs.deployed.value.front_slots[0].equips == []


def test_wrench_resolve_miss_split_by_consume() -> None:
    """源键反查不到按 consume 分裂:拆装扳手 → tool_xy_unresolved 拒单
    零写;精密扳手 → 豁免照写(见上测);拆装扳手命中零写断言在此。"""
    unit = Unit(char_id='罗刹', star=2, equips=['折叠小刀'])
    gs = _seed_gs(owned=['拆装扳手'], xy={'拆装扳手': [(1, 1)]},
                  front_units=[unit])
    param = CwActionWrenchUseParam(tool_cx=(9), tool_cy=(9),
                                   row='front', slot=1)
    outcome = report_action_wrench_use_param(gs, param, _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'tool_xy_unresolved'
    assert gs.equips.value == ['拆装扳手']   # 拒单零写
    assert gs.deployed.value.front_slots[0].equips == ['折叠小刀']


def test_wrench_inventory_missing_rejects_before_second_write() -> None:
    """禁消费窗口违反(拆装扳手):源坐标反查得到、名单里已没有它 →
    拒单 ``tool_not_in_inventory``、就地返回:equips 与行域(第二笔)都
    零写,角色身上的装备没被清空。"""
    unit = Unit(char_id='罗刹', star=2, equips=['和平手枪'])
    gs = _seed_gs(owned=['折叠小刀'],
                  xy={'拆装扳手': [_TOOL_XY]},
                  front_units=[unit])
    param = CwActionWrenchUseParam(tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1],
                                   row='front', slot=1)
    outcome = report_action_wrench_use_param(gs, param, _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'tool_not_in_inventory'
    assert gs.equips.value == ['折叠小刀']   # 零写
    assert gs.deployed.value.front_slots[0].equips == ['和平手枪']   # 没清空


def test_slot_target_missing_rejects_upgraded() -> None:
    """槽位解析升格锁测:越界/空槽 → tool_target_unit_missing
    applied=False 拒单(原 applied=True 缺陷留存退役)。"""
    unit = Unit(char_id='罗刹', star=2, equips=['折叠小刀'])
    gs = _seed_gs(owned=['拆装扳手'],
                  xy={'拆装扳手': [_TOOL_XY]},
                  front_units=[unit])
    # slot 越界(前排定长 4)
    bad = CwActionWrenchUseParam(tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1],
                                 row='front', slot=9)
    outcome = report_action_wrench_use_param(gs, bad, _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'tool_target_unit_missing'
    assert gs.equips.value == ['拆装扳手']
    # 空槽(slot=2 槽位无人)
    empty = CwActionWrenchUseParam(tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1],
                                   row='front', slot=2)
    outcome2 = report_action_wrench_use_param(gs, empty, _SIG)
    assert outcome2.applied is False
    assert outcome2.reason == 'tool_target_unit_missing'
    assert gs.deployed.value.front_slots[0].equips == ['折叠小刀']


def test_projector_cost_gate_zero_write_unchanged() -> None:
    """投影仪费用门超门(希露瓦 4 费 > 门 3)→ 零写分支不变
    (applied=True 保留,bug 面失败安全语义)。"""
    unit = Unit(char_id='希露瓦', star=2, equips=[])
    gs = _seed_gs(owned=['员工投影仪'],
                  xy={'员工投影仪': [_TOOL_XY]},
                  front_units=[unit])
    param = CwActionStaffProjectorUseParam(
        tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1], row='front', slot=1)
    outcome = report_action_staff_projector_use_param(gs, param, _SIG)
    assert outcome.applied is True
    assert outcome.reason == 'projector_cost_gate'
    assert gs.equips.value == ['员工投影仪']   # 零写


def test_projector_hit_removes_tool_and_gain_walks_chain() -> None:
    """投影仪反查命中(罗刹 3 费 ≤ 门):反查产物严格移除工具 +
    gain_character 走链(复制落备战空槽)。"""
    unit = Unit(char_id='罗刹', star=2, equips=[])
    gs = _seed_gs(owned=['员工投影仪'],
                  xy={'员工投影仪': [_TOOL_XY]},
                  front_units=[unit],
                  bench_slots=[BenchSlot() for _ in range(9)])
    param = CwActionStaffProjectorUseParam(
        tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1], row='front', slot=1)
    outcome = report_action_staff_projector_use_param(gs, param, _SIG)
    assert outcome.applied is True
    assert 'projector_copied' in outcome.reason
    assert gs.equips.value == []   # 反查产物严格移除工具
    landed = gs.bench.value.slots[0]
    assert landed.kind == 'unit' and landed.unit.char_id == '罗刹'


def test_projector_perfect_no_gate_and_tool_reject() -> None:
    """完美投影仪无费用门;源键反查不到 → tool_xy_unresolved 拒单零写。"""
    unit = Unit(char_id='希露瓦', star=2, equips=[])
    gs = _seed_gs(owned=['完美投影仪'], xy={'完美投影仪': [_TOOL_XY]},
                  front_units=[unit],
                  bench_slots=[BenchSlot() for _ in range(9)])
    param = CwActionPerfectProjectorUseParam(
        tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1], row='front', slot=1)
    outcome = report_action_perfect_projector_use_param(gs, param, _SIG)
    assert outcome.applied is True
    assert 'projector_copied' in outcome.reason   # 4 费无门
    assert gs.equips.value == []
    # 反查不到 → 拒单
    gs2 = _seed_gs(owned=['完美投影仪'], xy={'完美投影仪': [_TOOL_XY]},
                   front_units=[unit],
                   bench_slots=[BenchSlot() for _ in range(9)])
    param2 = CwActionPerfectProjectorUseParam(
        tool_cx=9, tool_cy=9, row='front', slot=1)
    outcome2 = report_action_perfect_projector_use_param(gs2, param2, _SIG)
    assert outcome2.applied is False
    assert outcome2.reason == 'tool_xy_unresolved'
    assert gs2.equips.value == ['完美投影仪']


def test_projector_inventory_missing_rejects_before_gain() -> None:
    """禁消费窗口违反(员工投影仪):源坐标反查得到、名单里已没有它 →
    拒单 ``tool_not_in_inventory``、就地返回:零写,复制进席不发生
    (备战席没多出复制角色)。"""
    unit = Unit(char_id='罗刹', star=2, equips=[])
    gs = _seed_gs(owned=['折叠小刀'],
                  xy={'员工投影仪': [_TOOL_XY]},
                  front_units=[unit],
                  bench_slots=[BenchSlot() for _ in range(9)])
    param = CwActionStaffProjectorUseParam(
        tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1], row='front', slot=1)
    outcome = report_action_staff_projector_use_param(gs, param, _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'tool_not_in_inventory'
    assert gs.equips.value == ['折叠小刀']   # 零写
    assert all(s.kind == 'empty' for s in gs.bench.value.slots)   # 没复制


def test_privilege_card_equip_transform_by_resolution() -> None:
    """特权卡 equip 分支反查改造回归:源坐标反查 + 目标按槽位号取格 → 严格
    移除工具 ∧ 反查产物 →·特权名替换(变换同笔);evidence 含反查产物名。"""
    gs = _seed_gs(owned=['特权赋予卡', '武器大师', '折叠小刀'],
                  xy={'特权赋予卡': [_TOOL_XY], '武器大师': [_TGT_CENTER]},
                  front_units=[Unit(char_id='罗刹', star=2, equips=[])],
                  cells=[_cell(_TGT_SLOT, '武器大师', *_TGT_CENTER)])
    outcome = report_action_privilege_card_use_param(gs, _priv_equip(), _SIG)
    assert outcome.applied is True
    assert gs.equips.value == ['武器大师·特权', '折叠小刀']
    assert '武器大师>武器大师·特权' in (gs.equips.evidence or '')


def test_privilege_card_resolve_miss_rejects() -> None:
    """特权卡反查不到:目标键(那一格没有元素)→ tool_target_slot_unresolved;
    源键 → tool_xy_unresolved;均零写(名称在库检查 privilege_target_missing
    退役回归)。"""
    unit = Unit(char_id='罗刹', star=2, equips=[])
    gs = _seed_gs(owned=['特权赋予卡', '武器大师'],
                  xy={'特权赋予卡': [_TOOL_XY], '武器大师': [_TGT_CENTER]},
                  front_units=[unit],
                  cells=[_cell(4, '武器大师', 1843, 247)])
    outcome = report_action_privilege_card_use_param(
        gs, _priv_equip(slot=7), _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'tool_target_slot_unresolved'
    assert gs.equips.value == ['特权赋予卡', '武器大师']
    gs2 = _seed_gs(owned=['特权赋予卡', '武器大师'],
                   xy={'特权赋予卡': [(1, 1)], '武器大师': [_TGT_CENTER]},
                   front_units=[unit],
                   cells=[_cell(_TGT_SLOT, '武器大师', *_TGT_CENTER)])
    outcome2 = report_action_privilege_card_use_param(
        gs2, _priv_equip(tool_xy=(9, 9)), _SIG)
    assert outcome2.applied is False
    assert outcome2.reason == 'tool_xy_unresolved'
    assert gs2.equips.value == ['特权赋予卡', '武器大师']


def test_privilege_card_inventory_missing_rejects() -> None:
    """禁消费窗口违反(特权卡):目标件反查得到、名单缺条目 → 存在性检查
    拒单 ``tool_target_slot_unresolved`` 零写(全替换口径不摘除,防静默空
    变换 → 拒单交回执,不抛异常)。"""
    gs = _seed_gs(owned=['特权赋予卡', '折叠小刀'],
                  xy={'特权赋予卡': [_TOOL_XY], '武器大师': [_TGT_CENTER]},
                  front_units=[Unit(char_id='罗刹', star=2, equips=[])],
                  cells=[_cell(_TGT_SLOT, '武器大师', *_TGT_CENTER)])
    outcome = report_action_privilege_card_use_param(gs, _priv_equip(), _SIG)
    assert outcome.applied is False
    assert outcome.reason == 'tool_target_slot_unresolved'
    assert gs.equips.value == ['特权赋予卡', '折叠小刀']   # 零写


def test_privilege_char_branch_fail_closed_unchanged() -> None:
    """特权卡 char 分支 fail-closed 零写不变(用户裁定 2026-09-21 语义)。"""
    gs = _seed_gs(owned=['特权赋予卡'], xy={'特权赋予卡': [_TOOL_XY]},
                  front_units=[Unit(char_id='罗刹', star=2, equips=[])])
    param = CwActionPrivilegeCardUseParam(
        target_kind='char', tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1],
        row='front', slot=1)
    outcome = report_action_privilege_card_use_param(gs, param, _SIG)
    assert outcome.applied is True
    assert outcome.reason == 'privilege_worn_unsupported'
    assert gs.equips.value == ['特权赋予卡']   # 零写


def test_lucky_token_zero_write_unchanged() -> None:
    """令牌零写留存证据不变(永不发出面;反查不适用)。"""
    gs = _seed_gs(owned=['好运令牌'], xy={'好运令牌': [_TOOL_XY]},
                  front_units=[Unit(char_id='罗刹', star=2, equips=[])])
    param = CwActionLuckyTokenUseParam(
        tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1], row='front', slot=1)
    outcome = report_action_lucky_token_use_param(gs, param, _SIG)
    assert outcome.applied is True
    assert outcome.reason == 'token_not_admitted'
    assert gs.equips.value == ['好运令牌']   # 零写


def test_furnace_char_leaves_corner_equip_untouched() -> None:
    """卡片左上角的骇客改件(``corner_equip``)不在冶金炉的穿戴件采样辖域:炉后它还在
    她身上、不进装备栏;下面的白名单内装备照常采样替换(既有行为回归)。"""
    gs = _seed_gs(owned=['冶金炉'],
                  xy={'冶金炉': [_TOOL_XY]},
                  front_units=[Unit(char_id='罗刹', star=2,
                                    equips=['和平手枪'],
                                    corner_equip='数据拷贝仪')])
    outcome = report_action_furnace_use_param(
        gs, _furnace_char(), _SIG, rng=random.Random(7))
    assert outcome.applied is True
    assert '冶金炉' not in gs.equips.value   # 工具端严格移除照走
    assert '数据拷贝仪' not in gs.equips.value, '左上角件不退装备栏'
    u = gs.deployed.value.front_slots[0]
    assert u.corner_equip == '数据拷贝仪', '左上角件还在她身上'
    assert u.equips == [], '下面的装备位照常清空回区'


def test_furnace_char_out_of_scope_below_slot_kept_unchanged() -> None:
    """名单外穿戴件保留 + 聚合留存证据(既有行为回归;键源 = 反查产物
    后的穿戴采样链)。固有装备「翻飞之币」类别不在白名单 → 原样保留并回装备栏。"""
    gs = _seed_gs(owned=['冶金炉', '翻飞之币'],
                  xy={'冶金炉': [_TOOL_XY]},
                  front_units=[Unit(char_id='罗刹', star=2,
                                    equips=['翻飞之币'])])
    outcome = report_action_furnace_use_param(
        gs, _furnace_char(), _SIG, rng=random.Random(7))
    assert outcome.applied is True
    assert '冶金炉' not in gs.equips.value   # 工具端严格移除照走
    assert '翻飞之币' in gs.equips.value   # 名单外保留原样


def test_wrench_returns_below_slot_equips_keeps_corner() -> None:
    """拆装扳手拖到带着左上角件的她身上:下面的装备位全量回区(回装备栏),
    ``corner_equip`` 还在她身上(扳手只动下面的装备位)。"""
    gs = _seed_gs(owned=['拆装扳手'],
                  xy={'拆装扳手': [_TOOL_XY]},
                  front_units=[Unit(char_id='罗刹', star=2,
                                    equips=['和平手枪'],
                                    corner_equip='数据拷贝仪')])
    param = CwActionWrenchUseParam(tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1],
                                   row='front', slot=1)
    outcome = report_action_wrench_use_param(gs, param, _SIG)
    assert outcome.applied is True
    assert '拆装扳手' not in gs.equips.value, '工具消耗 −1'
    assert '和平手枪' in gs.equips.value, '下面的装备回装备栏'
    assert '数据拷贝仪' not in gs.equips.value, '左上角件不进装备栏'
    u = gs.deployed.value.front_slots[0]
    assert u.equips == [], '下面的装备位清空'
    assert u.corner_equip == '数据拷贝仪', '左上角件还在她身上'


def test_unknown_target_guard_on_char_mode_tools() -> None:
    """目标格是未知格(有东西但认不出;规则出处 action-op.md「带强制参数的拒绝」的记账守卫;
    冶金炉拖角色、拆装扳手、员工投影仪三处各验一次):没带 ``force_unknown`` → 拒单
    ``target_unknown:`` 开头、零写;带了 → 扳手照常(穿戴件回装备栏、条目名下清空);
    投影仪复制角色要角色名、算不出:整笔零写、``applied=True``、原因写明。"""
    unknown = Unit(char_id='', star=2, equips=['折叠小刀'])

    def _gs(tool: str) -> GameState:
        return _seed_gs(owned=[tool], xy={tool: [_TOOL_XY]},
                        front_units=[unknown],
                        bench_slots=[BenchSlot(kind='empty') for _ in range(9)])

    def _wrench(tool_cx: int = _TOOL_XY[0], **kw) -> CwActionWrenchUseParam:
        return CwActionWrenchUseParam(tool_cx=tool_cx, tool_cy=_TOOL_XY[1],
                                      row='front', slot=1, **kw)

    def _projector(**kw) -> CwActionStaffProjectorUseParam:
        return CwActionStaffProjectorUseParam(
            tool_cx=_TOOL_XY[0], tool_cy=_TOOL_XY[1], row='front', slot=1, **kw)

    cases = [
        ('冶金炉', _furnace_char(), report_action_furnace_use_param),
        ('拆装扳手', _wrench(), report_action_wrench_use_param),
        ('员工投影仪', _projector(), report_action_staff_projector_use_param),
    ]
    for tool, param, report in cases:
        gs = _gs(tool)
        outcome = report(gs, param, _SIG)
        assert outcome.applied is False, tool
        assert outcome.reason.startswith('target_unknown:'), tool
        assert gs.equips.value == [tool], tool
        assert gs.deployed.value.front_slots[0] == unknown, tool
        assert all(s.kind == 'empty' for s in gs.bench.value.slots), tool

    gs = _gs('拆装扳手')
    outcome = report_action_wrench_use_param(
        gs, _wrench(force_unknown=True), _SIG)
    assert outcome.applied is True
    assert gs.equips.value == ['折叠小刀'], '工具消耗、穿戴件回装备栏'
    assert gs.deployed.value.front_slots[0].equips == []

    gs = _gs('员工投影仪')
    outcome = report_action_staff_projector_use_param(
        gs, _projector(force_unknown=True), _SIG)
    assert outcome.applied is True
    assert 'forced_unknown:copy_skipped' in outcome.reason
    assert gs.equips.value == ['员工投影仪'], '整笔零写:工具也不记消耗'
    assert gs.deployed.value.front_slots[0] == unknown
    assert all(s.kind == 'empty' for s in gs.bench.value.slots)


def test_equip_unknown_target_force_skips_whole_entry() -> None:
    """equip 目标格认不出、带了 ``force_unknown``:冶金炉/特权卡整笔不记
    (工具消耗也不记;效果要按目标件类别/名字算,算不出;消耗与效果同笔
    禁拆两笔),``applied=True``、原因写明 mutate/transform skipped。"""
    def _gs() -> GameState:
        return _seed_gs(owned=['冶金炉', '量产型装甲'],
                        xy={'冶金炉': [_TOOL_XY],
                            '量产型装甲': [_TGT_CENTER]},
                        front_units=[Unit(char_id='罗刹', star=2, equips=[])],
                        cells=[_cell(_TGT_SLOT, '', *_TGT_CENTER)])

    outcome = report_action_furnace_use_param(
        _gs(), _furnace_equip(force_unknown=True), _SIG,
        rng=random.Random(7))
    assert outcome.applied is True
    assert outcome.reason == 'forced_unknown:mutate_skipped'

    outcome2 = report_action_privilege_card_use_param(
        _gs(), _priv_equip(force_unknown=True), _SIG)
    assert outcome2.applied is True
    assert outcome2.reason == 'forced_unknown:transform_skipped'

    kept = _gs()
    outcome3 = report_action_furnace_use_param(
        kept, _furnace_equip(force_unknown=True), _SIG,
        rng=random.Random(7))
    assert outcome3.applied is True
    assert kept.equips.value == ['冶金炉', '量产型装甲'], '整笔不记,工具也不消耗'
