"""档案装配收尾的摘要扫描测试(``match_archive._scan_archive_summaries`` 及其三个消费方)。

锁的真实故障:结束原语 ``CwMatchContextEnd`` 一次装配把档案目录完整解析三遍
(重建索引、跨档归属收敛、跨档重复核验),306MB 档案耗时约 61 秒,超过工具调用
30 秒上限。锁的约定:自上次扫描没改动的档案不重新解析;三个消费方拿同一份摘要,
结果与逐个解析档案一致。扫描同时做装配收尾清理(不合格档案记台账后删除、残留
临时文件清理、摘要缓存落磁盘)——清理规则正本
``docs/develop/sr_od/application/currency_war/telemetry/match-archive.md`` §3、§4。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

import sr_od.application.currency_war.telemetry.match_archive as mod


def _write_archive(rd: Path, gid: str, runs: list[str], start_ts: str) -> Path:
    p = mod.archive_path(rd, gid)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({
        'schema_version': mod.SCHEMA_VERSION, 'slices': {},
        'game_id': gid, 'start_ts': start_ts, 'end_ts': start_ts,
        'segments': [{'run_id': r} for r in runs],
        'endgame': {'result': 'loss', 'final_hp': 0},
        'rounds': [{'round': 1}, {'round': 2}], 'loss_nodes': [],
    }), encoding='utf-8')
    return p


def _write_archive_file(rd: Path, gid: str, version: int,
                        **overrides: Any) -> Path:
    """写一份完整、只差指定字段的档案(清理表用例的合格基线)。"""
    p = mod.archive_path(rd, gid)
    p.parent.mkdir(parents=True, exist_ok=True)
    a: dict[str, Any] = {
        'schema_version': version, 'game_id': gid, 'segments': [],
        'slices': {}, 'start_ts': '2026-12-05T01:00:00',
        'end_ts': '2026-12-05T02:00:00',
        'endgame': {'result': 'loss', 'final_hp': 0}, 'rounds': [],
    }
    a.update(overrides)
    p.write_text(json.dumps(a), encoding='utf-8')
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


@pytest.fixture
def fresh_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """进程内摘要缓存与「版本更高告警一次」台账从空起。"""
    monkeypatch.setattr(mod, '_ARCHIVE_SUMMARY_CACHE', {})
    monkeypatch.setattr(mod, '_NEWER_SCHEMA_WARNED', set(), raising=False)


@pytest.fixture
def parse_counter(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """统计「读档案文件并 json.load」的次数(只数 match_*.json 的读取;
    写出点更新缓存条目也调摘要函数,不能拿它当解析数)。"""
    calls: list[str] = []
    real = json.load

    def counting(fp: Any, *a: Any, **k: Any) -> Any:
        name = str(getattr(fp, 'name', ''))
        if 'match_' in name and name.endswith('.json'):
            calls.append(name)
        return real(fp, *a, **k)

    monkeypatch.setattr(json, 'load', counting)
    return calls


def _ledger(md: Path) -> list[dict[str, Any]]:
    """读清理台账;文件不在 = 没删过任何档案。"""
    p = md / 'archive.retirement.jsonl'
    if not p.exists():
        return []
    return [json.loads(line) for line in
            p.read_text(encoding='utf-8').splitlines()]


def _index(md: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in
            (md / 'index.jsonl').read_text(encoding='utf-8').splitlines()]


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
    lines = [json.loads(line) for line in
             (mod.matches_dir(replay_dir) / 'index.jsonl').read_text(encoding='utf-8').splitlines()]
    assert [e['game_id'] for e in lines] == ['g1', 'g2', 'g3']
    assert [e['segments'] for e in lines] == [['r1', 'r2'], ['r2', 'r3'], ['r4']]
    assert lines[0]['n_rounds'] == 2 and lines[0]['result'] == 'loss'
    # g3 不在当前分组,但它持有的段不归别的局 → 收敛不碰任何档案
    games = [{'game_id': 'g1', 'segments': ['r1', 'r2']},
             {'game_id': 'g2', 'segments': ['r2', 'r3']}]
    assert mod._converge_cross_archive_ownership(replay_dir, games, summaries) == []


def test_invalid_retired_valid_and_newer_kept(
        tmp_path: Path, fresh_cache: None) -> None:
    """清理表主路径:版本过低的删(台账 stale_schema 一行),当前版本的保留并进
    摘要,版本更高的留在盘上、不进摘要(§1 第 3 行「不删不改不重装」)。
    修前红:版本 11 留在盘上。"""
    rd = tmp_path / 'telemetry'
    _write_archive_file(rd, 'g_old', 11)
    _write_archive_file(rd, 'g_cur', 12)
    _write_archive_file(rd, 'g_new', 13)
    scanned = mod._scan_archive_summaries(rd)
    md = mod.matches_dir(rd)
    assert sorted(p.name for p in md.glob('match_*.json')) == [
        'match_g_cur.json', 'match_g_new.json']
    assert [e['game_id'] for e in scanned.values()] == ['g_cur']
    ledger = _ledger(md)
    assert len(ledger) == 1
    assert ledger[0]['game_id'] == 'g_old'
    assert ledger[0]['file'] == 'match_g_old.json'
    assert ledger[0]['schema_version'] == 11
    assert ledger[0]['reason'] == 'stale_schema'
    assert isinstance(ledger[0]['bytes'], int)
    assert ledger[0]['retired_at']
    assert [e['game_id'] for e in _index(md)] == ['g_cur']


def _write_bad_archive(md: Path, kind: str) -> Path:
    md.mkdir(parents=True, exist_ok=True)
    p = md / 'match_g_bad.json'
    if kind == '截断json':
        p.write_text('{"schema_version":12,"game_id":"g_bad"', encoding='utf-8')
    elif kind == '非utf8':
        p.write_bytes(b'\xff\xfe{"schema_version":12}')
    elif kind == '最外层列表':
        p.write_text('[{"schema_version":12}]', encoding='utf-8')
    elif kind == '缺game_id':
        p.write_text(json.dumps(
            {'schema_version': 12, 'segments': [], 'slices': {}}), encoding='utf-8')
    elif kind == 'slices是列表':
        p.write_text(json.dumps(
            {'schema_version': 12, 'game_id': 'g_bad', 'segments': [],
             'slices': []}), encoding='utf-8')
    elif kind == 'endgame是列表':
        p.write_text(json.dumps(
            {'schema_version': 12, 'game_id': 'g_bad', 'segments': [],
             'slices': {}, 'endgame': [{'result': 'loss'}]}), encoding='utf-8')
    return p


@pytest.mark.parametrize(('kind', 'reason'), [
    ('截断json', 'corrupt'), ('非utf8', 'corrupt'), ('最外层列表', 'corrupt'),
    ('缺game_id', 'missing_keys'), ('slices是列表', 'missing_keys'),
    ('endgame是列表', 'missing_keys')],
    ids=['截断json-corrupt', '非utf8-corrupt', '最外层列表-corrupt',
         '缺game_id-missing_keys', 'slices是列表-missing_keys',
         'endgame是列表-missing_keys'])
def test_corrupt_and_missing_keys_retired(tmp_path: Path, fresh_cache: None,
                                          kind: str, reason: str) -> None:
    """读不成 JSON 对象的删(corrupt),缺必需键或摘要函数对怪形态抛异常的删
    (missing_keys);好档案不受牵连,扫描全程不抛异常。修前红:坏的都留在盘上,
    后三种还会让扫描抛异常、整段装配失败。"""
    rd = tmp_path / 'telemetry'
    good = _write_archive_file(rd, 'g_good', 12)
    bad = _write_bad_archive(mod.matches_dir(rd), kind)
    scanned = mod._scan_archive_summaries(rd)
    md = mod.matches_dir(rd)
    assert not bad.exists()
    assert good.exists()
    assert sorted(e['game_id'] for e in scanned.values()) == ['g_good']
    ledger = _ledger(md)
    assert len(ledger) == 1
    assert ledger[0]['game_id'] == 'g_bad'
    assert ledger[0]['reason'] == reason


def test_unreadable_archive_not_touched(tmp_path: Path, fresh_cache: None,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    """打不开的档案这次跳过:文件留下、不进台账(防「打不开」被做成「损坏」)。"""
    rd = tmp_path / 'telemetry'
    locked = _write_archive_file(rd, 'g_locked', 12)
    real_open = Path.open

    def fake_open(self: Path, *a: Any, **k: Any):
        if self.name == locked.name:
            raise PermissionError(13, '拒绝访问')
        return real_open(self, *a, **k)

    monkeypatch.setattr(Path, 'open', fake_open)
    mod._scan_archive_summaries(rd)
    assert locked.exists()
    assert _ledger(mod.matches_dir(rd)) == []


def test_disk_cache_avoids_reparse(tmp_path: Path, fresh_cache: None,
                                   parse_counter: list[str],
                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """磁盘摘要缓存垫在进程内缓存之下:进程缓存清空后命中盘缓存不解析;改动过的
    只解析改动份;缓存文件坏了当它不存在,全解析并重写出好缓存。修前红:清空
    进程内缓存后解析 2 份。"""
    rd = tmp_path / 'telemetry'
    p1 = _write_archive_file(rd, 'g1', 12)
    p2 = _write_archive_file(rd, 'g2', 12)
    md = mod.matches_dir(rd)
    mod._scan_archive_summaries(rd)
    assert len(parse_counter) == 2
    parse_counter.clear()
    monkeypatch.setattr(mod, '_ARCHIVE_SUMMARY_CACHE', {})
    scanned = mod._scan_archive_summaries(rd)
    assert parse_counter == []
    assert set(scanned) == {p1, p2}
    # 改写一份(内容不同,修改时间和大小必变)→ 只解析它
    _write_archive_file(rd, 'g2', 12, rounds=[{'round': 9}])
    parse_counter.clear()
    scanned = mod._scan_archive_summaries(rd)
    assert [Path(c).name for c in parse_counter] == ['match_g2.json']
    assert scanned[p2]['n_rounds'] == 1
    # 缓存文件写成垃圾 → 全解析,并重写出好缓存
    (md / '.summary_cache.json').write_text('垃圾{{', encoding='utf-8')
    monkeypatch.setattr(mod, '_ARCHIVE_SUMMARY_CACHE', {})
    parse_counter.clear()
    mod._scan_archive_summaries(rd)
    assert len(parse_counter) == 2
    cache = json.loads((md / '.summary_cache.json').read_text(encoding='utf-8'))
    assert cache['cache_version'] == 1
    assert sorted(e['file'] for e in cache['entries']) == [
        'match_g1.json', 'match_g2.json']


def test_bumped_version_purges_cached_archive_unread(
        tmp_path: Path, fresh_cache: None, parse_counter: list[str],
        monkeypatch: pytest.MonkeyPatch) -> None:
    """格式升版后,缓存里记着的旧档案不读文件就按版本清掉。只在解析时判版本的
    写法会红:不解析就不清,水位线以下的旧档案永远留在盘上。"""
    rd = tmp_path / 'telemetry'
    p = _write_archive_file(rd, 'g1', 12)
    md = mod.matches_dir(rd)
    mod._scan_archive_summaries(rd)
    monkeypatch.setattr(mod, 'SCHEMA_VERSION', mod.SCHEMA_VERSION + 1)
    monkeypatch.setattr(mod, '_ARCHIVE_SUMMARY_CACHE', {})
    parse_counter.clear()
    mod._scan_archive_summaries(rd)
    assert parse_counter == []
    assert not p.exists()
    ledger = _ledger(md)
    assert len(ledger) == 1
    assert ledger[0]['reason'] == 'stale_schema'
    assert ledger[0]['schema_version'] == 12


@pytest.mark.parametrize('tmp_name', [
    'match_g_x.json.ab12cd34.tmp',
    'index.jsonl.ab12cd34.tmp',
    '.summary_cache.json.ab12cd34.tmp'],
    ids=['档案tmp', '索引tmp', '缓存tmp'])
def test_tmp_leftovers_cleaned_after_one_hour(tmp_path: Path, fresh_cache: None,
                                              tmp_name: str) -> None:
    """三种原子写中间产物(档案/索引/摘要缓存)的残留 tmp 超 1 小时在扫描时清掉,
    不进台账;新鲜的留下。缺一种模式的清理,对应参数红(正本 §1)。"""
    rd = tmp_path / 'telemetry'
    _write_archive_file(rd, 'g1', 12)
    md = mod.matches_dir(rd)
    aged = md / tmp_name
    fresh = md / tmp_name.replace('.ab12cd34.', '.ef56gh78.')
    for p in (aged, fresh):
        p.write_text('{}', encoding='utf-8')
    old = time.time() - 2 * 3600.0
    os.utime(aged, (old, old))
    mod._scan_archive_summaries(rd)
    assert not aged.exists()
    assert fresh.exists()
    assert _ledger(md) == []
