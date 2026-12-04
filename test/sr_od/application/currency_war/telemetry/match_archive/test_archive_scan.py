"""档案装配收尾的摘要扫描测试(``match_archive._scan_archive_summaries`` 及其三个消费方)。

锁的真实故障:结束原语 ``CwMatchContextEnd`` 一次装配把档案目录完整解析三遍
(重建索引、跨档归属收敛、跨档重复核验),306MB 档案耗时约 61 秒,超过工具调用
30 秒上限。锁的约定:自上次扫描没改动的档案不重新解析;三个消费方拿同一份摘要,
结果与逐个解析档案一致。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import sr_od.application.currency_war.telemetry.match_archive as mod


def _write_archive(rd: Path, gid: str, runs: list[str], start_ts: str) -> Path:
    p = mod.archive_path(rd, gid)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({
        'game_id': gid, 'start_ts': start_ts, 'end_ts': start_ts,
        'segments': [{'run_id': r} for r in runs],
        'endgame': {'result': 'loss', 'final_hp': 0},
        'rounds': [{'round': 1}, {'round': 2}], 'loss_nodes': [],
    }), encoding='utf-8')
    return p


@pytest.fixture
def replay_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """三份档案的档案目录(r2 同时归 g1、g2 = 一条跨档重复);摘要缓存从空起。"""
    monkeypatch.setattr(mod, '_ARCHIVE_SUMMARY_CACHE', {})
    rd = tmp_path / 'telemetry'
    _write_archive(rd, 'g1', ['r1', 'r2'], '2026-12-05T01:00:00')
    _write_archive(rd, 'g2', ['r2', 'r3'], '2026-12-05T02:00:00')
    _write_archive(rd, 'g3', ['r4'], '2026-12-05T03:00:00')
    return rd


def test_unchanged_archives_are_parsed_once(replay_dir: Path,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    parsed: list[str] = []
    real = mod._archive_summary
    monkeypatch.setattr(mod, '_archive_summary',
                        lambda a: (parsed.append(str(a.get('game_id'))), real(a))[1])
    mod._scan_archive_summaries(replay_dir)
    mod._scan_archive_summaries(replay_dir)
    assert sorted(parsed) == ['g1', 'g2', 'g3']
    _write_archive(replay_dir, 'g2', ['r2', 'r3', 'r5'], '2026-12-05T02:00:00')
    scanned = mod._scan_archive_summaries(replay_dir)
    assert sorted(parsed) == ['g1', 'g2', 'g2', 'g3']
    assert scanned[mod.archive_path(replay_dir, 'g2')]['segments'] == ['r2', 'r3', 'r5']


def test_consumers_match_direct_parse(replay_dir: Path) -> None:
    summaries = mod._scan_archive_summaries(replay_dir)
    expected = [{'run_id': 'r2', 'archives': ['g1', 'g2']}]
    assert mod.find_cross_archive_segment_dups(replay_dir) == expected
    assert mod.find_cross_archive_segment_dups(replay_dir, summaries) == expected
    mod.rebuild_index(replay_dir, summaries)
    lines = [json.loads(l) for l in
             (mod.matches_dir(replay_dir) / 'index.jsonl').read_text(encoding='utf-8').splitlines()]
    assert [e['game_id'] for e in lines] == ['g1', 'g2', 'g3']
    assert [e['segments'] for e in lines] == [['r1', 'r2'], ['r2', 'r3'], ['r4']]
    assert lines[0]['n_rounds'] == 2 and lines[0]['result'] == 'loss'
    # g3 不在当前分组,但它持有的段不归别的局 → 收敛不碰任何档案
    games = [{'game_id': 'g1', 'segments': ['r1', 'r2']},
             {'game_id': 'g2', 'segments': ['r2', 'r3']}]
    assert mod._converge_cross_archive_ownership(replay_dir, games, summaries) == []
