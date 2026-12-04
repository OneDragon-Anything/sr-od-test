"""复盘渲染器:行分组(被测 ``build_report`` 的分组与无节点行归属)。

覆盖:节点按位面与轮次分组、无节点行的三类归属(开局段 / 未归节 / 未归行)、
开局段无画面归属行的注记桶。章内内容见 ``test_consume_row.py`` 与
``test_locate_screen.py``,命令行与策略遥测见 ``test_cli.py``;共用装置见同目录
``harness.py``。
"""

from __future__ import annotations

from test.tools.replay_render.harness import build, mkrow, section_of_kind

# ---------------------------------------------------------------------------
# 节点分组(pipeline §2)
# ---------------------------------------------------------------------------


def test_node_grouping_and_kind_first_row_wins():
    """节点按 (plane, round) 分组;类型取组内首行 node.kind——组内 kind
    翻转(备战→战斗窗过渡处 reward→battle 实测形态)不改变章标题。"""
    rows = [
        mkrow('t1', 'hp', 80, node=(1, 1, 'reward'), screen='货币战争-备战'),
        mkrow('t2', 'hp', 79, node=(1, 1, 'battle'), screen='货币战争-战斗等待'),
        mkrow('t3', 'hp', 78, node=(1, 2, 'supply'), screen='货币战争-备战'),
    ]
    report, md = build(rows)
    node_secs = [s for s in report.sections if s.kind == 'node']
    assert [s.node.kind_cn for s in node_secs] == ['奖励', '补给']
    assert [s.node.round for s in node_secs] == [1, 2]
    assert '## 节点 1-1 奖励' in md
    assert '## 节点 1-1 战斗' not in md  # 翻转值(次行)不选
    assert '## 节点 1-2 补给' in md


# ---------------------------------------------------------------------------
# 无 node 行三类归属(pipeline §3)
# ---------------------------------------------------------------------------


def test_no_node_rows_three_way_attachment():
    """无 node 行归属链(优先级从上到下,pipeline §3):首节点行之前 →
    开局段(含无证据行,开局段内开占位章);其后带画面证据 → 未归节
    虚拟组;其后无 node 且无画面证据 → 文末未归行清单(防静默丢行)。"""
    rows = [
        # 开局段:首节点行之前(归属链规则 1 优先,无证据行也在开局段)
        mkrow('t1', 'plane_bosses', ['bossA'], node=None,
              screen='货币战争-BOSS简报', actor='CwScreenBriefing'),
        mkrow('t2', 'gold', 5, node=None, actor='SimEngineV2'),
        mkrow('t3', 'hp', 80, node=(1, 1, 'reward'), screen='货币战争-备战'),
        # 未归节:首节点行之后、带画面证据(规则 2)
        mkrow('t4', 'invest_env_opts', ['a'], node=None, actor='CwScreenInvestEnv'),
        # 未归行:首节点行之后、无任何画面证据(规则 3)
        mkrow('t5', 'gold', 6, node=None, actor='SimEngineV2'),
    ]
    report, md = build(rows)
    assert [s.kind for s in report.sections] == ['open', 'node', 'unattached']
    assert len(report.annex_unattached) == 1
    assert 'SimEngineV2' in report.annex_unattached[0]
    assert '## 未归行' in md
    unattached = section_of_kind(report, 'unattached')
    assert unattached.screens[0].title == '画面-投资环境'


def test_opening_note_skips_empty_value_rows():
    """开局注记空值跳过:prev_screen 首行空串(sim 广播首对的实测采集
    时序形态)不出「字段=—」噪声行;唯一注记被跳过后开局桶整节不渲染。"""
    rows = [
        mkrow('t1', 'prev_screen', '', node=None, actor='SimEngineV2'),
        mkrow('t2', 'current_screen', '货币战争-简报', node=None,
              screen='货币战争-简报', actor='SimEngineV2'),
        mkrow('t3', 'gold', 3, node=(1, 1, 'reward'), screen='货币战争-备战'),
    ]
    report, md = build(rows)
    open_sec = section_of_kind(report, 'open')
    assert open_sec.opening_notes == []
    assert '开局初始化与基线观察' not in md
    assert 'prev_screen=—' not in md


def test_opening_unattributed_rows_bucketed():
    """开局段无画面归属行(写入者非注册画面 actor 且无 current_screen)→
    组级注记桶(开局初始化/开局基线观察),不粘进当前画面章的章内变化
    (§3 修订);注册 actor 行照常开章。board 写入行不入注记桶(同变化表:
    board 行只由快照差分派生,见 test_board_rows_derived_from_snapshot)。"""
    rows = [
        mkrow('t1', 'node_path',
              {'plane': 1, 'seq': [{'token': 'reward'}]},
              node=None, actor='GsOpeningSeed', family='logic_action'),
        mkrow('t2', 'back_layout', 9, node=None, actor='cw_back_layout'),
        mkrow('t3', 'board', {'仙舟': 1}, node=None, actor='cw_observation'),
        mkrow('t4', 'plane_bosses', ['bossA'], node=None,
              screen='货币战争-BOSS简报', actor='CwScreenBriefing'),
        mkrow('t5', 'hp', 80, node=(1, 1, 'reward'), screen='货币战争-备战'),
    ]
    report, md = build(rows)
    open_sec = section_of_kind(report, 'open')
    assert len(open_sec.opening_notes) == 2  # board 行不占注记位
    assert '开局初始化' in open_sec.opening_notes[0]
    assert 'GsOpeningSeed' in open_sec.opening_notes[0]
    assert '开局基线观察' in open_sec.opening_notes[1]
    assert '### 开局初始化与基线观察' in md
    briefing = open_sec.screens[0]
    assert briefing.title == '画面-BOSS简报'
    assert not briefing.trailing_changes  # 种子行不再粘进简报章
    assert not open_sec.screens[0]._same_skipped
