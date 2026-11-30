"""CwOperation.current_prep_screen 的画面判定契约。

它回答「这帧是不是备战家族画面」:实机走框架画面判定(各画面档的识别标志
全中),清单 = ``cw_obs_core.PREP_FAMILY_SCREENS``。锁四件事:
备战家族四个画面各自返回自己的画面名(满级帧也算备战——等级满 10 级后
左下「购买经验」那块显示「满级」,识别标志里没有这一块);备战上面压着面板
或浮层的帧不算备战画面(底屏在底下 ≠ 这一帧是备战);别的画面返回 None;
调用方可以用 ``extra_screens`` 追加画面。另锁模拟局那条路:装了后端时答后端
画面身份,不走实机识别链。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.sim_backend_runner import sim_backend_fixture

from sr_od.application.currency_war.operations.cw_operation_base import CwOperation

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
