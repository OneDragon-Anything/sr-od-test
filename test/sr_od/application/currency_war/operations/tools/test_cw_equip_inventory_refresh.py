"""CwEquipInventoryRefresh 装备读帧刷新原语测试(单一源回归 + 分支行为)。

锁的设计约定(被测单一源 = cw_equip_inventory_refresh + 共享读函数):

- 读数可信性判定(走真识别,不桩):合成确认浮层在场帧、角色详情面板帧、商店面板
  展开帧 → 拒写 round_fail(浮层期 owned_equips 把预览框误读为已入库的毒化防线;
  面板盖装备栏、商店开着时不识别右侧装备),状态带「未执行:读数不可信」与原因;
- 没有对局上下文(无局)→ 入口失败零截图零读零写(不触游戏、不调共享读、不写状态容器);
- 有局 → gs.observe 三键整表覆盖(equips + owned_equip_xy + owned_equip_cells,obs 通道);
- 识别域未就绪(共享读返 None)→ 三键都不写保现值(宁缺勿造),round_fail;
- sim 装配(有对局上下文)→ 零读零写跳过;MCP 可运行单元契约:构造仅 ctx。
"""

import inspect
import types

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    fast_sleep,
)

from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.operations.tools import cw_equip_inventory_refresh
from sr_od.application.currency_war.operations.tools.cw_equip_inventory_refresh import (
    CwEquipInventoryRefresh,
)

_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_2star')
_OVERLAY_FRAME: tuple[str, str] = ('货币战争-备战-合成确认', '合成确认浮层')
_CHAR_DETAIL_FRAME: tuple[str, str] = ('货币战争-备战-角色详情', '信息tab')
_SHOP_OPEN_FRAME: tuple[str, str] = ('货币战争-备战-开商店', 'shop_open')
_OBS = ChannelSig(family='obs', actor='test')

#: 共享读打桩产物(同名多条出现序 + 异名条目,派生口径断言样本)。
_STUB_HITS = [
    ('量产型装甲', (1740, 210), 50),
    ('量产型装甲', (1700, 300), 48),
    ('折叠小刀', (1760, 400), 47),
]
_STUB_NAMES = ['量产型装甲', '量产型装甲', '折叠小刀']
_STUB_XY = {'量产型装甲': [(1740, 210), (1700, 300)],
            '折叠小刀': [(1760, 400)]}
_STUB_CELLS = [
    {'slot': 4, 'name': '量产型装甲', 'cx': 1843, 'cy': 247},
    {'slot': 5, 'name': '量产型装甲', 'cx': 1843, 'cy': 322},
    {'slot': 6, 'name': '', 'cx': 1843, 'cy': 397},
]


def _run_op(test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch,
            frame: tuple[str, str]) -> tuple[OperationResult, CwEquipInventoryRefresh]:
    """装假控制器(单帧剧本)+ 跑刷新原语,返回(结果, op)供断言。"""
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])
    op = CwEquipInventoryRefresh(test_context)
    with fast_sleep(op):
        result = op.run()
    return result, op


def _stub_keys_ready(monkeypatch, hits=None) -> None:
    """共享读函数打桩(原语模块命名空间;识别本体不进测试)。"""
    if hits is None:
        hits = _STUB_HITS
    names = [n for n, _p, _s in hits]
    xy: dict = {}
    for n, (cx, cy), _s in hits:
        xy.setdefault(n, []).append((int(cx), int(cy)))
    monkeypatch.setattr(cw_equip_inventory_refresh,
                        'read_owned_equips_keys',
                        lambda ctx, frame: (names, xy, _STUB_CELLS))


@pytest.mark.parametrize(
    ('frame', 'reason'),
    [
        (_OVERLAY_FRAME, '合成确认浮层在场'),
        (_CHAR_DETAIL_FRAME, '角色详情面板在场'),
        (_SHOP_OPEN_FRAME, '商店面板展开'),
    ],
    ids=['合成确认浮层在场', '角色详情面板在场', '商店面板展开'],
)
def test_untrusted_frame_refuses_write(test_context, monkeypatch,
                                       frame: tuple[str, str],
                                       reason: str) -> None:
    """读数不可信的三种帧 → 拒写 round_fail:状态带「未执行:读数不可信」与原因;
    共享读函数根本不被调(读数不可信就不读装备栏)。"""
    monkeypatch.setattr(test_context, 'cw_match',
                        types.SimpleNamespace(session=types.SimpleNamespace()))
    monkeypatch.setattr(cw_equip_inventory_refresh,
                        'read_owned_equips_keys',
                        lambda ctx, f: pytest.fail(f'不可信帧不应读装备栏:{reason}'))
    result, _ = _run_op(test_context, monkeypatch, frame)
    assert not result.is_success
    assert '未执行:读数不可信' in (result.status or '')
    assert reason in (result.status or '')


def test_no_match_context_fails_before_reading(test_context, monkeypatch) -> None:
    """没有对局上下文(无局)→ 入口检查先于截图与读装备失败,零截图零读零写。"""
    monkeypatch.setattr(CwEquipInventoryRefresh, 'screenshot',
                        lambda self: pytest.fail('无局不应截图'))
    monkeypatch.setattr(cw_equip_inventory_refresh,
                        'read_owned_equips_keys',
                        lambda ctx, frame: pytest.fail('无局不应触发共享读'))
    result, _ = _run_op(test_context, monkeypatch, _PREP_FRAME)
    assert not result.is_success
    assert '没有对局上下文' in (result.status or '')
    assert result.data is None


def test_with_session_observes_keys(test_context, monkeypatch) -> None:
    """有局 → gs.observe 三键整表覆盖(obs 通道;evidence 无标记);运行结果 data 带三键。"""
    _stub_keys_ready(monkeypatch)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    gs = game_state_of(match.session)
    gs.observe(gs.equips, ['旧件'], sig=_OBS)
    gs.observe(gs.owned_equip_xy, {'旧件': [(1, 1)]}, sig=_OBS)
    gs.observe(gs.owned_equip_cells, [{'slot': 4, 'name': '旧件', 'cx': 1, 'cy': 1}], sig=_OBS)
    result, _ = _run_op(test_context, monkeypatch, _PREP_FRAME)
    assert result.is_success
    assert gs.equips.value == _STUB_NAMES
    assert gs.owned_equip_xy.value == _STUB_XY
    assert gs.owned_equip_cells.value == _STUB_CELLS
    assert result.data == {'owned_equips': _STUB_NAMES, 'owned_equip_xy': _STUB_XY,
                           'owned_equip_cells': _STUB_CELLS}


def test_read_not_ready_keeps_current(test_context, monkeypatch) -> None:
    """识别域未就绪(共享读返 None)→ 三键都不写保现值 + round_fail(宁缺勿造)。"""
    monkeypatch.setattr(cw_equip_inventory_refresh,
                        'read_owned_equips_keys',
                        lambda ctx, frame: None)
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(test_context, 'cw_match', match)
    gs = game_state_of(match.session)
    gs.observe(gs.equips, ['旧件'], sig=_OBS)
    gs.observe(gs.owned_equip_xy, {'旧件': [(1, 1)]}, sig=_OBS)
    gs.observe(gs.owned_equip_cells, [{'slot': 4, 'name': '旧件', 'cx': 1, 'cy': 1}], sig=_OBS)
    result, _ = _run_op(test_context, monkeypatch, _PREP_FRAME)
    assert not result.is_success
    assert '保现值不写' in (result.status or '')
    assert gs.equips.value == ['旧件']
    assert gs.owned_equip_xy.value == {'旧件': [(1, 1)]}
    assert gs.owned_equip_cells.value == [{'slot': 4, 'name': '旧件', 'cx': 1, 'cy': 1}]


def test_sim_installed_skips(test_context, monkeypatch) -> None:
    """sim 装配(有对局上下文)→ 零读零写跳过(机械面零触及;共享读不被调)。"""
    from sr_od.application.currency_war.sim import cw_sim_ports
    monkeypatch.setattr(test_context, 'cw_match',
                        types.SimpleNamespace(session=types.SimpleNamespace()))
    monkeypatch.setattr(cw_sim_ports, 'sim_backend_installed', lambda: True)
    monkeypatch.setattr(cw_equip_inventory_refresh,
                        'read_owned_equips_keys',
                        lambda ctx, frame: pytest.fail('sim 态不应触发共享读'))
    result, _ = _run_op(test_context, monkeypatch, _PREP_FRAME)
    assert result.is_success
    assert 'sim' in (result.status or '')


def test_mcp_runnable_contract() -> None:
    """MCP 可运行单元契约:构造签名仅 ctx(逐字命名,零业务参数)。"""
    sig = inspect.signature(CwEquipInventoryRefresh.__init__)
    assert list(sig.parameters) == ['self', 'ctx']
