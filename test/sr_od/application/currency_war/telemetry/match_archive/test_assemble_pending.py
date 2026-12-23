"""``assemble_pending`` 装配收尾行为测试(镜像锚 = match_archive.assemble_pending)。

锁的设计约定(正本
``docs/develop/sr_od/application/currency_war/telemetry/match-archive.md`` §2):
- 刚写出的档案不回读:写出点直接拿内存档案更新摘要缓存条目,收尾扫描零解析
  (大档案整档解析秒级,回读是白付的钱);
- 台账里记过的局不再刷「落后水位线未入档」假告警,真正漏装(从没进过台账)的局
  照旧告警。
``assign_games`` / ``build_archive`` 打桩;档案、水位线、缓存全在 ``tmp_path``,
不读本机档案目录。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import sr_od.application.currency_war.telemetry.match_archive as mod

_LEDGER_NAME = 'archive.retirement.jsonl'


@pytest.fixture
def fresh_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, '_ARCHIVE_SUMMARY_CACHE', {})
    monkeypatch.setattr(mod, '_NEWER_SCHEMA_WARNED', set(), raising=False)


@pytest.fixture
def parse_counter(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """统计「读档案文件并 json.load」的次数(只数 match_*.json 的读取)。"""
    calls: list[str] = []
    real = json.load

    def counting(fp: Any, *a: Any, **k: Any) -> Any:
        name = str(getattr(fp, 'name', ''))
        if 'match_' in name and name.endswith('.json'):
            calls.append(name)
        return real(fp, *a, **k)

    monkeypatch.setattr(json, 'load', counting)
    return calls


def _write_archive_file(rd: Path, gid: str, version: int,
                        **overrides: Any) -> Path:
    p = mod.archive_path(rd, gid)
    p.parent.mkdir(parents=True, exist_ok=True)
    a: dict[str, Any] = {
        'schema_version': version, 'game_id': gid, 'segments': [],
        'slices': {}, 'start_ts': '2026-01-01T20:00:00',
        'end_ts': '2026-01-01T23:00:00',
        'endgame': {'result': 'loss', 'final_hp': 0}, 'rounds': [],
    }
    a.update(overrides)
    p.write_text(json.dumps(a), encoding='utf-8')
    return p


def _minimal_archive(gid: str, segments: list[str]) -> dict[str, Any]:
    return {'schema_version': mod.SCHEMA_VERSION, 'game_id': gid,
            'segments': [{'run_id': r} for r in segments], 'slices': {},
            'start_ts': '2026-01-01T20:00:00',
            'end_ts': '2026-01-01T23:00:00',
            'endgame': {'result': 'win'}, 'rounds': []}


class _LogStub:
    """框架 logger propagate=False,caplog 收不到——打桩记录调用(先例
    test_cw_observe.py)。"""

    def __init__(self) -> None:
        self.warnings: list[str] = []

    def warning(self, msg: str, *a: Any) -> None:
        self.warnings.append(msg % a if a else msg)

    def info(self, msg: str, *a: Any) -> None:
        pass


def test_just_written_archive_not_reread(tmp_path: Path, fresh_cache: None,
                                         parse_counter: list[str],
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """收局装配写完档案直接用内存档案更新缓存条目,收尾扫描不再回读。
    修前红:解析 1 次。"""
    rd = tmp_path / 'telemetry'
    mod._write_watermark(rd, '2026-01-01T00:00:00')
    game = {'game_id': 'g_x', 'segments': ['run_x'],
            'start_ts': '2026-01-01T20:00:00', 'end_ts': '2026-01-01T23:00:00'}
    monkeypatch.setattr(mod, 'assign_games', lambda rd_: [game])
    monkeypatch.setattr(
        mod, 'build_archive',
        lambda rd_, g: _minimal_archive(g['game_id'], g['segments']))

    done = mod.assemble_pending(rd)

    assert done == ['g_x']
    assert parse_counter == []
    md = mod.matches_dir(rd)
    lines = [json.loads(line) for line in
             (md / 'index.jsonl').read_text(encoding='utf-8').splitlines()]
    assert [e['game_id'] for e in lines] == ['g_x']
    assert lines[0]['segments'] == ['run_x']


def test_retired_recent_game_no_false_behind_warning(
        tmp_path: Path, fresh_cache: None,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """被清理机制删过档案的局(台账在案)不再刷「落后水位线未入档」告警;
    从没入过档的真漏装局照旧告警。修前红:甲的过期档案没删。"""
    rd = tmp_path / 'telemetry'
    mod._write_watermark(rd, '2026-01-02T00:00:00')
    _write_archive_file(rd, 'g_jia', 11)
    games = [
        {'game_id': 'g_jia', 'segments': ['run_a'],
         'start_ts': '2026-01-01T20:00:00', 'end_ts': '2026-01-01T23:00:00'},
        {'game_id': 'g_yi', 'segments': ['run_b'],
         'start_ts': '2026-01-01T20:00:00', 'end_ts': '2026-01-01T23:00:00'},
    ]
    monkeypatch.setattr(mod, 'assign_games', lambda rd_: games)
    log_stub = _LogStub()
    monkeypatch.setattr(mod, 'log', log_stub)

    mod.assemble_pending(rd)   # 第一遍:甲的过期档案被清、记台账

    assert not mod.archive_path(rd, 'g_jia').exists()
    md = mod.matches_dir(rd)
    ledger = [json.loads(line) for line in
              (md / _LEDGER_NAME).read_text(encoding='utf-8').splitlines()]
    assert [e['game_id'] for e in ledger] == ['g_jia']

    log_stub.warnings.clear()
    mod.assemble_pending(rd)   # 第二遍:甲不告警(台账在案),乙照旧告警

    assert not any('g_jia' in w for w in log_stub.warnings)
    assert any('g_yi' in w for w in log_stub.warnings)
