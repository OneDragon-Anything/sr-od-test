"""复盘渲染器测试的目录内共用装置。

被测 = 货币战争复盘渲染器 ``skills/sr-od-dev-currency-war/scripts/replay_to_md.py``
(状态流水 → markdown 复盘报告;画面登记表 ``ACTOR_REGISTRY`` / ``SCREEN_REGISTRY``
住该脚本,见 skill ``references/match-review.md`` 第 2 步)。测试锁的是渲染器
自身的设计约定(以该脚本实现为准)。

目录 ``test/tools/replay_render/``:渲染器不是 src-layout 包里的模块,没有
「src 路径同源镜像」的落位,沿用所在目录 ``tools/`` 按工具名组织;测试超过
单文件拆分线后按被测方法拆成目录,各文件覆盖的范围写在各自文件头。

同目录测试文件共用的装置放这里:渲染器模块的加载与流水行 / 回执的构造器。
只被单个文件用的桩与夹具留在各自测试文件内。渲染器的加载是贵加载(含 src
导入链):四个测试文件以同一个绝对模块名导入本文件,模块缓存保证它全会话
只执行一次。

fixture 流水全部自造、只写 pytest tmp_path,零真实副作用(不连真游戏、不读本机
易失产物;真实流水只用于人工验收,不进测试断言)。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

_TOOL_PATH = (Path(__file__).resolve().parents[4] / 'skills'
              / 'sr-od-dev-currency-war' / 'scripts' / 'replay_to_md.py')
_spec = importlib.util.spec_from_file_location('cw_replay_to_md', _TOOL_PATH)
assert _spec is not None and _spec.loader is not None  # 模块加载失败即收集错
mod = importlib.util.module_from_spec(_spec)
# dataclass 处理器按 cls.__module__ 回查 sys.modules,必须先注册再执行
sys.modules['cw_replay_to_md'] = mod
_spec.loader.exec_module(mod)  # 贵加载(含 src import 链)全会话只执行一次


# ---------------------------------------------------------------------------
# fixture 行构造器(journal 行模型最小面:渲染依赖的核心字段)
# ---------------------------------------------------------------------------


def mkrow(ts: str, field: str, after: Any, *, run: str = 'run_t',
          row: str = 'write', node: tuple[int, int, str] | None = (1, 1, 'reward'),
          screen: str | None = None, actor: str = 'cw_observation',
          family: str = 'obs', same_value: bool = False,
          values_extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """构造一行 journal(渲染依赖面:v/ts/run_id/row/field/after/same_value/
    state.values(node/current_screen/extra)/sig.family/sig.actor)。"""
    values: dict[str, Any] = {}
    if node is not None:
        values['node'] = {'plane': node[0], 'round_num': node[1],
                          'kind': node[2]}
    if screen is not None:
        values['current_screen'] = screen
    if values_extra:
        values.update(values_extra)
    return {
        'v': 1, 'ts': ts, 'run_id': run, 'row': row,
        'field': field, 'after': after, 'same_value': same_value,
        'state': {'values': values},
        'sig': {'family': family, 'actor': actor, 'mode': 'compute'},
    }


def receipt(op: str, reason: str = '', detail: str = '',
            screen: str = '', **extra: Any) -> dict[str, Any]:
    """一条动作回执(载荷结构 = note_action_receipt 写端形态,纯动作
    事实:op + reason 受阻码,无成败布尔)。"""
    r: dict[str, Any] = {'op': op, 'reason': reason}
    if detail:
        r['detail'] = detail
    if screen:
        r['screen'] = screen
    r.update(extra)
    return r


def receipts_row(ts: str, *recs: dict[str, Any], **kw: Any) -> dict[str, Any]:
    """receipts 基准行(after = 回执滚动窗整窗)。"""
    kw.setdefault('family', 'logic_action')
    kw.setdefault('actor', 'CwScreenPrep')
    return mkrow(ts, 'receipts', list(recs), **kw)


def build(rows: list[dict[str, Any]]) -> tuple[Any, str]:
    """行列表 → (Report, markdown 全文)。"""
    report = mod.build_report(rows, mod.JournalReadStats(), game_id='fixture')
    return report, mod.render_markdown(report)


def section_of_kind(report: Any, kind: str) -> Any:
    """取第一个指定 kind 的章组(无则断言失败)。"""
    hits = [s for s in report.sections if s.kind == kind]
    assert hits, f'无 kind={kind} 章组: {[s.kind for s in report.sections]}'
    return hits[0]
