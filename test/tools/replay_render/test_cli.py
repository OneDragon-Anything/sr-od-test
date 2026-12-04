"""复盘渲染器:命令行与策略遥测装配(被测 ``main`` 的参数解析与退出码,以及
策略遥测从发现、加载到两级挂载的端到端链路)。

行入章与切章见 ``test_consume_row.py`` / ``test_locate_screen.py``;共用装置见
同目录 ``harness.py``,只供本文件用的决策记录构造器与流水文件写入留在本文件。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from test.tools.replay_render.harness import (
    mkrow,
    mod,
    receipt,
    receipts_row,
    section_of_kind,
)

# ---------------------------------------------------------------------------
# 行加载与 CLI(pipeline §1/§7)
# ---------------------------------------------------------------------------


def _write_journal(tmp_path: Path, lines: list[str]) -> Path:
    d = tmp_path / 'state'
    d.mkdir()
    f = d / 'journal.jsonl'
    f.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return f


def test_tolerant_read_counts_bad_lines(tmp_path: Path, capsys: Any):
    """宽容读取:坏行/非对象行逐行跳过 + 计数留痕(禁炸),计数进局头
    「数据完整性」行(render-spec §2:坏行 N/非对象 N/字节修复 N)。"""
    good = json.dumps(mkrow('t1', 'hp', 80), ensure_ascii=False)
    f = _write_journal(tmp_path, [good, '{"v": 1, 截断半行', '[1, 2]', good])
    out = tmp_path / 'out.md'
    code = mod.main(['--journal', str(f), '--game-id', 'badtest',
                     '--out', str(out)])
    assert code == 0
    md = out.read_text(encoding='utf-8')
    assert '- 数据完整性: 坏行 1/非对象 1/字节修复 0' in md
    assert '# 货币战争复盘 badtest' in md


def test_cli_usage_errors_exit_2(tmp_path: Path):
    """CLI 用法错误一律退出码 2(pipeline §7):--run 未知值(语义变更:
    旧渲染器「未知 run 全渲染+警告」已废);--match 档案缺失;--match 与
    --journal 互斥;二者均缺。"""
    f = _write_journal(tmp_path, [json.dumps(mkrow('t1', 'hp', 80))])
    assert mod.main(['--journal', str(f), '--game-id', 'x',
                     '--run', 'run_unknown']) == 2
    assert mod.main(['--match', 'g_not_exist_9999']) == 2
    assert mod.main(['--match', 'a', '--journal', str(f)]) == 2
    assert mod.main([]) == 2


def test_cli_stdout_renders_header(tmp_path: Path, capsys: Any):
    """--stdout 打印不落盘;局头 meta 逐行(render-spec §2)。"""
    rows = [
        mkrow('t1', 'hp', 80, run='run_a'),
        mkrow('t2', 'match_final', {'final_type': 'stopped', 'plane': 1,
                                    'round_num': 3, 'hp': 84, 'gold': 31,
                                    'duration_s': 206.3,
                                    'code_commit': 'c0ffee1',
                                    'registry_fingerprint': 'fp1'},
              run='run_a', family='logic_hook', actor='MatchClose'),
    ]
    f = _write_journal(tmp_path, [json.dumps(r, ensure_ascii=False)
                                  for r in rows])
    code = mod.main(['--journal', str(f), '--game-id', 'cli_smoke',
                     '--stdout'])
    assert code == 0
    md = capsys.readouterr().out
    assert '# 货币战争复盘 cli_smoke' in md
    assert '- 运行段: run_a' in md
    assert '- 策略版本 commit: c0ffee1' in md
    assert '- 终局: stopped 位面 P1-R3 hp 84 金 31 时长 206s' in md
    assert '- 数据完整性: 无' in md


# ---------------------------------------------------------------------------
# 策略遥测装配(render-assembly §1-§4;策略遥测迭代 T-5)
# ---------------------------------------------------------------------------


def mkrec(dtag: str, entry: str, *, op: str = 'CwActionObsParam',
          node: tuple[int, int] | None = (1, 1), payload: dict[str, Any] | None = None,
          strategy_id: str = 'probe', reason: str = '', route_tag: str = '',
          run_id: str = 'run_t') -> dict[str, Any]:
    """一条策略决策记录行(sink 落盘形态:envelope+payload;信封键闭集 =
    capture-store §2,sink 补 run_id)。"""
    env: dict[str, Any] = {
        'strategy_id': strategy_id, 'schema_version': 1,
        'dseq': int(dtag.rsplit(':', 1)[-1]),
        'dtag': dtag, 'entry': entry,
        'node': None if node is None else
                {'plane': node[0], 'round_num': node[1], 'kind': 'reward'},
        'ts': '2026-10-24T19:16:33',
        'emitted': [{'op': op, 'reason': reason, 'route_tag': route_tag}],
        'run_id': run_id,
    }
    return {'envelope': env, 'payload': payload if payload is not None else {}}


def write_strategy(tmp_path: Path, recs: list[dict[str, Any]], *,
                   name: str = 'probe_run_t.jsonl') -> Path:
    """决策记录 → tmp_path/strategy/*.jsonl(sink 同构落点)。"""
    d = tmp_path / 'strategy'
    d.mkdir(exist_ok=True)
    f = d / name
    f.write_text(
        '\n'.join(json.dumps(r, ensure_ascii=False) for r in recs) + '\n',
        encoding='utf-8')
    return d


def build_t(rows: list[dict[str, Any]], recs: list[dict[str, Any]],
            tmp_path: Path):
    """行 + 决策记录 → (report, md)(真实加载器 + build_report 两级 join)。"""
    tele = None
    if recs:
        tele = mod.load_strategy_telemetry(write_strategy(tmp_path, recs),
                                           {'run_t'})
    report = mod.build_report(rows, mod.JournalReadStats(), game_id='fixture',
                              strategy=tele)
    return report, mod.render_markdown(report)


def test_entry_screen_map_closed_set_18_rows():
    """章级挂载表 = render-assembly §2 的闭集直译(entry → 渲染章键,
    禁漂移;prep/shop/supply/合成确认浮层处置动作级 join、其余选择族
    章级挂载)。合成确认浮层是备战画面的子态,处置入口记在备战章下。
    梦境交织共舞 / 机心巧匠改装 = 分画面决策口随 op 线各新增一行。"""
    assert mod.ENTRY_SCREEN_MAP == {
        'decide_prep_screen': '画面-备战',
        'decide_synthesis_overlay': '画面-备战',
        'decide_shop_action': '画面-商店',
        'decide_invest_env': '画面-投资环境',
        'decide_invest_strategy': '画面-投资策略',
        'decide_supply': '画面-补给',
        'decide_encounter': '画面-遭遇',
        'decide_megastar': '画面-巨星',
        'decide_chimera_select': '画面-奇兽花园选择',
        'decide_dream_dance': '画面-梦境交织共舞',
        'decide_machinist_module': '画面-机心巧匠改装',
        'decide_partner': '画面-伙伴',
        'decide_planner': '画面-银狼策划',
        'decide_fortune': '画面-命运卜者',
        'decide_wish_trial': '画面-祈愿试炼',
        'decide_box_card': '画面-箱子',
        'decide_expert_invite': '画面-专家邀请',
        'decide_star_tome': '画面-书卡',
    }


def test_strategy_feature_off_zero_diff(tmp_path: Path):
    """功能关闭态(render-assembly §1):journal 同根无 strategy/(或目录
    空)→ 路径解析 None;记录全被 run 过滤 → 同关闭态;两种形态报告与
    无遥测渲染逐字节一致(局头无策略遥测行、无策略依据块);显式路径
    不存在 = 用法错。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战', screen='货币战争-备战'),
        receipts_row('t2', receipt('CwActionWearEquipParam', dtag='probe:1')),
    ]
    assert mod.strategy_telemetry_path(None, tmp_path) is None
    (tmp_path / 'strategy').mkdir()
    assert mod.strategy_telemetry_path(None, tmp_path) is None   # 空目录
    report = mod.build_report(rows, mod.JournalReadStats(), game_id='x')
    md_off = mod.render_markdown(report)
    assert '策略遥测' not in md_off
    assert '策略依据' not in md_off
    other = mod.load_strategy_telemetry(write_strategy(
        tmp_path, [mkrec('probe:1', 'decide_prep_screen', run_id='run_z')]),
        {'run_t'})
    assert other.records == []   # run 过滤全滤出
    report2 = mod.build_report(rows, mod.JournalReadStats(), game_id='x',
                               strategy=other)
    assert mod.render_markdown(report2) == md_off   # 零记录 = 关闭态零差异
    try:
        mod.strategy_telemetry_path(str(tmp_path / 'nope'), None)
        raise AssertionError('应抛 _UsageError')
    except mod._UsageError:
        pass


def test_loader_tolerates_bad_lines_and_filters_run(tmp_path: Path):
    """加载(render-assembly §1):非法行(坏 JSON/非对象/缺 envelope/缺
    dtag)逐行跳过不致命;envelope.run_id ∉ 本局运行段过滤丢弃;重复
    dtag 首现优先(dseq 唯一)。"""
    d = tmp_path / 'strategy'
    d.mkdir()
    good1 = json.dumps(mkrec('probe:1', 'decide_supply',
                             payload={'k': 1}), ensure_ascii=False)
    good2 = json.dumps(mkrec('probe:2', 'decide_supply'), ensure_ascii=False)
    dup = json.dumps(mkrec('probe:1', 'decide_box_card'), ensure_ascii=False)
    other = json.dumps(mkrec('probe:9', 'decide_supply', run_id='run_z'),
                       ensure_ascii=False)
    (d / 'probe_run_t.jsonl').write_text(
        '\n'.join(['{"v": 1, 截断半行', '[1, 2]', '"just a string"',
                   '{"no": "envelope"}', good1, good2, dup, other]),
        encoding='utf-8')
    tele = mod.load_strategy_telemetry(d, {'run_t'})
    assert [r.dtag for r in tele.records] == ['probe:1', 'probe:2']
    assert tele.by_dtag[('run_t', 'probe:1')].entry == 'decide_supply'   # 同段首现优先
    assert tele.records[0].payload == {'k': 1}
    assert ('decide_supply', 1, 1) in tele.by_chapter


def test_same_dtag_in_two_runs_mounts_on_own_segment(tmp_path: Path):
    """多段档案(续打)的策略遥测按 (run_id, dtag) 建索引:续打前重启服务会重建策略
    实例,第二段的决策序号从头数、dtag 与第一段同值——两条记录都留下,各挂在自己
    那个运行段的同一个节点章上,不串段(章级挂载只在本段的章里找)。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-遭遇节点',
              node=(1, 1, 'encounter'), screen='货币战争-遭遇节点', run='run_a'),
        mkrow('t2', 'match_final', {'final_type': 'stopped', 'plane': 1,
                                    'round_num': 1}, run='run_a',
              node=(1, 1, 'encounter'), family='logic_hook', actor='MatchClose'),
        mkrow('t3', 'current_screen', '货币战争-遭遇节点',
              node=(1, 1, 'encounter'), screen='货币战争-遭遇节点', run='run_b'),
    ]
    recs = [
        mkrec('probe:1', 'decide_encounter', node=(1, 1), payload={'seg': 'a'},
              run_id='run_a'),
        mkrec('probe:1', 'decide_encounter', node=(1, 1), payload={'seg': 'b'},
              run_id='run_b'),
    ]
    tele = mod.load_strategy_telemetry(write_strategy(tmp_path, recs),
                                       {'run_a', 'run_b'})
    assert [(r.run_id, r.dtag) for r in tele.records] \
        == [('run_a', 'probe:1'), ('run_b', 'probe:1')]   # 同 dtag 不同段:两条都留

    report = mod.build_report(rows, mod.JournalReadStats(), game_id='fixture',
                              strategy=tele)
    md = mod.render_markdown(report)

    chapters = [scr for seg in report.segments for sec in seg.sections
                for scr in sec.screens if scr.title == '画面-遭遇']
    assert [[r.run_id for r in c.strategy_records] for c in chapters] \
        == [['run_a'], ['run_b']]
    assert not tele.unattached
    i_a = md.index('- seg: a')
    i_seg2 = md.index('## 运行段 2  run_b')
    i_b = md.index('- seg: b')
    assert i_a < i_seg2 < i_b   # 第一段的依据在第一段里,第二段的在第二段里


def test_action_join_basis_block_position_and_payload(tmp_path: Path):
    """动作级 join(render-assembly §3 适用集):回执 dtag → 信封 dtag;
    依据块嵌入动作节(标题行下、动作行与状态变化表前);payload 通用
    键值渲染(嵌套紧凑 JSON,不解释语义),空 payload 单行占位。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战', screen='货币战争-备战'),
        mkrow('t2', 'gold', 30, screen='货币战争-备战',
              family='logic_action', actor='PrepActionExecutor'),
        receipts_row('t3', receipt('CwActionWearEquipParam',
                                   screen='货币战争-备战', dtag='probe:1')),
    ]
    recs = [
        mkrec('probe:1', 'decide_prep_screen', op='CwActionWearEquipParam',
              payload={'direction': {'locked': True},
                       'k_members': ['爻光']}),
        mkrec('probe:2', 'decide_prep_screen', op='CwActionWearEquipParam',
              payload={}),
    ]
    report, md = build_t(rows, recs, tmp_path)
    scr = section_of_kind(report, 'node').screens[0]
    assert [r.dtag for r in scr.actions[0].basis] == ['probe:1']
    assert '- 策略依据: probe:1(entry=decide_prep_screen, ' \
           'op=CwActionWearEquipParam)' in md
    assert '    - direction: {"locked":true}' in md
    assert '    - k_members: ["爻光"]' in md
    i_title = md.index('#### 1 穿装备')
    i_basis = md.index('- 策略依据: probe:1')
    i_action = md.index('- 动作:')
    i_table = md.index('| 字段 |')
    assert i_title < i_basis < i_action < i_table   # 标题下、变化表前
    # probe:2 无回执匹配 → 归属章「策略决策未落地」注记(不落章级小节)
    assert '- 策略决策未落地: probe:2(CwActionWearEquipParam)' in md
    assert '- 策略遥测: probe (2 条)' in md


def test_action_join_op_normalize_and_mismatch_note(tmp_path: Path):
    """指纹一致性校验(render-assembly §3):回执 op 经归一映射后与信封
    emitted.op 比对——CwOpOpenShop → CwActionOpenShopParam 命中正常挂
    依据;失配(陈旧 dtag 搭错)→ 回执按无依据处理 + 章尾「策略 dtag
    失配」注记。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战', screen='货币战争-备战'),
        receipts_row('t2', receipt('CwOpOpenShop', screen='货币战争-备战',
                                   dtag='probe:1')),
        receipts_row('t3', receipt('CwActionBuyCardParam', dtag='probe:2')),
    ]
    recs = [
        mkrec('probe:1', 'decide_prep_screen', op='CwActionOpenShopParam'),
        mkrec('probe:2', 'decide_prep_screen', op='CwActionWearEquipParam'),
    ]
    report, md = build_t(rows, recs, tmp_path)
    prep = section_of_kind(report, 'node').screens[0]
    assert [a.op for a in prep.actions] == ['CwOpOpenShop',
                                            'CwActionBuyCardParam']
    assert [r.dtag for r in prep.actions[0].basis] == ['probe:1']  # 归一命中
    assert prep.actions[1].basis == []   # 失配 = 按无依据
    assert '- 策略 dtag 失配: probe:2(CwActionBuyCardParam)' in md
    assert not report.strategy.unattached   # 失配记录已消费,不再计未归属


def test_retry_chain_multi_basis_in_receipt_order(tmp_path: Path):
    """重试链一节多回执(render-assembly §3):依据块按回执顺序逐条列出,
    每条标各自 dtag;链内无 dtag 回执跳过。"""
    rows = [
        receipts_row('t1', receipt('CwActionStartBattleParam',
                                   reason='弹窗未关', dtag='probe:1')),
        receipts_row('t2', receipt('CwActionStartBattleParam',
                                   reason='定位缺失', dtag='probe:2')),
        receipts_row('t3', receipt('CwActionStartBattleParam')),  # 无 dtag → 跳过
    ]
    recs = [
        mkrec('probe:1', 'decide_prep_screen', op='CwActionStartBattleParam'),
        mkrec('probe:2', 'decide_prep_screen', op='CwActionStartBattleParam'),
    ]
    report, md = build_t(rows, recs, tmp_path)
    act = section_of_kind(report, 'node').screens[0].actions[0]
    assert len(act.chain) == 3   # 三条回执合并一节
    assert [r.dtag for r in act.basis] == ['probe:1', 'probe:2']
    assert md.index('策略依据: probe:1') < md.index('策略依据: probe:2')


def test_chapter_level_fifo_and_section_position(tmp_path: Path):
    """章级挂载(render-assembly §3;章级族 fixture 取遭遇——补给已迁动作
    级 join,不再作章级 fixture):(entry, node) 匹配 + 同键
    多章 FIFO(records dseq 序对章首现序分配);依据 = 0 观察后独立小节
    「#### 策略依据」,不破坏「0 观察 → 动作×N → 策略评价」结构。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-遭遇节点',
              node=(1, 1, 'encounter'), screen='货币战争-遭遇节点'),
        mkrow('t2', 'current_screen', '货币战争-备战', node=(1, 1, 'encounter'),
              screen='货币战争-备战'),
        mkrow('t3', 'current_screen', '货币战争-遭遇节点',
              node=(1, 1, 'encounter'), screen='货币战争-遭遇节点'),
    ]
    recs = [
        mkrec('probe:1', 'decide_encounter', node=(1, 1), payload={}),
        mkrec('probe:2', 'decide_encounter', node=(1, 1),
              payload={'window': {'爻光': {'open': True}}}),
    ]
    report, md = build_t(rows, recs, tmp_path)
    screens = section_of_kind(report, 'node').screens
    assert [s.title for s in screens] == ['画面-遭遇', '画面-备战', '画面-遭遇']
    assert [r.dtag for r in screens[0].strategy_records] == ['probe:1']
    assert [r.dtag for r in screens[2].strategy_records] == ['probe:2']
    assert '- probe:1(entry=decide_encounter, op=CwActionObsParam)' in md
    assert '- payload: (本帧无策略载荷)' in md
    assert '- window: {"爻光":{"open":true}}' in md   # 嵌套紧凑 JSON
    i_obs = md.index('#### 0 观察')
    i_basis = md.index('#### 策略依据')
    i_next = md.index('### 节点 1-1 遭遇 画面-备战')
    assert i_obs < i_basis < i_next   # 0 观察后、下一章前
    assert not report.strategy.unattached


def test_supply_action_join_and_chapter_skip(tmp_path: Path):
    """补给迁动作级 join(补给决策链接入批):decide_supply ∈ 动作级适用
    集——回执 CwActionPickSupplyOp 经归一映射对 CwActionPickSupplyParam,
    依据块挂动作节;章级小节对适用集入口关闭(两级互斥);无回执匹配的
    补给记录 → 归属章「策略决策未落地」注记(与 prep/shop 同待遇)。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-补给', node=(1, 1, 'supply'),
              screen='货币战争-补给'),
        receipts_row('t2', receipt('CwActionPickSupplyOp',
                                   screen='货币战争-补给', dtag='probe:1')),
    ]
    recs = [
        mkrec('probe:1', 'decide_supply', op='CwActionPickSupplyParam'),
        mkrec('probe:2', 'decide_supply', op='CwActionPickSupplyParam'),
    ]
    report, md = build_t(rows, recs, tmp_path)
    scr = section_of_kind(report, 'node').screens[0]
    assert [r.dtag for r in scr.actions[0].basis] == ['probe:1']
    assert '- 策略依据: probe:1(entry=decide_supply, ' \
           'op=CwActionPickSupplyParam)' in md
    assert not scr.strategy_records   # 章级小节对适用集入口关闭
    assert '#### 策略依据' not in md
    assert '- 策略决策未落地: probe:2(CwActionPickSupplyParam)' in md


def test_header_three_states_and_unattached_counts(tmp_path: Path):
    """局头策略遥测行三态(render-assembly §4):无遥测整行省略;全归属 =
    「- 策略遥测: <sid> (N 条)」;未归属(node=null 帧 / 无归属章)> 0 →
    行尾追加 (未归属 M 条) 且不逐条展开。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战', screen='货币战争-备战'),
        receipts_row('t2', receipt('CwActionWearEquipParam', dtag='probe:1')),
    ]
    recs_ok = [mkrec('probe:1', 'decide_prep_screen',
                     op='CwActionWearEquipParam')]
    _, md_ok = build_t(rows, recs_ok, tmp_path)
    assert '- 策略遥测: probe (1 条)' in md_ok
    assert '未归属' not in md_ok
    recs_null = recs_ok + [
        mkrec('probe:2', 'decide_partner', node=None,
              op='CwActionPickPartnerParam'),   # node=null → 不入章级
        mkrec('probe:3', 'decide_supply', node=(5, 5),
              op='CwActionPickSupplyParam'),   # 无归属章
    ]
    report_n, md_n = build_t(rows, recs_null, tmp_path)
    assert '- 策略遥测: probe (3 条)(未归属 2 条)' in md_n
    assert 'probe:2' not in md_n   # 未归属不逐条展开
    assert 'probe:3' not in md_n
    assert report_n.strategy.unattached and len(report_n.strategy.unattached) == 2


def test_cli_strategy_telemetry_end_to_end(tmp_path: Path, capsys: Any):
    """CLI 集成(render-assembly §1):journal 同根 strategy/ 缺省发现生效
    (--stdout 报告含局头行与章级依据节;章级族 fixture 取遭遇——补给已迁
    动作级 join);无 strategy/ 目录时零差异(无策略遥测行);显式路径不
    存在 = 用法错退出 2。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-遭遇节点',
              node=(1, 1, 'encounter'), screen='货币战争-遭遇节点'),
    ]
    f = _write_journal(tmp_path, [json.dumps(r, ensure_ascii=False)
                                  for r in rows])
    argv = ['--journal', str(f), '--game-id', 'cli_t', '--stdout']
    assert mod.main(argv) == 0
    assert '策略遥测' not in capsys.readouterr().out   # 无 strategy/ → 关闭态
    rec = mkrec('probe:1', 'decide_encounter', node=(1, 1),
                payload={'k_members': ['爻光']})
    d = tmp_path / 'strategy'
    d.mkdir()
    (d / 'probe_run_t.jsonl').write_text(
        json.dumps(rec, ensure_ascii=False), encoding='utf-8')
    assert mod.main(argv) == 0
    md = capsys.readouterr().out
    assert '- 策略遥测: probe (1 条)' in md
    assert '#### 策略依据' in md   # 章级 = 独立小节(非动作级前缀形态)
    assert '- 策略依据: ' not in md
    assert '- probe:1(entry=decide_encounter, op=CwActionObsParam)' in md
    assert '    - k_members: ["爻光"]' in md
    assert mod.main(argv + ['--strategy-telemetry',
                            str(tmp_path / 'nope')]) == 2   # 显式缺路径 = 用法错


# ---------------------------------------------------------------------------
# 选择族动作 op 写回执以后(replay-renderer §5):新旧档案一套规则
# ---------------------------------------------------------------------------


def _encounter_rows(with_receipt: bool) -> list[dict[str, Any]]:
    rows = [mkrow('t1', 'current_screen', '货币战争-遭遇节点',
                  node=(1, 1, 'encounter'), screen='货币战争-遭遇节点')]
    if with_receipt:
        rows.append(receipts_row(
            't2', receipt('CwActionPickEncounterParam',
                          screen='货币战争-遭遇节点', dtag='probe:1'),
            node=(1, 1, 'encounter')))
    return rows


def _encounter_recs() -> list[dict[str, Any]]:
    return [mkrec('probe:1', 'decide_encounter', node=(1, 1),
                  op='CwActionPickEncounterParam', payload={'slot': 1}),
            mkrec('probe:2', 'decide_encounter', node=(1, 1),
                  op='CwActionPickEncounterParam', payload={'slot': 2})]


def test_legacy_archive_keeps_select_basis_on_chapter_level(tmp_path: Path):
    """存量档案形态(选择族动作不产回执、带选择族的遥测记录):10 个选择族入口照旧
    章级挂载(0 观察后的「#### 策略依据」小节,同键多章按先后分配),不写「策略决策
    未落地」。"""
    rows = [
        *_encounter_rows(False),
        mkrow('t3', 'current_screen', '货币战争-备战', node=(1, 1, 'encounter'),
              screen='货币战争-备战'),
        mkrow('t4', 'current_screen', '货币战争-遭遇节点',
              node=(1, 1, 'encounter'), screen='货币战争-遭遇节点'),
    ]
    report, md = build_t(rows, _encounter_recs(), tmp_path)
    encounter = [s for s in section_of_kind(report, 'node').screens
                 if s.title == '画面-遭遇']
    assert [[r.dtag for r in s.strategy_records] for s in encounter] \
        == [['probe:1'], ['probe:2']]
    assert not any(s.actions for s in encounter)
    assert '#### 策略依据' in md
    assert '策略决策未落地' not in md
    assert not report.strategy.unattached


def test_new_archive_mounts_select_basis_on_action_node(tmp_path: Path):
    """新形态档案(有选择族回执):选择族的依据挂在对应动作节下(与备战、商店一致),
    不再出章级小节;没有回执匹配的选择族记录 → 「策略决策未落地」。"""
    report, md = build_t(_encounter_rows(True), _encounter_recs(), tmp_path)
    scr = section_of_kind(report, 'node').screens[0]
    assert [r.dtag for a in scr.actions for r in a.basis] == ['probe:1']
    assert not scr.strategy_records
    assert '- 策略依据: probe:1(entry=decide_encounter, ' \
           'op=CwActionPickEncounterParam)' in md
    assert '    - slot: 1' in md
    assert '#### 策略依据' not in md
    assert '- 策略决策未落地: probe:2(CwActionPickEncounterParam)' in md


def test_reobserve_record_is_not_unlanded_nor_unattached(tmp_path: Path):
    """发出动作是 ``CwActionObsParam`` 的记录(执行器尾写删掉以后不再有回执可认领):
    不注记「策略决策未落地」,也不进未归属计数——重观察是 bot 的重读屏,不是对局
    动作。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战', screen='货币战争-备战'),
        mkrow('t2', 'deployed', {'front_slots': [None, None, None, None],
                                 'back_slots': [None] * 6},
              screen='货币战争-备战', family='logic_action', actor='CwScreenPrep'),
    ]
    recs = [mkrec('probe:1', 'decide_prep_screen', op='CwActionObsParam'),
            mkrec('probe:2', 'decide_prep_screen', op='CwActionObsParam',
                  node=None)]
    report, md = build_t(rows, recs, tmp_path)
    assert '策略决策未落地' not in md
    assert '- 策略遥测: probe (2 条)' in md
    assert '未归属' not in md
    assert report.strategy.unattached == []


def test_refresh_advice_records_become_one_summary_note(tmp_path: Path):
    """刷新建议(补给 / 遭遇 / 投资环境 / 投资策略四屏的刷新由画面 op 内联执行、不产
    回执):记录不注记「策略决策未落地」,改为在所属章的注记里汇总一行「刷新建议 N 条
    (画面 op 内联执行,无回执)」。"""
    rows = [
        _encounter_rows(True)[0],
        receipts_row('t2', receipt('CwActionPickEncounterParam',
                                   screen='货币战争-遭遇节点', dtag='probe:1'),
                     node=(1, 1, 'encounter')),
        mkrow('t3', 'current_screen', '货币战争-补给', node=(1, 1, 'supply'),
              screen='货币战争-补给'),
        receipts_row('t4', receipt('CwActionPickSupplyParam',
                                   screen='货币战争-补给', dtag='probe:2'),
                     node=(1, 1, 'supply')),
    ]
    recs = [
        mkrec('probe:1', 'decide_encounter', node=(1, 1),
              op='CwActionPickEncounterParam'),
        mkrec('probe:2', 'decide_supply', node=(1, 1), op='CwActionPickSupplyParam'),
        mkrec('probe:3', 'decide_encounter', node=(1, 1),
              op='CwActionRefreshNodeOptionsParam'),
        mkrec('probe:4', 'decide_encounter', node=(1, 1),
              op='CwActionRefreshNodeOptionsParam'),
        mkrec('probe:5', 'decide_supply', node=(1, 1),
              op='CwActionRefreshSupplyParam'),
    ]
    report, md = build_t(rows, recs, tmp_path)
    screens = {s.title: s for s in section_of_kind(report, 'node').screens}
    assert '刷新建议 2 条(画面 op 内联执行,无回执)' in screens['画面-遭遇'].annots
    assert '刷新建议 1 条(画面 op 内联执行,无回执)' in screens['画面-补给'].annots
    assert '刷新建议 2 条(画面 op 内联执行,无回执)' in md
    assert '策略决策未落地' not in md
    assert not report.strategy.unattached


def test_cli_match_detects_telemetry_without_explicit_path(tmp_path: Path,
                                                            monkeypatch: Any):
    """命令行 ``--match`` 不带 ``--strategy-telemetry`` 也能探到遥测:探测根 = 遥测
    写入根下的 ``live/``(遥测写入点在 ``<遥测根>/live/strategy/``);按 matches 目录
    的父级去探会探到不存在的 ``<遥测根>/strategy``,策略依据整块不出现。"""
    rows = _encounter_rows(False)
    telemetry = tmp_path / 'telemetry'
    matches = telemetry / 'matches'
    matches.mkdir(parents=True)
    (matches / 'match_g_x.json').write_text(json.dumps(
        {'slices': {mod.JOURNAL_REL: rows}}, ensure_ascii=False), encoding='utf-8')
    live = telemetry / 'live' / 'strategy'
    live.mkdir(parents=True)
    (live / 'probe_run_t.jsonl').write_text(json.dumps(mkrec(
        'probe:1', 'decide_encounter', node=(1, 1),
        op='CwActionPickEncounterParam', payload={'k': 1}), ensure_ascii=False),
        encoding='utf-8')
    monkeypatch.setattr(mod, 'DEFAULT_MATCHES_DIR', matches)
    out = tmp_path / 'out.md'
    assert mod.main(['--match', 'g_x', '--out', str(out)]) == 0
    md = out.read_text(encoding='utf-8')
    assert '- 策略遥测: probe (1 条)' in md
    assert '#### 策略依据' in md   # 没有选择族回执的档案:依据照旧在章级
