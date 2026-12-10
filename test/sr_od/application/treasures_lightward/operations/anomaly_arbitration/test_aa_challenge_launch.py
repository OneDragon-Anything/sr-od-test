"""TlAaLaunchChallenge(异相仲裁发起挑战)的真识别与流程测试(任务 7.12)。

锁设计约定(`docs/develop/sr_od/application/treasures_lightward/design.md` §10.3):
- 构造校验:stage 不在四个取值里抛 ValueError,消息列出可用值;
- 节点图:3 节点 3 条边(入口分发 KNIGHT_READY/KING_READY 分流,切到目标骑士默认到点前往挑战);
- 全链(knight_2 / king):切骑士的序号证据用真识别读帧(整行标题会被读成半角括号,
  只比序号才分得开),点「按钮-骑士N」与「按钮-前往挑战」各恰 1 次、各落在建档区域;
- 切骑士上限:没切过去(序号证据一直不中)点满 6 次转失败、绝不点「前往挑战」;
  第 6 次点完序号对上算切到,接着发起成功;
- 前往挑战只点 2 下:每一下之后 5 轮零点击观察,第二下只在还认得出起点画面时才点;
- 入口失败文案分两种:画面已经在这一局里(简报)只说「跑 TlAaBattle 接着做」,
  不给「先到这一屏」的建议;其余情况才说怎么到起点画面;
- 真识别:三个骑士的序号标题区域各命中各的;简报帧上起点画面的判定锚与
  「前往挑战」按钮块全不命中(「前往挑战最多两下」的前提)。

流程用例认画面打桩(桩按剧本当前帧的画面名应答);序号标题、按钮文字等
区域级判定走真识别。帧缺失时整条用例跳过。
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

from one_dragon.base.screen import screen_utils
from one_dragon.base.screen.screen_utils import FindAreaResultEnum
from sr_od.application.treasures_lightward.operations.anomaly_arbitration.challenge_launch import (
    TlAaLaunchChallenge,
)

_KNIGHT_SCREEN = '异相仲裁-骑士挑战'
_KING_SCREEN = '异相仲裁-王棋编队'
_BRIEF_SCREEN = '异相仲裁-骑士简报'
_SELECT_SCREEN = '异相仲裁-选关'
_K1_FRAME = (_KNIGHT_SCREEN, '骑士一')
_K2_FRAME = (_KNIGHT_SCREEN, '骑士二')
_K3_FRAME = (_KNIGHT_SCREEN, '骑士三')
_KING_FRAME = (_KING_SCREEN, '默认')
_BRIEF_K1_FRAME = (_BRIEF_SCREEN, '骑士一')
_BRIEF_KING_FRAME = (_BRIEF_SCREEN, '王棋')
_BRIEF_KING2_FRAME = (_BRIEF_SCREEN, '王棋-第二次')
_SELECT_FRAME = (_SELECT_SCREEN, '默认')
_SWITCH_LIMIT = 6  #: 设计定的切骑士连点上限。故意写死、不从被测代码的常量取:常量被改时上限用例要变红
_LAUNCH_LIMIT = 2  #: 设计定的「前往挑战」连点上限


class _WatchedLaunch(WatchdogOperationMixin, TlAaLaunchChallenge):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx, stage: str) -> None:
        TlAaLaunchChallenge.__init__(self, ctx, stage=stage)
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


def _run_execute(test_context: SrTestContext, op: object) -> object:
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


def _clicks_in(
    test_context: SrTestContext, ctrl: FixtureController,
    screen_name: str, area_name: str,
) -> int:
    """记录过的点击里,落在指定 area 内的次数。"""
    rect = test_context.screen_loader.get_area(screen_name, area_name).rect
    return sum(
        1 for pt in ctrl.recorded_clicks
        if rect.x1 <= pt.x <= rect.x2 and rect.y1 <= pt.y <= rect.y2
    )


def _stub_screen_check(
    monkeypatch: pytest.MonkeyPatch, op_cls: type, phases: list[dict],
) -> None:
    """认画面打桩(不跑真识别):按剧本当前帧的画面名应答,画面名不在候选列表里
    返回 None(与框架认不出画面一致);区域级判定不受影响,照真识别跑。"""
    def _fake_check_screen(self, screen=None, screen_name_list=None, crop_first=True):
        current = phases[self.ctx.controller.phase_idx]['frame'][0]
        if screen_name_list is not None and current in screen_name_list:
            return current
        return None

    monkeypatch.setattr(op_cls, 'check_and_update_current_screen', _fake_check_screen)


def _stub_save_screenshot(monkeypatch: pytest.MonkeyPatch, op_cls: type) -> None:
    """失败留证 no-op:不桩会真实写盘到 .debug(测试零真实副作用)。"""
    monkeypatch.setattr(op_cls, 'save_screenshot', lambda self, *a, **k: '')


def test_validate_stage(test_context: SrTestContext) -> None:
    """stage 不在四个取值里抛 ValueError,消息列出全部可用值;合法值构造不抛。"""
    with pytest.raises(ValueError, match='knight_1'):
        TlAaLaunchChallenge(test_context, stage='knight_4')
    with pytest.raises(ValueError, match='king'):
        TlAaLaunchChallenge(test_context, stage='knight')
    for stage in ('knight_1', 'knight_2', 'knight_3', 'king'):
        op = TlAaLaunchChallenge(test_context, stage=stage)
        assert op._stage == stage


def test_node_graph_three_nodes_three_edges(test_context: SrTestContext) -> None:
    """3 节点 3 条边:入口分发按 KNIGHT_READY/KING_READY 分流,切到目标骑士
    默认成功到点前往挑战;点前往挑战是终点(无出边)。"""
    op = TlAaLaunchChallenge(test_context, stage='knight_1')
    start, nodes, edges = op._analyse_node_annotations()
    node_names = {n.cn for n in nodes}
    assert start is not None and start.cn == '入口分发', f'起始节点应为入口分发:{start}'
    assert node_names == {'入口分发', '切到目标骑士', '点前往挑战'}, f'节点集不对:{node_names}'
    expected = [
        ('入口分发', '切到目标骑士', 'KNIGHT_READY', True),
        ('入口分发', '点前往挑战', 'KING_READY', True),
        ('切到目标骑士', '点前往挑战', None, True),
    ]
    assert len(edges) == 3, f'应恰 3 条边:{[(e.node_from.cn, e.node_to.cn) for e in edges]}'
    for from_cn, to_cn, status, success in expected:
        matched = [e for e in edges
                   if e.node_from.cn == from_cn and e.node_to.cn == to_cn
                   and e.status == status and e.success == success]
        assert len(matched) == 1, f'边 {from_cn} --{status}--> {to_cn} 应唯一'


@pytest.mark.parametrize('case', ['knight_2', 'king'])
def test_full_chain_success(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """全链:骑士二从「骑士一」帧起跑,点一次「按钮-骑士二」切过去(序号证据
    真识别:点以前不中、到骑士二帧才中),再点一次「前往挑战」到简报帧成功;
    王棋零下切骑士,点一次「前往挑战」到简报帧成功。三条边各走到一次。"""
    if case == 'knight_2':
        frames = [_K1_FRAME, _K2_FRAME, _BRIEF_K1_FRAME]
        phases = [
            {'frame': _K1_FRAME, 'exit': ('on_click_in', _KNIGHT_SCREEN, '按钮-骑士二')},
            {'frame': _K2_FRAME, 'exit': ('on_click_in', _KNIGHT_SCREEN, '按钮-前往挑战')},
            {'frame': _BRIEF_K1_FRAME},
        ]
        stage = 'knight_2'
    else:
        frames = [_KING_FRAME, _BRIEF_KING_FRAME]
        phases = [
            {'frame': _KING_FRAME, 'exit': ('on_click_in', _KING_SCREEN, '按钮-前往挑战')},
            {'frame': _BRIEF_KING_FRAME},
        ]
        stage = 'king'
    _require_screens(test_context, frames)
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, TlAaLaunchChallenge, phases)
    _stub_save_screenshot(monkeypatch, TlAaLaunchChallenge)
    op = _WatchedLaunch(test_context, stage=stage)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == '已发起挑战', (
        f'[{case}] 全链应成功且状态为已发起挑战:{result.status!r}')
    # 两个起点画面的「按钮-前往挑战」矩形同位重叠,按本 case 的起点画面分口径数
    launch_screen = _KNIGHT_SCREEN if case == 'knight_2' else _KING_SCREEN
    assert _clicks_in(test_context, fixture_controller,
                      launch_screen, '按钮-前往挑战') == 1, (
        f'[{case}] 应恰点 1 次前往挑战:{fixture_controller.recorded_clicks}')
    if case == 'knight_2':
        # 序号证据走真识别:骑士一帧上「标题-骑士二行」不中才点了 1 次切过去,
        # 到骑士二帧命中(实机整行读成「骑士（二)」,序号「二」照样命中)
        assert op._switch_clicks == 1, f'切骑士应恰点 1 次:{op._switch_clicks}'
        assert _clicks_in(test_context, fixture_controller,
                          _KNIGHT_SCREEN, '按钮-骑士二') == 1, (
            f'应恰点 1 次骑士二:{fixture_controller.recorded_clicks}')
    else:
        for button in ('按钮-骑士一', '按钮-骑士二', '按钮-骑士三'):
            assert _clicks_in(test_context, fixture_controller,
                              _KNIGHT_SCREEN, button) == 0, (
                f'[king] 王棋不应点骑士数字按钮:{fixture_controller.recorded_clicks}')


def test_switch_limit_never_launches_without_arrival(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """切骑士上限:画面一直停在骑士一帧(序号证据一直不中),点满 6 次
    「按钮-骑士二」转失败,不点第 7 次,「按钮-前往挑战」零点击(没切过去绝不发起)。"""
    _require_screens(test_context, [_K1_FRAME])
    phases = [{'frame': _K1_FRAME}]
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, TlAaLaunchChallenge, phases)
    _stub_save_screenshot(monkeypatch, TlAaLaunchChallenge)
    op = _WatchedLaunch(test_context, stage='knight_2')
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, f'没切过去应转失败:{result.status!r}'
    assert f'点了 {_SWITCH_LIMIT} 次 按钮-骑士二' in (result.status or ''), (
        f'失败消息应写明点了 {_SWITCH_LIMIT} 次按钮-骑士二:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller,
                      _KNIGHT_SCREEN, '按钮-骑士二') == _SWITCH_LIMIT, (
        f'应点满 {_SWITCH_LIMIT} 次即停,不再点第 {_SWITCH_LIMIT + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _KNIGHT_SCREEN, '按钮-前往挑战') == 0, (
        f'没切过去绝不点前往挑战:{fixture_controller.recorded_clicks}')


def test_sixth_switch_then_launch_succeeds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第 6 次边界:前 5 次点完画面不动,第 6 次点完切到骑士二帧,序号对上算切到,
    接着发起成功——上限判断在到达验证之后,第 6 次的结果验得到。"""
    _require_screens(test_context, [_K1_FRAME, _K2_FRAME, _BRIEF_K1_FRAME])
    phases = [
        {'frame': _K1_FRAME, 'exit': ('on_click_in', _KNIGHT_SCREEN, '按钮-骑士二')}
        for _ in range(_SWITCH_LIMIT)
    ]
    phases.append({'frame': _K2_FRAME, 'exit': ('on_click_in', _KNIGHT_SCREEN, '按钮-前往挑战')})
    phases.append({'frame': _BRIEF_K1_FRAME})
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, TlAaLaunchChallenge, phases)
    _stub_save_screenshot(monkeypatch, TlAaLaunchChallenge)
    op = _WatchedLaunch(test_context, stage='knight_2')
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == '已发起挑战', (
        f'第 {_SWITCH_LIMIT} 次点完切到骑士二应接着发起成功:{result.status!r}')
    assert op._switch_clicks == _SWITCH_LIMIT, (
        f'切骑士计数应恰 {_SWITCH_LIMIT}:{op._switch_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _KNIGHT_SCREEN, '按钮-骑士二') == _SWITCH_LIMIT, (
        f'不应点第 {_SWITCH_LIMIT + 1} 次骑士按钮:{fixture_controller.recorded_clicks}')
    assert _clicks_in(test_context, fixture_controller,
                      _KNIGHT_SCREEN, '按钮-前往挑战') == 1, (
        f'切到后应点 1 次前往挑战:{fixture_controller.recorded_clicks}')


def test_launch_clicks_only_two_with_observe_rounds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """前往挑战只点两下:画面停在起点帧不动,第一下之后 5 轮零点击、第二下之后
    又 5 轮零点击,然后失败,总共恰 2 下点击;第一下没被受理、第二下才出简报的
    剧本成功,也总共恰 2 下。"""
    _require_screens(test_context, [_K1_FRAME, _BRIEF_K1_FRAME])
    # 剧本一:起点帧不动,两下点完仍不出简报 → 失败
    phases = [{'frame': _K1_FRAME}]
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, TlAaLaunchChallenge, phases)
    _stub_save_screenshot(monkeypatch, TlAaLaunchChallenge)
    op = _WatchedLaunch(test_context, stage='knight_1')
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, f'简报一直不出现应转失败:{result.status!r}'
    assert f'点了 {_LAUNCH_LIMIT} 次 按钮-前往挑战' in (result.status or ''), (
        f'失败消息应写明点了 {_LAUNCH_LIMIT} 次:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller,
                      _KNIGHT_SCREEN, '按钮-前往挑战') == _LAUNCH_LIMIT, (
        f'应恰点 {_LAUNCH_LIMIT} 下,不再点第 {_LAUNCH_LIMIT + 1} 下:'
        f'{fixture_controller.recorded_clicks}')
    # 轮次结构:入口 1 + 切骑士 1(序号零点击通过) + 每下点击 1 轮 + 每下点击后
    # 观察 5 轮 + 失败 1;多一轮说明观察守卫少了,少一轮说明没等满观察就点了第二下
    assert op._watchdog_round_count == 2 + _LAUNCH_LIMIT * (1 + 5) + 1, (
        f'轮次结构不对(每下点击后应有 5 轮零点击观察):{op._watchdog_round_count}')

    # 剧本二:第一下没被受理(帧不动),第二下才出简报 → 成功
    phases = [
        {'frame': _K1_FRAME, 'exit': ('on_click_in', _KNIGHT_SCREEN, '按钮-前往挑战')},
        {'frame': _K1_FRAME, 'exit': ('on_click_in', _KNIGHT_SCREEN, '按钮-前往挑战')},
        {'frame': _BRIEF_K1_FRAME},
    ]
    fixture_controller.set_phases(phases)
    _stub_screen_check(monkeypatch, TlAaLaunchChallenge, phases)
    op = _WatchedLaunch(test_context, stage='knight_1')
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == '已发起挑战', (
        f'第二下才出简报的剧本应成功:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller,
                      _KNIGHT_SCREEN, '按钮-前往挑战') == _LAUNCH_LIMIT, (
        f'总共应恰点 {_LAUNCH_LIMIT} 下:{fixture_controller.recorded_clicks}')


def test_entry_fail_messages_two_kinds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """入口失败文案分两种:画面已经在这一局里(骑士简报)只说「跑 TlAaBattle 接着做」,
    绝不教回编队屏重新确认;不在流程里才说怎么到起点画面,并写出实际画面。零点击。"""
    _stub_save_screenshot(monkeypatch, TlAaLaunchChallenge)

    # 剧本一:起点是骑士简报帧(真识别认出简报,不打桩)
    _require_screens(test_context, [_BRIEF_K1_FRAME])
    phases = [{'frame': _BRIEF_K1_FRAME}]
    fixture_controller.set_phases(phases)
    op = _WatchedLaunch(test_context, stage='knight_2')
    op._init_watchdog()
    result = _run_execute(test_context, op)
    assert not result.success, f'画面已在简报应零点击失败:{result.status!r}'
    assert '这一局已经发起过了' in (result.status or ''), (
        f'文案应说这一局已经发起过了:{result.status!r}')
    assert '跑 TlAaBattle 接着做' in (result.status or ''), (
        f'文案应指去跑 TlAaBattle:{result.status!r}')
    assert '先到这一屏' not in (result.status or ''), (
        f'已在流程里时文案不得教回起点画面:{result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'入口失败应零点击:{fixture_controller.recorded_clicks}')

    # 剧本二:起点是选关帧(不在流程里,文案给出期望画面与实际画面)
    _require_screens(test_context, [_SELECT_FRAME])
    phases = [{'frame': _SELECT_FRAME}]
    fixture_controller.set_phases(phases)
    op = _WatchedLaunch(test_context, stage='knight_2')
    op._init_watchdog()
    result = _run_execute(test_context, op)
    assert not result.success, f'不在起点画面应零点击失败:{result.status!r}'
    assert '不在异相仲裁-骑士挑战' in (result.status or ''), (
        f'文案应写出期望的画面:{result.status!r}')
    assert '异相仲裁-选关' in (result.status or ''), (
        f'文案应写出实际停在的画面:{result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'入口失败应零点击:{fixture_controller.recorded_clicks}')


def test_title_ordinal_areas_match_own_frame(test_context: SrTestContext) -> None:
    """R1(真识别):三张骑士挑战屏的帧上,「标题-骑士一行/二行/三行」各只在自己的
    帧上命中(整行会被读成半角括号,只比序号才分得开)。"""
    frames = [_K1_FRAME, _K2_FRAME, _K3_FRAME]
    _require_screens(test_context, frames)
    areas = ['标题-骑士一行', '标题-骑士二行', '标题-骑士三行']
    # 一帧只识别一次的口径:每帧逐区域判一次,结果存表给全部断言共用
    verdicts: dict[tuple[str, str], dict[str, bool]] = {}
    for screen_name, state in frames:
        frame = test_context.load_screen(screen_name, state)
        verdicts[(screen_name, state)] = {
            area: screen_utils.find_area(test_context, frame, screen_name, area)
            == FindAreaResultEnum.TRUE
            for area in areas
        }
    for (screen_name, state), hits in verdicts.items():
        own = f'标题-骑士{state[-1]}行'
        assert hits[own], f'{screen_name}/{state} 应命中自己的序号区域 {own}:{hits}'
        for area, hit in hits.items():
            if area != own:
                assert not hit, f'{screen_name}/{state} 不应命中别的序号区域 {area}:{hits}'


def test_briefing_frames_hide_start_screen_anchors(test_context: SrTestContext) -> None:
    """R2(真识别):三张简报帧上,骑士挑战屏的两个判定锚、王棋编队屏的三个判定锚、
    两个起点画面的「按钮-前往挑战」块全不命中——「前往挑战最多两下、第二下只在
    还认得出起点画面时才点」的前提。"""
    frames = [_BRIEF_K1_FRAME, _BRIEF_KING_FRAME, _BRIEF_KING2_FRAME]
    _require_screens(test_context, frames)
    checks = [
        (_KNIGHT_SCREEN, '标签-敌人特性'),
        (_KNIGHT_SCREEN, '按钮-更换编队'),
        (_KNIGHT_SCREEN, '按钮-前往挑战'),
        (_KING_SCREEN, '标题-异相仲裁行'),
        (_KING_SCREEN, '标题-编队行'),
        (_KING_SCREEN, '按钮-敌方信息'),
        (_KING_SCREEN, '按钮-前往挑战'),
    ]
    verdicts: dict[tuple[str, str], dict[tuple[str, str], bool]] = {}
    for screen_name, state in frames:
        frame = test_context.load_screen(screen_name, state)
        verdicts[(screen_name, state)] = {
            (area_screen, area):
                screen_utils.find_area(test_context, frame, area_screen, area)
                == FindAreaResultEnum.TRUE
            for area_screen, area in checks
        }
    for (screen_name, state), hits in verdicts.items():
        for (area_screen, area), hit in hits.items():
            assert not hit, (
                f'{screen_name}/{state} 上起点画面判定锚 {area_screen}.{area} 应不命中')
