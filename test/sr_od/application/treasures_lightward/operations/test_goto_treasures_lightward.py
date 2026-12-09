"""GotoTreasuresLightward 入口导航 op 流程测试(fixture 剧本,不连真游戏)。

锁设计约定(见 src/sr_od/application/treasures_lightward/operations/goto_treasures_lightward.py 模块 docstring):
- 前置链共用:判定节点分流;大世界起走全链(大世界→手机菜单→指南→分类页→选关);
- 已在分类页且目标已选中→ 零点击直取;选中别的玩法→ 显式点目标分类后进入;
- 已在选关(混沌回忆视图干净态)→ 零点击直成功;
- 末日幻影全链:分类页零点击选中→传送→开场介绍页(已更新+前往挑战双锚,点前往挑战)→选关成功;
- 异相仲裁全链:分类页零点击选中(选中标记在两张期的帧上都命中)→点前往挑战→开场页点接受试炼
  /选关零点击(参数化起点)→「异相仲裁收尾」双锚收口;起点在异相仲裁编队/选关按离开表退出。

OFF_PATH 分支(委托 BackToNormalWorldPlus)内部分支依赖多画面 area,fixture
剧本难覆盖,由实机 run_operation 验证(编队屏起跑即命中该分支),本文件不测。

入口先走框架认画面、带到达验证的点击不传 until 且各设连点上限(出处 = 同文件
「识别当前画面」「逐光捡金内退出一步」两个节点和离开表 _LEAVE_TABLE;文件下半部分):
- 入口认出目标玩法自己的选关页:经边流向收尾节点,零点击成功(漏接边 = 以入口状态静默成功);
- 忘却之庭编队屏起跑:经 AT_TEAM 点返回箭头回选关,不零点击误进选关收尾;
- 起点在别的玩法的画面:退出节点按离开表点出口退一步(退到大世界也算走通),再走完菜单链;
- 退出节点和入口链上四处等待循环的点击:画面不动点满 6 次转失败、不再点,第 6 次点完到达算成功。
这些用例的认画面打桩(不跑真识别),桩按剧本当前帧的画面名应答;找按钮和到达证据照存档帧真识别。
- 目标忘却之庭、起点在紊流弹窗或回忆视图:「选关收尾」真的点掉弹窗、切回混沌回忆;画面不动时点满节点的重试预算后失败;
- 分类页选目标:第一下点分类没被游戏受理时,证据(左侧目标分类的选中标记)仍为假,不会接着点传送进错玩法;
- 收尾节点的点击没点成时,失败带着真实原因返回,不再空转;大世界打开菜单:控制器报告没点成的点击不计数;
- mode 只收四个值字符串:成员名和枚举成员都报错,消息里列出可用值。
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.geometry.point import Point
from one_dragon.base.screen.screen_utils import FindAreaResultEnum, find_area
from sr_od.application.treasures_lightward.operations.goto_treasures_lightward import (
    GotoTreasuresLightward,
    TLMode,
)
from sr_od.operations.sr_operation import SrOperation

_WORLD_FRAME = ('大世界', '普通')
_MENU_FRAME = ('菜单', '菜单-无邮件红点')
_GUIDE_FRAME = ('星际和平指南', '每日实训')
_CATEGORY_FH_FRAME = ('指南-逐光捡金', '分类页-忘却之庭总览')
_CATEGORY_AA_FRAME = ('指南-逐光捡金', '分类页-异相仲裁选中')
_CATEGORY_AA_LIVE_FRAME = ('指南-逐光捡金', '分类页-异相仲裁选中-隐藏关卡')
_CATEGORY_AS_FRAME = ('指南-逐光捡金', '分类页-末日幻影选中')
_SELECT_FRAME = ('逐光捡金', '忘却之庭选关')
_AS_INTRO_FRAME = ('末日幻影-开场', '新期介绍')
_PF_INTRO_FRAME = ('虚构叙事-开场', '新期介绍')
_AS_SELECT_FRAME = ('末日幻影-选关', '默认')
_AA_SELECT_FRAME = ('异相仲裁-选关', '默认')


class _WatchedGoto(WatchdogOperationMixin, GotoTreasuresLightward):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx, mode) -> None:
        # 直接走 SrOperation 构造跳过基类的 need_check_game_win 默认;
        # mode 赋值需自带(跳过了 GotoTreasuresLightward.__init__)。
        self.mode = mode if isinstance(mode, TLMode) else TLMode(mode)
        SrOperation.__init__(self, ctx, op_name='测试-前往逐光捡金', need_check_game_win=False)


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


def test_fh_from_world(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """大世界起走全链:手机菜单→指南→分类页→传送→选关干净态收尾成功。
    落到的分类页恰好已选中目标(指南记住上次的 tab):选中标记在,零点击直取传送,
    不再点一遍已经选中的分类。"""
    frames = [_WORLD_FRAME, _MENU_FRAME, _GUIDE_FRAME, _CATEGORY_FH_FRAME, _SELECT_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _WORLD_FRAME, 'exit': ('on_click_in', '大世界-普通', '左上图标-菜单')},
        {'frame': _MENU_FRAME, 'exit': ('on_click_in', '菜单', '入口-指南')},
        {'frame': _GUIDE_FRAME, 'exit': ('on_click_in', '星际和平指南', 'TAB-逐光捡金')},
        {'frame': _CATEGORY_FH_FRAME, 'exit': ('on_click_in', '指南-逐光捡金', '按钮-传送-卡片式')},
        {'frame': _SELECT_FRAME},
    ])
    op = _WatchedGoto(test_context, TLMode.FORGOTTEN_HALL)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'全链未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 4, (
        f'应推进到选关帧:phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.click_hit_area('大世界-普通', '左上图标-菜单'), \
        f'菜单图标点击缺失:{fixture_controller.recorded_clicks}'
    assert fixture_controller.click_hit_area('菜单', '入口-指南'), \
        '菜单指南入口点击缺失'
    assert fixture_controller.click_hit_area('星际和平指南', 'TAB-逐光捡金'), \
        'tab 点击缺失'
    assert fixture_controller.click_hit_area('指南-逐光捡金', '按钮-传送-卡片式'), \
        '卡片式传送点击缺失'


def test_fh_from_category_wrong_panel(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """分类页起跑且当前面板非目标(异相仲裁选中):显式点忘却之庭→面板切换→传送→选关。"""
    frames = [_CATEGORY_AA_FRAME, _CATEGORY_FH_FRAME, _SELECT_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _CATEGORY_AA_FRAME, 'exit': ('on_click_in', '指南-逐光捡金', '分类-忘却之庭')},
        {'frame': _CATEGORY_FH_FRAME, 'exit': ('on_click_in', '指南-逐光捡金', '按钮-传送-卡片式')},
        {'frame': _SELECT_FRAME},
    ])
    op = _WatchedGoto(test_context, TLMode.FORGOTTEN_HALL)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'分类页起跑未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到选关帧:phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.click_hit_area('指南-逐光捡金', '分类-忘却之庭'), \
        '目标分类点击缺失'
    assert fixture_controller.click_hit_area('指南-逐光捡金', '按钮-传送-卡片式'), \
        '卡片式传送点击缺失'


def test_already_at_select_zero_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """已在选关混沌回忆视图干净态:零点击直成功(判定→收尾即成功)。"""
    _require_screens(test_context, [_SELECT_FRAME])
    fixture_controller.set_phases([{'frame': _SELECT_FRAME}])
    op = _WatchedGoto(test_context, TLMode.FORGOTTEN_HALL)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, f'应直成功:status={result.status!r}'
    assert fixture_controller.phase_idx == 0, '不应有帧推进'
    assert not fixture_controller.recorded_clicks, (
        f'已在目标态应零点击:{fixture_controller.recorded_clicks}')


def test_as_from_category_success(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """末日幻影全链(分类页起):分类页已选中目标,零点击直取→传送→开场介绍页
    双锚(已更新+前往挑战)→点前往挑战→选关双锚(标题+难度)成功。

    开场页双锚是防误点关键:开场页整屏无标题文本(纯美术字),选关页有前往
    挑战按钮但无已更新标签——单前往挑战锚会把选关误判成开场页无限点空按钮。"""
    frames = [_CATEGORY_AS_FRAME, _AS_INTRO_FRAME, _AS_SELECT_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _CATEGORY_AS_FRAME, 'exit': ('on_click_in', '指南-逐光捡金', '按钮-传送-卡片式')},
        {'frame': _AS_INTRO_FRAME, 'exit': ('on_click_in', '末日幻影-开场', '按钮-前往挑战')},
        {'frame': _AS_SELECT_FRAME},
    ])
    op = _WatchedGoto(test_context, TLMode.APOCALYPTIC_SHADOW)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'末日幻影全链未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到选关帧:phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.click_hit_area('指南-逐光捡金', '按钮-传送-卡片式'), \
        '卡片式传送点击缺失'
    assert fixture_controller.click_hit_area('末日幻影-开场', '按钮-前往挑战'), \
        '开场页前往挑战点击缺失'


@pytest.mark.parametrize('category_frame', [_CATEGORY_AA_FRAME, _CATEGORY_AA_LIVE_FRAME],
                         ids=['存档帧', '实机回归帧'])
def test_aa_from_category_success(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    category_frame: tuple[str, str],
) -> None:
    """异相仲裁全链(分类页起):分类页已选中异相仲裁,零点击直取→点右面板「按钮-前往挑战-异相仲裁」
    →选关双锚(标题-异相仲裁行+战绩回顾)成功。
    参数化覆盖两张异相仲裁选中的帧:旧期存档帧与本机实机回归帧(隐藏关卡期)。实机回归帧的金色
    标题比存档帧更亮(最集中簇 RGB (255,229,166),G 通道超出旧色域上界 225),旧色域把字芯滤成
    空白导致证据读不出、导航点满 6 次失败(2026-12-09 实机);此用例锁「选中证据在两张帧上都命中」,
    色域再变窄或再漏帧时变红。"""
    frames = [category_frame, _AA_SELECT_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': category_frame, 'exit': ('on_click_in', '指南-逐光捡金', '按钮-前往挑战-异相仲裁')},
        {'frame': _AA_SELECT_FRAME},
    ])
    op = _WatchedGoto(test_context, TLMode.ANOMALY_ARBITRATION)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'异相仲裁全链未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 1, (
        f'应推进到选关帧:phase_idx={fixture_controller.phase_idx}')
    assert not fixture_controller.click_hit_area('指南-逐光捡金', '分类-异相仲裁'), \
        '分类页已选中目标,不应再点左侧分类'
    assert fixture_controller.click_hit_area('指南-逐光捡金', '按钮-前往挑战-异相仲裁'), \
        '前往挑战点击缺失'
    assert op._current_node.cn == '异相仲裁收尾', \
        f'应走到异相仲裁收尾:{op._current_node.cn}'


# ---------------------------------------------------------------------------
# 入口先走框架认画面、带到达验证的点击各设连点上限(出处 = goto_treasures_lightward.py 的
# 「识别当前画面」「逐光捡金内退出一步」两个节点和离开表 _LEAVE_TABLE)。
# 这些用例的认画面打桩;找按钮和到达证据照存档帧真识别。
# ---------------------------------------------------------------------------

_CLICK_LIMIT = 6  #: 设计定的连点上限。故意写死、不从被测代码的常量取:常量被改时上限用例要变红

_PF_SELECT_FRAME = ('虚构叙事-选关', '默认')
_AS_SELECTING_FRAME = ('末日幻影-选关', '难度03进行中')
_TEAM_FRAME = ('忘却之庭-编队', '编队屏-角色列表')
_AA_INTRO_FRAME = ('异相仲裁-开场', '新期介绍')
_AA_TEAM_FRAME = ('异相仲裁-编队', '未填人')
_POPUP_FRAME = ('逐光捡金-紊流弹窗', '弹窗')
_RECALL_FRAME = ('逐光捡金-回忆视图', '回忆视图-天艟求仙迷航录')
_CATEGORY_PF_FRAME = ('指南-逐光捡金', '分类页-虚构叙事选中')

_EXIT_NODE = '逐光捡金内退出一步'
_BACK_ARROW = ('忘却之庭-编队', '按钮-返回箭头')
_TL_CLOSE_X = ('逐光捡金', '按钮-关闭X')
_AS_CLOSE_X = ('末日幻影-选关', '按钮-关闭X')
_AA_CLOSE_X = ('异相仲裁-选关', '按钮-关闭X')
_AA_BACK_ARROW = ('异相仲裁-编队', '按钮-返回箭头')
_POPUP_BLANK = ('逐光捡金', 'NODE_FIRST_CLICK_EMPTY')
_PF_CATEGORY = ('指南-逐光捡金', '分类-虚构叙事')
_TRANSFER = ('指南-逐光捡金', '按钮-传送-卡片式')

# 一步 = (帧, 在这一帧上点了会切到下一帧的区域, 发出这次点击的节点);帧在剧本里的次序就是它的下标
_Step = tuple[tuple[str, str], tuple[str, str], str]

_MENU_ICON = ('大世界-普通', '左上图标-菜单')

#: 大世界走到虚构叙事选关要点的那几步
_WORLD_TO_PF: list[_Step] = [
    (_WORLD_FRAME, _MENU_ICON, '大世界打开菜单'),
    (_MENU_FRAME, ('菜单', '入口-指南'), '菜单进指南'),
    (_GUIDE_FRAME, ('星际和平指南', 'TAB-逐光捡金'), '指南切逐光捡金tab'),
    (_CATEGORY_FH_FRAME, _PF_CATEGORY, '分类页选目标'),
    (_CATEGORY_PF_FRAME, _TRANSFER, '虚构叙事进入'),
]


def _phases_from(steps: list[_Step], last: tuple[str, str]) -> list[dict]:
    """每帧点一下的步骤加上终点帧 → 剧本。"""
    return [{'frame': frame, 'exit': ('on_click_in', *area)} for frame, area, _ in steps] + [
        {'frame': last}]


def _expected(steps: list[_Step]) -> list[tuple[int, str, tuple[str, str]]]:
    """每帧点一下的步骤 → 期望的点击轨迹:第 i 次点击发生在第 i 帧、由发出它的那个节点点、
    落在那一帧要点的区域里。"""
    return [(i, node, area) for i, (_, area, node) in enumerate(steps)]


def _stub_screen_check(
    monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController, phases: list[dict],
) -> list[list[str] | None]:
    """认画面打桩(不跑真识别):按剧本当前帧的画面名返回,这个画面名不在传进来的列表里就返回 None
    (与框架认不出画面时一致)。返回它记下的每一次调用传进来的列表。"""
    seen: list[list[str] | None] = []

    def _fake_check_screen(self, screen=None, screen_name_list=None, crop_first=False):
        seen.append(list(screen_name_list) if screen_name_list is not None else None)
        current = phases[ctrl.phase_idx]['frame'][0]
        if screen_name_list is not None and current in screen_name_list:
            return current
        return None

    monkeypatch.setattr(GotoTreasuresLightward, 'check_and_update_current_screen',
                        _fake_check_screen)
    return seen


def _click_trace(
    ctrl: FixtureController, monkeypatch: pytest.MonkeyPatch, current_node: Callable[[], str],
) -> list[tuple[int, str, Point]]:
    """记下每次点击:点击时剧本停在第几帧、当时在哪个节点、点在哪。三个关闭叉和返回箭头的
    矩形互相重叠,只看点击位置分不出点的是哪个画面上的区域;同一个出口又可能由不同的节点点,
    所以帧、节点、位置三样要一起对。"""
    trace: list[tuple[int, str, Point]] = []
    orig_click = ctrl.click

    def _click(pos=None, press_time=0, pc_alt=False, gamepad_key=None) -> bool:
        if pos is not None:
            trace.append((ctrl.phase_idx, current_node(), Point(int(pos.x), int(pos.y))))
        return orig_click(pos, press_time=press_time, pc_alt=pc_alt, gamepad_key=gamepad_key)

    monkeypatch.setattr(ctrl, 'click', _click)
    return trace


def _run_goto(
    test_context: SrTestContext,
    ctrl: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    phases: list[dict],
    mode: TLMode,
) -> SimpleNamespace:
    """按剧本跑一遍导航操作单元:认画面打桩,点击连同时停在哪一帧、在哪个节点一起记。
    返回 op / result / candidate_lists(认画面桩记下的候选列表)/ clicks(点击轨迹)。"""
    _require_screens(test_context, [phase['frame'] for phase in phases])
    ctrl.set_phases(phases)
    seen = _stub_screen_check(monkeypatch, ctrl, phases)
    op = _WatchedGoto(test_context, mode)
    op._init_watchdog()
    trace = _click_trace(
        ctrl, monkeypatch,
        lambda: op._current_node.cn if op._current_node is not None else '')
    result = _run_execute(test_context, op)
    return SimpleNamespace(op=op, result=result, candidate_lists=seen, clicks=trace)


def _in_area(test_context: SrTestContext, area: tuple[str, str], pt: Point) -> bool:
    """点击位置是否落在建档区域里。"""
    rect = test_context.screen_loader.get_area(*area).rect
    return rect.x1 <= pt.x <= rect.x2 and rect.y1 <= pt.y <= rect.y2


def _assert_click_trace(
    test_context: SrTestContext,
    clicks: list[tuple[int, str, Point]],
    expected: list[tuple[int, str, tuple[str, str]]],
) -> None:
    """点击轨迹与 expected 一一对应:第 i 次点击发生在剧本第 expected[i][0] 帧、由节点
    expected[i][1] 发出、落在区域 expected[i][2] 里。点了几次也由它定住。"""
    assert [(idx, node) for idx, node, _ in clicks] == [(idx, node) for idx, node, _ in expected], (
        f'点击发生的帧和节点的序列不对(含点了几次):{[(idx, node) for idx, node, _ in clicks]},'
        f'期望 {[(idx, node) for idx, node, _ in expected]}')
    for i, (_, _, area) in enumerate(expected):
        assert _in_area(test_context, area, clicks[i][2]), (
            f'第 {i + 1} 次点击应落在 {area},实际 {clicks[i][2]}')


def _assert_intro_screen_never_candidate(candidate_lists: list[list[str] | None]) -> None:
    """认画面的候选列表里永远没有「末日幻影-开场」:它的判定锚「前往挑战」在异相仲裁选中的
    分类页上也会对上,放进列表会把分类页认成开场页。"""
    assert candidate_lists, '没有调过认画面'
    assert all(names is not None and '末日幻影-开场' not in names for names in candidate_lists), (
        candidate_lists)


def _assert_zero_click_arrived(
    test_context: SrTestContext,
    ctrl: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    frame: tuple[str, str],
    mode: TLMode,
    entry_status: str,
    settle_node: str,
) -> None:
    run = _run_goto(test_context, ctrl, monkeypatch, [{'frame': frame}], mode)

    assert run.result.success, f'应直接成功:status={run.result.status!r}'
    assert run.result.status != entry_status, (
        f'入口返回 {entry_status} 以后整个操作单元就结束了,没有经边流向「{settle_node}」'
        f'(漏接这条边 = 以入口状态静默成功)')
    assert run.op._current_node.cn == settle_node, (
        f'入口的 {entry_status} 应流向「{settle_node}」,实际停在 {run.op._current_node.cn}')
    assert not run.clicks, f'已经在终点应零点击:{run.clicks}'
    assert ctrl.phase_idx == 0, '不应有帧推进'
    _assert_intro_screen_never_candidate(run.candidate_lists)


def test_pf_from_pf_select_zero_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点已经在虚构叙事选关、目标虚构叙事:零点击直接成功。入口认出选关页返回 AT_PF_SELECT,
    要经边流向「虚构叙事收尾」收口——漏接这条边时,入口一返回整个操作单元就以 AT_PF_SELECT
    成功结束(静默假成功)。"""
    _assert_zero_click_arrived(test_context, fixture_controller, monkeypatch,
                               _PF_SELECT_FRAME, TLMode.PURE_FICTION, 'AT_PF_SELECT', '虚构叙事收尾')


def test_as_from_as_select_zero_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点在末日幻影选关的「难度进行中」状态、目标末日幻影:零点击直接成功(不用切难度)。
    入口认出选关页返回 AT_AS_SELECT,要经边流向「末日幻影收尾」收口;收尾节点自己的成功条件
    在这一帧上对得上,开场页那一组条件对不上。"""
    _assert_zero_click_arrived(test_context, fixture_controller, monkeypatch,
                               _AS_SELECTING_FRAME, TLMode.APOCALYPTIC_SHADOW,
                               'AT_AS_SELECT', '末日幻影收尾')


@pytest.mark.parametrize(
    'start_steps',
    [
        [(_AA_INTRO_FRAME, ('异相仲裁-开场', '按钮-接受试炼'), '异相仲裁收尾')],
        [],
    ],
    ids=['开场起点点接受试炼', '选关起点零点击'],
)
def test_aa_start_arrives_via_settle(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    start_steps: list[_Step],
) -> None:
    """起点已在异相仲裁的开场页/选关页、目标异相仲裁:入口返回 AT_AA_ENTRY 要经边流向
    「异相仲裁收尾」收口(漏接边 = 以入口状态静默成功)。开场页起点由收尾节点点「接受试炼」
    到选关(本期开场页接受过以后不再出、点分类页前往挑战直接落选关,见 reports/aa-flow-live.md
    2.2;开场页路径照设计写,开场双锚防把选关误判成开场页无限点空按钮);选关页起点零点击。
    两个起点的最终返回状态都不是 'AT_AA_ENTRY'。"""
    last = _AA_SELECT_FRAME
    phases = _phases_from(start_steps, last) if start_steps else [{'frame': last}]
    run = _run_goto(test_context, fixture_controller, monkeypatch, phases, TLMode.ANOMALY_ARBITRATION)

    assert run.result.success, (
        f'异相仲裁起点应经收尾节点成功:status={run.result.status!r} clicks={run.clicks}')
    assert run.result.status != 'AT_AA_ENTRY', (
        '入口返回 AT_AA_ENTRY 以后整个操作单元就结束了,没有经边流向「异相仲裁收尾」'
        '(漏接这条边 = 以入口状态静默成功)')
    assert run.op._current_node.cn == '异相仲裁收尾', (
        f'AT_AA_ENTRY 应流向「异相仲裁收尾」,实际停在 {run.op._current_node.cn}')
    if start_steps:
        _assert_click_trace(test_context, run.clicks, _expected(start_steps))
        assert fixture_controller.phase_idx == len(start_steps), '应推进到选关帧'
    else:
        assert not run.clicks, f'已在终点应零点击:{run.clicks}'
        assert fixture_controller.phase_idx == 0, '不应有帧推进'


def test_fh_from_team_back_to_select(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点在忘却之庭编队屏、目标忘却之庭:入口认出编队屏(认画面打桩)返回 AT_TEAM,由
    「编队返回选关」点「按钮-返回箭头」回到选关页,「选关收尾」成功,点击落在返回箭头上。
    编队屏左上的「忘却之庭」和选关页同位同文,不能按这一个字样把编队屏当成选关页、零点击
    放进选关收尾。到达证据照存档帧真识别:编队屏上 FH_TITLE 命中、但「标题-编队行」也命中,
    不算到达。"""
    run = _run_goto(test_context, fixture_controller, monkeypatch, [
        {'frame': _TEAM_FRAME, 'exit': ('on_click_in', *_BACK_ARROW)},
        {'frame': _SELECT_FRAME},
    ], TLMode.FORGOTTEN_HALL)

    assert run.result.success, (
        f'编队屏起跑应回选关成功:status={run.result.status!r} clicks={run.clicks}')
    assert run.op._current_node.cn == '选关收尾', f'应经「编队返回选关」到选关收尾:{run.op._current_node.cn}'
    assert fixture_controller.phase_idx == 1, '应推进到选关帧'
    _assert_click_trace(test_context, run.clicks, [(0, '编队返回选关', _BACK_ARROW)])


@pytest.mark.parametrize(
    'start_steps',
    [
        [(_AS_SELECT_FRAME, _AS_CLOSE_X, _EXIT_NODE)],
        [(_TEAM_FRAME, _BACK_ARROW, _EXIT_NODE)] * _CLICK_LIMIT
        + [(_SELECT_FRAME, _TL_CLOSE_X, _EXIT_NODE)],
    ],
    ids=['末日幻影选关起', '忘却之庭编队起'],
)
def test_cross_mode_exit_then_full_chain(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    start_steps: list[_Step],
) -> None:
    """起点在别的玩法的画面、目标虚构叙事:退出节点按离开表点出口退一步,落在大世界由
    开头的判定收口返回 AT_WORLD,再走完菜单链到虚构叙事选关。
    编队屏起的一组:返回箭头点了 6 次才切到逐光捡金选关,选关页还要再点一次关闭叉——
    换屏时连点计数不清零的话,这时已经到上限,选关页一下都点不了。
    入口节点和退出节点调认画面传的候选列表里都不能有「末日幻影-开场」。"""
    steps = start_steps + _WORLD_TO_PF
    run = _run_goto(test_context, fixture_controller, monkeypatch,
                    _phases_from(steps, _PF_SELECT_FRAME), TLMode.PURE_FICTION)

    assert run.result.success, (
        f'跨玩法退出再走全链应成功:status={run.result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} clicks={run.clicks}')
    assert run.result.status != 'AT_PF_SELECT', (
        '退出节点返回 AT_PF_SELECT 以后整个操作单元就结束了,没有经边流向「虚构叙事收尾」')
    assert run.op._current_node.cn == '虚构叙事收尾', (
        f'应走到虚构叙事收尾:{run.op._current_node.cn}')
    assert fixture_controller.phase_idx == len(steps), '应推进到虚构叙事选关帧'
    _assert_click_trace(test_context, run.clicks, _expected(steps))
    _assert_intro_screen_never_candidate(run.candidate_lists)


#: 「逐光捡金内退出一步」的出口族:(名字, 走法, 失败消息里写的停留画面, 失败消息里写的到达证据)。
#: 走法的第一步是这个出口族自己,后面是点完它落到的画面再往外走的步骤
_EXIT_FAMILIES: list[tuple[str, list[_Step], str, str]] = [
    ('逐光捡金选关', [(_SELECT_FRAME, _TL_CLOSE_X, _EXIT_NODE)], '逐光捡金', '角色图标'),
    ('末日幻影选关', [(_AS_SELECT_FRAME, _AS_CLOSE_X, _EXIT_NODE)], '末日幻影-选关', '角色图标'),
    ('异相仲裁选关', [(_AA_SELECT_FRAME, _AA_CLOSE_X, _EXIT_NODE)], '异相仲裁-选关', '角色图标'),
    ('异相仲裁编队',
     [(_AA_TEAM_FRAME, _AA_BACK_ARROW, _EXIT_NODE), (_AA_SELECT_FRAME, _AA_CLOSE_X, _EXIT_NODE)],
     '异相仲裁-编队', '标题-异相仲裁行 和 按钮-战绩回顾'),
    ('忘却之庭编队',
     [(_TEAM_FRAME, _BACK_ARROW, _EXIT_NODE), (_SELECT_FRAME, _TL_CLOSE_X, _EXIT_NODE)],
     '忘却之庭-编队', '标题-编队行 消失'),
    ('紊流弹窗',
     [(_POPUP_FRAME, _POPUP_BLANK, _EXIT_NODE), (_SELECT_FRAME, _TL_CLOSE_X, _EXIT_NODE)],
     '逐光捡金-紊流弹窗', '弹窗未关闭'),
    ('回忆视图', [(_RECALL_FRAME, _TL_CLOSE_X, _EXIT_NODE)], '逐光捡金', '没退到大世界'),
]


@pytest.mark.parametrize('sixth_lands', [False, True], ids=['画面不变', '第6次点完切到落点'])
@pytest.mark.parametrize(
    ('family', 'steps', 'stop_screen', 'evidence'),
    _EXIT_FAMILIES,
    ids=[family[0] for family in _EXIT_FAMILIES],
)
def test_exit_step_click_capped(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    family: str,
    steps: list[_Step],
    stop_screen: str,
    evidence: str,
    sixth_lands: bool,
) -> None:
    """「逐光捡金内退出一步」的连点上限和第 6 次边界,目标都是虚构叙事,覆盖离开表的五个出口
    (逐光捡金、忘却之庭编队、末日幻影选关、异相仲裁选关、异相仲裁编队)和忘却之庭两个
    没有精准识别档的子态(紊流弹窗、回忆视图)。
    异相仲裁编队起的一组是异相仲裁内的多步退出:编队点返回箭头→选关→点关闭叉→大世界——
    编队把 6 次预算用满、切到选关屏时计数清零,选关屏才点得动关闭叉。
    画面不变:同一个出口点满 6 次转失败,不再点第 7 次;失败消息写明停在哪个画面、点了哪个区域、
    等的是哪条到达证据。到达证据在起始画面上必须为假,否则零点击就算到达、这里到不了失败。
    第 6 次点完才切到落点(大世界,或先回逐光捡金选关再退到大世界):算成功,走完菜单链到
    虚构叙事选关。编队屏、弹窗两组的前一屏把 6 次预算用满,换屏时计数不清零的话选关页点不了。"""
    first, *rest = steps
    if sixth_lands:
        all_steps = [first] * _CLICK_LIMIT + rest + _WORLD_TO_PF
        phases = _phases_from(all_steps, _PF_SELECT_FRAME)
        expected = _expected(all_steps)
    else:
        phases = [{'frame': first[0]}]
        expected = [(0, _EXIT_NODE, first[1])] * _CLICK_LIMIT
    run = _run_goto(test_context, fixture_controller, monkeypatch, phases, TLMode.PURE_FICTION)

    _assert_click_trace(test_context, run.clicks, expected)
    if sixth_lands:
        assert run.result.success, (
            f'{family}: 第 {_CLICK_LIMIT} 次点完切到落点应算成功:status={run.result.status!r} '
            f'phase_idx={fixture_controller.phase_idx} clicks={run.clicks}')
        assert run.op._current_node.cn == '虚构叙事收尾', (
            f'{family}: 应走完菜单链到虚构叙事收尾:{run.op._current_node.cn}')
        assert fixture_controller.phase_idx == len(all_steps), '应推进到虚构叙事选关帧'
        return

    assert not run.result.success, (
        f'{family}: 画面不变应在点满 {_CLICK_LIMIT} 次后转失败:status={run.result.status!r}')
    assert run.op._current_node.cn == _EXIT_NODE, (
        f'{family}: 应停在退出节点:{run.op._current_node.cn}')
    status = run.result.status or ''
    assert f'在{stop_screen}点了 {_CLICK_LIMIT} 次 {first[1][1]}' in status, (
        f'{family}: 失败消息应写明停在哪个画面、点了几次哪个区域:{status!r}')
    assert evidence in status, f'{family}: 失败消息应写明等的是哪条到达证据:{status!r}'


#: 入口链上原有的四处等待循环:(用例名, 目标玩法, 每帧点一下的步骤, 终点帧, 结局, 结束时停在的节点)。
#: 「上限」= 画面一直不动,点满 6 次转失败;「第6次」= 第 6 次点完才切到落点,算成功;
#: 「传送已显示」= 起点的右面板上已经显示「按钮-传送-卡片式」(旧证据会误判成选中的形态),
#: 选中标记没亮就仍点左侧的目标分类
_ENTRY_CHAIN_CASES: list[
    tuple[str, TLMode, list[_Step], tuple[str, str] | None, str, str]
] = [
    ('编队返回选关-上限', TLMode.FORGOTTEN_HALL,
     [(_TEAM_FRAME, _BACK_ARROW, '编队返回选关')], None, '上限', '编队返回选关'),
    ('编队返回选关-第6次', TLMode.FORGOTTEN_HALL,
     [(_TEAM_FRAME, _BACK_ARROW, '编队返回选关')] * _CLICK_LIMIT, _SELECT_FRAME, '第6次', '选关收尾'),
    ('大世界打开菜单-上限', TLMode.FORGOTTEN_HALL,
     [(_WORLD_FRAME, ('大世界-普通', '左上图标-菜单'), '大世界打开菜单')], None, '上限', '大世界打开菜单'),
    ('指南切逐光捡金tab-上限', TLMode.FORGOTTEN_HALL,
     [(_GUIDE_FRAME, ('星际和平指南', 'TAB-逐光捡金'), '指南切逐光捡金tab')],
     None, '上限', '指南切逐光捡金tab'),
    ('分类页选目标-上限', TLMode.PURE_FICTION,
     [(_CATEGORY_AA_FRAME, _PF_CATEGORY, '分类页选目标')], None, '上限', '分类页选目标'),
    ('分类页选目标-右面板已有传送仍点分类', TLMode.PURE_FICTION,
     [(_CATEGORY_FH_FRAME, _PF_CATEGORY, '分类页选目标'),
      (_CATEGORY_PF_FRAME, _TRANSFER, '虚构叙事进入')],
     _PF_SELECT_FRAME, '传送已显示', '虚构叙事收尾'),
]


@pytest.mark.parametrize(
    ('mode', 'steps', 'last', 'kind', 'end_node'),
    [case[1:] for case in _ENTRY_CHAIN_CASES],
    ids=[case[0] for case in _ENTRY_CHAIN_CASES],
)
def test_entry_chain_click_capped(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    mode: TLMode,
    steps: list[_Step],
    last: tuple[str, str] | None,
    kind: str,
    end_node: str,
) -> None:
    """入口链上四处带到达验证的点击各设 6 次连点上限:编队返回选关(点返回箭头)、大世界打开菜单
    (点手机图标)、指南切逐光捡金tab(点页签)、分类页选目标(点左侧目标分类)。
    画面一直不动:点满 6 次转失败,不再点第 7 次,失败消息写明点了 6 次哪个区域。
    编队返回选关的第 6 次边界:第 6 次点完返回箭头才回到选关页,算成功(上限判断若写在
    到达验证之前,第 6 次的结果就验不到)。
    分类页选目标「右面板已有传送仍点分类」:起点的右面板已经显示着「按钮-传送-卡片式」
    (忘却之庭选中态),但那是别的玩法的入口,到达证据是左侧目标分类的选中标记、此时为假——
    第一下仍要点左侧的「分类-虚构叙事」;旧证据(右面板按钮)会把这一形态零点击误判成选中。"""
    if kind == '传送已显示':
        # 前提:起点这一帧(忘却之庭选中的分类页)的右面板上,「按钮-传送-卡片式」确实已显示着
        # (旧证据在这一帧就为真、会误判的形态)
        start_image = test_context.load_screen(*steps[0][0])
        found = find_area(
            ctx=test_context, screen=start_image, screen_name=_TRANSFER[0], area_name=_TRANSFER[1])
        assert found == FindAreaResultEnum.TRUE, (
            f'起点帧 {steps[0][0]} 的右面板上应已有 {_TRANSFER[1]},否则测不到「右面板已有传送仍点分类」')

    if last is None:
        phases = [{'frame': steps[0][0]}]
        expected = [(0, steps[0][2], steps[0][1])] * _CLICK_LIMIT
    else:
        phases = _phases_from(steps, last)
        expected = _expected(steps)
    run = _run_goto(test_context, fixture_controller, monkeypatch, phases, mode)

    _assert_click_trace(test_context, run.clicks, expected)
    assert run.op._current_node.cn == end_node, (
        f'结束时应停在「{end_node}」:{run.op._current_node.cn}')
    if kind == '上限':
        assert not run.result.success, (
            f'画面不动应在点满 {_CLICK_LIMIT} 次后转失败:status={run.result.status!r}')
        assert f'点了 {_CLICK_LIMIT} 次 {steps[0][1][1]}' in (run.result.status or ''), (
            f'失败消息应写明点了 {_CLICK_LIMIT} 次哪个区域:{run.result.status!r}')
        return

    assert run.result.success, (
        f'应成功:status={run.result.status!r} phase_idx={fixture_controller.phase_idx} clicks={run.clicks}')
    assert fixture_controller.phase_idx == len(steps), '应推进到终点帧'
    if kind == '传送已显示':
        # 单独断言:右面板已有传送按钮,左侧的目标分类仍被点,而且是第一次点击
        assert run.clicks[0][0] == 0 and _in_area(test_context, _PF_CATEGORY, run.clicks[0][2]), (
            f'右面板已有传送按钮时,第一下仍要点左侧的 {_PF_CATEGORY[1]}:{run.clicks}')


#: 「选关收尾」处理忘却之庭两个子态时点的地方:(起点帧, 在这一帧上点了会切到混沌回忆选关帧的区域)
_SETTLE_STARTS: list[tuple[tuple[str, str], tuple[str, str]]] = [
    (_POPUP_FRAME, _POPUP_BLANK),
    (_RECALL_FRAME, ('逐光捡金', '切换器-混沌回忆')),
]

#: 「选关收尾」一轮点一下并返回重试,节点的重试上限是 12 次,加上首轮一共这么多轮,点满转失败。
#: 故意写死、不读被测代码:重试上限变了这条用例要变红
_SETTLE_ROUNDS = 13

#: mode 的四个合法值(枚举 TLMode 的值)
_MODE_VALUES = ('forgotten_hall', 'pure_fiction', 'apocalyptic_shadow', 'anomaly_arbitration')


@pytest.mark.parametrize(('frame', 'area'), _SETTLE_STARTS, ids=['紊流弹窗', '回忆视图'])
def test_fh_from_popup_or_recall_to_chaos_select(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    frame: tuple[str, str],
    area: tuple[str, str],
) -> None:
    """目标忘却之庭、起点在紊流弹窗或回忆视图:入口宽松判出是自己的选关页,经 AT_TREASURES 进「选关收尾」,
    由它点掉弹窗、或切回混沌回忆,到混沌回忆选关帧成功。断言这一下真的点了、落在建档区域里:
    这两下点不下去时节点零点击空转,重试到上限后失败。"""
    run = _run_goto(test_context, fixture_controller, monkeypatch, [
        {'frame': frame, 'exit': ('on_click_in', *area)},
        {'frame': _SELECT_FRAME},
    ], TLMode.FORGOTTEN_HALL)

    assert run.result.success, (
        f'{frame} 起跑应回到混沌回忆选关:status={run.result.status!r} clicks={run.clicks}')
    assert run.op._current_node.cn == '选关收尾', f'应由选关收尾收口:{run.op._current_node.cn}'
    assert fixture_controller.phase_idx == 1, '应推进到混沌回忆选关帧'
    _assert_click_trace(test_context, run.clicks, [(0, '选关收尾', area)])


@pytest.mark.parametrize(('frame', 'area'), _SETTLE_STARTS, ids=['紊流弹窗', '回忆视图'])
def test_settle_click_bounded_by_node_retries(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    frame: tuple[str, str],
    area: tuple[str, str],
) -> None:
    """画面一直停在紊流弹窗或回忆视图:「选关收尾」每轮点一下并返回重试,点满节点的重试预算后失败,
    不会无限点下去。"""
    run = _run_goto(test_context, fixture_controller, monkeypatch, [{'frame': frame}], TLMode.FORGOTTEN_HALL)

    assert not run.result.success, (
        f'画面不动应在点满 {_SETTLE_ROUNDS} 轮后转失败:status={run.result.status!r}')
    assert run.op._current_node.cn == '选关收尾', f'应停在选关收尾:{run.op._current_node.cn}'
    assert [(idx, node) for idx, node, _ in run.clicks] == [(0, '选关收尾')] * _SETTLE_ROUNDS, (
        f'应点 {_SETTLE_ROUNDS} 下就停,实际 {len(run.clicks)} 下:{run.clicks}')
    assert all(_in_area(test_context, area, pt) for _, _, pt in run.clicks), f'每一下都应落在 {area}:{run.clicks}'


def test_menu_click_not_delivered_not_counted(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """大世界打开菜单:控制器报告没点成的点击不计数,返回重试;没点成的不占 6 次连点上限。
    前 6 下都没点成、第 7 下才点成:仍然走得通。计数不看返回值的话,第 7 轮已经到上限,一下都点不了。"""
    orig_click = fixture_controller.click
    undelivered = _CLICK_LIMIT

    def _click(pos=None, press_time=0, pc_alt=False, gamepad_key=None) -> bool:
        nonlocal undelivered
        if pos is not None and undelivered > 0:
            undelivered -= 1
            return False
        return orig_click(pos, press_time=press_time, pc_alt=pc_alt, gamepad_key=gamepad_key)

    monkeypatch.setattr(fixture_controller, 'click', _click)
    run = _run_goto(test_context, fixture_controller, monkeypatch,
                    _phases_from(_WORLD_TO_PF, _PF_SELECT_FRAME), TLMode.PURE_FICTION)

    assert run.result.success, (
        f'没点成的点击不占上限,第 {_CLICK_LIMIT + 1} 下点成应走得通:status={run.result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} clicks={run.clicks}')
    assert run.op._current_node.cn == '虚构叙事收尾', (
        f'应走到虚构叙事收尾:{run.op._current_node.cn}')
    _assert_click_trace(
        test_context, run.clicks,
        [(0, '大世界打开菜单', _MENU_ICON)] * _CLICK_LIMIT + _expected(_WORLD_TO_PF))


def test_mode_rejects_member_name_and_lists_valid_values(test_context: SrTestContext) -> None:
    """mode 只收枚举的四个值(字符串):成员名和枚举成员都不认,构造时抛 ValueError,
    消息里列出四个可用值,调用方照着能自纠;传值字符串都能构造。
    (MCP 可运行单元的传参契约:领域枚举只收 JSON 直传字符串,构造内转换。)"""
    with pytest.raises(ValueError) as exc_info:
        GotoTreasuresLightward(test_context, 'FORGOTTEN_HALL')

    message = str(exc_info.value)
    assert "'FORGOTTEN_HALL'" in message, f'报错应写明传错的是哪个值:{message}'
    for value in _MODE_VALUES:
        assert value in message, f'报错里缺可用值 {value}:{message}'
        assert GotoTreasuresLightward(test_context, value).mode is TLMode(value)

    with pytest.raises(ValueError) as member_exc_info:
        GotoTreasuresLightward(test_context, TLMode.FORGOTTEN_HALL)
    for value in _MODE_VALUES:
        assert value in str(member_exc_info.value), (
            f'传枚举成员的报错里也应有可用值 {value}:{member_exc_info.value}')


@pytest.mark.parametrize(
    ('mode', 'frame', 'stub_screen', 'expected_status', 'end_node'),
    [
        (TLMode.FORGOTTEN_HALL, _POPUP_FRAME, None, '点击失败 NODE_FIRST_CLICK_EMPTY', '选关收尾'),
        (TLMode.FORGOTTEN_HALL, _RECALL_FRAME, None, '点击失败 切换器-混沌回忆', '选关收尾'),
        (TLMode.PURE_FICTION, _PF_INTRO_FRAME, '虚构叙事-选关', '点击失败 按钮-开启故事', '虚构叙事收尾'),
        (TLMode.APOCALYPTIC_SHADOW, _AS_INTRO_FRAME, '末日幻影-选关', '点击失败 按钮-前往挑战', '末日幻影收尾'),
    ],
    ids=['紊流弹窗', '回忆视图', '虚构叙事开场页', '末日幻影开场页'],
)
def test_settle_click_not_delivered_reports_cause(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    mode: TLMode,
    frame: tuple[str, str],
    stub_screen: str | None,
    expected_status: str,
    end_node: str,
) -> None:
    """收尾节点的点击没点成(控制器报告点击失败)时,点击调用返回的失败原样返回:节点按重试
    预算失败,终态消息带着真实原因「点击失败 <区域>」。旧代码把返回值丢掉,同样点满预算
    才失败,但终态只写「选关-紊流弹窗」这类分支名,看不出点没点成、查不出真因。
    紊流弹窗、回忆视图两个起点走入口宽松判定(真识别);两个开场页没有精准识别档,
    认画面桩固定认成对应选关页直接进收尾,开场页判定锚照存档帧真识别。"""
    _require_screens(test_context, [frame])
    ctrl = fixture_controller
    ctrl.set_phases([{'frame': frame}])
    if stub_screen is None:
        _stub_screen_check(monkeypatch, ctrl, [{'frame': frame}])
    else:
        def _fixed_check_screen(self, screen=None, screen_name_list=None, crop_first=False):
            return stub_screen

        monkeypatch.setattr(GotoTreasuresLightward, 'check_and_update_current_screen',
                            _fixed_check_screen)

    def _fail_click(pos=None, press_time=0, pc_alt=False, gamepad_key=None) -> bool:
        return False

    monkeypatch.setattr(ctrl, 'click', _fail_click)
    op = _WatchedGoto(test_context, mode)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, f'点击全没点成应失败:{result.status!r}'
    assert expected_status in (result.status or ''), (
        f'终态消息应带着点击没点成的真实原因 {expected_status}:{result.status!r}')
    assert op._current_node.cn == end_node, f'应停在 {end_node}:{op._current_node.cn}'
    assert not ctrl.recorded_clicks, f'控制器没点成不应有点击落账:{ctrl.recorded_clicks}'


def test_category_select_first_click_ignored_then_arrives(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """起点在忘却之庭选中的分类页(右面板已显示着它的「按钮-传送-卡片式」)、目标虚构叙事:
    第一下点「分类-虚构叙事」没被游戏受理(点击发出去了,画面停在原帧),到达证据
    「分类-虚构叙事-选中」仍为假——再点一次,第二下选中后才点传送、进对玩法。
    旧证据(右面板「按钮-传送-卡片式」)在这一帧就为真:第一下没生效时会零点击误判选中,
    接着点传送进的是面板上那个别的玩法(忘却之庭),然后收尾节点重试到上限失败。
    异相仲裁选中的帧右面板是「前往挑战」、没有传送按钮,分辨不出新旧证据,不用它当起点。"""
    ctrl = fixture_controller
    phases = [
        {'frame': _CATEGORY_FH_FRAME, 'exit': ('on_click_in', *_PF_CATEGORY)},
        {'frame': _CATEGORY_PF_FRAME, 'exit': ('on_click_in', *_TRANSFER)},
        {'frame': _PF_SELECT_FRAME},
    ]
    _require_screens(test_context, [phase['frame'] for phase in phases])
    ctrl.set_phases(phases)
    _stub_screen_check(monkeypatch, ctrl, phases)
    # 第一次点击游戏没受理:控制器层面点出去了,画面不动
    orig_advance = ctrl._maybe_advance_on_click
    ignored = 1

    def _advance_with_first_ignored(pos) -> None:
        nonlocal ignored
        if pos is not None and ignored > 0:
            ignored -= 1
            return
        orig_advance(pos)

    monkeypatch.setattr(ctrl, '_maybe_advance_on_click', _advance_with_first_ignored)
    op = _WatchedGoto(test_context, TLMode.PURE_FICTION)
    op._init_watchdog()
    trace = _click_trace(
        ctrl, monkeypatch,
        lambda: op._current_node.cn if op._current_node is not None else '')
    result = _run_execute(test_context, op)

    assert result.success, (
        f'第二下点分类生效后应走通:status={result.status!r} '
        f'phase_idx={ctrl.phase_idx} clicks={trace}')
    assert ctrl.phase_idx == 2, f'应推进到虚构叙事选关帧:phase_idx={ctrl.phase_idx}'
    assert op._current_node.cn == '虚构叙事收尾', f'应走到虚构叙事收尾:{op._current_node.cn}'
    _assert_click_trace(test_context, trace, [
        (0, '分类页选目标', _PF_CATEGORY),
        (0, '分类页选目标', _PF_CATEGORY),
        (1, '虚构叙事进入', _TRANSFER),
    ])
