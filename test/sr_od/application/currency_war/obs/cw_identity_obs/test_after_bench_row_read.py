"""备战席认完角色以后的处理(``cw_identity_obs.after_bench_row_read``)。

锁的设计约定(规则出处 flow/guards.md「认不出的格子如实上报」):备战席里占用判断说有人、角色和物品模板
精确档都没认出的格子记成未知格(``BenchSlot(kind='unknown')``)——不再交给停机钩子,也不写成空格。

- 历史图(对局记录器、离线重建走的路)不复核:候选格直接是未知格,不睡、不截第二帧、留证目录零文件;
- 确认门(``confirm_unknown_slots``)的结果决定要复核的格子怎么写:仍认不出 → 未知格;
  复核后认出 → 写认出的角色;复核后那一格空了 → 写空格;
- 物品模板的模糊档命中不算认出(模糊档会把真角色当成物品);
- 超出活跃容量的格子号不进候选格。

样本(存档截图 ``货币战争-备战/deployed_2star``,本赛季实机帧,真值逐格看图人工核对):备战席 9 格全是
角色卡,第 4 到 8 格认得出,第 1、2、3、9 格认不出;第 1、3 格物品模板的模糊档会命中、精确档不命中。
全库模板、样本帧、样本帧上认角色各只做一次,几条用例共用。缺帧 / 缺模板 → skip。
"""
from __future__ import annotations

import time
import types
from pathlib import Path

import numpy as np
import pytest
from test.conftest import SrTestContext

import sr_od.application.currency_war.kernel.cw_observe as observe_mod
import sr_od.application.currency_war.obs.cw_identity_obs as identity_mod
from one_dragon.base.geometry.rectangle import Rect
from sr_od.application.currency_war.kernel.cw_game_state import (
    BenchSlot,
    BenchView,
    Unit,
    bench_slot_is_unknown,
)
from sr_od.application.currency_war.obs.currency_war_char_id import (
    load_avatar_templates,
)
from sr_od.context.frame_source import offline_frame

_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_2star')
#: 样本帧上认不出的备战席格子(1 基);第 1、3 格是「只有物品模板的模糊档会命中」的那种。
_UNKNOWN_SLOTS: frozenset[int] = frozenset({1, 2, 3, 9})
_RECOGNIZED_SLOTS: frozenset[int] = frozenset({4, 5, 6, 7, 8})


def _templates_dir() -> Path:
    from one_dragon.utils.file_utils import get_project_root
    return get_project_root() / 'assets' / 'template' / 'cw_character_avatar'


_needs_templates = pytest.mark.skipif(
    not any(_templates_dir().glob('*/raw.png')), reason='角色立绘模板库未归档')


@pytest.fixture(scope='module')
def avatar_templates() -> dict:
    """全库 SIFT 模板(贵加载,本模块只算一次)。"""
    return load_avatar_templates(_templates_dir())


@pytest.fixture(scope='module')
def frame(test_context: SrTestContext) -> np.ndarray:
    if not test_context.has_screen(*_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_FRAME[0]}/{_FRAME[1]}.webp')
    return test_context.load_screen(*_FRAME)


@pytest.fixture(scope='module')
def bench_hits(test_context: SrTestContext, frame: np.ndarray, avatar_templates: dict) -> list:
    """样本帧上备战席认出的角色(识别一次,本模块的结果给几条用例共用)。"""
    with offline_frame():
        return identity_mod.identify_bench_row(test_context, frame, avatar_templates)


def _unknown_slots_of(view: BenchView | None) -> set[int]:
    assert view is not None, '备战席有占用的格子,视图不该是空读'
    return {i for i, s in enumerate(view.slots, 1) if bench_slot_is_unknown(s)}


def test_historical_frame_candidate_is_unknown_without_recheck(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """历史图:占用却认不出的格子直接是未知格;不睡、不截第二帧、留证目录零文件。

    期望表现(认不出的格子如实上报的离线规则):读历史图时没有实时窗口可截,不复核、不留证,
    候选格直接按未知格出读数。帧内容判定全部打桩:两格里第 1 格有人说、认不出,第 2 格认得出。"""
    sleeps: list[float] = []
    shots: list[int] = []
    monkeypatch.setattr(identity_mod, 'time', types.SimpleNamespace(
        monotonic=time.monotonic, sleep=sleeps.append))
    monkeypatch.setattr(test_context.controller, 'screenshot',
                        lambda *_a, **_k: shots.append(1))
    shot_dir = tmp_path / 'shots'
    monkeypatch.setattr(observe_mod, '_SHOT_DIR', shot_dir)
    monkeypatch.setattr(identity_mod, '_ctx_slots', lambda ctx, prefix, count: [
        (1, Rect(0, 0, 10, 10)), (2, Rect(20, 0, 30, 10))])
    monkeypatch.setattr(identity_mod, '_bench_item_kind_by_slot', lambda ctx, screen: {})
    monkeypatch.setattr(identity_mod, 'slot_occupied',
                        lambda screen, x, y: (x, y) == (5, 5))   # 只有第 1 格的格子中心有人说

    with offline_frame():
        view = identity_mod.after_bench_row_read(
            test_context, np.zeros((40, 40, 3), dtype=np.uint8), hits=[(2, Unit('爻光', star=1))])

    assert view is not None
    assert [s.kind for s in view.slots] == ['unknown', 'unit'] + ['empty'] * 7
    assert sleeps == [], '历史图不复核:不睡'
    assert shots == [], '历史图不复核:不截第二帧'
    assert not shot_dir.exists() or not any(shot_dir.iterdir()), '历史图不留证'


@_needs_templates
def test_live_frame_still_unknown_when_second_frame_is_the_same(
        test_context: SrTestContext, frame: np.ndarray, bench_hits: list, avatar_templates: dict,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """实时帧复核,第二帧给的是同一张图:仍认不出 → 还是未知格。

    期望表现(未知格双帧确认门):取第二帧走真取帧口,等完截图、对第二帧整排重认一遍;
    两次都认不出的格子以第二次为准,记成未知格。"""
    monkeypatch.setattr(identity_mod, 'UNKNOWN_SLOT_RECHECK_WAIT', 0.0)   # 不真等
    # 假控制器的画面 = 这一张的副本(截图会就地涂黑 UID 区,副本不让原帧被改)
    monkeypatch.setattr(test_context.controller, 'mock_screenshot', frame.copy())
    candidates = identity_mod.bench_unknown_candidates(
        test_context, frame, bench_hits, capacity=9)
    assert candidates == _UNKNOWN_SLOTS, '前提:样本帧上这四格是候选格'

    frame2 = identity_mod.reread_frame_after_wait(test_context)

    assert frame2 is not None, '实时帧:取到了第二帧'

    def recheck(second_frame: np.ndarray) -> dict[int, tuple[str, Unit | None]]:
        hits2 = dict(identity_mod.identify_bench_row(test_context, second_frame, avatar_templates))
        return {s: ('unit', hits2[s]) if s in hits2 else ('unknown', None) for s in candidates}

    confirmed = identity_mod.confirm_unknown_slots(candidates, frozenset(), recheck, frame2)
    view = identity_mod.after_bench_row_read(
        test_context, frame, bench_hits, confirmed=confirmed)
    assert _unknown_slots_of(view) == _UNKNOWN_SLOTS


@_needs_templates
@pytest.mark.parametrize('verdict', ['unit', 'empty'], ids=['复核后认出', '复核后那一格空了'])
def test_confirmed_verdict_decides_how_the_rechecked_slot_is_written(
        test_context: SrTestContext, frame: np.ndarray, bench_hits: list, verdict: str) -> None:
    """确认门的结果决定要复核的格子怎么写:复核后认出 → 写认出的角色;复核后那一格空了 → 写空格。
    这一帧不用复核的候选格(窗口内已经确认是未知格的)照旧是未知格。"""
    confirmed: dict[int, tuple[str, Unit | None]] = dict.fromkeys(
        _UNKNOWN_SLOTS - {2}, ('unknown', None))
    confirmed[2] = (('unit', Unit('刃', star=2)) if verdict == 'unit' else ('empty', None))

    view = identity_mod.after_bench_row_read(test_context, frame, bench_hits, confirmed=confirmed)

    assert _unknown_slots_of(view) == _UNKNOWN_SLOTS - {2}
    slot2 = view.slots[1]
    if verdict == 'unit':
        assert slot2 == BenchSlot(kind='unit', unit=Unit('刃', star=2))
    else:
        assert slot2 == BenchSlot(kind='empty')


@_needs_templates
def test_fuzzy_item_match_does_not_count_as_recognized(
        test_context: SrTestContext, frame: np.ndarray, bench_hits: list) -> None:
    """物品模板的模糊档命中不算认出:样本帧第 1、3 格是真角色卡,物品模板的模糊档会对它们命中、
    精确档不命中,角色也认不出 → 这两格照样按未知格上报,不当成物品,也不静默丢弃成空格。

    期望表现:候选格 = 占用为真 − 角色命中 − 物品模板精确档命中;模糊档会把真角色当成物品,
    只被模糊档命中的格子不能算认出。"""
    view = identity_mod.after_bench_row_read(test_context, frame, bench_hits)

    assert _unknown_slots_of(view) == _UNKNOWN_SLOTS
    assert {i for i, s in enumerate(view.slots, 1) if s.kind == 'unit'} == _RECOGNIZED_SLOTS
    assert not any(s.kind in ('supply_box', 'tome', 'bookcard') for s in view.slots), '没有哪一格被当成物品'


@_needs_templates
def test_slots_beyond_active_capacity_are_not_candidates(
        test_context: SrTestContext, frame: np.ndarray, bench_hits: list,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """超出活跃容量的格子号不进候选格:活跃容量收到 6 以后,第 9 格(占着、认不出)不判未知,
    视图也只有 6 格——和角色命中越界丢弃是同一种处理。"""
    monkeypatch.setattr(identity_mod, 'active_capacity_limit', lambda gs: 6)

    view = identity_mod.after_bench_row_read(test_context, frame, bench_hits)

    assert view is not None and len(view.slots) == 6
    assert _unknown_slots_of(view) == frozenset({1, 2, 3})


@_needs_templates
def test_history_frame_capacity_is_default_not_match_state(
        test_context: SrTestContext, frame: np.ndarray, bench_hits: list,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """历史图不取对局状态里的容量:挂上对局、把活跃容量桩成 6,实时帧视图 6 格;
    同一张图当历史图读,视图是默认容量 9 格(契约 = ``active_bench_capacity`` docstring:
    历史图不是正在跑的那一局,不看对局状态)。"""
    monkeypatch.setattr(test_context, 'cw_match', types.SimpleNamespace(session=object()))
    monkeypatch.setattr(identity_mod, 'active_capacity_limit', lambda gs: 6)

    live_view = identity_mod.after_bench_row_read(test_context, frame, bench_hits)
    assert live_view is not None and len(live_view.slots) == 6, '实时帧:容量取对局状态(桩成 6)'

    with offline_frame():
        history_view = identity_mod.after_bench_row_read(test_context, frame, bench_hits)
    assert history_view is not None and len(history_view.slots) == 9, \
        '历史图:不看对局状态,给默认容量'
