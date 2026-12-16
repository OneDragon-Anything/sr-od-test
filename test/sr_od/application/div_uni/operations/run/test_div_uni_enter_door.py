"""DivUniEnterDoor(差分宇宙按随意门)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),识别走真实 OCR
与模板(提示-交互键 / 文本-交互对象 / 各弹窗锚),交互键与点击走假控制器记录。

锁的设计约定(出处 .debug/temp/app-explore/2026-12-15-差分宇宙/operation-flow-16.md,
实机验证后修改 S6):
- 起点要三样齐:在对局探索、「文本-交互对象」读到「随意门」;键帽在、文字
  是别的(实机:事件站的门没醒时是「事件」)失败零动作;键帽在、文字没读到
  用重试预算再看几轮;键帽不在直接失败「不在随意门前」(先调
  DivUniApproachDoor);
- 按交互键(配置键,不写死字母)后逐个认弹窗:面具升级/愿力满盈/信标已部署/
  说明弹窗,关弹窗用公共循环,到选择下一站页成功收场;
- 链上多一页「选择站点卡」(奇迹选到「指定 1 个区域」类,实机验证后修改
  R3):卡片网格整片现找第 N 张、点确定,接着走原链到选择下一站;现找张数
  不够第 N 张时失败并写明找到几张;
- 交互没生效(对局探索 + F 提示两样同时在)重按,按满 3 次失败。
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

from sr_od.application.div_uni.operations.run.div_uni_enter_door import (
    DivUniEnterDoor,
)

_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_EXPLORE_NO_HINT: tuple[str, str] = ('差分宇宙-探索', '默认')
_MASK_UPGRADE: tuple[str, str] = ('差分宇宙-面具升级', '面具已升级')
_MIRACLE_UNSELECTED: tuple[str, str] = ('差分宇宙-愿力满盈', '未选')
_MIRACLE_SELECTED: tuple[str, str] = ('差分宇宙-愿力满盈', '已选')
_CARD_PAGE: tuple[str, str] = ('差分宇宙-选择站点卡', '指定区域附加信标')
_BEACON: tuple[str, str] = ('差分宇宙-信标已部署', '默认')
_NEXT_STATION: tuple[str, str] = ('差分宇宙-选择下一站', '未选')
_OTHER: tuple[str, str] = ('差分宇宙-选择祝福', '战后-未选')


class _WatchedDivUniEnterDoor(WatchdogOperationMixin, DivUniEnterDoor):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx: SrTestContext, card_slot: int = 1) -> None:
        DivUniEnterDoor.__init__(self, ctx, miracle_slot=1, card_slot=card_slot)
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


def test_wrong_start_screen_fails_bounded(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """起点不是对局探索:重试预算内再认 3 轮仍认不出,有界失败,不按键。"""
    _require_screens(test_context, [_OTHER])
    fixture_controller.set_phases([{'frame': _OTHER}])
    op = _WatchedDivUniEnterDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'起点不对应失败:status={result.status!r}'
    assert '起点不对' in (result.status or ''), (
        f'失败状态应写明起点不对:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'起点不对不应按交互键:{fixture_controller.recorded_btn_taps}')


def test_fails_without_door_hint(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """在对局探索但没有 F 提示:直接失败「不在随意门前」,不按键。"""
    _require_screens(test_context, [_EXPLORE_NO_HINT])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_HINT}])
    op = _WatchedDivUniEnterDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'没有随意门提示应失败:status={result.status!r}'
    assert '不在随意门前' in (result.status or ''), (
        f'失败状态应写明不在随意门前:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'不在门前不应按交互键:{fixture_controller.recorded_btn_taps}')


def test_popup_chain_to_next_station(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """门口按交互键 → 面具升级弹窗、信标已部署弹窗逐个点空白关掉 →
    停在选择下一站页成功收场。"""
    frames = [_EXPLORE_DOOR_HINT, _MASK_UPGRADE, _BEACON, _NEXT_STATION]
    _require_screens(test_context, frames)
    interact_key = test_context.game_config.key_interact
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT, 'exit': ('on_key', interact_key)},
        {'frame': _MASK_UPGRADE,
         'exit': ('on_click_in', '差分宇宙-面具升级', '文本-点击空白处关闭')},
        {'frame': _BEACON,
         'exit': ('on_click_in', '差分宇宙-信标已部署', '文本-点击空白处关闭')},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniEnterDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 主断言:交互键按了一次(配置键);两处弹窗的关闭文字都被点过;成功停在选择下一站
    assert fixture_controller.recorded_btn_taps == [interact_key], (
        f'应恰好按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.click_hit_area(
        '差分宇宙-面具升级', '文本-点击空白处关闭'), '面具升级弹窗未被点空白关闭'
    assert fixture_controller.click_hit_area(
        '差分宇宙-信标已部署', '文本-点击空白处关闭'), '信标已部署弹窗未被点空白关闭'
    assert fixture_controller.phase_idx == 3, (
        f'应推进到选择下一站帧:phase_idx={fixture_controller.phase_idx}')
    assert result.success, f'弹窗链走完应成功:status={result.status!r}'
    assert result.status == DivUniEnterDoor.STATUS_AT_NEXT_STATION, (
        f'收场状态应为「已到选择下一站页」:status={result.status!r}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_repress_three_times_then_fail(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """按了交互键画面没变(对局探索 + F 提示两样同时在):重按,按满 3 次
    失败「按了 3 次随意门没反应」。"""
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    op = _WatchedDivUniEnterDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'按满 3 次没反应应失败:status={result.status!r}'
    assert '按了 3 次随意门没反应' in (result.status or ''), (
        f'失败状态应写明重按次数:status={result.status!r}')
    interact_key = test_context.game_config.key_interact
    assert fixture_controller.recorded_btn_taps == [interact_key] * DivUniEnterDoor.MAX_REPRESS, (
        f'应恰好按 {DivUniEnterDoor.MAX_REPRESS} 次交互键:{fixture_controller.recorded_btn_taps}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_chain_through_card_page_selects_card(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """链上多一页「选择站点卡」(实机验证后修改 R3):面具升级点空白 →
    愿力满盈子 op 选奇迹 → 站点卡页整片网格现找第 1 张点确定 →
    信标已部署点空白 → 选择下一站成功收场。"""
    frames = [_EXPLORE_DOOR_HINT, _MASK_UPGRADE, _MIRACLE_UNSELECTED,
              _MIRACLE_SELECTED, _CARD_PAGE, _BEACON, _NEXT_STATION]
    _require_screens(test_context, frames)
    interact_key = test_context.game_config.key_interact
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT, 'exit': ('on_key', interact_key)},
        {'frame': _MASK_UPGRADE,
         'exit': ('on_click_in', '差分宇宙-面具升级', '文本-点击空白处关闭')},
        {'frame': _MIRACLE_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '奇迹-1')},
        {'frame': _MIRACLE_SELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '按钮-确认')},
        # 点卡的点击是现找的、落卡框而非「确定」,不应推进;点确定才推进
        {'frame': _CARD_PAGE,
         'exit': ('on_click_in', '差分宇宙-选择站点卡', '按钮-确定')},
        {'frame': _BEACON,
         'exit': ('on_click_in', '差分宇宙-信标已部署', '文本-点击空白处关闭')},
        {'frame': _NEXT_STATION},
    ])
    op = _WatchedDivUniEnterDoor(test_context, card_slot=1)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert result.success, f'带选卡链应走到收场:status={result.status!r}'
    assert result.status == DivUniEnterDoor.STATUS_AT_NEXT_STATION, (
        f'收场状态应为「已到选择下一站页」:status={result.status!r}')
    assert fixture_controller.click_hit_area('差分宇宙-选择站点卡', '区域-卡片网格'), (
        '站点卡应点在卡片网格里(第 1 张卡的现找中心)')
    assert fixture_controller.click_hit_area('差分宇宙-选择站点卡', '按钮-确定'), (
        '选卡后的「确定」未点')
    assert fixture_controller.click_hit_area('差分宇宙-面具升级', '文本-点击空白处关闭'), (
        '面具升级弹窗未被点空白关闭')
    assert fixture_controller.click_hit_area('差分宇宙-信标已部署', '文本-点击空白处关闭'), (
        '信标已部署弹窗未被点空白关闭')
    assert fixture_controller.recorded_btn_taps == [interact_key], (
        f'应恰好按一次交互键:{fixture_controller.recorded_btn_taps}')
    assert fixture_controller.phase_idx == 6, (
        f'应推进到选择下一站帧:phase_idx={fixture_controller.phase_idx}')
    assert op._watchdog_round_count <= _WatchedDivUniEnterDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_card_slot_beyond_found_cards_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """要第 15 张、页上现找只有 13 张(实机验证后修改 R3):失败并写明
    「只找到 13 张」,不点确定。"""
    frames = [_EXPLORE_DOOR_HINT, _MASK_UPGRADE, _MIRACLE_UNSELECTED,
              _MIRACLE_SELECTED, _CARD_PAGE]
    _require_screens(test_context, frames)
    interact_key = test_context.game_config.key_interact
    fixture_controller.set_phases([
        {'frame': _EXPLORE_DOOR_HINT, 'exit': ('on_key', interact_key)},
        {'frame': _MASK_UPGRADE,
         'exit': ('on_click_in', '差分宇宙-面具升级', '文本-点击空白处关闭')},
        {'frame': _MIRACLE_UNSELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '奇迹-1')},
        {'frame': _MIRACLE_SELECTED,
         'exit': ('on_click_in', '差分宇宙-愿力满盈', '按钮-确认')},
        {'frame': _CARD_PAGE},
    ])
    op = _WatchedDivUniEnterDoor(test_context, card_slot=15)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'张数不够应失败:status={result.status!r}'
    assert '站点卡只找到 13 张' in (result.status or ''), (
        f'失败状态应写明只找到几张:status={result.status!r}')
    assert '第 15 张' in (result.status or ''), (
        f'失败状态应写明要的是第几张:status={result.status!r}')
    assert not fixture_controller.click_hit_area('差分宇宙-选择站点卡', '按钮-确定'), (
        '没有第 15 张不应点确定')
    assert op._watchdog_round_count <= _WatchedDivUniEnterDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def test_text_only_door_hint_passes_start(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """键帽模板认不出(后面是深色景物)、但「文本-交互对象」读到「随意门」
    (实机验证后修改 S3):算在门前,起点判定通过、交互键按了出去。"""
    from sr_od.application.div_uni.operations.run import div_uni_enter_door as mod

    monkeypatch.setattr(mod, 'read_area_text', lambda ctx, screen, s, a: '随意门')
    _require_screens(test_context, [_EXPLORE_NO_HINT])
    fixture_controller.set_phases([{'frame': _EXPLORE_NO_HINT}])
    op = _WatchedDivUniEnterDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    # 起点判定过了:交互键按出去、后续没有弹窗链到封顶失败;失败状态里
    # 不应有任何「不在门前 / 不是随意门」字样
    interact_key = test_context.game_config.key_interact
    assert fixture_controller.recorded_btn_taps == [interact_key], (
        f'文字读到随意门应算在门前、交互键按出去:{fixture_controller.recorded_btn_taps}')
    assert '不在随意门前' not in (result.status or ''), (
        f'不应判不在门前:status={result.status!r}')
    assert '不是随意门' not in (result.status or ''), (
        f'不应判提示不是随意门:status={result.status!r}')
    assert not result.success, f'无弹窗链应有界失败:status={result.status!r}'
    assert op._watchdog_round_count <= _WatchedDivUniEnterDoor.watchdog_max_rounds, (
        '轮次应被封顶拦住,而不是烧到看门狗')


def _install_fixture_frames(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    frames: dict[str, str],
) -> None:
    """让 ``load_screen`` 能按 state 名读 fixtures/div_uni 下的第六轮整帧。"""
    from pathlib import Path

    from one_dragon.utils import cv2_utils

    real_load = test_context.load_screen
    base = Path(__file__).resolve().parent
    fixtures_dir: Path | None = None
    for _ in range(8):
        cand = base / 'fixtures' / 'div_uni'
        if cand.is_dir():
            fixtures_dir = cand
            break
        base = base.parent
    if fixtures_dir is None:
        pytest.skip('未找到 fixtures/div_uni 目录')

    def fake_load(screen_name: str, state: str):
        if state in frames:
            path = fixtures_dir / frames[state]
            if not path.exists():
                pytest.skip(f'fixture 缺失:fixtures/div_uni/{frames[state]}')
            return cv2_utils.read_image(str(path))
        return real_load(screen_name, state)

    monkeypatch.setattr(test_context, 'load_screen', fake_load)


def test_event_prompt_at_door_fails_without_pressing(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """事件站的门在事件做完以前提示是「事件」(fixtures 实机帧,实机验证后
    修改 S6):起点判定失败、状态带「事件」与「不是随意门」,交互键零动作
    (照旧键帽判定会把 F 按到事件上)。"""
    _install_fixture_frames(
        test_context, monkeypatch,
        {'事件站门前': 'door-event-asleep-prompt.webp'})
    fixture_controller.set_phases([{'frame': ('差分宇宙-探索', '事件站门前')}])
    op = _WatchedDivUniEnterDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'门前是「事件」应失败:status={result.status!r}'
    assert '事件' in (result.status or ''), (
        f'失败状态应带上读到的提示文字:status={result.status!r}')
    assert '不是随意门' in (result.status or ''), (
        f'失败状态应写明不是随意门:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'门没醒不应按交互键:{fixture_controller.recorded_btn_taps}')


def test_keycap_without_text_retries_then_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """键帽在但「文本-交互对象」没读到字(识别偶发,实机验证后修改 S6):
    不按键,用节点重试预算再看几轮,用完失败、状态写明文字没读到。"""
    from sr_od.application.div_uni.operations.run import div_uni_enter_door as mod

    monkeypatch.setattr(mod, 'read_area_text', lambda ctx, screen, s, a: '')
    _require_screens(test_context, [_EXPLORE_DOOR_HINT])
    fixture_controller.set_phases([{'frame': _EXPLORE_DOOR_HINT}])
    op = _WatchedDivUniEnterDoor(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_execute(test_context, op)

    assert not result.success, f'文字一直没读到应失败:status={result.status!r}'
    assert '随意门文字未读到' in (result.status or ''), (
        f'失败状态应写明文字没读到:status={result.status!r}')
    assert fixture_controller.recorded_btn_taps == [], (
        f'没确认是随意门前不应按交互键:{fixture_controller.recorded_btn_taps}')
