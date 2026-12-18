"""tool_use_params_of 发出面参数构造(源槽位号 + 目标槽位号消费口)测试。

锁的设计约定(工具原子契约切换批;被测单一源 =
kernel/cw_equip_env.tool_use_params_of):
- 源槽位号与目标槽位号齐备才产原子:equip 模式 = src_slot 源槽位号 + 目标
  装备栏槽位号 slot(两者都来自 owned_equip_cells 按名取);
- 缺席 = 该原子本帧不产(计数返回值;自愈通道 = 帧稳定截断 →
  Obs outer_loop 重观察后自然重派,同穿装批);
- per-name 游标序贯消费(工具名/目标名各一游标,只在确定产原子时
  推进——缺席原子不白耗候选;单动作收敛生产形态下游标恒取首候选);
- 格子读数没读到(None)= 全跳过零产出
  (不产会指向空格的动作,构造期不报、运行时才失败);
- action_kind 值域封闭(furnace_single/privilege_upgrade),词表外键 =
  AssertionError 响亮暴露;char 模式原子不经本 helper(无 back_slot_count
  写入位,gs.back_layout 不消费);
- 落点守卫(实机):目标候选槽位号在装备栏左列(10..15)或顶部材料带(1..3)
  不可当落点 → 推进目标游标换下一候选(左列件只当拖拽源),候选全不可当落点
  = 本帧不产计数;工具源候选不判(左列的工具可以当源);sim 形态(机械 IO
  不可达)占位槽位号没有几何意义,不判——占位槽位号超 15 或落材料带段照常
  产参(出处 = 设计稿 2026-12-18「货币战争-工具动作操作契约简化」§3.2)。
"""

import pytest

from sr_od.application.currency_war.kernel.cw_equip_env import (
    tool_use_params_of,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionFurnaceUseParam,
    CwActionPrivilegeCardUseParam,
)
from sr_od.application.currency_war.sim import cw_sim_ports

_OBS = ChannelSig(family='obs', actor='test')


def _cell(slot: int, name: str, cx: int = 0, cy: int = 0) -> dict:
    """对局状态逐格读数元素。"""
    return {'slot': slot, 'name': name, 'cx': cx, 'cy': cy}


def _gs(cells=None) -> GameState:
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    if cells is not None:
        gs.observe(gs.owned_equip_cells, list(cells), sig=_OBS)
    return gs


def test_src_and_target_slots_present_builds_params() -> None:
    """源槽位号 + 目标槽位号齐备产原子:字段逐位断言(两类各一)。"""
    cells = [_cell(4, '冶金炉'), _cell(7, '量产型装甲'),
             _cell(5, '特权赋予卡'), _cell(8, '武器大师')]
    gs = _gs(cells)
    params, skipped = tool_use_params_of(gs, [
        ('冶金炉', 'furnace_single', '量产型装甲'),
        ('特权赋予卡', 'privilege_upgrade', '武器大师'),
    ])
    assert skipped == 0
    assert len(params) == 2
    p1 = params[0]
    assert isinstance(p1, CwActionFurnaceUseParam)
    assert p1.target_kind == 'equip'
    assert p1.src_slot == 4
    assert p1.slot == 7
    p2 = params[1]
    assert isinstance(p2, CwActionPrivilegeCardUseParam)
    assert p2.target_kind == 'equip'
    assert p2.src_slot == 5
    assert p2.slot == 8


def test_missing_tool_or_target_skips_with_count() -> None:
    """工具名槽位候选缺席 / 目标名槽位候选缺席 → 该原子跳过 + 计数;缺席原子
    不白耗候选(后续原子仍消费首候选)。"""
    cells = [_cell(4, '冶金炉'), _cell(7, '量产型装甲')]
    gs = _gs(cells)
    # 工具名缺席(拆装扳手不在格子读数里)
    params, skipped = tool_use_params_of(gs, [
        ('拆装扳手', 'furnace_single', '量产型装甲'),
    ])
    assert params == [] and skipped == 1
    # 目标名缺席(折叠小刀不在格子读数里)——且冶金炉候选未被上面缺席原子消耗
    params2, skipped2 = tool_use_params_of(gs, [
        ('冶金炉', 'furnace_single', '折叠小刀'),
    ])
    assert params2 == [] and skipped2 == 1
    # 齐备的原子正常产出(首候选未被消耗)
    params3, skipped3 = tool_use_params_of(gs, [
        ('冶金炉', 'furnace_single', '量产型装甲'),
    ])
    assert skipped3 == 0 and len(params3) == 1
    assert params3[0].src_slot == 4
    assert params3[0].slot == 7


def test_cells_none_skips_all() -> None:
    """格子读数没读到(None)→ 全跳过零产出
    (不产槽位号指向空格的动作,构造期不报、运行时才失败)。"""
    gs = _gs(None)
    params, skipped = tool_use_params_of(gs, [
        ('冶金炉', 'furnace_single', '量产型装甲'),
    ])
    assert params == [] and skipped == 1


def test_cursor_sequential_consumption_per_name() -> None:
    """游标序贯消费(单次调用内;游标为每次调用新建,生产单动作收敛形态
    下每帧至多消费一次):同名两原子各消费一候选,候选耗尽后第三原子
    缺席计数(工具与目标游标独立推进)。"""
    cells = [_cell(4, '冶金炉'), _cell(5, '冶金炉'),
             _cell(7, '量产型装甲'), _cell(8, '量产型装甲')]
    gs = _gs(cells)
    params, skipped = tool_use_params_of(gs, [
        ('冶金炉', 'furnace_single', '量产型装甲'),
        ('冶金炉', 'furnace_single', '量产型装甲'),
        ('冶金炉', 'furnace_single', '量产型装甲'),
    ])
    assert len(params) == 2 and skipped == 1
    assert (params[0].src_slot, params[0].slot) == (4, 7)
    assert (params[1].src_slot, params[1].slot) == (5, 8)


def test_left_column_and_trail_target_candidates_skipped(
        monkeypatch) -> None:
    """落点守卫(实机):目标候选槽位号在装备栏左列(10..15)或顶部材料带
    (1..3)不可当落点 → 推进目标游标换下一候选产原子;候选全不可当落点 →
    该原子本帧不产计数;工具源候选槽位号在左列/材料带段不受守卫(左列件
    只当拖拽源)。"""
    # 左列候选(12)让位:换右列候选(7)产原子
    gs = _gs([_cell(4, '冶金炉'),
              _cell(12, '量产型装甲'), _cell(7, '量产型装甲')])
    params, skipped = tool_use_params_of(
        gs, [('冶金炉', 'furnace_single', '量产型装甲')])
    assert skipped == 0 and len(params) == 1
    assert params[0].slot == 7
    # 材料带候选(1..3)同样让位
    gs2 = _gs([_cell(4, '冶金炉'),
               _cell(1, '量产型装甲'), _cell(2, '量产型装甲'),
               _cell(7, '量产型装甲')])
    params2, skipped2 = tool_use_params_of(
        gs2, [('冶金炉', 'furnace_single', '量产型装甲')])
    assert skipped2 == 0 and len(params2) == 1
    assert params2[0].slot == 7
    # 候选全不可当落点(左列 + 材料带):换尽后缺席计数,零产出
    gs3 = _gs([_cell(4, '冶金炉'),
               _cell(12, '量产型装甲'), _cell(1, '量产型装甲')])
    params3, skipped3 = tool_use_params_of(
        gs3, [('冶金炉', 'furnace_single', '量产型装甲')])
    assert params3 == [] and skipped3 == 1
    # 源候选槽位号在左列段不受守卫(守卫只判目标;左列的工具可以当源)
    gs4 = _gs([_cell(12, '冶金炉'), _cell(7, '量产型装甲')])
    params4, skipped4 = tool_use_params_of(
        gs4, [('冶金炉', 'furnace_single', '量产型装甲')])
    assert skipped4 == 0 and len(params4) == 1
    assert params4[0].src_slot == 12
    assert params4[0].slot == 7


def test_sim_placeholder_slots_not_guarded(monkeypatch) -> None:
    """sim 形态(机械 IO 不可达):占位槽位号没有几何意义,不判左列/材料带
    (占位序号库存超 9 件就会落到 10 以上,判了这些目标全被跳掉、不产参);
    占位槽位号 12 和 20 照常产原子(源与目标同形态)。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    gs = _gs([_cell(11, '冶金炉'), _cell(19, '冶金炉'),
              _cell(12, '量产型装甲'), _cell(20, '量产型装甲')])
    params, skipped = tool_use_params_of(
        gs, [('冶金炉', 'furnace_single', '量产型装甲'),
             ('冶金炉', 'furnace_single', '量产型装甲')])
    assert skipped == 0 and len(params) == 2
    assert [p.slot for p in params] == [12, 20]
    assert [p.src_slot for p in params] == [11, 19]


def test_unknown_action_kind_raises() -> None:
    """action_kind 词表外键 = AssertionError 响亮暴露(禁静默跳过)。"""
    gs = _gs([_cell(4, '冶金炉'), _cell(2, '量产型装甲')])
    with pytest.raises(AssertionError):
        tool_use_params_of(gs, [('冶金炉', 'projector_copy', '量产型装甲')])


def test_back_layout_not_consumed() -> None:
    """equip 分支无 back_slot_count 写入位:gs.back_layout 不入本 helper
    (值任意/未观察均不影响产出字段)。"""
    gs = _gs([_cell(4, '冶金炉'), _cell(7, '量产型装甲')])
    gs.observe(gs.back_layout, 8, sig=_OBS)
    params, _ = tool_use_params_of(gs, [
        ('冶金炉', 'furnace_single', '量产型装甲'),
    ])
    assert len(params) == 1
    assert params[0].back_slot_count is None   # 词表缺省(没传),不经 back_layout
