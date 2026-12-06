"""CwOperation.current_prep_screen / at_screen 的画面判定契约。

``current_prep_screen`` 回答「这帧是不是备战家族画面」:实机走框架画面判定(各画面档的
识别标志全中),清单 = ``cw_obs_core.PREP_FAMILY_SCREENS``。锁四件事:
备战家族四个画面各自返回自己的画面名(满级帧也算备战——等级满 10 级后
左下「购买经验」那块显示「满级」,识别标志里没有这一块);备战上面压着面板
或浮层的帧不算备战画面(底屏在底下 ≠ 这一帧是备战);别的画面返回 None;
调用方可以用 ``extra_screens`` 追加画面。

``at_screen`` 回答「这帧是不是某个指定画面」(画面 op 认子态用):同一套框架画面判定,
认得出 = 该画面档的识别标志全中;别的画面一律 False,哪怕底下的备战界面还在。

另锁模拟局那条路:装了后端时两个函数都答后端画面身份,不走实机识别链。

另锁 ``CwOperation.run_action_op``:画面 op 派发动作 op 时它在构造那一步被拒(抛
``ValueError``),助手以失败结束本次访问,状态文案 = 动作标识 + 「未成功:」+ 原因。

另锁 ``reject_unknown_slot``:对局状态没就绪时它不报(取不到对局状态,或那一排还没读进
对局状态),留给 ``run`` 入口按原样处理。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import fast_sleep
from test.harness.sim_backend_runner import sim_backend_fixture

from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    GameState,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    Action,
    CwActionPickChimeraParam,
)
from sr_od.application.currency_war.operations import cw_operation_base
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.context.sr_context import SrContext
from sr_od.operations.sr_operation import SrOperation

#: (归档帧画面目录, 帧) → 期望画面名(None = 不是备战画面)。
_CASES: list[tuple[tuple[str, str], str | None]] = [
    (('货币战争-备战', 'deployed_2star'), '货币战争-备战'),
    (('货币战争-备战', '奇兽花园横幅-后台9格满编'), '货币战争-备战'),
    (('货币战争-备战-免战', '跳过态'), '货币战争-备战-免战'),
    (('货币战争-备战-选择主角', '奇兽花园横幅-4只0of3'), '货币战争-备战-选择主角'),
    (('货币战争-备战-茶歇预告', '茶歇预告态'), '货币战争-备战-茶歇预告'),
    (('货币战争-备战-开商店', 'shop_open'), None),
    (('货币战争-备战-奇遇介绍', '介绍浮层'), None),
    (('货币战争-幕后茶歇', '分支选项'), None),
]


@pytest.mark.parametrize(
    'frame,expected',
    [pytest.param(f, e, id=f'{f[0]}/{f[1]}') for f, e in _CASES],
)
def test_current_prep_screen(
        test_context: SrTestContext, frame: tuple[str, str], expected: str | None) -> None:
    """家族画面返回画面名,其余 None。"""
    screen_name, state = frame
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    op = CwOperation(test_context)
    img = test_context.load_screen(screen_name, state)

    assert op.current_prep_screen(img) == expected


def test_extra_screens_count_as_prep(test_context: SrTestContext) -> None:
    """调用方追加的画面也算:压着「奇遇介绍」浮层的帧,追加该浮层画面后返回它。"""
    frame = ('货币战争-备战-奇遇介绍', '介绍浮层')
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    img = test_context.load_screen(*frame)

    assert CwOperation(test_context).current_prep_screen(
        img, extra_screens=('货币战争-备战-奇遇介绍',)) == '货币战争-备战-奇遇介绍'


def test_sim_backend_answers_identity_without_live_recognition(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:答后端画面身份(清单内 → 画面名,清单外 → None),
    实机识别链 ``check_and_update_current_screen`` 不被调用。"""
    identity = {'name': '货币战争-备战-免战'}
    backend = SimpleNamespace(screen_identity=lambda: identity['name'])

    def _no_live_read(*args, **kwargs):
        raise AssertionError('装了模拟局后端时不应走实机识别链')

    monkeypatch.setattr(CwOperation, 'check_and_update_current_screen', _no_live_read)
    with sim_backend_fixture(backend):
        op = CwOperation(test_context)
        assert op.current_prep_screen(None) == '货币战争-备战-免战'
        identity['name'] = '货币战争-备战-开商店'
        assert op.current_prep_screen(None) is None
        assert op.current_prep_screen(
            None, extra_screens=('货币战争-备战-开商店',)) == '货币战争-备战-开商店'


#: (归档帧, 问的画面, 是不是)。「是」= 这张帧就是这个画面;「不是」里最重要的是商店面板压在
#: 备战上的帧——底下是备战界面,但问「是不是备战画面」要答不是(认画面 = 识别标志全中,
#: 「出战」钮被面板盖住认不出)。
_AT_SCREEN_CASES: list[tuple[tuple[str, str], str, bool]] = [
    (('货币战争-备战', 'deployed_2star'), '货币战争-备战', True),
    (('货币战争-备战', 'deployed_2star'), '货币战争-备战-开商店', False),
    (('货币战争-备战', 'deployed_2star'), '货币战争-备战-选择主角', False),
    (('货币战争-备战-开商店', 'shop_open'), '货币战争-备战-开商店', True),
    (('货币战争-备战-开商店', 'shop_open'), '货币战争-备战', False),
    (('货币战争-备战-选择主角', '奇兽花园横幅-4只0of3'), '货币战争-备战-选择主角', True),
    (('货币战争-备战-选择主角', '奇兽花园横幅-4只0of3'), '货币战争-备战', False),
]


@pytest.mark.parametrize(
    'frame,asked,expected',
    [pytest.param(f, a, e, id=f'{f[0]}/{f[1]}→{a}={e}') for f, a, e in _AT_SCREEN_CASES],
)
def test_at_screen(
        test_context: SrTestContext, frame: tuple[str, str], asked: str, expected: bool) -> None:
    """问的画面认得出 → True;别的画面 → False。"""
    screen_name, state = frame
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    op = CwOperation(test_context)
    img = test_context.load_screen(screen_name, state)

    assert op.at_screen(img, asked) is expected


def test_at_screen_sim_backend_answers_identity(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟局:后端画面身份等于问的画面 → True,否则 False;实机识别链不被调用。"""
    backend = SimpleNamespace(screen_identity=lambda: '货币战争-备战-开商店')

    def _no_live_read(*args, **kwargs):
        raise AssertionError('装了模拟局后端时不应走实机识别链')

    monkeypatch.setattr(cw_operation_base, 'is_target_screen', _no_live_read)
    with sim_backend_fixture(backend):
        op = CwOperation(test_context)
        assert op.at_screen(None, '货币战争-备战-开商店') is True
        assert op.at_screen(None, '货币战争-备战') is False


def test_run_action_op_rejected_at_construction_ends_visit(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """画面 op 派发动作 op 时它在构造那一步被拒(抛 ValueError):以失败结束本次访问,
    状态文案 = 动作标识 + 「未成功:」+ 原因;动作 op 没有被构造出来,更没有执行
    (出处:skills/sr-od-dev-currency-war/references/flow/screen-op.md §1「派发动作 op 后读结果」)。"""
    def _reject(action: Action, ctx: SrContext,
                env: object = None) -> SrOperation:
        raise ValueError('param.slot 越界:slot=3 len=2')

    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_op.cw_action_registry.action_op_for',
        _reject)
    op = CwOperation(test_context)

    with fast_sleep(op):
        res = op.run_action_op(CwActionPickChimeraParam(slot=3), 'pick_chimera')

    assert res is not None and res.is_fail
    assert res.status == 'pick_chimera 未成功:param.slot 越界:slot=3 len=2'


def test_reject_unknown_slot_silent_when_game_state_not_ready() -> None:
    """``reject_unknown_slot``:对局状态没就绪时不报,留给 ``run`` 入口按原样处理——取不到对局状态
    (没有对局上下文)、或那一排还没读进对局状态(值是空),三种域都不抛(三种域的拒绝和带强制
    执行参数时不报,各动作 op 的用例已经各走过一遍,这里不重复;
    出处:flow/action-op.md「带强制参数的拒绝」)。"""
    for domain in ('bench', 'front', 'back'):
        cw_operation_base.reject_unknown_slot(None, domain, 1)
        cw_operation_base.reject_unknown_slot(
            GameState(schema_version=GAME_STATE_SCHEMA_VERSION), domain, 1)
