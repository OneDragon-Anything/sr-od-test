"""位面情报采集 op 测试(CwScreenPlaneIntel)。

- 查看位面判据(认一遍里的 ``read_viewing_plane``)在语料帧上的信号:查看态白环命中位优先 + 当前位面金环兜底。
  金环是当前位面恒亮标记而非选中信号,只按金环判会把「查看位面2/3」误判成「仍在位面1」——白环帧判 2 锁
  白环优先级,金环帧判 1 锁白环不误命中金环卡,浮层负样本帧判 None;
- sim 改道口:装了后端时读数由后端直出(正在看的位面照给),零模板匹配;
- 联动核:点卡后复查同一判据,命中即放行(零重试);
- 识别一个位面:实机读链 = 认一遍两次(点首领节点前一次、点后一次);节点条最后一格是点击目标;
  节点序列按台账的词汇记(台账里没有的图标名记空);词缀只在位面 1 读;详情条类型名不是「首领」时这一轮重试。

帧资产 = 测试仓 ``screens/货币战争-位面详情/``(金环态 = 位面详情全屏 / 位面1选中-棋盘格纹理 /
位面1查看态-开场;白环态 = 位面2查看态-白环);负样本 = 敌人信息浮层(帧实属敌人信息浮层屏,浮层独立建屏后
语料随迁其目录 ``screens/货币战争-敌人信息浮层/``,按帧实属屏加载)。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext

import sr_od.application.currency_war.operations.cw_screen.cw_screen_plane_intel as opmod
from sr_od.application.currency_war.obs.cw_plane_detail_obs import (
    PlaneDetailFrameReading,
    read_viewing_plane,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_plane_intel import (
    CwScreenPlaneIntel,
)

_PD: str = '货币战争-位面详情'
_EI: str = '货币战争-敌人信息浮层'

# (存档屏, 存档 state 名, 期望查看位面号 | None=两族模板全 miss)
_CORPUS_FRAMES: tuple[tuple[str, str, int | None], ...] = (
    (_PD, '位面详情全屏', 1),
    (_PD, '位面1选中-棋盘格纹理', 1),
    (_PD, '位面1查看态-开场', 1),
    (_PD, '位面2查看态-白环', 2),
    (_EI, '敌方信息-逐光捡金物竞天择其十', None),
)

#: 位面 2 七节点的节点条读数(存档帧「位面2-七节点-幕后茶歇」的排布:第 2 格 diamond 已收进台账
#: 词汇表 = battle(带投资策略选择的战斗格),第 6 格 tea_break 不在词汇表里记空;最后一格是首领)。
_NODES_2 = [
    {'slot': 1, 'type': 'battle', 'cx': 443, 'cy': 585},
    {'slot': 2, 'type': 'diamond', 'cx': 624, 'cy': 585},
    {'slot': 3, 'type': 'supply', 'cx': 805, 'cy': 585},
    {'slot': 4, 'type': 'battle', 'cx': 986, 'cy': 585},
    {'slot': 5, 'type': 'encounter', 'cx': 1167, 'cy': 585},
    {'slot': 6, 'type': 'tea_break', 'cx': 1348, 'cy': 585},
    {'slot': 7, 'type': 'boss', 'cx': 1529, 'cy': 587},
]


def _require_frames(test_context: SrTestContext) -> None:
    for screen, state, _ in _CORPUS_FRAMES:
        if not test_context.has_screen(screen, state):
            pytest.skip(f'存档截图缺失:screens/{screen}/{state}.webp')


def test_viewing_plane_signal_on_corpus_frames(
        test_context: SrTestContext) -> None:
    """判据信号在全部语料帧上稳定(模板信号不依赖 OCR 检测参数)。"""
    _require_frames(test_context)
    for screen, state, expected in _CORPUS_FRAMES:
        frame = test_context.load_screen(screen, state)
        assert read_viewing_plane(test_context, frame) == expected, \
            f'帧 {screen}/{state} 期望查看位面判读={expected}'


def test_viewing_plane_sim_port_passthrough(
        test_context: SrTestContext,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """sim 改道口语义不变:装了后端时正在看的位面由后端直出,不读画面。"""
    import sr_od.application.currency_war.sim.cw_sim_ports as ports

    class _FakeBackend:
        def plane_intel_view(self):
            return PlaneDetailFrameReading(viewing_plane=3)

    monkeypatch.setattr(ports, '_BACKEND', _FakeBackend())
    op = CwScreenPlaneIntel(test_context)
    assert op._selected_plane_no(None) == 3


def test_select_plane_click_then_verify_by_template_signal(
        test_context: SrTestContext,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """联动核:点位面卡1 → 复查同一判据命中 → 放行(None,零重试)。"""
    if not test_context.has_screen(_PD, '位面详情全屏'):
        pytest.skip(f'存档截图缺失:screens/{_PD}/位面详情全屏.webp')
    from test.harness.cw_fixture_controller import CwFixtureController
    from test.harness.fixture_controller import fast_sleep
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    # 固定帧剧本(无 exit):位面1选中帧恒在场,判据应直接命中放行
    ctrl.set_phases([{'frame': (_PD, '位面详情全屏')}])
    op = CwScreenPlaneIntel(test_context)
    with fast_sleep(op):
        rs = op._select_plane(1)
    assert rs is None, f'选中态命中应放行,实际 {getattr(rs, "status", None)!r}'
    assert ctrl.click_hit_area(_PD, '按钮-位面卡1'), \
        f'应点击按钮-位面卡1,实际点击 {ctrl.recorded_clicks}'


def _plane_recognition_op(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        readings: list[PlaneDetailFrameReading]) -> CwScreenPlaneIntel:
    """装假控制器,把认一遍换成按顺序交回 ``readings`` 的桩(用完再调就报错)。"""
    from test.harness.cw_fixture_controller import CwFixtureController
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': (_PD, '位面2选中-不死者联盟')}])
    given = iter(readings)
    monkeypatch.setattr(opmod, 'read_plane_detail_frame', lambda ctx, screen: next(given))
    return CwScreenPlaneIntel(test_context)


#: 点首领节点前那一帧(位面 2,选中的是第 1 格战斗节点)。手造的读数形状,不是从存档帧读出来的
#: (认一遍的真帧用例在 ``obs/test_cw_plane_detail_obs.py``)。
_BEFORE = PlaneDetailFrameReading(
    viewing_plane=2, nodes=_NODES_2, node_type_label='战斗节点',
    affixes=['供不应求'], difficulty_ref=35)
#: 点首领节点后那一帧(详情条选中首领节点;手造)。
_AFTER_BOSS = PlaneDetailFrameReading(
    viewing_plane=2, nodes=_NODES_2, node_type_label='首领节点', boss_icon_name='不死者联盟')


def test_recognize_plane_reads_twice_clicks_last_node_and_records_boss(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """识别位面 2:认一遍两次;点的是节点条最后一格(首领)的圆心;首领名记到位面 2;
    节点序列按台账词汇记;难度参考值记下;词缀只在位面 1 读,这里不读。"""
    from test.harness.fixture_controller import fast_sleep
    op = _plane_recognition_op(test_context, monkeypatch, [_BEFORE, _AFTER_BOSS])

    with fast_sleep(op):
        rs = op._recognize_current_plane(2)

    assert rs.is_success, rs.status
    clicks = test_context.controller.recorded_clicks
    assert [(p.x, p.y) for p in clicks] == [(1529, 587)]
    assert op._plane_bosses == [None, '不死者联盟', None]
    assert op._detail_seqs == {2: ['battle', 'battle', 'supply', 'battle', 'encounter', None, 'boss']}
    assert op._difficulty_refs == {2: 35}
    assert op._affixes == []


def test_recognize_plane_retries_when_label_is_not_boss(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """点完以后详情条类型名还是「战斗节点」(点到的不是首领):这一轮重试,首领名不记。"""
    from test.harness.fixture_controller import fast_sleep
    op = _plane_recognition_op(test_context, monkeypatch, [_BEFORE, _BEFORE])

    with fast_sleep(op):
        rs = op._recognize_current_plane(2)

    assert not rs.is_success and not rs.is_fail
    assert '非首领' in (rs.status or '')
    assert op._plane_bosses == [None, None, None]
