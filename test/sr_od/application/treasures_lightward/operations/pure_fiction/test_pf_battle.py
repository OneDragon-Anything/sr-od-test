"""TlPfBattleOp 收尾的「快速通关」弹窗处理刻画测试 + 节点战斗循环对「新纪录」版
结算页的识别锁。

实机:首次三星通关后,「快速通关」弹窗在操作单元返回成功约 4 秒后才出现,
没人处理。现在:回到选关屏后守候约 10 秒,
弹窗出现 → 点「确认」(到达证据 = 获得物品页「点击空白处关闭」)→ 点空白关获得物品页
(到达证据 = 选关屏 PF_TITLE)→ 成功;守候期满没弹照旧成功;两处点击各有 6 次连点上限,
到上限转失败并写明等的是哪条证据。

直接驱动收尾节点(_click_back / _watch_quick_pass,模拟框架每轮先截图再从函数第一行
重入);不连真游戏,帧用实机存档(screens/虚构叙事-快速通关/),缺失跳过。
结算画面帧实机未留档,「返回虚构叙事」按钮路径不在本文件锁定范围(既有全绿覆盖不涉它)。
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from test import conftest as test_conftest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController, fast_sleep

from one_dragon.base.operation.operation_round_result import (
    OperationRoundResult,
    OperationRoundResultEnum,
)
from one_dragon.utils import cv2_utils
from sr_od.application.treasures_lightward.operations.pure_fiction.battle import (
    TlPfBattleOp,
)

if TYPE_CHECKING:
    from cv2.typing import MatLike

_POPUP_FRAME = ('虚构叙事-快速通关', '弹窗')
_GIFT_FRAME = ('虚构叙事-快速通关', '获得物品页')
_SELECT_FRAME = ('虚构叙事-选关', '默认')
_QUICK_SCREEN = '虚构叙事-快速通关'
_SELECT_SCREEN = '逐光捡金'
_CONFIRM_AREA = '按钮-确认'
_BLANK_AREA = '区域-获得物品空白'
_CLICK_LIMIT = 6  #: 设计定的连点上限,故意写死(常量被改松时用例要红)

#: 「新纪录」版结算页帧的剧本槽位名(见 test_battle_loop_recognizes_new_record_settlement)
_NEW_RECORD_FRAME = (_SELECT_SCREEN, '结算-新纪录')
#: 该帧存档(测试目录,非 screens/ 归档库:这张帧不被任何画面精准命中,进不了
#: id_mark 全扫的 screens/,惯例同 normal_world_battle_fail.png 放测试目录)
_NEW_RECORD_IMG = (Path('test') / 'sr_od' / 'application' / 'treasures_lightward'
                   / 'operations' / 'pure_fiction' / 'frames'
                   / 'pf_final_result_new_record.webp')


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


def _refresh_frame(op: TlPfBattleOp) -> None:
    """手动驱动节点前刷新 last_screenshot(框架 execute 循环每轮开头做的事)。"""
    op.last_screenshot_time, op.last_screenshot = op.ctx.controller.screenshot()


def _drive(op: TlPfBattleOp, node, max_rounds: int = 24) -> list[OperationRoundResult]:
    """手动驱动一个节点:每轮刷新帧后从函数第一行重入,到 SUCCESS/FAIL 停。"""
    results: list[OperationRoundResult] = []
    with fast_sleep(op):
        for _ in range(max_rounds):
            _refresh_frame(op)
            r = node()
            results.append(r)
            if r.result in (OperationRoundResultEnum.SUCCESS, OperationRoundResultEnum.FAIL):
                break
    return results


def _clicks_in(ctrl: FixtureController, screen_name: str, area_name: str) -> int:
    """记录过的点击里,落在指定 area 内的次数。"""
    rect = ctrl.ctx.screen_loader.get_area(screen_name, area_name).pc_rect
    return sum(
        1 for p in ctrl.recorded_clicks
        if rect.x1 <= p.x <= rect.x2 and rect.y1 <= p.y <= rect.y2
    )


def test_quick_pass_popup_handled_then_success(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """锁「回到选关屏 → 弹窗出现 → 点确认 → 关获得物品 → 回选关屏」:
    守候中弹窗出现就点一次「确认」、点一次空白关获得物品页,然后成功;
    两处点击各恰好一次,且都落在建档区域里。变异检查:去掉守候与处理,本用例变红。"""
    _require_screens(test_context, [_SELECT_FRAME, _POPUP_FRAME, _GIFT_FRAME])
    fixture_controller.set_phases([
        # 回到选关屏:守候第 2 轮时弹窗出现
        {'frame': _SELECT_FRAME, 'exit': ('on_polls', 2)},
        {'frame': _POPUP_FRAME,
         'exit': ('on_click_in', _QUICK_SCREEN, _CONFIRM_AREA)},
        {'frame': _GIFT_FRAME,
         'exit': ('on_click_in', _QUICK_SCREEN, _BLANK_AREA)},
        {'frame': _SELECT_FRAME},
    ])
    op = TlPfBattleOp(test_context)
    results = _drive(op, op._watch_quick_pass)

    assert results and results[-1].result == OperationRoundResultEnum.SUCCESS, (
        f'弹窗处理完应成功:{[r.status for r in results]}')
    assert '快速通关弹窗已处理' in (results[-1].status or ''), (
        f'成功状态应写明弹窗已处理:{results[-1].status!r}')
    assert _clicks_in(fixture_controller, _QUICK_SCREEN, _CONFIRM_AREA) == 1, (
        f'应恰好点一次「确认」:{fixture_controller.recorded_clicks}')
    assert _clicks_in(fixture_controller, _QUICK_SCREEN, _BLANK_AREA) == 1, (
        f'应恰好点一次空白关获得物品页:{fixture_controller.recorded_clicks}')
    assert len(fixture_controller.recorded_clicks) == 2, (
        f'全程应只有这两次点击:{fixture_controller.recorded_clicks}')
    statuses = [r.status or '' for r in results]
    assert any('守候快速通关弹窗' in s for s in statuses), (
        f'弹窗出现前应先守候:{statuses}')
    assert any('点快速通关确认' in s for s in statuses), f'应点确认:{statuses}'
    assert any('点空白关获得物品页' in s for s in statuses), f'应关获得物品页:{statuses}'


def test_no_popup_success_after_watch(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """锁「等够了没弹窗 → 照旧成功」:守候期满(每轮 1 秒 × 10 轮)无弹窗,
    成功且零点击。"""
    _require_screens(test_context, [_SELECT_FRAME])
    fixture_controller.set_phases([{'frame': _SELECT_FRAME}])
    op = TlPfBattleOp(test_context)
    results = _drive(op, op._watch_quick_pass)

    assert results[-1].result == OperationRoundResultEnum.SUCCESS, (
        f'守候期满无弹窗应成功:{[r.status for r in results]}')
    assert '无快速通关弹窗' in (results[-1].status or ''), (
        f'成功状态应写明没弹:{results[-1].status!r}')
    assert len(results) - 1 == 10, (
        f'应守候满 10 轮才收尾(实际 {len(results) - 1} 轮):{[r.status for r in results]}')
    assert fixture_controller.recorded_clicks == [], (
        f'没弹窗不应有任何点击:{fixture_controller.recorded_clicks}')


def test_confirm_click_capped(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """「确认」点不生效(获得物品页一直不出现):点满上限转失败、不再多点,
    失败消息写明等的是哪条证据。"""
    _require_screens(test_context, [_POPUP_FRAME])
    fixture_controller.set_phases([{'frame': _POPUP_FRAME}])
    op = TlPfBattleOp(test_context)
    results = _drive(op, op._watch_quick_pass)

    assert results[-1].result == OperationRoundResultEnum.FAIL, (
        f'确认一直不生效应转失败:{[r.status for r in results]}')
    assert f'点了 {_CLICK_LIMIT} 次' in (results[-1].status or ''), (
        f'失败消息应写明点了什么、等的是什么:{results[-1].status!r}')
    assert _clicks_in(fixture_controller, _QUICK_SCREEN, _CONFIRM_AREA) == _CLICK_LIMIT, (
        f'应点满上限即停:{fixture_controller.recorded_clicks}')


def test_blank_click_capped(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """空白点击不生效(获得物品页关不掉):点满上限转失败、不再多点。"""
    _require_screens(test_context, [_GIFT_FRAME])
    fixture_controller.set_phases([{'frame': _GIFT_FRAME}])
    op = TlPfBattleOp(test_context)
    results = _drive(op, op._watch_quick_pass)

    assert results[-1].result == OperationRoundResultEnum.FAIL, (
        f'获得物品页关不掉应转失败:{[r.status for r in results]}')
    assert f'点了 {_CLICK_LIMIT} 次' in (results[-1].status or ''), (
        f'失败消息应写明点了什么、等的是什么:{results[-1].status!r}')
    assert _clicks_in(fixture_controller, _QUICK_SCREEN, _BLANK_AREA) == _CLICK_LIMIT, (
        f'应点满上限即停:{fixture_controller.recorded_clicks}')


def test_click_back_handles_popup_before_arriving(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """弹窗在结算画面就弹出时(实机未见、防御分支):「返回虚构叙事」节点先点确认,
    到达选关屏后照常成功。"""
    _require_screens(test_context, [_POPUP_FRAME, _SELECT_FRAME])
    fixture_controller.set_phases([
        {'frame': _POPUP_FRAME,
         'exit': ('on_click_in', _QUICK_SCREEN, _CONFIRM_AREA)},
        {'frame': _SELECT_FRAME},
    ])
    op = TlPfBattleOp(test_context)
    results = _drive(op, op._click_back)

    assert results[-1].result == OperationRoundResultEnum.SUCCESS, (
        f'点完确认应到达选关屏成功:{[r.status for r in results]}')
    assert _clicks_in(fixture_controller, _QUICK_SCREEN, _CONFIRM_AREA) == 1, (
        f'应恰好点一次「确认」:{fixture_controller.recorded_clicks}')
    assert _clicks_in(fixture_controller, _QUICK_SCREEN, _BLANK_AREA) == 0, (
        f'获得物品页未出现不应点空白:{fixture_controller.recorded_clicks}')


def test_battle_loop_recognizes_new_record_settlement(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """锁「带「新纪录！」标记的虚构叙事结算页认得出打完」:这一版结算页的「挑战成功」
    下移到关卡名行下面(旧行位置装的是关卡名「虚事成理其一」),PF_AFTER_BATTLE_SUCCESS_2
    盖住新位置后,节点战斗循环一轮即成功、状态写「挑战完成」、零点击;
    「战斗失败」判定区在同一页不命中(命中会转失败,断言成功即含此意)。
    变异检查:SUCCESS_2 退回旧矩形(盖关卡名行)时本用例红(整轮空等不到成功)。

    帧来源:实机存证(虚构叙事关卡结算页、积分 80000 带「新纪录！」标记的版式);
    它不被任何画面精准命中,进不了 screens/ 归档库(id_mark 全扫要求自家锚全命中),
    按识别类测试惯例存测试目录 frames/ 下。建档出处:
    assets/game_data/screen_info/treasures_light.yml 的 PF_AFTER_BATTLE_SUCCESS_2。"""
    test_repo = Path(test_conftest.__file__).resolve().parent.parent
    img_path = test_repo / _NEW_RECORD_IMG
    if not img_path.exists():
        pytest.skip(f'结算帧缺失:{_NEW_RECORD_IMG}')
    img = cv2_utils.read_image(str(img_path))
    assert img is not None, f'读图失败:{_NEW_RECORD_IMG}'
    real_load_screen = test_context.load_screen

    def _load_with_new_record(screen_name: str, state: str) -> MatLike:
        if (screen_name, state) == _NEW_RECORD_FRAME:
            return img
        return real_load_screen(screen_name, state)

    monkeypatch.setattr(test_context, 'load_screen', _load_with_new_record)
    fixture_controller.set_phases([{'frame': _NEW_RECORD_FRAME}])
    op = TlPfBattleOp(test_context)
    results = _drive(op, op._battle_loop)

    assert results and results[-1].result == OperationRoundResultEnum.SUCCESS, (
        f'新纪录版结算页应认出打完(先查 treasures_light.yml 里 '
        f'PF_AFTER_BATTLE_SUCCESS_2 的矩形是否还盖着旧位置):{[r.status for r in results]}')
    assert TlPfBattleOp.STATUS_DONE in (results[-1].status or ''), (
        f'成功状态应写「挑战完成」:{results[-1].status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'结算判定轮不应有任何点击:{fixture_controller.recorded_clicks}')
