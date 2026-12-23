"""``observe_prep_screen`` 里白厄「可转化」标记复看的测试(镜像 cw_screen_prep_observer.py)。

锁的设计约定:标记看不看得准由调用方交不交重新截图函数定——画面 op 传自己的截图口,单帧没看到时
先重新截图复看,复看到一次就定「在」,连续复看没看到才定「不在」;定下的值写进状态容器,给 agent
看的也是这个值。画面观察器(analyze_screen 的入口)按帧来源分:实时帧(服务自己截的当前画面)
照旧交复看函数;传历史图不交——读屏只分析传进来的这一帧,不去截当前游戏窗口
(两种各有一条走观察器的用例锁)。白厄不在上阵的前后排(没有标记读数)时这个字段
一步不写、不重新截图。其中真识别链的用例锁的是编排、不锁认装备读得对不对,整帧读数用的装备模板库换成
缩小的子集(见 ``conftest.py`` 的 ``_small_frame_libraries``)。
同目录共用的辅助函数在 ``harness.py``,环境见 ``conftest.py`` 的 ``manual_env``。
"""

from __future__ import annotations

import types
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from test.sr_od.application.currency_war.operations.cw_screen.cw_screen_prep_observer.harness import (
    _CLEAN_FRAME,
    _SELECT_FRAME,
    _fake_reading,
    _fields_written,
    _live_frame,
    _load,
    _rows_written_by,
    _stub_frame_readers,
)

from sr_od.context.frame_source import offline_frame

if TYPE_CHECKING:
    from cv2.typing import MatLike

from one_dragon.base.geometry.rectangle import Rect
from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs import cw_convert_marker as marker_mod
from sr_od.application.currency_war.obs import cw_observe_full as full_mod
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_prep_observer as pmod,
)

# ===== 白厄「可转化」标记 =====

#: 白厄在上阵的前后排、标记不在的本赛季备战帧。
_MARKER_OFF_FRAME: tuple[str, str] = ('货币战争-备战', 'convert_marker_off_phainon_deployed')


def _marker_reading(seen: bool, plane: int | None = 2) -> full_mod.PrepFrameReading:
    """一份「白厄在后排第 4 格、单帧看到 = ``seen``」的备战读数(其余读数同 ``_fake_reading``);
    ``plane`` = 这一帧读到的位面(None = 没读到)。"""
    reading = replace(_fake_reading(), convert_marker=marker_mod.ConvertMarkerReading(
        row='back', slot=4, rect=Rect(967, 600, 1097, 739), score=0.0, seen=seen))
    return replace(reading, read_receipt=replace(reading.read_receipt, plane=plane))


def test_convert_marker_unseen_frame_is_reread_before_writing(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """单帧没看到标记、调用方给了复看函数(画面 op 传自己的截图口,这里以显式 ``confirm_frame``
    直驱底层函数同语义):先重新截图复看,复看到一次就定「在」;连续复看没看到才定「不在」。
    定下的值写进状态容器(证据标签 = 本节点的位面和轮次),给 agent 看的也是这个值。
    本节点已经定过「不在」以后,再没看到的帧不复看;位面没读到的帧不算同一个节点,照样复看。"""
    image = _live_frame(manual_env, monkeypatch, _CLEAN_FRAME)
    _stub_frame_readers(monkeypatch)
    monkeypatch.setattr(marker_mod, 'CONFIRM_INTERVAL_S', 0.0)
    reread_results: list[bool] = []
    shots: list[int] = []
    monkeypatch.setattr(marker_mod, 'reread_seen',
                        lambda frame, _reading: (shots.append(id(frame)), reread_results.pop(0))[1])
    gs = game_state_of(manual_env.match.session)

    def observe(reading: full_mod.PrepFrameReading, results: list[bool]) -> tuple[dict, set[str]]:
        """这一帧的读数是 ``reading``,复看按 ``results`` 依次交回;返回 (给 agent 看的读数, 写了的字段集)。"""
        reread_results.extend(results)
        monkeypatch.setattr(full_mod, 'read_prep_frame', lambda *_a, **_k: reading)
        holder: list[tuple] = []
        rows = _rows_written_by(manual_env, lambda: holder.append(
            pmod.observe_prep_screen(
                manual_env.ctx, image, heavy=True, session=manual_env.match.session,
                find_area=lambda *_a: False, is_screen=lambda *_a: True,
                prev_spheres_raw=None, gold_reread=None,
                confirm_frame=lambda: object())))
        obs = holder[0][0]
        return full_mod.prep_extras_of(obs.reading, full_read=True), _fields_written(rows)

    extras, fields = observe(_marker_reading(False), [False, True])
    assert gs.phainon_convert_ready.value is True and gs.phainon_convert_ready.evidence == 'convert#p2-r5'
    assert 'phainon_convert_ready' in fields and extras['phainon_convert_ready'] is True
    assert len(shots) == 2, '每次复看重新截一帧'

    extras, _fields = observe(_marker_reading(False), [False, False, False])
    assert gs.phainon_convert_ready.value is False and extras['phainon_convert_ready'] is False
    assert len(shots) == 5

    extras, _fields = observe(_marker_reading(False), [])
    assert gs.phainon_convert_ready.value is False and extras['phainon_convert_ready'] is False
    assert len(shots) == 5, '本节点已经定过不在:不复看'

    extras, _fields = observe(_marker_reading(False, plane=None), [False, False, False])
    assert gs.phainon_convert_ready.value is False and gs.phainon_convert_ready.evidence == 'convert#pNone-r5'
    assert len(shots) == 8, '位面没读到:不算本节点确认过,照样复看'

    observe(_marker_reading(False, plane=None), [False, False, False])
    assert len(shots) == 11, '连续两帧都没读到位面:前一面定下的不作数'


def test_no_marker_reading_writes_nothing(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """白厄不在上阵的前后排(没有标记读数):这个字段一步不写、保原来的值,也不重新截图;
    给 agent 看的读数是空。"""
    image = _live_frame(manual_env, monkeypatch, _CLEAN_FRAME)
    _stub_frame_readers(monkeypatch)
    shots: list[int] = []
    monkeypatch.setattr(marker_mod, 'reread_seen', lambda frame, _reading: shots.append(1))
    receipts: list[dict] = []

    rows = _rows_written_by(manual_env, lambda: receipts.append(
        pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)))

    assert 'phainon_convert_ready' not in _fields_written(rows)
    assert game_state_of(manual_env.match.session).phainon_convert_ready.value is None
    assert receipts[0]['extras']['phainon_convert_ready'] is None
    assert shots == []


def test_observer_read_does_not_recapture(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """画面观察器(analyze_screen 的入口)读屏不复看:读屏只分析传进来的这一帧,
    白厄标记没看到的帧也不去截当前游戏窗口——传历史图走一遍读屏,
    假控制器的截图口一次都不调(本机多会话共用游戏窗口,读屏回抓实时画面会混帧)。"""
    image = _load(manual_env.ctx, _MARKER_OFF_FRAME)
    monkeypatch.setattr(manual_env.ctx.controller, 'mock_screenshot', image.copy())
    monkeypatch.setattr(marker_mod, 'CONFIRM_INTERVAL_S', 0.0)
    shots: list[MatLike | None] = []
    real_get = manual_env.ctx.controller.get_screenshot

    def recording(independent: bool = False) -> MatLike | None:
        shots.append(real_get(independent))
        return shots[-1]

    monkeypatch.setattr(manual_env.ctx.controller, 'get_screenshot', recording)

    with offline_frame():
        pmod.BattlePrepObserver().read_and_report(
            manual_env.ctx, image, manual_env.match.session)

    assert shots == [], '传图读屏不回抓实时窗口'


def test_observer_read_recaptures_on_live_frame(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """画面观察器读实时帧(``analyze_screen`` 自己截的当前画面)照旧复看:观察器把重新截图的
    函数交给底层,标记没看到的帧复看跑满 3 次,复看都没看到 → 报「不在」并写进状态容器
    (读链打桩让标记复看成为唯一截图源;对比历史图那条:不交函数,零截图)。"""
    image = _live_frame(manual_env, monkeypatch, _CLEAN_FRAME)
    _stub_frame_readers(monkeypatch)
    monkeypatch.setattr(marker_mod, 'CONFIRM_INTERVAL_S', 0.0)
    monkeypatch.setattr(full_mod, 'read_prep_frame',
                        lambda *_a, **_k: _marker_reading(False))
    reread_results: list[bool] = [False, False, False]
    monkeypatch.setattr(marker_mod, 'reread_seen',
                        lambda _frame, _reading: reread_results.pop(0))
    shots: list[MatLike | None] = []
    real_get = manual_env.ctx.controller.get_screenshot

    def recording(independent: bool = False) -> MatLike | None:
        shots.append(real_get(independent))
        return shots[-1]

    monkeypatch.setattr(manual_env.ctx.controller, 'get_screenshot', recording)
    receipts: list[dict] = []

    rows = _rows_written_by(manual_env, lambda: receipts.append(
        pmod.BattlePrepObserver().observe(manual_env.ctx, image, None)))

    assert len(shots) == 3, '实时帧没看到标记:观察器交复看函数,底层复看 3 次'
    assert (receipts[0]['written'], receipts[0]['extras']['phainon_convert_ready']) == (True, False)
    assert game_state_of(manual_env.match.session).phainon_convert_ready.value is False
    assert 'phainon_convert_ready' in _fields_written(rows)


@pytest.mark.parametrize(('frame', 'observer_type', 'expected'), [
    (_SELECT_FRAME, pmod.BattlePrepSelectHeroObserver, True),
    (_MARKER_OFF_FRAME, pmod.BattlePrepObserver, False),
], ids=['marker-on', 'marker-off-phainon-deployed'])
def test_convert_marker_read_on_archived_frame(
        manual_env: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
        frame: tuple[str, str], observer_type: type, expected: bool) -> None:
    """真识别链:白厄在上阵的前后排的归档帧上读到标记在不在;给 agent 看的读数和写进状态容器的值一致。"""
    image = _live_frame(manual_env, monkeypatch, frame)
    monkeypatch.setattr(marker_mod, 'CONFIRM_INTERVAL_S', 0.0)
    receipts: list[dict] = []

    rows = _rows_written_by(manual_env, lambda: receipts.append(
        observer_type().observe(manual_env.ctx, image, None)))

    assert receipts[0]['extras']['phainon_convert_ready'] is expected
    assert game_state_of(manual_env.match.session).phainon_convert_ready.value is expected
    assert 'phainon_convert_ready' in _fields_written(rows)
