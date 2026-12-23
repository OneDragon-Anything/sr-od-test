"""DivUniChooseCurio(差分宇宙选奇物)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
与「按钮-确认-可点」的颜色筛选,挑卡走真实数据表比对。

锁的设计约定(开发 skill ``sr-od-dev-div-uni`` 的 ``SKILL.md`` §3;与祝福 op 同一张节点图,这里锁奇物特有的点法与对称场景):
- 点的是规则挑中的那个固定卡位(未选帧 3 张卡星级 1/2/1,规则应挑星级最高
  的第 2 张),点完卡以后去点确认(锁「奇物卡-N」纯定位区的恒成功返回值
  没被当成选卡出口),确认后亮色「确认」消失 → 成功,返回数据带本页选项
  和选中序号;
- 进来时已有卡被选中(素材已选帧,亮色「确认」在):不点卡、直接去确认;
  返回数据里 options、chosen_slot 都是 None;
- 起点认不出本页:等满 3 轮(每轮 1 秒)后失败,等待期间不点任何东西。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.div_uni.operations.run.div_uni_choose_curio import (
    DivUniChooseCurio,
)
from sr_od.context.sr_context import SrContext

_UNSELECTED: tuple[str, str] = ('差分宇宙-选择奇物', '未选')
_SELECTED: tuple[str, str] = ('差分宇宙-选择奇物', '已选')
# 「确认已生效、亮色确认消失」的替身帧:同为奇物页但未选中状态(亮色确认不在)
_NEXT_PAGE: tuple[str, str] = ('差分宇宙-选择奇物', '精英后-未选')
_EVENT_DIALOG: tuple[str, str] = ('差分宇宙-事件对话', '对话中')

#: 未选帧 3 张卡星级 1/2/1(危险记忆存储器/无人通讯/终末之音),规则挑第 2 张
_CHOSEN_SLOT: int = 2


class _WatchedDivUniChooseCurio(WatchdogOperationMixin, DivUniChooseCurio):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext) -> None:
        DivUniChooseCurio.__init__(self, ctx)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


@pytest.fixture()
def fixture_controller(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> FixtureController:
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(ctrl, 'mouse_move', lambda pos: None, raising=False)
    # 本文件的挑卡期望按「无名单(原规则)」写死:策略配置一律取不到,
    # 不让出厂预设名单的内容变化影响挑卡结果
    monkeypatch.setattr(
        SrContext, 'div_uni_strategy_config', property(lambda self: None))
    return ctrl


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _count_clicks_in_area(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    screen_name: str,
    area_name: str,
) -> int:
    """落在指定画面区域内的点击次数。"""
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'画面档缺少区域 ({screen_name}, {area_name})'
    rect = area.pc_rect
    region = (rect.x1, rect.y1, rect.x2, rect.y2)
    return sum(1 for p in fixture_controller.recorded_clicks
               if region[0] <= p.x <= region[2] and region[1] <= p.y <= region[3])


def test_pick_by_rule_clicks_slot_then_confirm(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """未选页按规则点第 2 个卡位(星级最高) → 点完卡接着去点确认(纯定位区
    的返回值没被当成选卡出口) → 亮色「确认」消失:成功,返回数据带本页选项
    和选中序号。"""
    frames = [_UNSELECTED, _SELECTED, _NEXT_PAGE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-选择奇物', '奇物卡-2')},
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择奇物', '按钮-确认')},
        {'frame': _NEXT_PAGE},
    ])
    op = _WatchedDivUniChooseCurio(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.click_hit_area('差分宇宙-选择奇物', '奇物卡-2'), (
        '未点规则挑中的第 2 个卡位(星级最高的)')
    assert fixture_controller.click_hit_area('差分宇宙-选择奇物', '按钮-确认'), (
        '点完卡后未去点确认(奇物卡-N 的返回值被当成了选卡出口?)')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到亮色确认消失的帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'确认生效应成功收场:status={result.status!r}'
    assert f'已选第 {_CHOSEN_SLOT} 张' in (result.status or ''), (
        f'收场状态应写明选了第几张:status={result.status!r}')
    data = result.data
    assert isinstance(data, dict) and set(data.keys()) == {'options', 'chosen_slot'}, (
        f'返回数据形态不对:{data}')
    assert data['chosen_slot'] == _CHOSEN_SLOT, f'选中序号应为第 2 张:{data}'
    options = data['options']
    assert options is not None and len(options) == 3, f'应带本页 3 个选项:{data}'
    assert [o['slot'] for o in options] == [1, 2, 3], f'选项序号应从 1 连续:{data}'
    assert options[1]['name'] == '无人通讯', f'第 2 张卡名:{data}'
    assert options[1]['curio'][0]['rarity'] == 2, f'第 2 张星级:{data}'
    assert fixture_controller.recorded_btn_taps == [], (
        f'不应按任何键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseCurio.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_pre_selected_confirms_without_picking(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """进来时已有卡被选中(亮色「确认」在):不点卡、直接去确认;返回数据里
    options、chosen_slot 都是 None,状态写明没挑卡。"""
    frames = [_SELECTED, _NEXT_PAGE]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _SELECTED, 'exit': ('on_click_in', '差分宇宙-选择奇物', '按钮-确认')},
        {'frame': _NEXT_PAGE},
    ])
    op = _WatchedDivUniChooseCurio(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    for card_area in ('奇物卡-1', '奇物卡-2', '奇物卡-3'):
        assert _count_clicks_in_area(
            test_context, fixture_controller, '差分宇宙-选择奇物', card_area) == 0, (
            f'已有卡被选中时不应点卡({card_area})')
    assert fixture_controller.click_hit_area('差分宇宙-选择奇物', '按钮-确认'), (
        '应直接去点确认')
    assert result.success, f'已有选中应确认后成功收场:status={result.status!r}'
    assert '发起时已有卡被选中' in (result.status or ''), (
        f'收场状态应写明没挑卡:status={result.status!r}')
    data = result.data
    assert isinstance(data, dict), f'应带返回数据:{data}'
    assert data['options'] is None and data['chosen_slot'] is None, (
        f'没读卡时两项都应是 None:{data}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseCurio.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_start_never_recognized_fails_without_clicks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点一直认不出本页:等满 3 轮(每轮 1 秒)后有界失败,等待期间不点
    任何东西,状态写明起点不对。"""
    _require_screens(test_context, [_EVENT_DIALOG])
    fixture_controller.set_phases([{'frame': _EVENT_DIALOG}])
    op = _WatchedDivUniChooseCurio(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert fixture_controller.recorded_clicks == [], (
        f'起点等待期间不应点任何东西:{fixture_controller.recorded_clicks}')
    assert not result.success, f'起点一直认不出应失败:status={result.status!r}'
    assert result.status == DivUniChooseCurio.STATUS_WRONG_START, (
        f'失败状态应为「起点不对」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniChooseCurio.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')
