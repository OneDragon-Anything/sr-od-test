"""动作词表参数面契约测试(穿装 + 工具原子七类坐标参数化形态)。

锁的设计约定:
- ``from_dict`` = MCP run_operation JSON 通道的唯一构造形态(只取已声明
  字段/未知键忽略/缺字段落 dataclass 默认值;单一源 = cw_replay_reader
  .from_dict 同构,工具七类经共享 ``action_param_from_dict`` 委托)
  ——坐标是跨进程契约,直调方按它传参;
- ``action_key`` 幂等键含名称(不同名件 = 不同动作实例),``route_tag``
  不入键(词表全族统一契约,见 cw_vocab route_tag 字段契约块)。

被测单一源 = ``cw_vocab`` 各参数类 docstring(记账路径总契约首例 =
CwActionWearEquipParam、第二适用者 = 工具七类;契约正文 = action-op.md
「记账路径总契约」条款)。
"""

from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionWearEquipParam,
    action_key,
)


def test_from_dict_full_and_minimal() -> None:
    """全字段 dict 逐字段透传;最小 dict(必填 4 项)落全缺省。"""
    full = CwActionWearEquipParam.from_dict({
        'src_cx': 1740, 'src_cy': 210, 'row': 'front', 'slot': 2,
        'back_slot_count': 7, 'item_name': '量产型装甲',
        'char_name': '银狼', 'route_tag': 'm7'})
    assert (full.src_cx, full.src_cy) == (1740, 210)
    assert full.row == 'front'
    assert full.slot == 2
    assert full.back_slot_count == 7
    assert full.item_name == '量产型装甲'
    assert full.char_name == '银狼'
    assert full.route_tag == 'm7'

    minimal = CwActionWearEquipParam.from_dict(
        {'src_cx': 1, 'src_cy': 2, 'row': 'back', 'slot': 1})
    assert (minimal.src_cx, minimal.src_cy) == (1, 2)
    assert minimal.back_slot_count is None   # 没传 = None,动作 op 取对局状态观察值
    assert minimal.item_name == ''
    assert minimal.char_name == ''
    assert minimal.route_tag == ''


def test_from_dict_ignores_unknown_keys() -> None:
    """未知键忽略(读端容忍:调用方多传历史/扩展键不炸构造)。"""
    p = CwActionWearEquipParam.from_dict({
        'src_cx': 3, 'src_cy': 4, 'row': 'front', 'slot': 1,
        'item_name': '量产型装甲', 'legacy_extra': 'x'})
    assert (p.src_cx, p.src_cy) == (3, 4)
    assert p.item_name == '量产型装甲'


def test_action_key_names_in_route_tag_out() -> None:
    """幂等键含名称(不同名件 = 不同动作实例);route_tag 不入键。"""
    base = {'src_cx': 10, 'src_cy': 20, 'row': 'front', 'slot': 2}
    k_a = action_key(CwActionWearEquipParam(item_name='甲', **base))
    k_b = action_key(CwActionWearEquipParam(item_name='乙', **base))
    assert k_a != k_b
    k_tag = action_key(
        CwActionWearEquipParam(item_name='甲', route_tag='m7', **base))
    assert k_tag == k_a


# ===== 工具原子七类(参数面迁移形态;from_dict 经共享 action_param_from_dict)=====

from sr_od.application.currency_war.kernel.cw_vocab import (  # noqa: E402
    CwActionFurnaceUseParam,
    CwActionLuckyTokenUseParam,
    CwActionPerfectProjectorUseParam,
    CwActionPrecisionWrenchUseParam,
    CwActionPrivilegeCardUseParam,
    CwActionStaffProjectorUseParam,
    CwActionWrenchUseParam,
    action_param_from_dict,
)

_DUAL_CLASSES = (CwActionFurnaceUseParam, CwActionPrivilegeCardUseParam)
_CHAR_CLASSES = (CwActionWrenchUseParam, CwActionPrecisionWrenchUseParam,
                 CwActionStaffProjectorUseParam, CwActionPerfectProjectorUseParam,
                 CwActionLuckyTokenUseParam)


def test_dual_mode_from_dict_full_and_minimal() -> None:
    """双模类 from_dict:全字段 dict 逐字段透传;最小 dict(必填 3 项)
    落全缺省(slot 未传哨兵 0/back_slot_count None);名字参数与目标坐标
    字段已删(契约切换:equip 目标传槽位号 slot,名字 op 从对局状态自读);
    未知键与退役旧键都忽略。"""
    full = CwActionFurnaceUseParam.from_dict({
        'target_kind': 'equip', 'tool_cx': 1660, 'tool_cy': 120,
        'slot': 7, 'row': '', 'back_slot_count': None,
        'route_tag': 'm7_5'})
    assert full.target_kind == 'equip'
    assert (full.tool_cx, full.tool_cy) == (1660, 120)
    assert full.slot == 7
    assert full.row == '' and full.back_slot_count is None
    assert full.route_tag == 'm7_5'
    assert not hasattr(full, 'tgt_cx') and not hasattr(full, 'tgt_cy')
    assert not hasattr(full, 'item_name') and not hasattr(full, 'char_name')

    minimal = CwActionPrivilegeCardUseParam.from_dict(
        {'target_kind': 'equip', 'tool_cx': 1, 'tool_cy': 2})
    assert minimal.target_kind == 'equip'
    assert (minimal.tool_cx, minimal.tool_cy) == (1, 2)
    assert minimal.slot == 0   # 未传哨兵,op 构造期拒
    assert minimal.row == ''
    assert minimal.back_slot_count is None   # 没传 = None,动作 op 取对局状态观察值
    assert minimal.route_tag == ''

    p = CwActionFurnaceUseParam.from_dict({
        'target_kind': 'char', 'tool_cx': 3, 'tool_cy': 4,
        'row': 'front', 'slot': 1,
        'tgt_cx': 9, 'tgt_cy': 9, 'item_name': '量产型装甲',
        'char_name': '罗刹', 'legacy_extra': 'x'})
    assert p.row == 'front' and p.slot == 1
    assert not hasattr(p, 'item_name')   # 退役旧键被忽略(不报错、不进字段)


def test_char_mode_from_dict_full_and_minimal() -> None:
    """char 单模类 from_dict:必填 4 项(tool_cx/tool_cy/row/slot);
    缺省全落;名字参数已删,退役旧键忽略(五类逐一过)。"""
    for cls in _CHAR_CLASSES:
        full = cls.from_dict({'tool_cx': 1620, 'tool_cy': 120,
                              'row': 'back', 'slot': 7,
                              'back_slot_count': 7,
                              'route_tag': 'm7_5'})
        assert (full.tool_cx, full.tool_cy) == (1620, 120)
        assert full.row == 'back' and full.slot == 7
        assert full.back_slot_count == 7
        assert full.route_tag == 'm7_5'
        assert not hasattr(full, 'char_name') and not hasattr(full, 'item_name')

        minimal = cls.from_dict({'tool_cx': 1, 'tool_cy': 2,
                                 'row': 'front', 'slot': 1})
        assert minimal.back_slot_count is None   # 没传 = None,动作 op 取对局状态观察值
        assert minimal.route_tag == ''

    p = CwActionWrenchUseParam.from_dict({
        'tool_cx': 1, 'tool_cy': 2, 'row': 'front', 'slot': 1,
        'char_name': '刃', 'legacy_extra': 'x'})
    assert not hasattr(p, 'char_name')   # 退役旧键被忽略


def test_action_param_from_dict_shared_shape() -> None:
    """共享形态单一源:action_param_from_dict 与类 from_dict 委托等价
    (只取已声明字段/未知键忽略/缺字段落默认)。"""
    d = {'tool_cx': 5, 'tool_cy': 6, 'row': 'front', 'slot': 2,
         'unknown_key': 1}
    assert action_param_from_dict(CwActionStaffProjectorUseParam, d) == \
        CwActionStaffProjectorUseParam.from_dict(d)


def test_tool_action_key_rules() -> None:
    """工具类幂等键(名字参数已删,键不含名字):目标槽位不同产不同键;
    源坐标不同产不同键;route_tag 不入键(双模与 char 单模各验一类)。"""
    equip_a = CwActionFurnaceUseParam(target_kind='equip', tool_cx=10,
                                      tool_cy=20, slot=7)
    equip_b = CwActionFurnaceUseParam(target_kind='equip', tool_cx=10,
                                      tool_cy=20, slot=8)
    assert action_key(equip_a) != action_key(equip_b)
    equip_c = CwActionFurnaceUseParam(target_kind='equip', tool_cx=11,
                                      tool_cy=20, slot=7)
    assert action_key(equip_a) != action_key(equip_c)
    equip_tag = CwActionFurnaceUseParam(target_kind='equip', tool_cx=10,
                                        tool_cy=20, slot=7, route_tag='m7_5')
    assert action_key(equip_tag) == action_key(equip_a)

    char_a = CwActionWrenchUseParam(tool_cx=10, tool_cy=20, row='front',
                                    slot=2)
    char_b = CwActionWrenchUseParam(tool_cx=10, tool_cy=20, row='front',
                                    slot=3)
    assert action_key(char_a) != action_key(char_b)
    char_tag = CwActionWrenchUseParam(tool_cx=10, tool_cy=20, row='front',
                                      slot=2, route_tag='m7_5')
    assert action_key(char_tag) == action_key(char_a)


def test_equip_slot_boundary_constants_match_grid() -> None:
    """槽位边界常量与读链网格常量一致(静态数据一致性,归测试不放在导入期):
    上限 15 = 材料带 3 格 + 装备区 12 格;左列下界 10 = 材料带 3 格 + 右列
    6 格 + 1;材料带上界 3 = 材料带格数。"""
    from sr_od.application.currency_war.obs.cw_equipment import (
        _EQUIP_GRID_NORMAL,
    )
    from sr_od.application.currency_war.kernel.cw_vocab import (
        EQUIP_BAR_SLOT_MAX,
        EQUIP_TGT_LEFT_COLUMN_SLOT_MIN,
        EQUIP_TGT_MATERIAL_TRAIL_SLOT_MAX,
    )
    trail_cells, equip_cells = _EQUIP_GRID_NORMAL
    assert EQUIP_BAR_SLOT_MAX == len(trail_cells) + len(equip_cells)
    right_column_cells = len(equip_cells) // 2   # 装备区右列/左列各半
    assert EQUIP_TGT_LEFT_COLUMN_SLOT_MIN == \
        len(trail_cells) + right_column_cells + 1
    assert EQUIP_TGT_MATERIAL_TRAIL_SLOT_MAX == len(trail_cells)


# ===== 统一拖动(槽位键参数面迁移形态;from_dict 经共享 action_param_from_dict)=====

from sr_od.application.currency_war.kernel.cw_vocab import (  # noqa: E402
    CwActionMoveUnitParam,
)


def test_move_unit_from_dict_full_and_minimal() -> None:
    """统一拖动 from_dict:全字段 dict 逐字段透传;最小 dict(必填 4 项)
    落全缺省(back_slot_count None/reason/expect/route_tag 空);未知键忽略。"""
    full = CwActionMoveUnitParam.from_dict({
        'src_domain': 'bench', 'src_slot': 2, 'dst_domain': 'back',
        'dst_slot': 7, 'back_slot_count': 8, 'reason': 'deploy_diff_place',
        'expect': '银狼', 'route_tag': 'yield_plan_deploy'})
    assert full.src_domain == 'bench' and full.src_slot == 2
    assert full.dst_domain == 'back' and full.dst_slot == 7
    assert full.back_slot_count == 8
    assert full.reason == 'deploy_diff_place'
    assert full.expect == '银狼'
    assert full.route_tag == 'yield_plan_deploy'

    minimal = CwActionMoveUnitParam.from_dict({
        'src_domain': 'front', 'src_slot': 1,
        'dst_domain': 'bench', 'dst_slot': 1})
    assert minimal.back_slot_count is None   # 没传 = None,动作 op 取对局状态观察值
    assert minimal.reason == '' and minimal.expect == ''
    assert minimal.route_tag == ''

    p = CwActionMoveUnitParam.from_dict({
        'src_domain': 'bench', 'src_slot': 1, 'dst_domain': 'front',
        'dst_slot': 1, 'legacy_extra': 'x'})
    assert p.back_slot_count is None   # 未知键不影响缺省


def test_move_unit_action_key_rules() -> None:
    """统一拖动幂等键:back_slot_count 不同产不同键(同槽位不同布局档 =
    不同拖拽落点,禁共享屏蔽粒度);reason/expect 入键、route_tag 不入键。"""
    base = {'src_domain': 'bench', 'src_slot': 1,
            'dst_domain': 'back', 'dst_slot': 7}
    k6 = action_key(CwActionMoveUnitParam(**base))
    k8 = action_key(CwActionMoveUnitParam(back_slot_count=8, **base))
    assert k6 != k8
    k_tag = action_key(CwActionMoveUnitParam(route_tag='x', **base))
    assert k_tag == k6


# ===== 卖上阵(槽位键参数面迁移形态;from_dict 经共享 action_param_from_dict)=====

from sr_od.application.currency_war.kernel.cw_vocab import (  # noqa: E402
    CwActionSellDeployedParam,
)


def test_sell_deployed_from_dict_full_and_minimal() -> None:
    """卖上阵 from_dict:全字段 dict 逐字段透传;最小 dict(必填 2 项 row/slot)
    落全缺省(back_slot_count None/income None/reason/expect/route_tag 空);
    未知键忽略。"""
    full = CwActionSellDeployedParam.from_dict({
        'row': 'back', 'slot': 7, 'back_slot_count': 8, 'income': 5,
        'reason': 'deploy_star_swap', 'expect': '银狼',
        'route_tag': 'yield_plan_sell'})
    assert full.row == 'back' and full.slot == 7
    assert full.back_slot_count == 8
    assert full.income == 5
    assert full.reason == 'deploy_star_swap'
    assert full.expect == '银狼'
    assert full.route_tag == 'yield_plan_sell'

    minimal = CwActionSellDeployedParam.from_dict({
        'row': 'front', 'slot': 4})
    assert minimal.row == 'front' and minimal.slot == 4
    assert minimal.back_slot_count is None   # 没传 = None,动作 op 取对局状态观察值
    assert minimal.income is None
    assert minimal.reason == '' and minimal.expect == ''
    assert minimal.route_tag == ''

    p = CwActionSellDeployedParam.from_dict({
        'row': 'front', 'slot': 1, 'legacy_extra': 'x'})
    assert p.back_slot_count is None   # 未知键不影响缺省


def test_sell_deployed_action_key_rules() -> None:
    """卖上阵幂等键:back_slot_count 不同产不同键(同槽位不同布局档 =
    不同拖拽落点,禁共享屏蔽粒度);route_tag 不入键(reason 入键 =
    SellDeployed 现状非 action_key_exclude 字段,零变化不锁测)。"""
    base = {'row': 'back', 'slot': 4}
    k6 = action_key(CwActionSellDeployedParam(**base))
    k8 = action_key(CwActionSellDeployedParam(back_slot_count=8, **base))
    assert k6 != k8
    k_tag = action_key(CwActionSellDeployedParam(route_tag='x', **base))
    assert k_tag == k6


# ===== 卖备战席(槽位键参数面迁移形态;from_dict 经共享 action_param_from_dict)=====

from sr_od.application.currency_war.kernel.cw_vocab import (  # noqa: E402
    CwActionSellBenchParam,
)


def test_sell_bench_from_dict_full_and_minimal() -> None:
    """卖备战席 from_dict:全字段 dict 逐字段透传(含 convert_reason/
    route_tag/force_unknown);最小 dict(必填 1 项 slot)落全缺省(income None/
    expect/reason/convert_reason/route_tag 空,force_unknown False);未知键忽略。"""
    full = CwActionSellBenchParam.from_dict({
        'slot': 5, 'income': 3, 'reason': 'shop_swap',
        'expect': '银狼', 'convert_reason': 'funding_hold_liquidated',
        'route_tag': 'shop_swap', 'force_unknown': True})
    assert full.slot == 5
    assert full.income == 3
    assert full.reason == 'shop_swap'
    assert full.expect == '银狼'
    assert full.convert_reason == 'funding_hold_liquidated'
    assert full.route_tag == 'shop_swap'
    # 强制执行参数要在参数类里声明才取得到:agent 经 MCP 传 force_unknown=True 靠它生效
    assert full.force_unknown is True

    minimal = CwActionSellBenchParam.from_dict({'slot': 1})
    assert minimal.slot == 1
    assert minimal.income is None
    assert minimal.expect == '' and minimal.reason == ''
    assert minimal.convert_reason == '' and minimal.route_tag == ''
    assert minimal.force_unknown is False

    p = CwActionSellBenchParam.from_dict({
        'slot': 9, 'legacy_extra': 'x'})
    assert p.slot == 9   # 未知键不影响缺省
    assert p.income is None


def test_sell_bench_action_key_rules() -> None:
    """卖备战席幂等键:slot 不同产不同键;route_tag 不入键
    (metadata 既有;reason 入键 = 现状实态,失配归词表域批量契约批,
    零变化不锁测);force_unknown 不入键(bot 路径的动作实例键不因它变)。"""
    base = {'slot': 3}
    k3 = action_key(CwActionSellBenchParam(**base))
    k6 = action_key(CwActionSellBenchParam(slot=6))
    assert k3 != k6
    k_tag = action_key(CwActionSellBenchParam(route_tag='x', **base))
    assert k_tag == k3
    k_forced = action_key(CwActionSellBenchParam(force_unknown=True, **base))
    assert k_forced == k3


# ===== 开简易武装箱(slot 必填 None 废除形态;from_dict 经共享 action_param_from_dict)=====

import pytest  # noqa: E402

from sr_od.application.currency_war.kernel.cw_vocab import (  # noqa: E402
    CwActionOpenBoxParam,
)


def test_open_box_from_dict_and_required_slot() -> None:
    """开简易武装箱 from_dict:最小 dict ``{"slot": N}`` 逐字段透传
    (route_tag 空缺省);未知键忽略;缺 slot 键 = TypeError(必填锁测
    ——slot=None 语义废除的构造面出口);``{"slot": null}`` 可构造
    (None 拦截归 op 守卫——构造面不做类型校验的家族口径)。"""
    p = CwActionOpenBoxParam.from_dict({'slot': 5})
    assert p.slot == 5
    assert p.route_tag == ''

    p = CwActionOpenBoxParam.from_dict({'slot': 1, 'legacy_extra': 'x'})
    assert p.slot == 1   # 未知键忽略

    with pytest.raises(TypeError):
        CwActionOpenBoxParam.from_dict({})   # 缺 slot 键 = 构造面缺参

    p = CwActionOpenBoxParam.from_dict({'slot': None})
    assert p.slot is None   # 构造面放行,拦截归 op 守卫


def test_open_box_action_key_rules() -> None:
    """开简易武装箱幂等键:slot 不同产不同键(行为参数);route_tag 不入键
    (metadata 既有)。"""
    k1 = action_key(CwActionOpenBoxParam(slot=1))
    k9 = action_key(CwActionOpenBoxParam(slot=9))
    assert k1 != k9
    k_tag = action_key(CwActionOpenBoxParam(slot=1, route_tag='x'))
    assert k_tag == k1


# ===== 开书册卡(slot 必填 None 废除形态;from_dict 经共享 action_param_from_dict)=====

from sr_od.application.currency_war.kernel.cw_vocab import (  # noqa: E402
    CwActionOpenBookcardParam,
)


def test_open_bookcard_from_dict_and_required_slot() -> None:
    """开书册卡 from_dict:最小 dict ``{"slot": N}`` 逐字段透传
    (route_tag 空缺省);未知键忽略;缺 slot 键 = TypeError(必填锁测
    ——slot=None 语义废除的构造面出口);``{"slot": null}`` 可构造
    (None 拦截归 op 守卫——构造面不做类型校验的家族口径)。"""
    p = CwActionOpenBookcardParam.from_dict({'slot': 5})
    assert p.slot == 5
    assert p.route_tag == ''

    p = CwActionOpenBookcardParam.from_dict({'slot': 1, 'legacy_extra': 'x'})
    assert p.slot == 1   # 未知键忽略

    with pytest.raises(TypeError):
        CwActionOpenBookcardParam.from_dict({})   # 缺 slot 键 = 构造面缺参

    p = CwActionOpenBookcardParam.from_dict({'slot': None})
    assert p.slot is None   # 构造面放行,拦截归 op 守卫


def test_open_bookcard_action_key_rules() -> None:
    """开书册卡幂等键:slot 不同产不同键(行为参数);route_tag 不入键
    (metadata 既有)。"""
    k1 = action_key(CwActionOpenBookcardParam(slot=1))
    k9 = action_key(CwActionOpenBookcardParam(slot=9))
    assert k1 != k9
    k_tag = action_key(CwActionOpenBookcardParam(slot=1, route_tag='x'))
    assert k_tag == k1


# ===== 开秘密典籍(slot 必填 None 废除形态;from_dict 经共享 action_param_from_dict)=====

from sr_od.application.currency_war.kernel.cw_vocab import (  # noqa: E402
    CwActionOpenTomeParam,
)


def test_open_tome_from_dict_and_required_slot() -> None:
    """开秘密典籍 from_dict:最小 dict ``{"slot": N}`` 逐字段透传
    (route_tag 空缺省);未知键忽略;缺 slot 键 = TypeError(必填锁测
    ——slot=None 语义废除的构造面出口);``{"slot": null}`` 可构造
    (None 拦截归 op 守卫——构造面不做类型校验的家族口径)。"""
    p = CwActionOpenTomeParam.from_dict({'slot': 5})
    assert p.slot == 5
    assert p.route_tag == ''

    p = CwActionOpenTomeParam.from_dict({'slot': 1, 'legacy_extra': 'x'})
    assert p.slot == 1   # 未知键忽略

    with pytest.raises(TypeError):
        CwActionOpenTomeParam.from_dict({})   # 缺 slot 键 = 构造面缺参

    p = CwActionOpenTomeParam.from_dict({'slot': None})
    assert p.slot is None   # 构造面放行,拦截归 op 守卫


def test_open_tome_action_key_rules() -> None:
    """开秘密典籍幂等键:slot 不同产不同键(行为参数);route_tag 不入键
    (metadata 既有)。"""
    k1 = action_key(CwActionOpenTomeParam(slot=1))
    k9 = action_key(CwActionOpenTomeParam(slot=9))
    assert k1 != k9
    k_tag = action_key(CwActionOpenTomeParam(slot=1, route_tag='x'))
    assert k_tag == k1


# ===== 买经验 / 拾晶矿 / 出战(直接调用形态:单价可省、坐标点从 JSON 列表转整数对)=====

from sr_od.application.currency_war.kernel.cw_vocab import (  # noqa: E402
    CwActionCollectOreParam,
    CwActionLevelUpParam,
    CwActionStartBattleParam,
)


def test_level_up_and_start_battle_from_dict_defaults() -> None:
    """买经验 from_dict:单价可不传(缺省 None = 动作 op 取对局状态现算的
    单击价),击数缺省 1;出战 from_dict 空字典即得实例。"""
    p = CwActionLevelUpParam.from_dict({})
    assert (p.cost, p.clicks, p.auth_basis, p.route_tag) == (None, 1, '', '')
    p = CwActionLevelUpParam.from_dict(
        {'clicks': 3, 'cost': 4, 'auth_basis': 'stay_gate'})
    assert (p.cost, p.clicks, p.auth_basis) == (4, 3, 'stay_gate')
    assert CwActionStartBattleParam.from_dict({}).route_tag == ''


def test_collect_ore_from_dict_converts_points() -> None:
    """拾晶矿 from_dict:坐标点从 JSON 列表转成整数对元组;形状不对抛带可用值
    的 ValueError(文案里有合法样例)。"""
    p = CwActionCollectOreParam.from_dict({'points': [[1300, 400], [1450, 430]]})
    assert p.points == ((1300, 400), (1450, 430))
    assert CwActionCollectOreParam.from_dict({}).points == ()

    with pytest.raises(ValueError) as e1:
        CwActionCollectOreParam.from_dict({'points': [[1300], [1, 2]]})
    assert '[x, y] 两个整数' in str(e1.value) and '如 [1300, 400]' in str(e1.value)
    with pytest.raises(ValueError, match='坐标点列表'):
        CwActionCollectOreParam.from_dict({'points': 5})
