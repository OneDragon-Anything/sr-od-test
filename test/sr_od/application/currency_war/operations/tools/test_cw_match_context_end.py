"""CwMatchContextEnd 手动局结束原语测试(镜像锚 = cw_match_context_end.py)。

锁的设计约定:

- 入口判画面:win / loss 只在局终以后才会到的六张画面(终局结算、通关战果、对局详情、
  战报、挑战失败、大厅)受理;局中的普通结算页(货币战争-结算)不受理——局中每打完一场
  都会到它,在这里收局会截断还没打完的局;它前面的演出页(货币战争-结算-演出)同样不受理;
  stopped 在货币战争的任何画面受理;别的画面拒绝,不动任何状态。win、loss 的名单是
  生产代码里写明的画面名,stopped 的名单按对局中前缀现算;受理与拒绝都用归档帧走真识别
  ——画面名写错,对应用例就认不出画面。
- 四步收尾:局终行落盘(类型 = 参数,位面/轮次/血量取对局状态,来源名带 ``@mcp`` 后缀);
  运行记录收尾(缓冲里的行全部写盘);对局档案装配出来;对局上下文被丢掉。
- 先停后续:第一段以 stopped 收尾,第二段以 win 收尾,两段并成一个档案,结果取最后一段。
- 没有手动局对局上下文的拒绝分三种,其中「已经收过尾」那一种不提示调开局原语。

流水和档案都装在 pytest 的临时目录。夹具先写一个很早的水位线:空目录上的第一次装配只
记水位线、不装任何档案,不写的话装配断言必挂。缓冲阈值调到很大,测试期间落盘只可能
来自运行记录收尾。
"""
from __future__ import annotations

import json
from collections.abc import Callable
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
from sr_od.application.currency_war.kernel.cw_game_state import ChannelSig, NodeKey
from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.operations.tools.cw_match_context_begin import (
    CwMatchContextBegin,
)
from sr_od.application.currency_war.operations.tools.cw_match_context_end import (
    CwMatchContextEnd,
)
from sr_od.application.currency_war.telemetry import match_archive
from sr_od.application.currency_war.telemetry import state as cw_state
from sr_od.application.currency_war.telemetry.journal_query import (
    read_journal_stats,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

#: 画面匹配打桩时假控制器照常要给的帧(不被识别)。
_ANY_FRAME: tuple[str, str] = ('货币战争-简报', 'default')
#: 夹具写下的水位线:早于任何一局,装配才装得出档案。
_EARLY_WATERMARK: str = '2000-01-01T00:00:00'
_OBS = ChannelSig(family='obs', actor='test')
#: 画面匹配的原函数(打桩前记下,走真识别的那一步要换回去)。
_REAL_GET_MATCH_SCREEN_NAME = screen_utils.get_match_screen_name


class _WatchedBegin(WatchdogOperationMixin, CwMatchContextBegin):
    """带看门狗的开局原语(流程测试防无限轮)。"""


class _WatchedEnd(WatchdogOperationMixin, CwMatchContextEnd):
    """带看门狗的结束原语(流程测试防无限轮)。"""


@pytest.fixture
def manual_env(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
               tmp_path: Path) -> Iterator[SimpleNamespace]:
    """结束原语的运行环境:运行记录态复位、容器清空、生产接线打桩、状态流水与对局档案
    装到 tmp、写一个很早的水位线;离场复位运行记录态与档案根。

    生产接线打桩掉以后,行出口判「容器是不是手动局的」那个槽是空的;这里照生产的接法
    把它接上,局终行的来源名才带 ``@mcp`` 后缀。"""
    cw_state.reset_run_state()
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(test_context, 'cw_selected_difficulty', None,
                        raising=False)
    monkeypatch.setattr(decision_assembly, 'install_match_telemetry',
                        lambda ctx: None)
    monkeypatch.setattr(cw_mismatch_policy, '_ANDON_HOOK', None)
    monkeypatch.setattr(
        cw_game_state, '_MATCH_IS_MANUAL_PROVIDER',
        lambda: bool(getattr(getattr(test_context, 'cw_match', None),
                             'manual', False)))
    cw_state_journal.install_state_telemetry(
        tmp_path / 'state' / 'journal.jsonl', flush_every=1_000_000,
        run_id_provider=cw_state.current_run_id)
    cw_state.set_recorder_replay_dir(tmp_path)
    _reset_watermark(tmp_path)
    yield SimpleNamespace(ctx=test_context, tmp_path=tmp_path)
    cw_state.set_recorder_replay_dir(None)
    cw_state.reset_run_state()


def _reset_watermark(replay_dir: Path) -> None:
    """把水位线拨回很早的时间。

    装配只装「结束时间晚于水位线」的局,结束时间和水位线都是秒级时间戳。同一局收第二次
    尾(续打以后)如果和上一次落在同一秒,会被判成不晚于水位线而跳过——这是装配的既有
    规则;测试里两次收尾只隔零点几秒,所以每次收尾前都把水位线拨回去。"""
    matches_dir = match_archive.matches_dir(replay_dir)
    matches_dir.mkdir(parents=True, exist_ok=True)
    (matches_dir / match_archive._WATERMARK_NAME).write_text(
        json.dumps({'archived_through': _EARLY_WATERMARK}), encoding='utf-8')


def _run_op(env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
            make_op: Callable[[SrTestContext], CwOperation], *,
            screen_name: str | None = None,
            frame: tuple[str, str] | None = None) -> OperationResult:
    """装假控制器 + 跑完整 execute(),返回 op 结果。

    不给 ``frame`` = 把画面匹配打桩成「当前就是 ``screen_name`` 这张画面」,只在
    ``screen_name`` 落在本次要判的名单里时才答;给了 ``frame`` = 走真识别。"""
    ctx = env.ctx
    if frame is None:
        def _match(ctx, screen, screen_name_list=None, **kwargs):
            if screen_name is not None and (screen_name_list is None
                                            or screen_name in screen_name_list):
                return screen_name
            return None
        monkeypatch.setattr(screen_utils, 'get_match_screen_name', _match)
        frame = _ANY_FRAME
    else:
        # 同一条测试里前一步(造容器)打的桩还在,走真识别前换回原函数。
        monkeypatch.setattr(screen_utils, 'get_match_screen_name',
                            _REAL_GET_MATCH_SCREEN_NAME)
    ctrl = FixtureController(
        ctx=ctx,
        standard_width=ctx.project_config.screen_standard_width,
        standard_height=ctx.project_config.screen_standard_height,
    )
    monkeypatch.setattr(ctx, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])
    op = make_op(ctx)
    op._init_watchdog()  # type: ignore[attr-defined]
    enter_running_state(ctx)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(ctx, op)


def _begin_match(env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, *,
                 plane: int = 2, round_num: int = 3, hp: int = 40,
                 gold: int = 17, streak: int = 3) -> str:
    """调开局原语建一个手动局容器,再往对局状态里写几个观察值;返回运行记录号。"""
    result = _run_op(env, monkeypatch, _WatchedBegin,
                     screen_name='货币战争-简报')
    assert result.success, f'status={result.status}'
    gs = env.ctx.cw_match.gs
    gs.observe(gs.node, NodeKey(plane=plane, round_num=round_num), sig=_OBS)
    gs.observe(gs.hp, hp, sig=_OBS)
    gs.observe(gs.gold, gold, sig=_OBS)
    gs.observe(gs.streak, streak, sig=_OBS)
    return str(result.data['run_id'])


def _final_rows_on_disk(env: SimpleNamespace, run_id: str) -> list[dict]:
    rows, _stats = read_journal_stats(env.tmp_path)
    return [r for r in rows
            if r.get('run_id') == run_id
            and r.get('field') == cw_game_state.MATCH_FINAL_FIELD]


def _read_archive(env: SimpleNamespace, game_id: str) -> dict:
    path = match_archive.archive_path(env.tmp_path, game_id)
    return json.loads(path.read_text(encoding='utf-8'))


def test_rejects_unknown_result_at_construction(
        test_context: SrTestContext) -> None:
    """result 传集外的值 → 构造时报错,报错信息里列出三个可用值。"""
    with pytest.raises(ValueError) as exc_info:
        CwMatchContextEnd(test_context, result='abandoned')

    message = str(exc_info.value)
    for value in ('win', 'loss', 'stopped'):
        assert value in message


def test_end_closes_run_writes_final_row_archives_and_discards(
        manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """大厅上调 win:局终行落盘(类型、位面、轮次、血量、来源名带后缀);运行记录已收尾;
    档案装配出来且档案里是这一段;对局上下文被丢掉;回执三项齐。"""
    run_id = _begin_match(manual_env, monkeypatch)

    result = _run_op(manual_env, monkeypatch, lambda ctx: _WatchedEnd(ctx, 'win'),
                     screen_name='货币战争-大厅')

    assert result.success, f'status={result.status}'
    game_id = match_archive.game_id_from_run(run_id)
    assert result.data == {'run_id': run_id, 'final_type': 'win',
                           'archived': [game_id]}
    finals = _final_rows_on_disk(manual_env, run_id)
    assert len(finals) == 1, '缓冲阈值很大,局终行在盘上 = 收尾把缓冲写了盘'
    final = finals[0]['after']
    assert final['final_type'] == 'win'
    assert (final['plane'], final['round_num'], final['hp']) == (2, 3, 40)
    assert finals[0]['sig']['actor'] == (
        f'MatchClose{cw_game_state.MCP_ACTOR_SUFFIX}')
    assert cw_state.close_open_run('abandoned', '测试') is False, '运行记录已收尾'
    assert manual_env.ctx.cw_match is None, '对局上下文被丢掉'
    archive = _read_archive(manual_env, game_id)
    assert [s['run_id'] for s in archive['segments']] == [run_id]
    assert archive['endgame']['match_final']['final']['final_type'] == 'win'


def test_paused_then_resumed_match_is_archived_as_one_game(
        manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """先停后续:第一段在备战画面以 stopped 收尾(装配出一个档案);再调开局原语开第二段,
    以 win 收尾——两段并进同一个档案,档案的局终行取第二段、类型 win。"""
    advancing_run_clock(monkeypatch)   # 运行记录号是秒级时间戳,造出跨秒前提
    run_a = _begin_match(manual_env, monkeypatch, plane=2, round_num=3)
    game_id = match_archive.game_id_from_run(run_a)

    paused = _run_op(manual_env, monkeypatch,
                     lambda ctx: _WatchedEnd(ctx, 'stopped'),
                     screen_name='货币战争-备战')

    assert paused.success, f'status={paused.status}'
    assert paused.data['final_type'] == 'stopped'
    assert paused.data['archived'] == [game_id]
    archive = _read_archive(manual_env, game_id)
    assert [s['run_id'] for s in archive['segments']] == [run_a]
    assert archive['endgame']['match_final']['final']['final_type'] == 'stopped'

    run_b = _begin_match(manual_env, monkeypatch, plane=2, round_num=4, hp=30)
    assert run_b != run_a
    _reset_watermark(manual_env.tmp_path)
    finished = _run_op(manual_env, monkeypatch,
                       lambda ctx: _WatchedEnd(ctx, 'win'),
                       screen_name='货币战争-结算-终局')

    assert finished.success, f'status={finished.status}'
    archive = _read_archive(manual_env, game_id)
    assert [s['run_id'] for s in archive['segments']] == [run_a, run_b], (
        '续段的第一个节点不是 (1, 1),要并进上一局的档案')
    assert archive['endgame']['match_final']['run_id'] == run_b
    assert archive['endgame']['match_final']['final']['final_type'] == 'win'


def test_win_is_rejected_outside_settlement_and_lobby(
        manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """备战画面上调 win → 拒绝,文案写明当前画面;对局上下文还在、运行记录还开着、
    没写局终行。"""
    run_id = _begin_match(manual_env, monkeypatch)
    match = manual_env.ctx.cw_match

    result = _run_op(manual_env, monkeypatch, lambda ctx: _WatchedEnd(ctx, 'win'),
                     screen_name='货币战争-备战')

    assert not result.success
    assert '未执行' in (result.status or '')
    assert '货币战争-备战' in (result.status or '')
    assert manual_env.ctx.cw_match is match, '拒绝时不得动对局上下文'
    assert cw_state.close_open_run('abandoned', '测试') is True, '运行记录还开着'
    assert _final_rows_on_disk(manual_env, run_id) == []
    assert match.gs.match_final.value is None


@pytest.mark.parametrize(('result', 'screen_name'), [
    ('win', '货币战争-结算'),
    ('loss', '货币战争-结算'),
    ('win', '货币战争-结算-演出'),
    ('loss', '货币战争-结算-演出'),
], ids=['普通结算+win', '普通结算+loss', '演出页+win', '演出页+loss'])
def test_plain_settlement_rejects_win_and_loss(
        manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
        result: str, screen_name: str) -> None:
    """局中的普通结算页(货币战争-结算)与演出页(货币战争-结算-演出)上 win、loss
    不受理:回未执行、文案写明带引号的完整当前画面名(演出页的名字含「货币战争-结算」
    子串,断言子串没有区分力);对局上下文还在、运行记录还开着、没写局终行。"""
    run_id = _begin_match(manual_env, monkeypatch)
    match = manual_env.ctx.cw_match

    op_result = _run_op(manual_env, monkeypatch,
                        lambda ctx: _WatchedEnd(ctx, result),
                        screen_name=screen_name)

    assert not op_result.success
    assert '未执行' in (op_result.status or '')
    assert f'「{screen_name}」' in (op_result.status or '')
    assert manual_env.ctx.cw_match is match, '拒绝时不得动对局上下文'
    assert cw_state.close_open_run('abandoned', '测试') is True, '运行记录还开着'
    assert _final_rows_on_disk(manual_env, run_id) == []
    assert match.gs.match_final.value is None


def test_rejects_without_manual_match_context(
        manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """三种拒绝:本进程还没有运行记录 → 文案让先调开局原语;收尾成功以后再调 →
    文案说已经收过尾、不提开局原语;对局上下文不是手动局的 → 文案说明不归本原语收尾。"""
    ctx = manual_env.ctx

    fresh = _run_op(manual_env, monkeypatch,
                    lambda ctx: _WatchedEnd(ctx, 'win'),
                    screen_name='货币战争-大厅')

    assert not fresh.success
    assert 'CwMatchContextBegin' in (fresh.status or '')

    _begin_match(manual_env, monkeypatch)
    first = _run_op(manual_env, monkeypatch,
                    lambda ctx: _WatchedEnd(ctx, 'win'),
                    screen_name='货币战争-大厅')
    assert first.success, f'status={first.status}'

    again = _run_op(manual_env, monkeypatch,
                    lambda ctx: _WatchedEnd(ctx, 'win'),
                    screen_name='货币战争-结算-终局')

    assert not again.success
    assert '已经收过尾' in (again.status or '')
    assert 'CwMatchContextBegin' not in (again.status or ''), (
        '收尾以后再提示调开局原语,会在结算画面建出一个只有种子行的空段')
    assert ctx.cw_match is None

    _begin_match(manual_env, monkeypatch)
    bot_match = ctx.cw_match
    monkeypatch.setattr(bot_match, 'manual', False)

    foreign = _run_op(manual_env, monkeypatch,
                      lambda ctx: _WatchedEnd(ctx, 'win'),
                      screen_name='货币战争-大厅')

    assert not foreign.success
    assert '不是手动局' in (foreign.status or '')
    assert ctx.cw_match is bot_match


@pytest.mark.parametrize(
    ('frame', 'result', 'accepted'),
    [(('货币战争-结算-终局', 'default'), 'win', True),
     (('货币战争-结算-通关-战果', 'default'), 'win', True),
     (('货币战争-结算-对局详情', 'default'), 'win', True),
     (('货币战争-结算-战报', 'default'), 'win', True),
     (('货币战争-挑战失败', 'failed'), 'loss', True),
     (('货币战争-大厅', 'lobby'), 'win', True),
     (('货币战争-结算', 'win'), 'stopped', True),
     (('货币战争-结算', 'win'), 'win', False),
     (('货币战争-结算', 'ended'), 'loss', False),
     (('货币战争-结算-演出', '进度加2'), 'stopped', True),
     (('货币战争-结算-演出', '进度加2'), 'win', False),
     (('货币战争-备战', 'deployed_2star'), 'stopped', True),
     (('货币战争-备战', 'deployed_2star'), 'win', False),
     (('大世界', '普通'), 'stopped', False)],
    ids=['终局结算画面+win', '通关战果画面+win', '对局详情画面+win', '战报画面+win',
         '挑战失败画面+loss', '大厅+win', '普通结算画面+stopped',
         '普通结算画面+win', '普通结算画面+loss', '演出页画面+stopped', '演出页画面+win',
         '备战+stopped', '备战+win',
         '货币战争以外的画面+stopped'])
def test_accepts_recorded_screens_by_result(
        manual_env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
        test_context: SrTestContext, frame: tuple[str, str], result: str,
        accepted: bool) -> None:
    """归档帧走真识别:局终以后才会到的六张画面按 win、loss 受理;局中的普通结算页
    与演出页不按 win、loss 受理;货币战争的任何画面按 stopped 受理;备战不按 win 受理;
    货币战争以外的画面不受理。受理时容器被丢掉,拒绝时容器还在。"""
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    _begin_match(manual_env, monkeypatch)
    match = manual_env.ctx.cw_match

    op_result = _run_op(manual_env, monkeypatch,
                        lambda ctx: _WatchedEnd(ctx, result), frame=frame)

    assert op_result.success is accepted, f'status={op_result.status}'
    if accepted:
        assert manual_env.ctx.cw_match is None
    else:
        assert manual_env.ctx.cw_match is match
