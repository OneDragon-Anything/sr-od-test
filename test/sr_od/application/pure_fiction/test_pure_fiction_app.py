"""PureFictionApp 进编队节点的两种布局接线测试(任务 5.16)。

实机 2026-12-09:三星通关后选关屏右侧多出「星启模式」面板,三面旗标(连同纸鹤)
整体左移出「虚构叙事-选关」原建档区域(reports/review-batch-6.md 3.2)。修法 = 先
探测通关后布局独有锚「文本-星启模式」(即通关后屏 id_mark)在场与否,再取对应
画面档的「纸鹤-关卡01」——不能用画面匹配认画面(两档 id_mark 在通关后帧同帧全
命中,get_match_screen_name 按画面档加载顺序取先者,落点不确定)。

锁三件事(存档帧真识别,不 mock 识别链):
1. 通关后布局帧:点通关后屏的纸鹤区域(中心 (685,585)),不点原画面同位区域
   (中心 (890,630) 在通关后布局是空档,点空 → 重试耗尽失败);重入后到编队屏
   (until 双锚在编队帧全命中)成功;
2. 未通关布局帧:照旧点「虚构叙事-选关」的纸鹤区域(行为不回归);
3. 已在编队屏:直接短路成功,零点击。

存档帧:screens/虚构叙事-选关-通关后/三星通关后.webp、screens/虚构叙事-选关/默认.webp、
screens/虚构叙事-编队/常规态.webp,缺失跳过。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import fast_sleep

from sr_od.application.pure_fiction.pure_fiction_app import PureFictionApp
from sr_od.application.sr_application import SrApplication

_CLEARED_FRAME = ('虚构叙事-选关-通关后', '三星通关后')
_NORMAL_FRAME = ('虚构叙事-选关', '默认')
_TEAM_FRAME = ('虚构叙事-编队', '常规态')


class _DirectPureFictionApp(PureFictionApp):
    """绕过游戏窗口前置与实例配置的 PureFictionApp(只调节点方法,不 execute)。

    跳过 PureFictionApp.__init__(其会按实例建 PureFictionConfig,测试不写配置文件),
    被测节点只用 last_screenshot / controller,不触 config。
    """

    def __init__(self, ctx) -> None:
        SrApplication.__init__(
            self, ctx, 'pure_fiction', op_name='虚构叙事',
            need_check_game_win=False, run_record=None,
        )


def _require_frames(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _click_center_of(test_context: SrTestContext, screen_name: str, area_name: str) -> tuple[int, int]:
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'{screen_name}.{area_name} 未建档'
    rect = area.pc_rect
    return (rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2


def _run_node_to_success(
    test_context: SrTestContext,
    app: PureFictionApp,
    select_frame: tuple[str, str],
) -> object:
    """按生产轮次语义重入进编队节点:选中帧上点击,切编队帧后重入(until 双锚
    验证)直至成功;超预算(看门狗等价)断言失败。"""
    app.last_screenshot = test_context.load_screen(*select_frame)
    result = None
    with fast_sleep(app):
        for _ in range(12):
            result = app.enter_team_screen()
            if result.is_success:
                return result
            app.last_screenshot = test_context.load_screen(*_TEAM_FRAME)
    raise AssertionError(f'进编队节点未在预算内成功:{result.status!r}')


@pytest.mark.parametrize(
    'select_frame,crane_screen',
    [
        (_CLEARED_FRAME, '虚构叙事-选关-通关后'),
        (_NORMAL_FRAME, '虚构叙事-选关'),
    ],
    ids=['通关后布局', '未通关布局'],
)
def test_enter_team_clicks_layout_own_crane(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    select_frame: tuple[str, str],
    crane_screen: str,
) -> None:
    """按布局点对应画面的纸鹤:通关后帧点通关后屏区域(变异检查:固定用原画面
    区域时通关后用例变红),未通关帧照旧点原画面区域;两帧都不点另一布局的同位区域。"""
    _require_frames(test_context, [select_frame, _TEAM_FRAME])
    app = _DirectPureFictionApp(test_context)
    clicks: list = []
    monkeypatch.setattr(
        test_context.controller, 'click',
        lambda point, press_time=0.1, pc_alt=False, gamepad_key=None:
        clicks.append((point.x, point.y)) or True)

    result = _run_node_to_success(test_context, app, select_frame)

    assert result.is_success, f'应推进到编队屏成功:{result.status!r}'
    expected = _click_center_of(test_context, crane_screen, '纸鹤-关卡01')
    assert clicks == [expected], (
        f'应恰好点一次 {crane_screen} 的纸鹤中心 {expected}:{clicks}')
    other_screens = {'虚构叙事-选关', '虚构叙事-选关-通关后'} - {crane_screen}
    for other in other_screens:
        other_center = _click_center_of(test_context, other, '纸鹤-关卡01')
        assert all(
            abs(cx - other_center[0]) > 1 or abs(cy - other_center[1]) > 1
            for cx, cy in clicks
        ), f'不该点另一布局画面 {other} 的同位区域 {other_center}:{clicks}'


def test_enter_team_short_circuit_on_team_screen(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """已在编队屏(双锚在场):节点直接成功,零点击(挑战组合 op 前置短路)。"""
    _require_frames(test_context, [_TEAM_FRAME])
    app = _DirectPureFictionApp(test_context)
    clicks: list = []
    monkeypatch.setattr(
        test_context.controller, 'click',
        lambda point, press_time=0.1, pc_alt=False, gamepad_key=None:
        clicks.append((point.x, point.y)) or True)
    app.last_screenshot = test_context.load_screen(*_TEAM_FRAME)

    with fast_sleep(app):
        result = app.enter_team_screen()

    assert result.is_success, f'编队屏应短路成功:{result.status!r}'
    assert clicks == [], f'编队屏短路不应有点击:{clicks}'
