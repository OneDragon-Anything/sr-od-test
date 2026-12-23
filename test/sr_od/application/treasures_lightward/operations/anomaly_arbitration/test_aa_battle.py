"""TlAaBattle(异相仲裁自动战斗并退出)的真识别与流程测试。

锁设计约定(`docs/develop/sr_od/application/treasures_lightward/design.md` §10.4):
- 节点图:7 节点 10 条边;「等待战斗结束」有且只有一条失败边(框架「执行超时」)
  指向「超时收尾」;两个退出节点和「超时收尾」没有出边;
- 超时值:等待窗 > 实测最长一局约 622 秒的两倍,操作单元超时 > 等待窗;
- 打赢全链(三键/两键两种排法):简报 → 节点画面 → 开战(前进 2 秒 + 不带 Alt 的
  画面中心点击)→ 战斗 → 结算页先认排法再点按钮 → 选关;状态第一眼「挑战成功」,
  数据带星数与战斗中最后读数;全程零点击四个挑战类按钮;
- 胜利页星数读不到按轮重读(2 秒一轮、最多 3 轮),到上限不拦退出,状态里
  「没读到 星」后面带「星数到异相仲裁-选关或异相仲裁-骑士挑战屏上看」;
- 波次读数按「现在/总数」结构做规则修正:去前导零、还原被读成「1」的斜杠,
  修不出合法读数返回空值;
- 打输全链:状态第一眼「战斗失败」,带「不是操作出错」「不要自动重新发起」,
  「按钮-再次挑战」零点击;
- 上限:开战 4 次(骑士与王棋节点画面各走一遍)、退出 6 次、没点到 8 轮、
  关简报 6 次、等待连续 12 轮没证据;
- 入口连看三张才下结论;超时收尾连看三张、零点击;
- 真识别:两张胜利页该点的按钮命中、另外三个挑战类按钮不在点击名单;三张战斗帧
  至少一个战斗证据命中、四张动画帧全不命中;三张胜利帧读星数 3、2、3。

流程用例认画面打桩(桩按剧本当前帧的画面名应答);按钮文字、战斗证据、星数等
区域级判定走真识别。帧缺失时整条用例跳过。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import MethodType

import numpy as np
import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from one_dragon.base.operation.operation import Operation
from one_dragon.base.operation.operation_round_result import OperationRoundResultEnum
from one_dragon.utils import cv2_utils
from sr_od.application.treasures_lightward.operations.anomaly_arbitration import (
    battle as aa_battle,
)
from sr_od.application.treasures_lightward.operations.anomaly_arbitration.battle import (
    TlAaBattle,
    _decide_victory_button,
)
from sr_od.context.sr_pc_controller import SrPcController

_SELECT_SCREEN = '异相仲裁-选关'
_BRIEF_SCREEN = '异相仲裁-骑士简报'
_NODE_SCREEN = '异相仲裁-节点画面'
_KING_NODE_SCREEN = '异相仲裁-王棋节点画面'
_VICTORY_SCREEN = '异相仲裁-战斗胜利'
_FAIL_SCREEN = '异相仲裁-战斗失败'
_BRIEF_FRAME = (_BRIEF_SCREEN, '骑士一')
_NODE_FRAME = (_NODE_SCREEN, '骑士一待命')
_KING_NODE_FRAME = (_KING_NODE_SCREEN, '王棋待命')
_BATTLE_FRAME = ('异相仲裁-战斗中', '骑士一开打')
_VICTORY_3KEY_FRAME = (_VICTORY_SCREEN, '默认')
_VICTORY_2KEY_FRAME = (_VICTORY_SCREEN, '末位骑士-两键布局')
_FAIL_FRAME = (_FAIL_SCREEN, '默认')
_SELECT_FRAME = (_SELECT_SCREEN, '默认')
_ATTACK_LIMIT = 4  #: 设计定的开战上限。故意写死、不从被测代码的常量取:常量被改时上限用例要变红
_EXIT_LIMIT = 6  #: 设计定的退出连点上限
_IDLE_LIMIT = 8  #: 设计定的没点到轮数上限
_SCREEN_CENTER = (960, 540)  #: 1920×1080 的画面中心,框架 initiate_attack 的点击位
#: 骑士一开打帧上战斗读区的实读真值(帧上核对于 2026-12-10)
_BATTLE_READINGS = {'wave': '1/2', 'rounds': 0, 'progress': '0%'}
_FIXTURES_DIR = Path(__file__).parents[5] / 'fixtures' / 'anomaly_arbitration'


def _frame_digest(frame) -> str:
    """整帧内容摘要(打桩按内容把帧对回画面名)。"""
    return hashlib.sha256(np.ascontiguousarray(frame).tobytes()).hexdigest()


class _WatchedBattle(WatchdogOperationMixin, TlAaBattle):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx) -> None:
        TlAaBattle.__init__(self, ctx)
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
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    phases: list[dict],
) -> None:
    """认画面打桩(不跑真识别):按「操作单元当前拿着的那一帧」应答其画面名,
    画面名不在候选列表里返回 None(与框架认不出画面一致);区域级判定不受影响,
    照真识别跑。按帧内容对回画面名而非剧本下标:on_polls 的推进发生在截图返回
    之前,节点拿到的头一帧属于上一格剧本,按下标答会答错格。"""
    digest_to_name: dict[str, str] = {}

    def _setup_digests() -> None:
        for phase in phases:
            frame = test_context.load_screen(*phase['frame'])
            digest_to_name[_frame_digest(frame)] = phase['frame'][0]

    seen: dict[int, str] = {}  #: id(截图数组) → 画面名(FixtureController 按帧复用同一数组)

    def _fake_check_screen(self, screen=None, screen_name_list=None, crop_first=True):
        if screen is None:
            return None
        if id(screen) not in seen:
            _setup_digests()
            name = digest_to_name.get(_frame_digest(screen))
            if name is not None:
                seen[id(screen)] = name
        current = seen.get(id(screen))
        if current is not None and (screen_name_list is None or current in screen_name_list):
            return current
        return None

    monkeypatch.setattr(TlAaBattle, 'check_and_update_current_screen', _fake_check_screen)


def _stub_save_screenshot(monkeypatch: pytest.MonkeyPatch) -> None:
    """失败留证 no-op:不桩会真实写盘到 .debug(测试零真实副作用)。"""
    monkeypatch.setattr(TlAaBattle, 'save_screenshot', lambda self, *a, **k: '')


def _spy_click(
    ctrl: FixtureController, monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[int, int, bool, int]]:
    """包装 ctrl.click,记下每次点击的 (x, y, 是否带 Alt, 点击时剧本走到第几帧)。"""
    clicks: list[tuple[int, int, bool, int]] = []
    real_click = ctrl.click

    def _spy(pos=None, press_time=0, pc_alt=False, gamepad_key=None):
        if pos is not None:
            clicks.append((int(pos.x), int(pos.y), bool(pc_alt), ctrl.phase_idx))
        return real_click(pos=pos, press_time=press_time, pc_alt=pc_alt,
                          gamepad_key=gamepad_key)

    monkeypatch.setattr(ctrl, 'click', _spy)
    return clicks


def _stub_move(ctrl: FixtureController, monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """假控制器没有前进(真控制器 SrPcController 才有):补一个只记时长的。"""
    moves: list[float] = []

    def _move(direction, press_time=0, run=False) -> None:
        moves.append(press_time)

    monkeypatch.setattr(ctrl, 'move', _move, raising=False)
    return moves


def _use_real_initiate_attack(
    ctrl: FixtureController, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """让假控制器用真控制器的开战动作(不带 Alt 点画面中心),落到 click 被记下。"""
    monkeypatch.setattr(
        ctrl, 'initiate_attack',
        MethodType(SrPcController.initiate_attack, ctrl), raising=False)


def _assert_no_challenge_button_clicks(
    test_context: SrTestContext, ctrl: FixtureController,
    legit_screen: str, legit_area: str, extra_note: str,
) -> None:
    """没有任何点击落在挑战类按钮的矩形里(再开一场就再花挑战次数)。

    两键页的「按钮-继续挑战」矩形套着「按钮-返回异相仲裁」那块位置,点后者的
    合法点击必然落进前者,按设计口径只数不与合法按钮矩形重叠的部分。"""
    legit_rect = test_context.screen_loader.get_area(legit_screen, legit_area).pc_rect

    def _in(rect, pt) -> bool:
        return rect.x1 <= pt.x <= rect.x2 and rect.y1 <= pt.y <= rect.y2

    for screen_name, area in (
        (_VICTORY_SCREEN, '按钮-重新挑战'),
        (_VICTORY_SCREEN, '按钮-重新挑战-末位布局'),
        (_VICTORY_SCREEN, '按钮-继续挑战'),
        (_FAIL_SCREEN, '按钮-再次挑战'),
    ):
        rect = test_context.screen_loader.get_area(screen_name, area).pc_rect
        bad = [pt for pt in ctrl.recorded_clicks
               if _in(rect, pt) and not _in(legit_rect, pt)]
        assert not bad, (
            f'{extra_note} 有点击落进 {screen_name}.{area}:{bad}')


def test_node_graph_and_timeouts(test_context: SrTestContext) -> None:
    """B1 + B2:7 节点 10 条边;「等待战斗结束」有且只有一条失败边、状态是框架
    「执行超时」、指向「超时收尾」;两个退出节点与「超时收尾」无出边;
    等待窗 > 实测最长一局约 622 秒的两倍,操作单元超时 > 等待窗。"""
    op = TlAaBattle(test_context)
    start, nodes, edges = op._analyse_node_annotations()
    node_names = {n.cn for n in nodes}
    assert start is not None and start.cn == '入口分发', f'起始节点应为入口分发:{start}'
    assert node_names == {'入口分发', '关闭简报', '走近开战', '等待战斗结束',
                          '胜利页退出', '从失败页退回选关', '超时收尾'}, (
        f'节点集不对:{node_names}')
    assert len(edges) == 10, f'应恰 10 条边:{[(e.node_from.cn, e.node_to.cn, e.status) for e in edges]}'
    expected = [
        ('入口分发', '关闭简报', 'AT_BRIEF', True),
        ('入口分发', '走近开战', 'AT_NODE', True),
        ('入口分发', '等待战斗结束', 'AT_BATTLE', True),
        ('入口分发', '胜利页退出', 'AT_VICTORY', True),
        ('入口分发', '从失败页退回选关', 'AT_FAIL', True),
        ('关闭简报', '走近开战', None, True),
        ('走近开战', '等待战斗结束', None, True),
        ('等待战斗结束', '胜利页退出', 'BATTLE_WON', True),
        ('等待战斗结束', '从失败页退回选关', 'BATTLE_LOST', True),
        ('等待战斗结束', '超时收尾', Operation.STATUS_TIMEOUT, False),
    ]
    for from_cn, to_cn, status, success in expected:
        matched = [e for e in edges
                   if e.node_from.cn == from_cn and e.node_to.cn == to_cn
                   and e.status == status and e.success == success]
        assert len(matched) == 1, f'边 {from_cn} --{status}--> {to_cn} 应唯一'
    wait_node = next(n for n in nodes if n.cn == '等待战斗结束')
    assert wait_node.timeout_seconds is not None and wait_node.timeout_seconds > 622 * 2, (
        f'等待窗应大于实测最长一局约 622 秒的两倍:{wait_node.timeout_seconds}')
    assert op.timeout_seconds > wait_node.timeout_seconds, (
        f'操作单元超时应大于等待窗:{op.timeout_seconds} <= {wait_node.timeout_seconds}')
    for end_node in ('胜利页退出', '从失败页退回选关', '超时收尾'):
        assert not [e for e in edges if e.node_from.cn == end_node], (
            f'{end_node} 是终点节点,不应有出边')


@pytest.mark.parametrize('case', ['three_key', 'two_key'])
def test_win_full_chain(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """B3 打赢全链,参数化三键/两键排法。三键:简报帧起跑,点空白关简报,走近
    2 秒 + 不带 Alt 点画面中心开战,战斗帧停两轮(真识别读数),到三键胜利页
    用真识别认出排法点「按钮-退出」回选关:成功,状态第一眼「挑战成功」,数据
    stars 3、rounds 0、last_wave '1/2'、last_progress '0%'(真值 = 骑士一开打帧
    实读)。两键:从两键胜利页起跑,点的是
    「按钮-返回异相仲裁」。开战那一下不带 Alt 且落在「区域-画面中心」里,
    前进时长 2 秒,全程零点击四个挑战类按钮。"""
    if case == 'three_key':
        frames = [_BRIEF_FRAME, _NODE_FRAME, _BATTLE_FRAME, _VICTORY_3KEY_FRAME, _SELECT_FRAME]
        phases = [
            {'frame': _BRIEF_FRAME, 'exit': ('on_click_in', _BRIEF_SCREEN, '区域-空白关闭点')},
            {'frame': _NODE_FRAME, 'exit': ('on_click_in', _NODE_SCREEN, '区域-画面中心')},
            # 走近开战那轮把战斗帧的头一张截走后,等待节点至少还要在战斗帧上巡看两轮
            {'frame': _BATTLE_FRAME, 'exit': ('on_polls', 3)},
            {'frame': _VICTORY_3KEY_FRAME, 'exit': ('on_click_in', _VICTORY_SCREEN, '按钮-退出')},
            {'frame': _SELECT_FRAME},
        ]
    else:
        frames = [_VICTORY_2KEY_FRAME, _SELECT_FRAME]
        phases = [
            {'frame': _VICTORY_2KEY_FRAME, 'exit': ('on_click_in', _VICTORY_SCREEN, '按钮-返回异相仲裁')},
            {'frame': _SELECT_FRAME},
        ]
    _require_screens(test_context, frames)
    fixture_controller.set_phases(phases)
    _stub_screen_check(test_context, monkeypatch, phases)
    _stub_save_screenshot(monkeypatch)
    clicks = _spy_click(fixture_controller, monkeypatch)
    moves = _stub_move(fixture_controller, monkeypatch)
    _use_real_initiate_attack(fixture_controller, monkeypatch)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status.startswith('挑战成功'), (
        f'[{case}] 打赢应成功且状态第一眼是挑战成功:{result.status!r}')
    data = result.data
    assert data['stars'] == 3, f'[{case}] 默认帧三颗星应读出 3:{data}'
    _assert_no_challenge_button_clicks(
        test_context, fixture_controller,
        _VICTORY_SCREEN, '按钮-退出' if case == 'three_key' else '按钮-返回异相仲裁',
        f'[{case}]')
    if case == 'three_key':
        # 骑士一开打帧真值:波次 1/2、消耗轮次 0、棋局进度 0%
        assert data['rounds'] == _BATTLE_READINGS['rounds'], (
            f'战斗中最后读到的消耗轮次应为开打帧实读值:{data}')
        assert data['last_wave'] == _BATTLE_READINGS['wave'], (
            f'波次应为开打帧实读值:{data}')
        assert data['last_progress'] == _BATTLE_READINGS['progress'], (
            f'棋局进度应为开打帧实读值:{data}')
        assert moves == [2], f'走近开战应按住前进键 2 秒:{moves}'
        attack_clicks = [c for c in clicks if c[3] == 1]
        assert len(attack_clicks) == 1, f'开战应恰一下点击:{clicks}'
        assert attack_clicks[0][2] is False, (
            f'开战那一下不得带 Alt(带 Alt 的点击游戏不当成攻击):{clicks}')
        center_rect = test_context.screen_loader.get_area(
            _NODE_SCREEN, '区域-画面中心').pc_rect
        assert center_rect.x1 <= attack_clicks[0][0] <= center_rect.x2 \
            and center_rect.y1 <= attack_clicks[0][1] <= center_rect.y2, (
            f'开战应点在区域-画面中心里:{attack_clicks}')
        assert _clicks_in(test_context, fixture_controller,
                          _BRIEF_SCREEN, '区域-空白关闭点') == 1, (
            f'关简报应恰点 1 次空白关闭点:{fixture_controller.recorded_clicks}')
        assert _clicks_in(test_context, fixture_controller,
                          _VICTORY_SCREEN, '按钮-退出') == 1, (
            f'三键排法应点按钮-退出:{fixture_controller.recorded_clicks}')
        assert _clicks_in(test_context, fixture_controller,
                          _VICTORY_SCREEN, '按钮-返回异相仲裁') == 0, (
            f'三键排法不应点按钮-返回异相仲裁(那块读的是继续挑战):'
            f'{fixture_controller.recorded_clicks}')
    else:
        assert data['rounds'] is None and data['last_wave'] is None, (
            f'两键剧本没进等待节点,战斗读数应全空:{data}')
        assert _clicks_in(test_context, fixture_controller,
                          _VICTORY_SCREEN, '按钮-返回异相仲裁') == 1, (
            f'两键排法应点按钮-返回异相仲裁:{fixture_controller.recorded_clicks}')
        assert _clicks_in(test_context, fixture_controller,
                          _VICTORY_SCREEN, '按钮-退出') == 0, (
            f'两键排法不应点按钮-退出:{fixture_controller.recorded_clicks}')


@pytest.mark.parametrize('case', ['from_fail', 'from_battle'])
def test_lose_full_chain(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """B4 打输全链,参数化两种起点。从失败页起跑:点「按钮-返回异相仲裁」回选关,
    失败收场,状态第一眼「战斗失败」并带「不是操作出错」「不要自动重新发起」,
    没进过等待节点,读数全写「没读到」,stars/rounds 空值;从战斗帧起跑再输:
    状态里带着战斗中最后读数。「按钮-再次挑战」零点击。"""
    if case == 'from_fail':
        frames = [_FAIL_FRAME, _SELECT_FRAME]
        phases = [
            {'frame': _FAIL_FRAME, 'exit': ('on_click_in', _FAIL_SCREEN, '按钮-返回异相仲裁')},
            {'frame': _SELECT_FRAME},
        ]
    else:
        frames = [_BATTLE_FRAME, _FAIL_FRAME, _SELECT_FRAME]
        phases = [
            # 入口那一轮截走头一张后,等待节点还要在战斗帧上巡看一轮把读数带走
            {'frame': _BATTLE_FRAME, 'exit': ('on_polls', 2)},
            {'frame': _FAIL_FRAME, 'exit': ('on_click_in', _FAIL_SCREEN, '按钮-返回异相仲裁')},
            {'frame': _SELECT_FRAME},
        ]
    _require_screens(test_context, frames)
    fixture_controller.set_phases(phases)
    _stub_screen_check(test_context, monkeypatch, phases)
    _stub_save_screenshot(monkeypatch)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, f'[{case}] 打输应返回失败:{result.status!r}'
    assert result.status.startswith('战斗失败'), (
        f'[{case}] 状态第一眼应是战斗失败:{result.status!r}')
    assert '不是操作出错' in (result.status or ''), (
        f'[{case}] 状态应写明不是操作出错:{result.status!r}')
    assert '不要自动重新发起' in (result.status or ''), (
        f'[{case}] 状态应写明不要自动重新发起:{result.status!r}')
    data = result.data
    assert data['stars'] is None, f'[{case}] 打输星数应为空值:{data}'
    assert _clicks_in(test_context, fixture_controller,
                      _FAIL_SCREEN, '按钮-再次挑战') == 0, (
        f'[{case}] 再次挑战零点击:{fixture_controller.recorded_clicks}')
    if case == 'from_fail':
        assert data['rounds'] is None and data['last_wave'] is None \
            and data['last_progress'] is None, f'没进过等待节点读数应全空:{data}'
        assert '没读到' in (result.status or ''), f'读数没读到应写进状态:{result.status!r}'
    else:
        # 骑士一开打帧真值:波次 1/2、消耗轮次 0、棋局进度 0%
        assert data['rounds'] == _BATTLE_READINGS['rounds'], f'读数应带开打帧实读值:{data}'
        assert data['last_wave'] == _BATTLE_READINGS['wave'], f'读数应带开打帧实读值:{data}'
        assert data['last_progress'] == _BATTLE_READINGS['progress'], (
            f'读数应带开打帧实读值:{data}')
        assert _BATTLE_READINGS['wave'] in (result.status or ''), (
            f'状态应带战斗中最后读数:{result.status!r}')


@pytest.mark.parametrize('case', ['knight', 'king'])
def test_attack_limit(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """B5 开战上限:节点画面帧不动,发满 4 次(4 次前进 + 4 次不带 Alt 的中心
    点击)转失败,不发第 5 次,消息带「发起了 4 次攻击」与「可能走过头」;
    第 4 次发完切到战斗帧算进战斗。王棋节点画面那一组另验:入口认得出这一屏
    分到走近开战,一次开战进战斗帧。"""
    node_frame = _NODE_FRAME if case == 'knight' else _KING_NODE_FRAME
    node_screen = _NODE_SCREEN if case == 'knight' else _KING_NODE_SCREEN
    _require_screens(test_context, [node_frame, _BATTLE_FRAME, _FAIL_FRAME, _SELECT_FRAME])
    clicks = _spy_click(fixture_controller, monkeypatch)
    moves = _stub_move(fixture_controller, monkeypatch)
    _use_real_initiate_attack(fixture_controller, monkeypatch)
    _stub_save_screenshot(monkeypatch)

    # 剧本一:画面不动,发满 4 次转失败
    phases = [{'frame': node_frame}]
    fixture_controller.set_phases(phases)
    _stub_screen_check(test_context, monkeypatch, phases)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)
    assert not result.success, f'[{case}] 一直没进战斗应转失败:{result.status!r}'
    assert f'发起了 {_ATTACK_LIMIT} 次攻击' in (result.status or ''), (
        f'[{case}] 失败消息应写明发起了几次攻击:{result.status!r}')
    assert '可能走过头' in (result.status or ''), (
        f'[{case}] 失败消息应提醒可能走过头:{result.status!r}')
    rect = test_context.screen_loader.get_area(node_screen, '区域-画面中心').pc_rect
    attacks = [c for c in clicks if rect.x1 <= c[0] <= rect.x2 and rect.y1 <= c[1] <= rect.y2]
    assert len(attacks) == _ATTACK_LIMIT, (
        f'[{case}] 应发满 {_ATTACK_LIMIT} 次即停,不再点第 {_ATTACK_LIMIT + 1} 下:{clicks}')
    assert moves == [2] * _ATTACK_LIMIT, f'[{case}] 每轮前进 2 秒:{moves}'

    # 剧本二:第 4 次发完切到战斗帧 → 进入等待 → 失败页 → 选关
    phases = [
        {'frame': node_frame, 'exit': ('on_click_in', node_screen, '区域-画面中心')},
        {'frame': _BATTLE_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _FAIL_FRAME, 'exit': ('on_click_in', _FAIL_SCREEN, '按钮-返回异相仲裁')},
        {'frame': _SELECT_FRAME},
    ]
    fixture_controller.set_phases(phases)
    _stub_screen_check(test_context, monkeypatch, phases)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)
    assert not result.success and result.status.startswith('战斗失败'), (
        f'[{case}] 第 4 次发完进战斗后应走到打输收场:{result.status!r}')
    _assert_no_challenge_button_clicks(
        test_context, fixture_controller, _FAIL_SCREEN, '按钮-返回异相仲裁', f'[{case}]')


@pytest.mark.parametrize('case', ['three_key', 'two_key', 'fail'])
def test_exit_limit_and_sixth_click(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """B6 退出上限与第 6 次边界,参数化三键/两键/失败页:页面不动点满 6 次转失败、
    不点第 7 次,消息带「点了 6 次」和按钮名;前 5 次不动、第 6 次点完到选关帧算
    退出。胜利页两组另断言另外三个挑战类按钮零点击。"""
    if case == 'three_key':
        page_frame, page_screen, button = _VICTORY_3KEY_FRAME, _VICTORY_SCREEN, '按钮-退出'
    elif case == 'two_key':
        page_frame, page_screen, button = _VICTORY_2KEY_FRAME, _VICTORY_SCREEN, '按钮-返回异相仲裁'
    else:
        page_frame, page_screen, button = _FAIL_FRAME, _FAIL_SCREEN, '按钮-返回异相仲裁'
    _require_screens(test_context, [page_frame, _SELECT_FRAME])
    _stub_save_screenshot(monkeypatch)

    # 剧本一:页面不动,点满 6 次转失败
    phases = [{'frame': page_frame}]
    fixture_controller.set_phases(phases)
    _stub_screen_check(test_context, monkeypatch, phases)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)
    assert not result.success, f'[{case}] 页面不动应转失败:{result.status!r}'
    assert f'点了 {_EXIT_LIMIT} 次 {button}' in (result.status or ''), (
        f'[{case}] 失败消息应写明点了 {_EXIT_LIMIT} 次哪个按钮:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller, page_screen, button) == _EXIT_LIMIT, (
        f'[{case}] 应点满 {_EXIT_LIMIT} 次即停,不再点第 {_EXIT_LIMIT + 1} 次:'
        f'{fixture_controller.recorded_clicks}')
    if case in ('three_key', 'two_key'):
        _assert_no_challenge_button_clicks(
            test_context, fixture_controller, page_screen, button, f'[{case}]')

    # 剧本二:前 5 次不动、第 6 次点完到选关帧,算退出
    phases = [
        {'frame': page_frame, 'exit': ('on_click_in', page_screen, button)}
        for _ in range(_EXIT_LIMIT)
    ]
    phases.append({'frame': _SELECT_FRAME})
    fixture_controller.set_phases(phases)
    _stub_screen_check(test_context, monkeypatch, phases)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)
    if case == 'fail':
        assert not result.success and result.status.startswith('战斗失败'), (
            f'[{case}] 第 {_EXIT_LIMIT} 次点完回选关应以打输收场:{result.status!r}')
    else:
        assert result.success and result.status.startswith('挑战成功'), (
            f'[{case}] 第 {_EXIT_LIMIT} 次点完回选关应算退出:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller, page_screen, button) == _EXIT_LIMIT, (
        f'[{case}] 不应点第 {_EXIT_LIMIT + 1} 次:{fixture_controller.recorded_clicks}')


def test_unknown_victory_layout_and_off_settlement(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B7:桩把选关帧谎报成「异相仲裁-战斗胜利」,上面既读不到「返回异相仲裁」
    也读不到「继续挑战」→ 不点,8 轮没点到后转失败,消息带「没找到可点的
    按钮-退出 或 按钮-返回异相仲裁」;谎报成认不出画面 → 8 轮零点击后转失败,
    消息带「既不是异相仲裁-选关也不是结算页」。"""
    _require_screens(test_context, [_SELECT_FRAME])
    _stub_save_screenshot(monkeypatch)

    # 剧本一:全程谎报胜利页(区域判定走真识别:选关帧上三个按钮读不到)
    phases = [{'frame': _SELECT_FRAME}]
    fixture_controller.set_phases(phases)

    def _lie_victory(self, screen=None, screen_name_list=None, crop_first=True):
        return '异相仲裁-战斗胜利'

    monkeypatch.setattr(TlAaBattle, 'check_and_update_current_screen', _lie_victory)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)
    assert not result.success, f'没见过的排法应转失败:{result.status!r}'
    assert '没找到可点的 按钮-退出 或 按钮-返回异相仲裁' in (result.status or ''), (
        f'失败消息应写明没找到可点按钮:{result.status!r}')
    assert '没有点重新挑战和继续挑战' in (result.status or ''), (
        f'失败消息应写明没点挑战类按钮:{result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'没见过的排法应零点击:{fixture_controller.recorded_clicks}')

    # 剧本二:第一次谎报胜利页放行入口,之后谎报认不出画面
    phases = [{'frame': _SELECT_FRAME}]
    fixture_controller.set_phases(phases)
    calls: list[int] = []

    def _lie_then_unknown(self, screen=None, screen_name_list=None, crop_first=True):
        calls.append(1)
        if len(calls) == 1:
            return '异相仲裁-战斗胜利'
        return None

    monkeypatch.setattr(TlAaBattle, 'check_and_update_current_screen', _lie_then_unknown)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)
    assert not result.success, f'停在别的画面应转失败:{result.status!r}'
    assert '既不是异相仲裁-选关也不是结算页' in (result.status or ''), (
        f'失败消息应写明停在别的画面:{result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'认不出画面应零点击干等:{fixture_controller.recorded_clicks}')


def test_wait_no_evidence_twelve_rounds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B8:入口谎报战斗中放行,等待时桩把画面谎报成认不出、战斗证据也读不到:
    连续 12 轮后失败,消息带「既没有结算页、也读不到战斗界面的文字」,全程零点击。"""
    _require_screens(test_context, [_SELECT_FRAME])
    phases = [{'frame': _SELECT_FRAME}]
    fixture_controller.set_phases(phases)
    calls: list[int] = []

    def _lie_unknown_after_entry(self, screen=None, screen_name_list=None, crop_first=True):
        calls.append(1)
        if len(calls) == 1:
            return '异相仲裁-战斗中'
        return None

    monkeypatch.setattr(TlAaBattle, 'check_and_update_current_screen', _lie_unknown_after_entry)
    monkeypatch.setattr(aa_battle.flow_probe, 'has_battle_evidence', lambda ctx, screen: False)
    _stub_save_screenshot(monkeypatch)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, f'连续没证据应转失败:{result.status!r}'
    assert '既没有结算页、也读不到战斗界面的文字' in (result.status or ''), (
        f'失败消息应写明连续没证据:{result.status!r}')
    assert op._no_evidence_rounds == 12, f'没证据轮数应恰 12:{op._no_evidence_rounds}'
    assert fixture_controller.recorded_clicks == [], (
        f'等待全程零点击:{fixture_controller.recorded_clicks}')


def test_close_briefing_limit(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B9 关简报上限:简报帧不动,点满 6 次「区域-空白关闭点」转失败,不点第 7 次。"""
    _require_screens(test_context, [_BRIEF_FRAME])
    phases = [{'frame': _BRIEF_FRAME}]
    fixture_controller.set_phases(phases)
    _stub_screen_check(test_context, monkeypatch, phases)
    _stub_save_screenshot(monkeypatch)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, f'简报关不掉应转失败:{result.status!r}'
    assert '点了 6 次 区域-空白关闭点' in (result.status or ''), (
        f'失败消息应写明点了 6 次空白关闭点:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller,
                      _BRIEF_SCREEN, '区域-空白关闭点') == 6, (
        f'应点满 6 次即停,不点第 7 次:{fixture_controller.recorded_clicks}')


def test_entry_needs_three_frames(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B10 入口连看三张:战斗帧起跑,前两张桩让画面认不出、战斗证据读不到,
    第三张读到战斗证据 → 入口分到等待节点接着走到选关成功,入口零点击;
    三张都没有结论 → 零点击失败,消息带着技能动画那一句。"""
    _require_screens(test_context, [_BATTLE_FRAME, _VICTORY_3KEY_FRAME, _SELECT_FRAME])
    _stub_save_screenshot(monkeypatch)

    def _real_unless_battle_screen(self, screen=None, screen_name_list=None, crop_first=True):
        real = Operation.check_and_update_current_screen(
            self, screen, screen_name_list=screen_name_list, crop_first=crop_first)
        if real == '异相仲裁-战斗中':
            return None  # 谎报战斗画面认不出,逼入口走战斗证据
        return real

    # 剧本一:前两次证据读不到,第三次读到
    phases = [
        {'frame': _BATTLE_FRAME, 'exit': ('on_polls', 3)},
        {'frame': _VICTORY_3KEY_FRAME, 'exit': ('on_click_in', _VICTORY_SCREEN, '按钮-退出')},
        {'frame': _SELECT_FRAME},
    ]
    fixture_controller.set_phases(phases)
    monkeypatch.setattr(TlAaBattle, 'check_and_update_current_screen', _real_unless_battle_screen)
    evidence_calls: list[int] = []

    def _fake_evidence(ctx, screen):
        evidence_calls.append(1)
        return len(evidence_calls) >= 3  # 前两张读不到,第三张读到

    monkeypatch.setattr(aa_battle.flow_probe, 'has_battle_evidence', _fake_evidence)
    clicks = _spy_click(fixture_controller, monkeypatch)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status.startswith('挑战成功'), (
        f'第三张读到战斗证据应接着打完并成功:{result.status!r}')
    assert not [c for c in clicks if c[3] == 0], (
        f'入口应零点击:{clicks}')

    # 剧本二:三张都没有结论
    phases = [{'frame': _BATTLE_FRAME}]
    fixture_controller.set_phases(phases)
    monkeypatch.setattr(TlAaBattle, 'check_and_update_current_screen', _real_unless_battle_screen)
    monkeypatch.setattr(aa_battle.flow_probe, 'has_battle_evidence', lambda ctx, screen: False)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, f'三张都没有结论应失败:{result.status!r}'
    assert '多半是战斗里的技能动画' in (result.status or ''), (
        f'失败消息应带技能动画那一句:{result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'入口失败应零点击:{fixture_controller.recorded_clicks}')


def test_timeout_wrap_up_zero_clicks(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B11 超时收尾(直接调用收尾节点):战斗帧上失败消息带「战斗没结束」和最后
    读数;选关帧上带「停在异相仲裁-选关」;前两张读不到、第三张读到战斗证据的
    剧本也算在战斗里;三种都零点击。"""
    _require_screens(test_context, [_BATTLE_FRAME, _SELECT_FRAME])
    _stub_save_screenshot(monkeypatch)

    def _real_unless_battle_screen(self, screen=None, screen_name_list=None, crop_first=True):
        real = Operation.check_and_update_current_screen(
            self, screen, screen_name_list=screen_name_list, crop_first=crop_first)
        if real == '异相仲裁-战斗中' and screen_name_list is not None:
            return None  # 流程画面谎报认不出;全量搜(None)照真识别,选关帧能认出
        return real

    monkeypatch.setattr(TlAaBattle, 'check_and_update_current_screen', _real_unless_battle_screen)

    # 剧本一:战斗帧,证据一直读得到 → 算在战斗里,消息带最后读数
    phases = [{'frame': _BATTLE_FRAME}]
    fixture_controller.set_phases(phases)
    monkeypatch.setattr(aa_battle.flow_probe, 'has_battle_evidence', lambda ctx, screen: True)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    op.last_screenshot = fixture_controller.current_frame
    op._last_wave = _BATTLE_READINGS['wave']
    op._last_rounds = _BATTLE_READINGS['rounds']
    op._last_progress = _BATTLE_READINGS['progress']
    op._wait_start_time = __import__('time').time() - 1805
    with fast_sleep(op):
        result = op._timeout_wrap_up()
    assert not result.is_success and '战斗没结束' in (result.status or ''), (
        f'战斗帧收尾应报战斗没结束:{result.status!r}')
    assert _BATTLE_READINGS['wave'] in (result.status or ''), (
        f'收尾消息应带最后读数:{result.status!r}')

    # 剧本二:选关帧,流程画面认不出但全量搜认得出 → 停在异相仲裁-选关
    phases = [{'frame': _SELECT_FRAME}]
    fixture_controller.set_phases(phases)
    monkeypatch.setattr(aa_battle.flow_probe, 'has_battle_evidence', lambda ctx, screen: False)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    op.last_screenshot = fixture_controller.current_frame
    op._wait_start_time = __import__('time').time() - 1805
    with fast_sleep(op):
        result = op._timeout_wrap_up()
    assert not result.is_success and '停在异相仲裁-选关' in (result.status or ''), (
        f'选关帧收尾应写明停在选关:{result.status!r}')

    # 剧本三:前两张读不到、第三张读到战斗证据 → 也算在战斗里
    phases = [{'frame': _BATTLE_FRAME}]
    fixture_controller.set_phases(phases)
    evidence_calls: list[int] = []

    def _fake_evidence(ctx, screen):
        evidence_calls.append(1)
        return len(evidence_calls) >= 3

    monkeypatch.setattr(aa_battle.flow_probe, 'has_battle_evidence', _fake_evidence)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    op.last_screenshot = fixture_controller.current_frame
    op._wait_start_time = __import__('time').time() - 1805
    with fast_sleep(op):
        result = op._timeout_wrap_up()
    assert not result.is_success and '战斗没结束' in (result.status or ''), (
        f'第三张读到证据应算在战斗里:{result.status!r}')
    assert fixture_controller.recorded_clicks == [], (
        f'超时收尾三种剧本都应零点击:{fixture_controller.recorded_clicks}')


def test_victory_buttons_on_real_frames(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R3(真识别):三键帧上「按钮-继续挑战」「按钮-退出」命中、「按钮-返回异相
    仲裁」不命中,决定函数返回「按钮-退出」;两键帧相反,决定函数返回
    「按钮-返回异相仲裁」。决定函数只返回这两个区域名之一或空值;即使两键帧上
    「按钮-退出」那块误报命中(模拟按钮淡入时在空白按钮面冒出的字),决定函数
    也必须先认排法、返回「按钮-返回异相仲裁」。"""
    _require_screens(test_context, [_VICTORY_3KEY_FRAME, _VICTORY_2KEY_FRAME])
    verdicts = {}
    for screen_name, state in (_VICTORY_3KEY_FRAME, _VICTORY_2KEY_FRAME):
        frame = test_context.load_screen(screen_name, state)
        verdicts[state] = {
            '退出': _decide_victory_button(test_context, frame),
            '按钮-退出': aa_battle._find_area(test_context, frame, _VICTORY_SCREEN, '按钮-退出'),
            '按钮-继续挑战': aa_battle._find_area(test_context, frame, _VICTORY_SCREEN, '按钮-继续挑战'),
            '按钮-返回异相仲裁': aa_battle._find_area(
                test_context, frame, _VICTORY_SCREEN, '按钮-返回异相仲裁'),
        }
    three = verdicts['默认']
    assert three['按钮-退出'] and three['按钮-继续挑战'] and not three['按钮-返回异相仲裁'], (
        f'三键帧的按钮命中应为 退出+继续挑战、无返回异相仲裁:{three}')
    assert three['退出'] == '按钮-退出', f'三键帧应点按钮-退出:{three}'
    two = verdicts['末位骑士-两键布局']
    assert two['按钮-返回异相仲裁'] and not two['按钮-退出'] and not two['按钮-继续挑战'], (
        f'两键帧的按钮命中应只有返回异相仲裁:{two}')
    assert two['退出'] == '按钮-返回异相仲裁', f'两键帧应点按钮-返回异相仲裁:{two}'
    for state, verdict in verdicts.items():
        assert verdict['退出'] in (None, '按钮-退出', '按钮-返回异相仲裁'), (
            f'[{state}] 决定函数不得返回挑战类按钮:{verdict}')

    # 排法守卫:两键帧上「按钮-退出」误报命中时,先认排法的函数仍只点返回异相仲裁
    frame = test_context.load_screen(*_VICTORY_2KEY_FRAME)
    real_find = aa_battle._find_area

    def _lie_exit(ctx, screen, screen_name, area_name):
        if area_name == '按钮-退出':
            return True  # 模拟淡入时空白按钮面冒出「退出」二字的误报
        return real_find(ctx, screen, screen_name, area_name)

    monkeypatch.setattr(aa_battle, '_find_area', _lie_exit)
    assert _decide_victory_button(test_context, frame) == '按钮-返回异相仲裁', (
        '两键排法下即使按钮-退出误报命中,也必须先认排法点按钮-返回异相仲裁')


def test_battle_evidence_and_animation_frames(test_context: SrTestContext) -> None:
    """R4(真识别):三张战斗帧上战斗证据至少一个标签命中;四张动画帧两个全不
    命中;拿动画帧跑等待节点的一轮,走的是「没证据轮数」加一。"""
    battle_states = ('骑士一开打', '骑士一-第二波', '王棋-棋局进度31')
    _require_screens(test_context, [('异相仲裁-战斗中', state) for state in battle_states])
    verdicts = {}
    for state in battle_states:
        frame = test_context.load_screen('异相仲裁-战斗中', state)
        verdicts[state] = aa_battle.flow_probe.has_battle_evidence(test_context, frame)
    for state, hit in verdicts.items():
        assert hit, f'{state} 应读到战斗证据:{verdicts}'

    animation_names = ('战斗动画-骑士一大招', '战斗动画-王棋-大招',
                       '战斗动画-王棋-深度学习中', '战斗动画-王棋-阿哈大招')
    frames = {}
    for name in animation_names:
        path = _FIXTURES_DIR / f'{name}.webp'
        if not path.exists():
            pytest.skip(f'动画帧缺失:test/fixtures/anomaly_arbitration/{name}.webp')
        frames[name] = cv2_utils.read_image(str(path))
    for name, frame in frames.items():
        assert not aa_battle.flow_probe.has_battle_evidence(test_context, frame), (
            f'{name} 是技能动画帧,战斗证据两个标签都不应命中')

    op = TlAaBattle(test_context)
    op.last_screenshot = frames['战斗动画-骑士一大招']
    result = op._wait_battle_end()
    assert result.result == OperationRoundResultEnum.WAIT, (
        f'动画帧的一轮应返回等待(单帧读不到不下结论):{result.status!r}')
    assert op._no_evidence_rounds == 1, (
        f'动画帧的一轮应走没证据轮数加一:{op._no_evidence_rounds}')


def test_read_stars_on_real_frames(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R5(真识别):三张胜利帧读出 3、2、3;槽位被别的东西盖住时整项读成空值。"""
    _require_screens(test_context, [_VICTORY_3KEY_FRAME, _VICTORY_2KEY_FRAME])
    verdicts = {}
    for screen_name, state in (_VICTORY_3KEY_FRAME,
                               (_VICTORY_SCREEN, '骑士二-两星'), _VICTORY_2KEY_FRAME):
        frame = test_context.load_screen(screen_name, state)
        verdicts[state] = aa_battle._read_stars(test_context, frame)
    assert verdicts['默认'] == 3, f'默认帧应读出 3 星:{verdicts}'
    assert verdicts['骑士二-两星'] == 2, f'骑士二-两星帧应读出 2 星:{verdicts}'
    assert verdicts['末位骑士-两键布局'] == 3, f'末位骑士帧应读出 3 星:{verdicts}'

    # 槽位被盖住:把默认帧的槽位 1 整块涂成与金灰都无关的颜色,星数应读成空值
    frame = test_context.load_screen(*_VICTORY_3KEY_FRAME).copy()
    rect = test_context.screen_loader.get_area(_VICTORY_SCREEN, '区域-星级槽1').rect
    frame[rect.y1:rect.y2, rect.x1:rect.x2] = (30, 200, 30)
    assert aa_battle._read_stars(test_context, frame) is None, (
        '槽位被光效之类盖住时星数应整项读成空值,不硬凑')


def test_stars_reread_then_exit(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """胜利页星数按轮重读(实机 live-12 首帧读空):第一轮读空时等 2 秒重读、
    第二轮读到 2 星后照常点退出回选关,状态不带「星数到」提醒、不带「没读到」;
    连续读空到 3 轮上限不拦退出——照点退出回选关、成功收场,状态写
    「没读到 星」并带「星数到异相仲裁-选关或异相仲裁-骑士挑战屏上看」,
    数据 stars 空值,读数恰 3 轮即停。"""
    _require_screens(test_context, [_VICTORY_2KEY_FRAME, _SELECT_FRAME])
    _stub_save_screenshot(monkeypatch)

    # 剧本一:第一轮读空、第二轮读到 2 星
    phases = [
        {'frame': _VICTORY_2KEY_FRAME, 'exit': ('on_click_in', _VICTORY_SCREEN, '按钮-返回异相仲裁')},
        {'frame': _SELECT_FRAME},
    ]
    fixture_controller.set_phases(phases)
    _stub_screen_check(test_context, monkeypatch, phases)
    calls: list[int] = []

    def _fail_then_two(ctx, screen):
        calls.append(1)
        return 2 if len(calls) >= 2 else None

    monkeypatch.setattr(aa_battle, '_read_stars', _fail_then_two)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status.startswith('挑战成功'), (
        f'第二轮读到星数应照常成功退出:{result.status!r}')
    assert len(calls) == 2, f'第一轮读空应重读一轮,共读 2 次:{calls}'
    assert result.data['stars'] == 2, f'重读到的星数应进返回数据:{result.data}'
    assert '没读到 星' not in (result.status or '') and '星数到' not in (result.status or ''), (
        f'读到了就不该带没读到 星与看屏提醒:{result.status!r}')
    assert _clicks_in(test_context, fixture_controller,
                      _VICTORY_SCREEN, '按钮-返回异相仲裁') == 1, (
        f'读到星数后应点退出:{fixture_controller.recorded_clicks}')

    # 剧本二:三轮全读空,到上限不拦退出
    phases = [
        {'frame': _VICTORY_2KEY_FRAME, 'exit': ('on_click_in', _VICTORY_SCREEN, '按钮-返回异相仲裁')},
        {'frame': _SELECT_FRAME},
    ]
    fixture_controller.set_phases(phases)
    _stub_screen_check(test_context, monkeypatch, phases)
    calls = []

    def _always_none(ctx, screen):
        calls.append(1)
        return None

    monkeypatch.setattr(aa_battle, '_read_stars', _always_none)
    op = _WatchedBattle(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status.startswith('挑战成功'), (
        f'星数读不到不拦退出,应照常成功:{result.status!r}')
    assert len(calls) == 3, f'读数应恰 3 轮即停,不读第 4 轮:{calls}'
    assert '没读到 星' in (result.status or ''), (
        f'读不到时状态应照旧写没读到 星:{result.status!r}')
    assert '星数到异相仲裁-选关或异相仲裁-骑士挑战屏上看' in (result.status or ''), (
        f'读不到时状态应提醒到别的屏上看:{result.status!r}')
    assert result.data['stars'] is None, f'读不到时数据 stars 应是空值:{result.data}'
    assert _clicks_in(test_context, fixture_controller,
                      _VICTORY_SCREEN, '按钮-返回异相仲裁') == 1, (
        f'读不到也应点退出回选关:{fixture_controller.recorded_clicks}')


def test_normalize_wave_text() -> None:
    """波次读数的规则修正(「现在/总数」结构,实机 live-12 两次读成「01/1」):
    去前导零、「/」被读成「1」的还原(两侧都是 1-9 个位才拆)、
    还原不了的读串(带小图标读出的杂串、位数不对)返回空值。"""
    cases = {
        '1/2': '1/2',
        '2/2': '2/2',
        '01/1': '1/1',
        '001/03': '1/3',
        '112': '1/2',
        '111': '1/1',
        '212': '2/2',
        '272': None,
        '12': None,
        '1111': None,
        '': None,
    }
    for text, expected in cases.items():
        actual = aa_battle._normalize_wave_text(text)
        assert actual == expected, f'波次「{text}」应修正成 {expected},实际 {actual}'
