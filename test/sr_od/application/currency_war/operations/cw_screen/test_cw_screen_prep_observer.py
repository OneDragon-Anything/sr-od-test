"""备战家族画面的观察器测试(镜像 cw_screen_prep_observer.py 的观察器部分)。

锁的设计约定(BattlePrepObserverBase):

- 手动局容器在场 + 干净帧 → 调 observe_prep_screen 写状态,回执可用;画面 op 的入口
  观察与观察器两条路径写进状态容器的字段集一致(两边是同一段代码);
- 四种帧不写、回执原因「画面有遮挡」:上层画面在场、商店开着、合成确认浮层在场、
  金币说明浮层在场;
- 采集停机钩子触发过的帧回执不可用(原因代码进 halt_reason),读数已写入撤不回;
- 模拟后端下不产生回执、不停光标;上下文没接控制器时不停光标;wants_state 只对手动局
  容器为真。

真识别链的用例(三张归档帧各写入一次、两条路径字段集、停机钩子)一条要跑 4–7 秒,
登记在慢速集。帧默认标成离线帧:读数里的双帧门在离线帧下不截图,否则会经假控制器的
截图口读到别的测试留下的画面。采集停机钩子那两条例外——钩子只在实时帧上判,所以用
实时帧语义,把假控制器的画面设成用例自己的帧(见 live_env)。容器用 SimpleNamespace
仿造(观察器只读 session 与 manual 两个字段),session 每测新建 = 状态容器新支。
"""

from __future__ import annotations

import json
import types
from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel import (
    cw_game_state,
    cw_obs_core,
    cw_state_journal,
)
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs import currency_war_cv as cv_mod
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs.cw_observation import (
    reset_phase_round_cache,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_prep import (
    CwScreenPrep,
)
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.context.frame_source import offline_frame
from sr_od.operations.sr_operation import SrOperation

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from cv2.typing import MatLike

#: 归档帧(画面名, 子态)。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_p1r9')
_SKIP_FRAME: tuple[str, str] = ('货币战争-备战-免战', '跳过态')
_TEA_FRAME: tuple[str, str] = ('货币战争-备战-茶歇预告', '茶歇预告态')

#: 有遮挡的归档帧:上层画面在场 / 商店开着 / 合成确认浮层在场(这张帧认出来是选择主角)。
_OCCLUDED_FRAMES: list[tuple[tuple[str, str], str]] = [
    (('货币战争-备战-角色详情', 'char_detail_equipped'), 'upper-screen'),
    (('货币战争-备战-开商店', 'shop_open'), 'shop-open'),
    (('货币战争-备战-合成确认', '合成确认浮层'), 'synthesis-overlay'),
]

#: 测试里状态流水行的运行记录号(任意非空常量:行落盘以运行记录号在场为前提)。
_RUN_ID = 'test_manual_match'

_USABLE = {'written': True, 'reason': None, 'halt_reason': None}
_OCCLUDED = {'written': False, 'reason': pmod.OCCLUDED_FRAME_REASON, 'halt_reason': None}


@pytest.fixture
def manual_env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
               tmp_path: Path) -> Iterator[types.SimpleNamespace]:
    """手动局环境:上下文挂一个手动局容器,状态流水装到 tmp_path,停机钩子触发账、
    节点图标采集防抖表、位面轮次缓存都换成本用例自己的(都是模块级状态,不留给别的
    用例)。状态流水的缓冲阈值调到很大:落盘只可能来自本用例显式调的 flush。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace(), manual=True)
    monkeypatch.setattr(test_context, 'cw_match', match)
    monkeypatch.setattr(cw_obs_core, '_STOP_HOOK_LEDGER', OrderedDict())
    monkeypatch.setattr(pmod, '_NODE_ICON_SHOT_TS', {})
    reset_phase_round_cache()
    journal = tmp_path / 'state' / 'journal.jsonl'
    cw_state_journal.install_state_telemetry(
        journal, flush_every=1_000_000, run_id_provider=lambda: _RUN_ID)
    yield types.SimpleNamespace(ctx=test_context, match=match, journal=journal)
    cw_state_journal.reset_state_telemetry()


def _load(test_context: SrTestContext, frame: tuple[str, str]) -> MatLike:
    """读归档帧;缺帧 skip。"""
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    return test_context.load_screen(*frame)


def _must_not_observe(*args, **kwargs) -> None:  # noqa: ANN001, ANN002
    pytest.fail('这一帧不该写状态,observe_prep_screen 不该被调')


def _count_observe_calls(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """给 observe_prep_screen 包一层计数(真函数照跑),返回计数列表。"""
    calls: list[int] = []
    real = pmod.observe_prep_screen

    def counting(*args, **kwargs):  # noqa: ANN001, ANN002
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(pmod, 'observe_prep_screen', counting)
    return calls


def _journal_rows(journal: Path) -> list[dict]:
    """把状态流水缓冲落盘后读出全部行。"""
    cw_state_journal.flush_pending()
    if not journal.exists():
        return []
    return [json.loads(line) for line in
            journal.read_text(encoding='utf-8').splitlines() if line]


def _rows_written_by(env: types.SimpleNamespace,
                     action: Callable[[], object]) -> list[dict]:
    """``action`` 期间状态流水新增的行。

    容器先建出来再数行:建容器时写的开局种子行不是观察写的,不算进去。
    """
    game_state_of(env.match.session)
    before = len(_journal_rows(env.journal))
    action()
    return _journal_rows(env.journal)[before:]


def _fields_written(rows: list[dict]) -> set[str]:
    return {row['field'] for row in rows if row.get('row') == 'write'}


def _actors_of(rows: list[dict]) -> set[str]:
    return {row['sig']['actor'] for row in rows}


def _make_every_bench_slot_unrecognized(monkeypatch: pytest.MonkeyPatch) -> None:
    """让身份读链认不出任何槽位、每个槽位都判「占用」:备战席上每一槽都是「占着又
    认不出」,召唤物停机钩子确认触发条件(记触发账)。物品槽识别照跑真识别——帧上的
    角色不会被认成占槽物品。"""
    monkeypatch.setattr(identity_mod, 'identify_slots_tiered',
                        lambda *args, **kwargs: [])
    monkeypatch.setattr(cv_mod, 'slot_occupied', lambda screen, x, y: True)


# ===== 干净帧写入一次 =====

def test_clean_prep_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """普通备战帧:观察器调一次 observe_prep_screen 写状态,回执可用。"""
    image = _load(manual_env.ctx, _PREP_FRAME)
    calls = _count_observe_calls(monkeypatch)

    with offline_frame():
        receipt = pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)

    assert calls == [1]
    assert receipt == _USABLE


def test_clean_skip_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """免战帧:免战画面的观察器同样写一次,回执可用。

    期望表现(画面观察器在备战家族画面上写状态):只给普通备战画面配观察器的话,这种
    帧上状态就断了。"""
    image = _load(manual_env.ctx, _SKIP_FRAME)
    calls = _count_observe_calls(monkeypatch)

    with offline_frame():
        receipt = pmod.BattlePrepSkipObserver().observe(manual_env.ctx, image, None)

    assert calls == [1]
    assert receipt == _USABLE


def test_clean_tea_notice_frame_written_once(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """茶歇预告帧:茶歇预告画面的观察器同样写一次,回执可用。"""
    image = _load(manual_env.ctx, _TEA_FRAME)
    calls = _count_observe_calls(monkeypatch)

    with offline_frame():
        receipt = pmod.BattlePrepTeaNoticeObserver().observe(manual_env.ctx, image, None)

    assert calls == [1]
    assert receipt == _USABLE


@pytest.mark.skip(reason='选择主角形态没有归档帧,识别类测试的输入图不许合成;'
                         '实机验证取一张证帧入库(screens/货币战争-备战-选择主角/)以后'
                         '补上这条用例')
def test_clean_select_hero_frame_written_once() -> None:
    """选择主角帧:选择主角画面的观察器写一次,回执可用(等证帧入库后补)。"""


# ===== 两条路径写入的字段集 =====

def test_observer_and_screen_op_write_same_fields(
        manual_env: types.SimpleNamespace) -> None:
    """同一张帧走画面 op 的入口观察与观察器:写进状态容器的字段集一致、写入者相同;
    两路写出的行靠来源名分得开——观察器写的行来源名带 ``@mcp`` 后缀。

    期望表现(画面观察器):观察器调的就是画面 op 观察节点里「读屏 + 写入」那一段
    代码,不是第二套实现;观察器把自己写状态那一段标成 MCP 这条路。画面 op 路径在
    这里按 bot 局算(没有注入「容器是不是手动局的」读取函数)。"""
    image = _load(manual_env.ctx, _PREP_FRAME)
    ctx = manual_env.ctx

    with offline_frame():
        observer_rows = _rows_written_by(
            manual_env, lambda: pmod.BattlePrepObserver().observe(ctx, image, None))
        # 换一个新 session = 新的状态容器,两条路径的行不混在一起。
        manual_env.match.session = types.SimpleNamespace()
        screen_op_rows = _rows_written_by(
            manual_env,
            lambda: CwScreenPrep(ctx)._observe(heavy=True, screen=image))

    observer_fields = _fields_written(observer_rows)
    screen_op_fields = _fields_written(screen_op_rows)
    assert observer_fields, '观察器路径应有写入'
    assert screen_op_fields, '画面 op 路径应有写入'
    assert observer_fields == screen_op_fields

    suffix = cw_game_state.MCP_ACTOR_SUFFIX
    assert _actors_of(observer_rows) == {actor + suffix
                                          for actor in _actors_of(screen_op_rows)}


# ===== 有遮挡的帧不写 =====

@pytest.mark.parametrize('frame', [frame for frame, _kind in _OCCLUDED_FRAMES],
                         ids=[kind for _frame, kind in _OCCLUDED_FRAMES])
def test_occluded_frame_not_written(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
        frame: tuple[str, str]) -> None:
    """上层画面在场 / 商店开着 / 合成确认浮层在场的帧:不写,回执原因「画面有遮挡」。"""
    image = _load(manual_env.ctx, frame)
    monkeypatch.setattr(pmod, 'observe_prep_screen', _must_not_observe)

    with offline_frame():
        receipt = pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)

    assert receipt == _OCCLUDED


def test_shop_open_flag_blocks_even_when_frame_looks_clean(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """开商店的识别标志找得到:不写,原因「画面有遮挡」。

    归档帧造不出「认成备战家族画面、商店却开着」的图(商店面板开着时画面认出来的是
    开商店画面,上一条用例就挡住了);商店开着的判据单独用桩触发:按画面档找区域的
    函数恒答找到。"""
    image = _load(manual_env.ctx, _PREP_FRAME)
    monkeypatch.setattr(pmod, 'observe_prep_screen', _must_not_observe)
    monkeypatch.setattr(pmod, '_find_area', lambda ctx, screen, sn, an: True)

    with offline_frame():
        receipt = pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)

    assert receipt == _OCCLUDED


def test_gold_info_overlay_open_not_written(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """金币说明浮层在场的帧:不写,原因「画面有遮挡」。

    这个浮层没有画面档,「干净的备战帧」判据看不见它,观察器自己多查一道;归档帧造
    不出浮层开着的图,判定函数打桩成「开着」。"""
    image = _load(manual_env.ctx, _PREP_FRAME)
    monkeypatch.setattr(pmod, 'observe_prep_screen', _must_not_observe)
    monkeypatch.setattr(pmod, 'gold_info_overlay_open', lambda ctx, screen: True)

    with offline_frame():
        receipt = pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)

    assert receipt == _OCCLUDED


# ===== 采集停机钩子触发过的帧 =====

_UNUSABLE = {'written': False, 'reason': pmod.UNKNOWN_ITEM_REASON,
             'halt_reason': 'summon_unknown'}


@pytest.fixture
def live_env(manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
             tmp_path: Path) -> types.SimpleNamespace:
    """实时帧语义的环境(给采集停机钩子的用例用)。

    召唤物停机钩子只在实时帧上判「槽位占用且认不出」,离线帧在函数体第一句就早退、
    不记触发账;观察器在实机上跑的也是实时帧。所以这几条用例不标离线帧,改为把实时
    路径上会碰到的三处收口:假控制器的画面由用例设成本用例自己的帧(重读拿到的还是
    同一张,不会读到别的测试留下的画面);留证目录指 tmp_path;停机调用换成记录桩
    (真的运行上下文是全部用例共用的,不能被改成停止状态)。"""
    import sr_od.application.currency_war.kernel.cw_observe as observe_mod
    monkeypatch.setattr(observe_mod, '_SHOT_DIR', tmp_path / 'shots')
    stops: list[dict] = []
    monkeypatch.setattr(manual_env.ctx, 'run_context', types.SimpleNamespace(
        stop_running=lambda **kwargs: stops.append(kwargs)))
    manual_env.stops = stops
    return manual_env


def _use_frame_as_live_screen(env: types.SimpleNamespace,
                              monkeypatch: pytest.MonkeyPatch,
                              image: MatLike) -> None:
    """把假控制器的截图口设成这张帧的副本(副本:控制器截图后会就地涂黑 UID 区)。"""
    monkeypatch.setattr(env.ctx.controller, 'mock_screenshot', image.copy())


def test_frame_with_stop_hook_fired_is_unusable(
        live_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """召唤物停机钩子在这一帧触发过:观察照做(读数撤不回),回执不可用并带原因代码。

    钩子在观察器路径上真触发:它收到的帧就是观察器收到的那个对象,记的账观察器查得到。"""
    image = _load(live_env.ctx, _PREP_FRAME)
    calls = _count_observe_calls(monkeypatch)
    _make_every_bench_slot_unrecognized(monkeypatch)
    _use_frame_as_live_screen(live_env, monkeypatch, image)

    receipt = pmod.BattlePrepObserver().observe(live_env.ctx, image, None)

    assert calls == [1], '钩子触发不拦观察,读数照常写入'
    assert receipt == _UNUSABLE
    assert live_env.stops == [{'reason': 'hook:summon_unknown', 'save_screenshot': True}], \
        '前提:普通备战帧上钩子确实走到了停机'


def test_stop_hook_on_skip_frame_unusable_and_stable_across_reads(
        live_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """免战帧上有认不出的槽位:钩子过不了自己的帧态门(不停机),回执同样不可用;同一张
    帧连读两次,两次回执一样。

    期望表现(按帧记的停机钩子触发账):记账先于钩子内部的各道门,过不了门的帧上账
    也有这一帧——否则认不出的槽位被丢掉了,回执却报成可用。「第二次留证按内容去重、
    钩子不再停」那半边由 obs/test_identity_obs.py 的钩子用例锁。"""
    image = _load(live_env.ctx, _SKIP_FRAME)
    _make_every_bench_slot_unrecognized(monkeypatch)
    _use_frame_as_live_screen(live_env, monkeypatch, image)
    observer = pmod.BattlePrepSkipObserver()

    first = observer.observe(live_env.ctx, image, None)
    second = observer.observe(live_env.ctx, image, None)

    assert live_env.stops == [], '免战帧不在钩子帧态门的名单里:不停机'
    assert first == _UNUSABLE
    assert second == first


# ===== 模拟后端 / 停光标 / 要不要写状态 =====

def test_sim_backend_yields_no_receipt_and_parks_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """装了模拟后端:观察器不产生回执、不跑实机读链;停光标不动鼠标、返回假。"""
    monkeypatch.setattr(cw_sim_ports, '_BACKEND', object())
    monkeypatch.setattr(pmod, 'observe_prep_screen', _must_not_observe)
    observer = pmod.BattlePrepObserver()

    assert observer.observe(test_context, object(), None) is None
    assert observer.park_cursor(test_context) is False


def test_park_cursor_moves_to_park_point(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """实机:停光标把鼠标移到固定的停放点(画面左下角显示 UID 的位置),返回真。"""
    moves: list[tuple] = []
    monkeypatch.setattr(
        test_context.controller, 'park_cursor',
        lambda pos, before_wait=0.0, after_wait=0.2:
            moves.append((pos, before_wait, after_wait)))

    assert pmod.BattlePrepObserver().park_cursor(test_context) is True
    assert moves == [(SrOperation.PARK_POINT, 0.1, 0.2)]


def test_park_cursor_returns_false_without_controller(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """上下文还没接上控制器:没有鼠标可移,返回假(不抛异常)。

    ``analyze`` 只看返回值:返回假 = 鼠标没动,不重截、沿用第一张。这里对控制器层
    抛出任何异常都会让一次本来能读屏的调用整次报错。"""
    monkeypatch.setattr(test_context, 'controller', None)

    assert pmod.BattlePrepObserver().park_cursor(test_context) is False


def test_manual_match_container_wants_state(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """现在的容器是手动局的:要写状态。"""
    monkeypatch.setattr(test_context, 'cw_match',
                        types.SimpleNamespace(session=object(), manual=True))

    assert pmod.BattlePrepObserver().wants_state(test_context) is True


@pytest.mark.parametrize('match', [
    None,
    types.SimpleNamespace(session=object(), manual=False),
    types.SimpleNamespace(session=None, manual=True),
], ids=['no-match', 'bot-match', 'manual-match-without-session'])
def test_without_manual_match_observer_declines(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        match: object) -> None:
    """没有容器 / 容器不是手动局的 / 手动局容器没有 session:不写状态;硬调 observe
    也不写,回执原因写「没有手动局的对局上下文」。"""
    monkeypatch.setattr(test_context, 'cw_match', match)
    monkeypatch.setattr(pmod, 'observe_prep_screen', _must_not_observe)
    observer = pmod.BattlePrepObserver()

    assert observer.wants_state(test_context) is False
    with offline_frame():
        receipt = observer.observe(test_context, object(), None)

    assert receipt == {'written': False, 'reason': pmod.NO_MANUAL_MATCH_REASON,
                       'halt_reason': None}
