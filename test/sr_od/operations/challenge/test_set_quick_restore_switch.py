"""SetQuickRestoreSwitch(调「快捷补充开拓力」开关)的测试:纯函数 + 节点流程。

锁的设计约定:
- 纯函数 read_quick_restore_switch:按挪了、没挪的顺序找圆点亮斑(三通道都亮、
  宽高 16–30、面积 ≥250);圆点位置(框中心右半=开)和行带黄度(圆点中心上下各 10 行、
  大于分界 25=开)两个信号一致才算读出,不一致按读不到;黄度算行带不算整框——
  凝滞虚影面板整框黄度只有 13、行带是 56,要读出「开」;
- 面板挪了时没挪的框里是下面的加号按钮(宽 60 上下),不被当成圆点;
- 入口判定:画面级判定(挑战副本),认不出面板也重试(3 轮);开关已是要的状态按
  「本来就一致」成功返回、全程不点;返回数据是 {'state': '开'|'关'};
- 调开关:只点一下圆点中心,点完等 0.3 秒再 park_cursor(before_wait=0) 停开光标;
  点了没变等满 3 个识别轮次按「开关调不动」失败;读不到开关重试用尽按失败返回。

画面事实出处:sr-od-test/screens/挑战副本-快捷补充开关/ 的开关裁图(来自实机截图,
圆点中心人工核对:开没挪 (1860,818)、开挪了 (1860,775)、关没挪 (1829,818)、
饰品提取开挪了 (1860,786));流程素材 = screens/拟造花萼-金/ 的面板帧与编队帧
(面板帧识别为挑战副本、编队帧不识别,均经框架画面判定实测)。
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

from sr_od.operations.challenge import set_quick_restore_switch
from sr_od.operations.challenge.set_quick_restore_switch import (
    SetQuickRestoreSwitch,
    SwitchReading,
    read_quick_restore_switch,
)

_CROPS_SCREEN = '挑战副本-快捷补充开关'
"""测试仓开关裁图目录(screens/<目录>/<裁图>.webp)"""

_CROP_ORIGIN = (1812, 754)
"""裁图在原截图里的左上角(两个开关框的联合区域的左上角)"""

_BOX_MOVED = (1812, 754, 1880, 802)
"""「快捷补充开关-挪了」的位置框(1920×1080,设计档口径)"""

_BOX_UNMOVED = (1812, 800, 1880, 848)
"""「快捷补充开关-没挪」的位置框(1920×1080,设计档口径)"""

# (裁图名, 期望状态, 期望圆点中心·绝对坐标)
_REAL_CROPS: list[tuple[str, str, tuple[int, int]]] = [
    ('开-没挪.webp', '开', (1860, 818)),
    ('开-挪了.webp', '开', (1860, 775)),
    ('关-没挪.webp', '关', (1829, 818)),
    ('开-挪了-饰品提取.webp', '开', (1860, 786)),
]

_CHALLENGE_FRAME = ('拟造花萼-金', '挑战面板')
_TEAM_FRAME = ('拟造花萼-金', '编队')

_DOT_ON_CHALLENGE_FRAME = (1860, 818)
"""面板帧(没挪)上开关圆点的真实中心,纯函数在该帧上的实测值"""


def _read_crop(test_context: SrTestContext, crop_name: str):
    """读一张开关裁图:框用裁图平移后的两个开关框,返回 (读数, 原点偏移)。

    裁图只含两个开关框的联合区域,框平移到裁图坐标系;读数中心再偏移回原截图坐标。
    """
    if not test_context.has_screen(_CROPS_SCREEN, crop_name.removesuffix('.webp')):
        pytest.skip(f'开关裁图缺失:screens/{_CROPS_SCREEN}/{crop_name}')
    img = test_context.load_screen(_CROPS_SCREEN, crop_name.removesuffix('.webp'))
    x0, y0 = _CROP_ORIGIN
    boxes = [
        (0, 0, _BOX_MOVED[2] - x0, _BOX_MOVED[3] - y0),
        (0, _BOX_UNMOVED[1] - y0, _BOX_UNMOVED[2] - x0, _BOX_UNMOVED[3] - y0),
    ]
    return read_quick_restore_switch(img, boxes), (x0, y0)


def test_read_quick_restore_switch_real_crops(test_context: SrTestContext) -> None:
    """四张真实裁图各读对状态和圆点中心(绝对坐标)。"""
    for crop_name, state, center in _REAL_CROPS:
        reading, origin = _read_crop(test_context, crop_name)
        assert reading is not None, crop_name
        assert reading.state == state, crop_name
        assert (reading.center_x + origin[0], reading.center_y + origin[1]) == center, crop_name


def test_moved_panel_plus_button_not_taken_as_dot(test_context: SrTestContext) -> None:
    """面板挪了时,没挪的框里是下面的加号按钮:读数必须来自挪了的框
    (圆点中心落在挪了的框的高度范围),不被加号带偏。
    """
    reading, origin = _read_crop(test_context, '开-挪了.webp')
    assert reading is not None
    assert reading.state == '开'
    abs_y = reading.center_y + origin[1]
    assert _BOX_MOVED[1] <= abs_y < _BOX_MOVED[3]


def test_signals_disagree_reads_none(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """圆点位置、行带黄度两个信号只有一个对时按读不到处理:把黄度分界抬高到
    位置信号、黄度信号必然分错的程度,真实「开-没挪」裁图(行带黄度 63)读出 None。
    """
    monkeypatch.setattr(set_quick_restore_switch, '_YELLOW_THRESHOLD', 100.0)
    reading, _origin = _read_crop(test_context, '开-没挪.webp')
    assert reading is None


def test_old_echo_panel_reads_none(test_context: SrTestContext) -> None:
    """历战余响旧面板(旧版本界面,没有这个开关)读不出:返回 None。"""
    reading, _origin = _read_crop(test_context, '旧面板-历战余响.webp')
    assert reading is None


def test_band_yellowness_not_whole_box(test_context: SrTestContext) -> None:
    """凝滞虚影面板整框黄度只有 13、行带黄度 56:读出「开」证明黄度算的是
    圆点中心上下各 10 行的行带,不是整个滑条框(整框平均会读成「关」)。
    """
    reading, origin = _read_crop(test_context, '凝滞虚影.webp')
    assert reading is not None
    assert reading.state == '开'
    assert (reading.center_x + origin[0], reading.center_y + origin[1]) == (1860, 818)


class _WatchedSwitch(WatchdogOperationMixin, SetQuickRestoreSwitch):
    """带看门狗 + 免游戏窗口检查(MockController 环境无真实窗口)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx, turn_on: bool) -> None:
        SetQuickRestoreSwitch.__init__(self, ctx, turn_on=turn_on)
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
    return ctrl


def _require_frames(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run(test_context: SrTestContext, op: SetQuickRestoreSwitch):
    """跑完整 op,返回 (运行结果, 被跳过的等待时长列表)。"""
    enter_running_state(test_context)
    try:
        with fast_sleep(op) as skipped:
            return op.execute(), skipped
    finally:
        reset_running_state(test_context, op)


def test_entry_retry_then_already_consistent(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """前两帧认不出面板、第三帧认得出;开关已是开、要调成的也是开:
    按「本来就一致」成功返回,返回数据 {'state': '开'},全程不点任何东西。

    开关框喂真框(两个开关区还没进运行时画面档):读数照真跑,
    面板帧上的开关真实读数是「开」、圆点中心 (1860,818)。
    """
    _require_frames(test_context, [_CHALLENGE_FRAME, _TEAM_FRAME])
    fixture_controller.set_phases([
        {'frame': _TEAM_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _TEAM_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _CHALLENGE_FRAME},
    ])
    monkeypatch.setattr(
        SetQuickRestoreSwitch, '_load_switch_boxes', lambda self: [_BOX_MOVED, _BOX_UNMOVED])
    op = _WatchedSwitch(test_context, turn_on=True)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == SetQuickRestoreSwitch.STATUS_ALREADY
    assert result.data == {'state': '开'}
    assert fixture_controller.recorded_clicks == []


def test_entry_never_recognized_fails(
    test_context: SrTestContext, fixture_controller: FixtureController,
) -> None:
    """一直认不出面板:重试 3 次用尽后按「不在挑战副本面板」失败,不点任何东西。"""
    _require_frames(test_context, [_TEAM_FRAME])
    fixture_controller.set_phases([{'frame': _TEAM_FRAME}])
    op = _WatchedSwitch(test_context, turn_on=True)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '不在挑战副本面板'
    assert fixture_controller.recorded_clicks == []


def test_click_once_then_changed(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开关是开、要调成关:点一下圆点中心,下一轮读到关,按「已调好」成功返回,
    返回数据 {'state': '关'},全程只点过一下;点完先等 0.3 秒再调
    park_cursor(before_wait=0) 停开光标。

    测试仓没有开关关着的整屏存档帧:读数用脚本桩(前两轮读开、之后读关,
    圆点中心取面板帧实测值),锁的是路由与点击行为;开关框喂真框。
    """
    _require_frames(test_context, [_CHALLENGE_FRAME])
    fixture_controller.set_phases([{'frame': _CHALLENGE_FRAME}])
    monkeypatch.setattr(
        SetQuickRestoreSwitch, '_load_switch_boxes', lambda self: [_BOX_MOVED, _BOX_UNMOVED])
    park_calls: list[float] = []

    def _fake_park_cursor(game_pos, before_wait: float = 0.0, after_wait: float = 0.2) -> None:
        park_calls.append(before_wait)

    monkeypatch.setattr(fixture_controller, 'park_cursor', _fake_park_cursor)
    read_calls = {'n': 0}

    def _scripted_read(self, screen) -> SwitchReading:
        read_calls['n'] += 1
        if read_calls['n'] <= 2:
            return SwitchReading(state='开',
                                 center_x=_DOT_ON_CHALLENGE_FRAME[0],
                                 center_y=_DOT_ON_CHALLENGE_FRAME[1])
        return SwitchReading(state='关',
                             center_x=_DOT_ON_CHALLENGE_FRAME[0],
                             center_y=_DOT_ON_CHALLENGE_FRAME[1])

    monkeypatch.setattr(SetQuickRestoreSwitch, '_read_switch', _scripted_read)

    op = _WatchedSwitch(test_context, turn_on=False)
    result, _skipped = _run(test_context, op)
    assert result.success
    assert result.status == SetQuickRestoreSwitch.STATUS_CHANGED
    assert result.data == {'state': '关'}
    assert len(fixture_controller.recorded_clicks) == 1
    click = fixture_controller.recorded_clicks[0]
    assert (click.x, click.y) == _DOT_ON_CHALLENGE_FRAME
    assert park_calls == [0]
    # 点前 0.3 秒、点完先等 0.3 秒再 park_cursor(把点击和挪光标隔开,防判成拖拽)
    assert _skipped.count(0.3) == 2


def test_click_no_change_fails_after_three_waits(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """点了没变(帧一直是开、要调成关):不再点第二下,等满 3 个识别轮次后
    按「开关调不动」失败,全程只点过一下圆点中心(真实读数)。
    """
    _require_frames(test_context, [_CHALLENGE_FRAME])
    fixture_controller.set_phases([{'frame': _CHALLENGE_FRAME}])
    monkeypatch.setattr(
        SetQuickRestoreSwitch, '_load_switch_boxes', lambda self: [_BOX_MOVED, _BOX_UNMOVED])
    op = _WatchedSwitch(test_context, turn_on=False)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '开关调不动'
    assert len(fixture_controller.recorded_clicks) == 1
    click = fixture_controller.recorded_clicks[0]
    assert (click.x, click.y) == _DOT_ON_CHALLENGE_FRAME


def test_switch_unreadable_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """入口认得出面板但开关读不到:重试 3 次用尽后按「开关读不到」失败,
    不点任何东西(入口画面判定照真跑)。
    """
    _require_frames(test_context, [_CHALLENGE_FRAME])
    fixture_controller.set_phases([{'frame': _CHALLENGE_FRAME}])
    monkeypatch.setattr(SetQuickRestoreSwitch, '_read_switch', lambda self, screen: None)
    op = _WatchedSwitch(test_context, turn_on=True)
    result, _skipped = _run(test_context, op)
    assert not result.success
    assert result.status == '开关读不到'
    assert fixture_controller.recorded_clicks == []
