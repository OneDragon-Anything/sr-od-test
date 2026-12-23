"""QuickExtractOrnament 流程与纯函数测试(fixture 剧本 + 真实归档帧,不连真游戏)。

锁设计约定(出处:src/sr_od/application/trailblaze_power/quick_extract_ornament.py
的节点图与 docstring;帧素材 = 测试仓 screens/指南-生存索引*/ 的实机归档帧):

- 提取两轮的全程:每轮点一次「提取」(点在对应世界行的「提取」上)、核对通过
  才点一次「确认」、出结果记账一次、点一次「关闭」、数量减 1 才进下一轮;
  刷满后窗口关掉,状态「提取完成」,回调调了两次;
- 世界在列表第二屏:拖动列表以后找到,再走完一轮;
- 拖到底也没有这个世界:一次「提取」都不点,窗口关掉,状态「窗口里没有这个世界」
  (世界列表识别用桩按实拍标定的 15 屏先后喂;指南数据里也没有的名字拖到底才报,
  世界列表读不出按失败);
- 确认弹窗的次数不是 1 / 问的不是这个世界:都点「取消」不点「确认」,按对应状态失败;
- 窗口数量是 0:不点「提取」,状态「深度沉浸器不够」,窗口关掉;
- 提取前 12、提取后 10:按「消耗和预期不符」失败,回调只调了一次;
- 「结算遗器设置」弹窗开着:什么都不点,按「结算遗器设置弹窗开着」失败。
- 「提取次数」后面带杂字按读不出处理(点「确认」前守门不猜数);真实帧的
  「提取次数1」照常读出,次数不是 1、世界名对不上不点「确认」。

导航三步桩成假实现(桩在 open_ornament_quick_extract 模块的命名空间上);
横幅/窗口标题/确认弹窗结构/结果画面判定、确认弹窗文本(次数、问句)、
世界列表行识别走真实识别。窗口右上数量读数按用例各自治息:
数量递减的判定链用桩喂序列(实拍只有 12/12、11/12 两档,造不出第三档),
其余用例用真实读数。「点提取」是 mouse_move + 无坐标 click,fixture 记不到,
用 mouse_move 记录桩断言落点、剧本按截图轮数(on_polls)推进画面;
「结算遗器设置弹窗」与「别的世界弹窗」没有实拍帧,读数同样用桩喂。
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

import sr_od.interastral_peace_guide.open_ornament_quick_extract as open_op_module
from one_dragon.base.geometry.point import Point
from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.trailblaze_power.quick_extract_ornament import (
    QuickExtractOrnament,
    find_world_extract_point,
)

SCREEN = '指南-生存索引'
SCREEN_WINDOW = '指南-生存索引-快速提取弹窗'
SCREEN_CONFIRM = '指南-生存索引-快速提取确认弹窗'
SCREEN_RESULT = '指南-生存索引-快速提取结果'
SCREEN_SETTLEMENT = '指南-生存索引-结算遗器设置弹窗'

FRAME_ORNAMENT = (SCREEN, '三格-饰品提取')
FRAME_WINDOW_TOP = (SCREEN_WINDOW, '页顶')
FRAME_WINDOW_SCROLLED = (SCREEN_WINDOW, '拖过一下')
FRAME_WINDOW_BOTTOM = (SCREEN_WINDOW, '拖到底-坚城不倒')
FRAME_CONFIRM = (SCREEN_CONFIRM, '弹窗')
FRAME_RESULT = (SCREEN_RESULT, '结果')
FRAME_SETTLEMENT = (SCREEN_SETTLEMENT, '弹窗')

#: 实机标定的窗口列表 15 屏(从顶到底,每屏 (世界名, 名字上沿 y);出处:标定报告 §2.2 的逐屏表,
#: 只露半截读不出的名字不收)。识别结果用桩按这个先后喂,前 14 屏没有「坚城不倒」、第 15 屏有
CALIBRATED_SCREENS: list[list[tuple[str, int]]] = [
    [('戏剧中人', 453), ('虫虫来袭', 574), ('鎏金追忆', 696)],
    [('虫虫来袭', 471), ('鎏金追忆', 594), ('西风丛中', 714)],
    [('鎏金追忆', 490), ('西风丛中', 614), ('月下朱殷', 738)],
    [('西风丛中', 511), ('月下朱殷', 635), ('纷争不休', 758)],
    [('西风丛中', 410), ('月下朱殷', 533), ('纷争不休', 652), ('蠹役饥肠', 777)],
    [('月下朱殷', 402), ('纷争不休', 521), ('蠹役饥肠', 645), ('永恒笑剧', 768)],
    [('纷争不休', 425), ('蠹役饥肠', 546), ('永恒笑剧', 670), ('伴你入眠', 792)],
    [('蠹役饥肠', 443), ('永恒笑剧', 564), ('伴你入眠', 687)],
    [('永恒笑剧', 461), ('伴你入眠', 581), ('天剑如雨', 706)],
    [('伴你入眠', 478), ('天剑如雨', 600), ('孽果盘生', 722)],
    [('天剑如雨', 498), ('孽果盘生', 621), ('百年冻土', 746)],
    [('天剑如雨', 402), ('孽果盘生', 521), ('百年冻土', 646), ('温柔话语', 769)],
    [('孽果盘生', 418), ('百年冻土', 542), ('温柔话语', 664), ('浴火钢心', 785)],
    [('百年冻土', 438), ('温柔话语', 563), ('浴火钢心', 684)],
    [('温柔话语', 500), ('浴火钢心', 621), ('坚城不倒', 745)],
]


def _calibrated_items(worlds: list[tuple[str, int]]) -> list[OcrMatchResult]:
    """按标定的一屏造世界列表识别结果:每个世界一条名字,同一行右边一条「提取」。"""
    items: list[OcrMatchResult] = []
    for name, y in worlds:
        items.append(OcrMatchResult(1.0, 626, y, 99, 30, data=name))
        items.append(OcrMatchResult(1.0, 1368, y, 53, 32, data='提取'))
    return items


def _stub_world_list_reads(test_context: SrTestContext,
                           monkeypatch: pytest.MonkeyPatch,
                           screens: list[list[tuple[str, int]]]) -> None:
    """把「世界列表」区域的识别桩成按实拍先后喂的屏幕序列(耗尽后停在最后一屏);
    其他区域照走真实识别。"""
    area = test_context.screen_loader.get_area(SCREEN_WINDOW, '世界列表')
    target = (area.rect.x1, area.rect.y1, area.rect.x2, area.rect.y2)
    real_get = test_context.ocr_service.get_ocr_result_list
    seq = [_calibrated_items(worlds) for worlds in screens]

    def _fake(image, rect=None, **kwargs):
        if rect is not None and (rect.x1, rect.y1, rect.x2, rect.y2) == target:
            return list(seq.pop(0) if len(seq) > 1 else seq[0])
        return real_get(image, rect=rect, **kwargs)

    monkeypatch.setattr(test_context.ocr_service, 'get_ocr_result_list', _fake)

STATUS_FINISHED = QuickExtractOrnament.STATUS_FINISHED
STATUS_DEEP_SHORT = QuickExtractOrnament.STATUS_DEEP_SHORT
STATUS_WORLD_NOT_LISTED = QuickExtractOrnament.STATUS_WORLD_NOT_LISTED


class _Recorder:
    """记录子操作单元的调用顺序。"""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        recorder = self

        class FakeOpen:
            def __init__(self, ctx) -> None:
                recorder.calls.append('open')

            def execute(self) -> OperationResult:
                return OperationResult(success=True)

        class FakeTab:
            def __init__(self, ctx, tab) -> None:
                recorder.calls.append('tab')

            def execute(self) -> OperationResult:
                return OperationResult(success=True)

        class FakeCategory:
            def __init__(self, ctx, target) -> None:
                recorder.calls.append('category')

            def execute(self) -> OperationResult:
                return OperationResult(success=True)

        monkeypatch.setattr(open_op_module, 'GuideOpen', FakeOpen)
        monkeypatch.setattr(open_op_module, 'GuideChooseTab', FakeTab)
        monkeypatch.setattr(open_op_module, 'GuideChooseCategory', FakeCategory)


class _WatchedExtract(WatchdogOperationMixin, QuickExtractOrnament):
    """带看门狗 + 关闭游戏窗口前置(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx, world: str, max_times: int,
                 on_extract_success=None) -> None:
        QuickExtractOrnament.__init__(self, ctx, world, max_times, on_extract_success)
        self.need_check_game_win = False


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


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _in_rect(pos, rect: list[int]) -> bool:
    return rect[0] <= pos.x <= rect[2] and rect[1] <= pos.y <= rect[3]


def _area_rect(test_context: SrTestContext, screen_name: str, area_name: str) -> list[int]:
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'画面档缺失区域:{screen_name}.{area_name}'
    return [area.rect.x1, area.rect.y1, area.rect.x2, area.rect.y2]


def _stub_window_counts(monkeypatch: pytest.MonkeyPatch,
                        readings: list[tuple[int, int | None]]) -> None:
    """把窗口右上数量读数桩成按序吐出的序列;耗尽后停在最后一个。"""
    seq = list(readings)

    def _fake(self) -> tuple[int, int | None]:
        return seq.pop(0) if len(seq) > 1 else seq[0]

    monkeypatch.setattr(QuickExtractOrnament, '_read_window_count', _fake)


def _stub_confirm_popup(monkeypatch: pytest.MonkeyPatch,
                        times: int, world: str) -> None:
    """把确认弹窗读数桩成固定值(实拍只有戏剧中人、次数 1 一张)。"""
    monkeypatch.setattr(QuickExtractOrnament, '_read_confirm_popup',
                        lambda self, screen: (times, world))


def _spy_extract_moves(fixture_controller: FixtureController,
                       monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, int]]:
    """把 mouse_move 换成记录桩:每次 mouse_move 后紧跟一次提取点击,记坐标元组。"""
    moves: list[tuple[int, int]] = []
    orig_move = fixture_controller.mouse_move

    def _spy(pos) -> None:
        moves.append((int(pos.x), int(pos.y)))
        orig_move(pos)

    monkeypatch.setattr(fixture_controller, 'mouse_move', _spy, raising=False)
    return moves


def _world_extract_point(test_context: SrTestContext, frame: tuple[str, str],
                         world: str) -> Point | None:
    img = test_context.load_screen(*frame)
    area = test_context.screen_loader.get_area(SCREEN_WINDOW, '世界列表')
    items = test_context.ocr_service.get_ocr_result_list(img, rect=area.rect, crop_first=True)
    return find_world_extract_point(items, world)


def _clicks_in(fixture_controller: FixtureController, rect: list[int]) -> list[Point]:
    return [p for p in fixture_controller.recorded_clicks if _in_rect(p, rect)]


PHASE_OPEN = {'frame': FRAME_ORNAMENT, 'exit': ('on_click_in', SCREEN, '按钮-前往提取')}
PHASE_CONFIRM_OK = {'frame': FRAME_CONFIRM, 'exit': ('on_click_in', SCREEN_CONFIRM, '按钮-确认')}
PHASE_RESULT = {'frame': FRAME_RESULT, 'exit': ('on_click_in', SCREEN_RESULT, '按钮-关闭结果')}
PHASE_WINDOW_CLOSE = {'frame': FRAME_WINDOW_TOP,
                      'exit': ('on_click_in', SCREEN_WINDOW, '按钮-关闭快速提取弹窗')}
PHASE_CLOSED = {'frame': FRAME_ORNAMENT}


def test_extract_two_rounds_full_cycle(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """提取两轮的全程:每轮各点一次提取/确认/关闭,数量减 1 才进下一轮,
    刷满后窗口关掉,状态提取完成,times 是 2,回调调了两次。"""
    _require_screens(test_context, [FRAME_ORNAMENT, FRAME_WINDOW_TOP,
                                    FRAME_CONFIRM, FRAME_RESULT])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    # (够不够, 核对数量) × 2 轮 + 第三轮够不够;12 -> 11 -> 10
    _stub_window_counts(monkeypatch, [(12, 12), (11, 12), (11, 12), (10, 12), (10, 12)])
    rewards: list[tuple[int, int]] = []
    moves = _spy_extract_moves(fixture_controller, monkeypatch)
    fixture_controller.set_phases([
        PHASE_OPEN,
        # 回顶+找行+够不够+点提取共 6 次截图(含子 op 开窗后的 2 次),第 6 次后切到确认弹窗
        {'frame': FRAME_WINDOW_TOP, 'exit': ('on_polls', 6)},
        PHASE_CONFIRM_OK,
        PHASE_RESULT,
        {'frame': FRAME_WINDOW_TOP, 'exit': ('on_polls', 4)},
        PHASE_CONFIRM_OK,
        PHASE_RESULT,
        PHASE_WINDOW_CLOSE,
        PHASE_CLOSED,
    ])
    op = _WatchedExtract(test_context, '戏剧中人', 2,
                         lambda times, used: rewards.append((times, used)))
    result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_FINISHED, f'status={result.status!r}'
    assert result.data == {'times': 2, 'deep_left': 10}, f'data={result.data!r}'
    assert rewards == [(1, 1), (1, 1)], f'每出一个结果记一次账:{rewards}'
    point = _world_extract_point(test_context, FRAME_WINDOW_TOP, '戏剧中人')
    assert point is not None
    assert moves == [(point.x, point.y), (point.x, point.y)], f'每轮点一次提取,都点在戏剧中人行的提取上:{moves}'
    rect_confirm = _area_rect(test_context, SCREEN_CONFIRM, '按钮-确认')
    assert len(_clicks_in(fixture_controller, rect_confirm)) == 2, (
        f'确认每轮只点一次:{fixture_controller.recorded_clicks}')
    rect_close = _area_rect(test_context, SCREEN_RESULT, '按钮-关闭结果')
    assert len(_clicks_in(fixture_controller, rect_close)) == 2, (
        f'关闭每轮只点一次:{fixture_controller.recorded_clicks}')
    rect_cancel = _area_rect(test_context, SCREEN_CONFIRM, '按钮-取消')
    assert not _clicks_in(fixture_controller, rect_cancel), (
        f'核对通过不该点取消:{fixture_controller.recorded_clicks}')
    rect_x = _area_rect(test_context, SCREEN_WINDOW, '按钮-关闭快速提取弹窗')
    assert len(_clicks_in(fixture_controller, rect_x)) == 1, (
        f'收尾应把窗口关掉:{fixture_controller.recorded_clicks}')
    assert recorder.calls == ['open', 'tab', 'category'], f'子 op 导航三步:{recorder.calls}'


def test_world_found_at_list_end(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """排在最后一个的世界找得到:世界列表识别按实拍先后喂 15 屏(标定 §2.2 的表),
    前 14 屏没有它、第 15 屏有——拖 14 下才找到,再走完一轮提取,「提取」点在它那一行。"""
    _require_screens(test_context, [FRAME_ORNAMENT, FRAME_WINDOW_TOP,
                                    FRAME_CONFIRM, FRAME_RESULT])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    _stub_world_list_reads(test_context, monkeypatch, CALIBRATED_SCREENS)
    _stub_window_counts(monkeypatch, [(12, 12), (11, 12), (11, 12)])
    _stub_confirm_popup(monkeypatch, 1, '坚城不倒')
    rewards: list[tuple[int, int]] = []
    moves = _spy_extract_moves(fixture_controller, monkeypatch)
    fixture_controller.set_phases([
        PHASE_OPEN,
        # 窗口帧覆盖:开窗判定 1 + 读数 1 + 回顶 1 + 找行 15 轮 + 数量够 1 + 点提取 1,
        # 共 20 次截图后切确认弹窗
        {'frame': FRAME_WINDOW_TOP, 'exit': ('on_polls', 20)},
        PHASE_CONFIRM_OK,
        PHASE_RESULT,
        PHASE_WINDOW_CLOSE,
        PHASE_CLOSED,
    ])
    op = _WatchedExtract(test_context, '坚城不倒', 1,
                         lambda times, used: rewards.append((times, used)))
    with caplog.at_level(10):
        result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_FINISHED, f'status={result.status!r}'
    assert result.data == {'times': 1, 'deep_left': 11}, f'data={result.data!r}'
    assert rewards == [(1, 1)]
    assert op._scroll_count == 14, f'前 14 屏没有它,应拖 14 下才找到:实际 {op._scroll_count}'
    assert '窗口列表拖回顶部 8 下' in caplog.text, '回顶结束应有日志'
    assert '找 坚城不倒 往下拖第 14 下' in caplog.text, '每拖一下应有日志'
    assert '找到 坚城不倒' in caplog.text, '找到应有日志'
    last_row = CALIBRATED_SCREENS[-1]
    extract_point = Point(1368 + 53 // 2, last_row[-1][1] + 32 // 2)
    assert moves == [(extract_point.x, extract_point.y)], (
        f'提取应点在最后一屏坚城不倒行的提取上:{moves}')
    rect_confirm = _area_rect(test_context, SCREEN_CONFIRM, '按钮-确认')
    assert len(_clicks_in(fixture_controller, rect_confirm)) == 1
    rect_x = _area_rect(test_context, SCREEN_WINDOW, '按钮-关闭快速提取弹窗')
    assert len(_clicks_in(fixture_controller, rect_x)) == 1, (
        f'收尾应把窗口关掉:{fixture_controller.recorded_clicks}')


@pytest.mark.parametrize('world,stub_screens,expected_status', [
    ('测试世界', CALIBRATED_SCREENS, STATUS_WORLD_NOT_LISTED),
    ('戏剧中人', [[]], '世界列表读不出'),
])
def test_world_not_listed_never_extracts(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    world: str,
    stub_screens: list[list[tuple[str, int]]],
    expected_status: str,
) -> None:
    """拖到底也没有这个世界、世界列表读不出,两种输入跑同一剧本:
    前者传指南数据里也没有的名字,同一屏连读两轮文字一样才报「窗口里没有这个世界」;
    后者每轮一个字都没认出,按「世界列表读不出」失败。
    两种都不点「提取」「确认」「取消」,收尾把窗口关掉。"""
    _require_screens(test_context, [FRAME_ORNAMENT, FRAME_WINDOW_TOP])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    _stub_world_list_reads(test_context, monkeypatch, stub_screens)
    moves = _spy_extract_moves(fixture_controller, monkeypatch)
    # 拖动轮次与收尾关窗共用窗口帧:拖动不点击、不切帧,收尾点下关窗叉才切走
    fixture_controller.set_phases([
        PHASE_OPEN,
        PHASE_WINDOW_CLOSE,
        PHASE_CLOSED,
    ])
    op = _WatchedExtract(test_context, world, 1)
    with caplog.at_level(10):
        result = _run_execute(test_context, op)

    assert result.success == (expected_status == STATUS_WORLD_NOT_LISTED), (
        f'success={result.success},status={result.status!r}')
    assert result.status == expected_status, f'status={result.status!r}'
    if expected_status == STATUS_WORLD_NOT_LISTED:
        assert result.data == {'times': 0, 'deep_left': 12}, f'data={result.data!r}'
        assert '找 测试世界 往下拖第 15 下' in caplog.text, (
            '到底前每拖一下应有日志,最后一屏拖到底确认')
    assert moves == [], f'没这个世界不该点提取:{moves}'
    rect_confirm = _area_rect(test_context, SCREEN_CONFIRM, '按钮-确认')
    rect_cancel = _area_rect(test_context, SCREEN_CONFIRM, '按钮-取消')
    assert not _clicks_in(fixture_controller, rect_confirm)
    assert not _clicks_in(fixture_controller, rect_cancel)
    rect_x = _area_rect(test_context, SCREEN_WINDOW, '按钮-关闭快速提取弹窗')
    assert len(_clicks_in(fixture_controller, rect_x)) == 1, (
        f'收尾应把窗口关掉:{fixture_controller.recorded_clicks}')


@pytest.mark.parametrize('stub_times,stub_world,expected_status', [
    (3, '戏剧中人', '提取次数不是 1：3'),
    (1, '虫虫来袭', '确认弹窗的世界不对：虫虫来袭'),
])
def test_confirm_popup_rejected(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    stub_times: int,
    stub_world: str,
    expected_status: str,
) -> None:
    """确认弹窗不对:点「取消」不点「确认」,按对应状态失败,回调没调。"""
    _require_screens(test_context, [FRAME_ORNAMENT, FRAME_WINDOW_TOP, FRAME_CONFIRM])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    _stub_confirm_popup(monkeypatch, stub_times, stub_world)
    rewards: list[tuple[int, int]] = []
    moves = _spy_extract_moves(fixture_controller, monkeypatch)
    fixture_controller.set_phases([
        PHASE_OPEN,
        {'frame': FRAME_WINDOW_TOP, 'exit': ('on_polls', 6)},
        {'frame': FRAME_CONFIRM, 'exit': ('on_click_in', SCREEN_CONFIRM, '按钮-取消')},
        PHASE_CLOSED,
    ])
    op = _WatchedExtract(test_context, '戏剧中人', 1,
                         lambda times, used: rewards.append((times, used)))
    result = _run_execute(test_context, op)

    assert not result.success, f'弹窗不对应以失败结束:{result.status!r}'
    assert result.status == expected_status, f'status={result.status!r}'
    assert rewards == [], f'没确认就没记账:{rewards}'
    assert result.data is None
    rect_confirm = _area_rect(test_context, SCREEN_CONFIRM, '按钮-确认')
    assert not _clicks_in(fixture_controller, rect_confirm), (
        f'弹窗不该点确认:{fixture_controller.recorded_clicks}')
    rect_cancel = _area_rect(test_context, SCREEN_CONFIRM, '按钮-取消')
    assert len(_clicks_in(fixture_controller, rect_cancel)) == 1, (
        f'应点一次取消把弹窗关掉:{fixture_controller.recorded_clicks}')
    point = _world_extract_point(test_context, FRAME_WINDOW_TOP, '戏剧中人')
    assert moves == [(point.x, point.y)]


def test_deep_zero_never_extracts(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """窗口数量是 0:不点提取,状态「深度沉浸器不够」,窗口关掉。"""
    _require_screens(test_context, [FRAME_ORNAMENT, FRAME_WINDOW_TOP])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    _stub_window_counts(monkeypatch, [(0, 12)])
    rewards: list[tuple[int, int]] = []
    moves = _spy_extract_moves(fixture_controller, monkeypatch)
    fixture_controller.set_phases([
        PHASE_OPEN,
        {'frame': FRAME_WINDOW_TOP, 'exit': ('on_polls', 4)},
        PHASE_WINDOW_CLOSE,
        PHASE_CLOSED,
    ])
    op = _WatchedExtract(test_context, '戏剧中人', 1,
                         lambda times, used: rewards.append((times, used)))
    result = _run_execute(test_context, op)

    assert result.success and result.status == STATUS_DEEP_SHORT, f'status={result.status!r}'
    assert result.data == {'times': 0, 'deep_left': 0}, f'data={result.data!r}'
    assert rewards == []
    assert moves == [], f'数量不够不该点提取:{moves}'
    rect_x = _area_rect(test_context, SCREEN_WINDOW, '按钮-关闭快速提取弹窗')
    assert len(_clicks_in(fixture_controller, rect_x)) == 1, (
        f'收尾应把窗口关掉:{fixture_controller.recorded_clicks}')


def test_count_mismatch_fails_after_one_reward(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """提取前 12、提取后 10:按「消耗和预期不符」失败,回调只调了一次。"""
    _require_screens(test_context, [FRAME_ORNAMENT, FRAME_WINDOW_TOP,
                                    FRAME_CONFIRM, FRAME_RESULT])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    _stub_window_counts(monkeypatch, [(12, 12), (10, 12)])
    rewards: list[tuple[int, int]] = []
    moves = _spy_extract_moves(fixture_controller, monkeypatch)
    fixture_controller.set_phases([
        PHASE_OPEN,
        {'frame': FRAME_WINDOW_TOP, 'exit': ('on_polls', 6)},
        PHASE_CONFIRM_OK,
        PHASE_RESULT,
        PHASE_WINDOW_CLOSE,
        PHASE_CLOSED,
    ])
    op = _WatchedExtract(test_context, '戏剧中人', 1,
                         lambda times, used: rewards.append((times, used)))
    result = _run_execute(test_context, op)

    assert not result.success, f'数量对不上应以失败结束:{result.status!r}'
    assert result.status == '消耗和预期不符：提取前 12，提取后 10', f'status={result.status!r}'
    assert rewards == [(1, 1)], f'回调只调一次:{rewards}'
    rect_confirm = _area_rect(test_context, SCREEN_CONFIRM, '按钮-确认')
    assert len(_clicks_in(fixture_controller, rect_confirm)) == 1
    rect_close = _area_rect(test_context, SCREEN_RESULT, '按钮-关闭结果')
    assert len(_clicks_in(fixture_controller, rect_close)) == 1
    point = _world_extract_point(test_context, FRAME_WINDOW_TOP, '戏剧中人')
    assert moves == [(point.x, point.y)]


def test_settlement_popup_open_touches_nothing(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点提取后弹出的是「结算遗器设置」:什么都不点,按「结算遗器设置弹窗开着」失败。"""
    _require_screens(test_context, [FRAME_ORNAMENT, FRAME_WINDOW_TOP, FRAME_SETTLEMENT])
    recorder = _Recorder()
    recorder.install(monkeypatch)
    rewards: list[tuple[int, int]] = []
    moves = _spy_extract_moves(fixture_controller, monkeypatch)
    fixture_controller.set_phases([
        PHASE_OPEN,
        {'frame': FRAME_WINDOW_TOP, 'exit': ('on_polls', 6)},
        {'frame': FRAME_SETTLEMENT},
    ])
    op = _WatchedExtract(test_context, '戏剧中人', 1,
                         lambda times, used: rewards.append((times, used)))
    result = _run_execute(test_context, op)

    assert not result.success, f'设置弹窗开着应以失败结束:{result.status!r}'
    assert result.status == '结算遗器设置弹窗开着', f'status={result.status!r}'
    assert rewards == []
    point = _world_extract_point(test_context, FRAME_WINDOW_TOP, '戏剧中人')
    assert moves == [(point.x, point.y)], f'只应点过一次提取:{moves}'
    rect_goto = _area_rect(test_context, SCREEN, '按钮-前往提取')
    assert _clicks_in(fixture_controller, rect_goto), '子 op 应点过一次前往提取'
    # 除了「前往提取」和「提取」(无坐标 click,记不到)不应再有任何点击
    rect_settlement = _area_rect(test_context, SCREEN_SETTLEMENT, '标题-结算遗器设置')
    for screen_name, area_name in [
        (SCREEN_CONFIRM, '按钮-取消'), (SCREEN_CONFIRM, '按钮-确认'),
        (SCREEN_RESULT, '按钮-关闭结果'), (SCREEN_WINDOW, '按钮-关闭快速提取弹窗'),
    ]:
        assert not _clicks_in(fixture_controller, _area_rect(test_context, screen_name, area_name)), (
            f'设置弹窗开着不该点{screen_name}.{area_name}')
    assert not _clicks_in(fixture_controller, rect_settlement), '不该碰结算遗器设置弹窗自己'


class TestFindWorldExtractPoint:
    """find_world_extract_point:真实帧识别 + 合成识别结果的两条边界。"""

    def test_finds_row_on_top_frame(self, test_context: SrTestContext) -> None:
        """页顶帧:戏剧中人行右边的「提取」中心。"""
        point = _world_extract_point(test_context, FRAME_WINDOW_TOP, '戏剧中人')
        assert point is not None
        assert 1300 <= point.x <= 1480 and 430 <= point.y <= 510, f'point={point}'

    def test_finds_row_on_scrolled_frame(self, test_context: SrTestContext) -> None:
        """拖过一下帧:西风丛中行右边的「提取」中心。"""
        point = _world_extract_point(test_context, FRAME_WINDOW_SCROLLED, '西风丛中')
        assert point is not None
        assert 1300 <= point.x <= 1480 and 580 <= point.y <= 660, f'point={point}'

    def test_finds_row_on_bottom_frame(self, test_context: SrTestContext) -> None:
        """列表到底帧(实机截图 47):坚城不倒行右边的「提取」中心。"""
        point = _world_extract_point(test_context, FRAME_WINDOW_BOTTOM, '坚城不倒')
        assert point is not None
        assert 1300 <= point.x <= 1480 and 700 <= point.y <= 790, f'point={point}'

    def test_circle_icon_is_not_extract(self) -> None:
        """名字右边的圆圈(识别成「心」)不算「提取」,没有「提取」返回 None。"""
        items = [
            OcrMatchResult(1.0, 626, 452, 99, 30, data='戏剧中人'),
            OcrMatchResult(1.0, 1219, 459, 24, 23, data='心'),
        ]
        assert find_world_extract_point(items, '戏剧中人') is None

    def test_name_only_no_extract(self) -> None:
        """只有名字没有「提取」:None。"""
        items = [OcrMatchResult(1.0, 626, 452, 99, 30, data='戏剧中人')]
        assert find_world_extract_point(items, '戏剧中人') is None

    def test_world_absent(self) -> None:
        """列表里没有这个世界(含模糊匹配不过阈值):None。"""
        items = [
            OcrMatchResult(1.0, 626, 452, 99, 30, data='戏剧中人'),
            OcrMatchResult(1.0, 1368, 452, 53, 32, data='提取'),
        ]
        assert find_world_extract_point(items, '坚城不倒') is None


class TestResultScreenCheck:
    """_result_screen_on:结果画面判定只认新画面自己的两个标志。"""

    def test_result_screen_on(self, test_context: SrTestContext) -> None:
        op = QuickExtractOrnament(test_context, '戏剧中人', 1)
        img = test_context.load_screen(SCREEN_RESULT, '结果')
        assert op._result_screen_on(img) is True

    def test_other_reward_screen_not_result(self, test_context: SrTestContext) -> None:
        """别的「获得物品」画面(邮件领取后)不算结果画面:它的关闭按钮不在。"""
        op = QuickExtractOrnament(test_context, '戏剧中人', 1)
        img = test_context.load_screen('获得物品', '邮件领取后')
        assert op._result_screen_on(img) is False


class TestConfirmTimesStrictParsing:
    """「提取次数」后面带杂字按读不出处理:点「确认」前的最后一道守门不猜数。"""

    def test_garbled_tail_not_parsed(self, test_context: SrTestContext,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
        """次数条目带杂字尾巴(如「提取次数1·」)不是纯数字:次数按读不出,
        问句的世界名照常读出。"""
        op = QuickExtractOrnament(test_context, '戏剧中人', 1)
        img = test_context.load_screen(SCREEN_CONFIRM, '弹窗')
        times_area = test_context.screen_loader.get_area(SCREEN_CONFIRM, '文本-提取次数')
        real_get = test_context.ocr_service.get_ocr_result_list

        def _fake_get(image, rect=None, **kwargs):
            if rect is times_area.rect:
                return [OcrMatchResult(1.0, 905, 590, 109, 24, data='提取次数1·')]
            return real_get(image, rect=rect, **kwargs)

        monkeypatch.setattr(test_context.ocr_service, 'get_ocr_result_list', _fake_get)
        times, world_asked = op._read_confirm_popup(img)
        assert times is None
        assert world_asked == '戏剧中人'
