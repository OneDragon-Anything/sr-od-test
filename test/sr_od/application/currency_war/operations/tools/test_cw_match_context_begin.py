"""CwMatchContextBegin 手动局开局原语测试(镜像锚 = cw_match_context_begin.py)。

锁的设计约定:

- 入口判画面:三张新局画面(难度确认、模式选择、简报)与对局中态画面受理;大厅态
  画面、带存档的「模式选择-进行中」、玩法外的画面、认不出的画面拒绝,不动任何
  状态(对局容器、运行记录、生产接线都原样),失败文案写明当前在哪张画面。受理
  名单由生产代码现算,受理与拒绝都用归档帧走真识别——名单里拼错一个名字,对应的
  用例就认不出画面。
- 每次都新建 game state:没有容器时建一个(``manual`` 真、``opened_via`` 是
  takeover),上一段没收尾的运行记录被收尾;已有手动局容器时弃置重建,两次的
  容器与运行记录号都不同,旧那一段已收尾(它留在缓冲里的行已写盘),新的一段里
  查不到旧行。
- 执行后生产接线做了;真失配停机钩子不被装;
- 建容器时写下的行来源名带 ``@mcp`` 后缀(建容器的那一次调用包在 MCP 写路径里)。

归档帧造不出「任何画面档都认不出」的图,这一条画面匹配打桩;「每次都新建」与
识别无关,也打桩(便宜)。
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)
from test.harness.run_id_clock import advancing_run_clock

from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.screen import screen_utils
from sr_od.application.currency_war import decision_assembly
from sr_od.application.currency_war.kernel import (
    cw_game_state,
    cw_mismatch_policy,
    cw_state_journal,
)
from sr_od.application.currency_war.kernel.cw_game_state import ChannelSig
from sr_od.application.currency_war.operations.tools.cw_match_context_begin import (
    CwMatchContextBegin,
)
from sr_od.application.currency_war.telemetry import state as cw_state
from sr_od.application.currency_war.telemetry.journal_query import (
    read_journal_stats,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

#: 画面匹配打桩时假控制器照常要给的帧(不被识别)。
_ANY_FRAME: tuple[str, str] = ('货币战争-简报', 'default')
#: 在旧一段的 game state 里写下的金币值,用来在新一段的行里找「有没有串段」。
_GOLD_MARK = 12345
_OBS = ChannelSig(family='obs', actor='test')


class _WatchedBegin(WatchdogOperationMixin, CwMatchContextBegin):
    """带看门狗的开局原语(流程测试防无限轮)。"""


@pytest.fixture
def manual_env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
               tmp_path: Path) -> Iterator[SimpleNamespace]:
    """开局原语的运行环境:运行记录态复位、容器清空、生产接线打桩(记录调用)、
    状态流水装到 tmp、停机钩子槽清空;离场复位运行记录态。

    状态流水的缓冲阈值调到很大:测试期间落盘只可能来自运行记录收尾,缓冲自动
    落盘不会把「收尾时写盘」这条断言变成假绿。"""
    cw_state.reset_run_state()
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(test_context, 'cw_selected_difficulty', None,
                        raising=False)
    installs: list = []
    monkeypatch.setattr(decision_assembly, 'install_match_telemetry',
                        lambda ctx: installs.append(ctx))
    monkeypatch.setattr(cw_mismatch_policy, '_ANDON_HOOK', None)
    cw_state_journal.install_state_telemetry(
        tmp_path / 'state' / 'journal.jsonl', flush_every=1_000_000,
        run_id_provider=cw_state.current_run_id)
    yield SimpleNamespace(ctx=test_context, installs=installs, tmp_path=tmp_path)
    cw_state.reset_run_state()


def _run_begin(env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, *,
               frame: tuple[str, str] | None = None,
               screen_name: str | None = None) -> OperationResult:
    """装假控制器 + 跑完整 execute(),返回 op 结果。

    给 ``frame``(归档帧键)= 走真识别;不给 = 把画面匹配打桩成「当前就是
    ``screen_name`` 这张画面」,不限名单的那次识别也答它;``screen_name`` 为
    None 时两次识别都答认不出。"""
    ctx = env.ctx
    if frame is None:
        def _match(ctx, screen, screen_name_list=None, **kwargs):
            if screen_name is not None and (screen_name_list is None
                                            or screen_name in screen_name_list):
                return screen_name
            return None
        monkeypatch.setattr(screen_utils, 'get_match_screen_name', _match)
        frame = _ANY_FRAME
    ctrl = FixtureController(
        ctx=ctx,
        standard_width=ctx.project_config.screen_standard_width,
        standard_height=ctx.project_config.screen_standard_height,
    )
    monkeypatch.setattr(ctx, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])
    op = _WatchedBegin(ctx)
    op._init_watchdog()  # type: ignore[attr-defined]
    enter_running_state(ctx)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(ctx, op)


def _require_screens(test_context: SrTestContext,
                     frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _rows_on_disk(replay_dir: Path) -> list[dict]:
    rows, _stats = read_journal_stats(replay_dir)
    return rows


def _gold_marks(rows: list[dict], run_id: str | None) -> list:
    return [r.get('after') for r in rows
            if r.get('run_id') == run_id and r.get('field') == 'gold'
            and r.get('after') == _GOLD_MARK]


@pytest.mark.parametrize(
    'frame',
    [('货币战争-难度确认', 'a5'), ('货币战争-模式选择', 'default'),
     ('货币战争-简报', 'default'), ('货币战争-备战', 'deployed_2star'),
     ('货币战争-结算-演出', '进度加2')],
    ids=['难度确认', '模式选择', '简报', '对局中态画面(备战)', '对局中态画面(演出页)'])
def test_accepts_new_match_and_in_match_screens(
    manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
    test_context: SrTestContext, frame: tuple[str, str],
) -> None:
    """三张新局画面与对局中态画面的归档帧(全真识别)→ 受理:建手动局容器
    (manual 真、takeover),运行记录号经 data 返回,生产接线做一次。
    演出页也在对局中态名单里(建档即入名单):在它上面调会丢掉已有的对局状态,不可撤回,
    这条锁的是受理事实,不是使用建议。"""
    _require_screens(test_context, [frame])
    ctx = manual_env.ctx

    result = _run_begin(manual_env, monkeypatch, frame=frame)

    assert result.success, f'status={result.status}'
    match = ctx.cw_match
    assert match.manual is True
    assert match.opened_via == 'takeover'
    assert result.data == {'run_id': match.created_run_id}
    assert manual_env.installs == [ctx]


@pytest.mark.parametrize(
    ('frame', 'seen'),
    [(('货币战争-大厅', 'lobby'), '货币战争-大厅'),
     (('货币战争-模式选择-进行中', 'default'), '货币战争-模式选择-进行中'),
     (('大世界', '普通'), '大世界-普通')],
    ids=['大厅态画面', '带存档的模式选择-进行中', '玩法外的画面'])
def test_rejects_recorded_screens_that_cannot_begin(
    manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
    test_context: SrTestContext, frame: tuple[str, str], seen: str,
) -> None:
    """大厅态画面、带存档的模式选择-进行中、玩法外的画面的归档帧(全真识别)
    → 拒绝,失败文案写明认出的画面;容器、运行记录、生产接线都没动。"""
    _require_screens(test_context, [frame])
    ctx = manual_env.ctx
    sentinel = object()
    monkeypatch.setattr(ctx, 'cw_match', sentinel)
    orphan = cw_state.ensure_run_started(owner=object(), difficulty='')

    result = _run_begin(manual_env, monkeypatch, frame=frame)

    assert not result.success
    assert '未执行' in (result.status or '')
    assert seen in (result.status or '')
    assert ctx.cw_match is sentinel, '拒绝时不得动已有的对局容器'
    assert cw_state.current_run_id() == orphan, '拒绝时不得动运行记录'
    assert manual_env.installs == [], '拒绝时不做生产接线'


def test_rejects_unrecognized_screen(
    manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """两次识别都认不出画面 → 拒绝,失败文案如实说认不出;容器、运行记录、
    生产接线都没动。"""
    ctx = manual_env.ctx
    sentinel = object()
    monkeypatch.setattr(ctx, 'cw_match', sentinel)
    orphan = cw_state.ensure_run_started(owner=object(), difficulty='')

    result = _run_begin(manual_env, monkeypatch, screen_name=None)

    assert not result.success
    assert '未执行' in (result.status or '')
    assert '认不出画面' in (result.status or '')
    assert ctx.cw_match is sentinel
    assert cw_state.current_run_id() == orphan
    assert manual_env.installs == []


def test_always_rebuilds_game_state_and_closes_previous_run(
    manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """每次都新建:没有容器时建一个、上一段运行记录被收尾;已有手动局容器时弃置
    重建——两次的容器、运行记录号都不同,旧那一段已收尾(留在缓冲里的行已写盘),
    新的一段里查不到旧行。真失配停机钩子不被装。"""
    advancing_run_clock(monkeypatch)   # 运行记录号是秒级时间戳,造出跨秒前提
    ctx = manual_env.ctx

    # 没有 game state、却有一段开了没收尾的运行记录(bot 入口链失败留下的形态);
    # 往它的缓冲里塞一行,用来验证「收尾 = 留在缓冲里的行写盘」。
    orphan = cw_state.ensure_run_started(owner=object(), difficulty='')
    cw_state_journal.state_journal_instance().append(
        {'run_id': orphan, 'row': 'probe', 'field': 'orphan_probe'})

    first = _run_begin(manual_env, monkeypatch, screen_name='货币战争-简报')

    a = ctx.cw_match
    assert first.success, f'status={first.status}'
    assert a.manual is True and a.opened_via == 'takeover'
    assert first.data == {'run_id': a.created_run_id}
    assert a.created_run_id == cw_state.current_run_id() != orphan, '不沿用上一段运行记录'
    assert manual_env.installs == [ctx]
    rows = _rows_on_disk(manual_env.tmp_path)
    assert [r.get('field') for r in rows if r.get('run_id') == orphan] == [
        'orphan_probe'], '上一段运行记录要被收尾:留在缓冲里的行写盘'

    a.gs.observe(a.gs.gold, _GOLD_MARK, sig=_OBS)   # 旧一段的 game state 里的一行

    second = _run_begin(manual_env, monkeypatch, screen_name='货币战争-简报')

    b = ctx.cw_match
    assert second.success, f'status={second.status}'
    assert b is not a, '已有容器时弃置重建,不沿用'
    assert b.manual is True
    assert second.data == {'run_id': b.created_run_id}
    assert b.created_run_id != a.created_run_id, '连续调两次,运行记录号不同'
    assert manual_env.installs == [ctx, ctx]
    rows = _rows_on_disk(manual_env.tmp_path)
    assert _gold_marks(rows, a.created_run_id) == [_GOLD_MARK], (
        '旧那一段要被收尾:它的行留在缓冲里没写盘,新的一段开了就补不回来')
    cw_state_journal.flush_pending()
    rows = _rows_on_disk(manual_env.tmp_path)
    assert [r for r in rows if r.get('run_id') == b.created_run_id], '新的一段有自己的行'
    assert _gold_marks(rows, b.created_run_id) == [], '新的一段里查不到旧一段的行'

    assert cw_mismatch_policy._ANDON_HOOK is None, 'MCP 这条路上不装真失配停机钩子'


def test_rows_of_built_container_carry_mcp_suffix(
        manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """跑一次开局原语:它建容器时写下的行,来源名都带 ``@mcp`` 后缀。

    期望表现(MCP 这条路的来源标记):建容器发生在容器的手动局标记置真之前,这几行
    只能靠「建容器的那一次调用包在 MCP 写路径里」带上标记。不包的话,手动局开头的
    行与 bot 局的行同名,按来源名取数的脚本会把它们算进 bot 的统计。
    行的落盘由运行记录收尾触发:夹具把状态流水的缓冲阈值调得很大,缓冲不会自己落盘。"""
    result = _run_begin(manual_env, monkeypatch, screen_name='货币战争-简报')

    assert result.success, f'status={result.status}'
    run_id = result.data['run_id']
    assert cw_state.close_open_run('abandoned', '测试:让缓冲里的行落盘')
    rows = [r for r in _rows_on_disk(manual_env.tmp_path) if r.get('run_id') == run_id]

    assert rows, '前提:开局原语建容器时写下了这一段的行'
    actors = [row['sig']['actor'] for row in rows]
    assert all(actor.endswith(cw_game_state.MCP_ACTOR_SUFFIX) for actor in actors)
