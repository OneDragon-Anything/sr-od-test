"""复盘渲染器:行入章(被测 ``_consume_row`` / ``_consume_row_into_chapter``)。

覆盖:回执建动作节与重试链合并、动作节的章归属、状态差分的因果归属(效果
写入先于回执落盘)、观察道与未注册画面 op 写入的去向、羁绊派生行
(``_BoardDeriver``),以及动作节与变化表的显示。切章与登记表见
``test_locate_screen.py``,行分组见 ``test_build_report.py``,命令行与策略
遥测见 ``test_cli.py``;共用装置见同目录 ``harness.py``。
"""

from __future__ import annotations

from typing import Any

import pytest
from test.tools.replay_render.harness import (
    build,
    mkrow,
    mod,
    receipt,
    receipts_row,
    section_of_kind,
)


def test_unregistered_screen_actor_gap_annotated_mid_chapter():
    """未注册画面 op 行(pipeline §4「未注册 actor」+「缺口可见性为设计
    目标」):不切分,挂当前画面章尾注 + 记缺口;obs 与非 obs 两 family 都
    显示 actor 名(同章同 actor 聚合一条带计数);非 obs 行禁止静默混入动作
    状态变化表(一律走尾注);receipts 动作节机制与快照章形态 op
    (CwScreenPrep 等)/非画面 actor(cw_observation)不受判定影响。"""
    rows = [
        mkrow('t1', 'hp', 80, screen='货币战争-备战'),            # 开备战章
        receipts_row('t2', receipt('BuyCard')),                   # 动作节 1
        # obs 未注册画面 op:值显示(观察尾注)+ actor 显示(缺口)
        mkrow('t3', 'new_screen_payload', {'opts': ['x']},
              screen='货币战争-备战', actor='CwScreenBrandNewPayload'),
        # 非 obs 未注册画面 op ×2:聚合一条尾注,不入变化表
        mkrow('t4', 'brand_new_choice', 'opt2', screen='货币战争-备战',
              family='logic_action', actor='CwScreenBrandNewPayload'),
        mkrow('t5', 'brand_new_pick', 'opt3', screen='货币战争-备战',
              family='logic_action', actor='CwScreenBrandNewPayload'),
        # 未注册画面 op 的 receipts 行仍走动作节机制(不静音)
        receipts_row('t6', receipt('BrandNewOp'),
                     actor='CwScreenBrandNewPayload'),
        mkrow('t7', 'hp', 79, screen='货币战争-备战'),            # 普通 obs 不受影响
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    joined = '\n'.join(scr.annots)
    # actor 名显示:obs ×1 + 非 obs ×2 聚合一条带计数
    assert '缺口: 未注册写入者 CwScreenBrandNewPayload ×3' in joined
    assert '- 缺口: 未注册写入者 CwScreenBrandNewPayload ×3' in md
    # obs family:值显示进 0 观察动态段(非注册键观察写入);非 obs family:不走观察尾注
    assert '- new_screen_payload {"opts":["x"]}' in md
    assert not any(a.startswith('观察: new_screen_payload=')
                   for a in scr.annots)
    assert not any(a.startswith('观察: brand_new_choice') for a in scr.annots)
    assert not any(a.startswith('观察: brand_new_pick') for a in scr.annots)
    # 非 obs 未注册行禁入动作节 deltas 与章内变化块
    assert all(d.field not in ('brand_new_choice', 'brand_new_pick')
               for a in scr.actions for d in a.deltas)
    assert all(d.field not in ('brand_new_choice', 'brand_new_pick')
               for d in scr.trailing_changes)
    # 未注册 actor 的 receipts 行仍产动作节;快照形态 op / 非画面 actor 不判
    assert [a.op for a in scr.actions] == ['BuyCard', 'BrandNewOp']
    assert '未注册写入者 CwScreenPrep' not in joined
    assert '未注册写入者 cw_observation' not in joined


# ---------------------------------------------------------------------------
# 动作节(pipeline §5)
# ---------------------------------------------------------------------------


def test_receipt_same_value_noop_not_an_action():
    """动作基准 = receipts 且 same_value≠true;no-op 整窗重写(same_value=
    true,实测 524 条中 183 条)不产动作节。"""
    win = [receipt('BuyCard', screen='货币战争-备战-开商店')]
    rows = [
        receipts_row('t1', *win),
        receipts_row('t2', *win, same_value=True),  # no-op 重写
        receipts_row('t3', receipt('SellBench', detail='卖备战槽1 ✓')),
    ]
    report, _ = build(rows)
    actions = section_of_kind(report, 'node').screens[0].actions
    assert [a.op for a in actions] == ['BuyCard', 'SellBench']
    assert [a.no for a in actions] == [1, 2]


def test_retry_chain_merged_into_one_action():
    """重试链合并:连续回执同 op 且前条 reason 非空 → 合并一节,节内
    逐条列出(实测样例 StartBattle 重发链);异 op 基准仍开新节。"""
    rows = [
        receipts_row('t1', receipt('StartBattle', reason='弹窗未关')),
        receipts_row('t2', receipt('StartBattle', detail='出战已点击')),
        receipts_row('t3', receipt('BuyCard')),
    ]
    report, md = build(rows)
    actions = section_of_kind(report, 'node').screens[0].actions
    assert [a.op for a in actions] == ['StartBattle', 'BuyCard']
    assert len(actions[0].chain) == 2  # 链内逐条
    assert actions[0].chain[0]['reason'] == '弹窗未关'  # 合并判据基准 = reason 非空
    assert '#### 1 出战' in md
    assert '⚠ ' in md and 'applied' not in md  # 受阻样式挂 reason,布尔零显示


def test_transition_action_attributed_to_issuing_screen():
    """动作节章归属基准 = 回执 screen(动作发出画面;出处 =
    skills/sr-od-dev-currency-war/scripts/replay_to_md.py 模块头「渲染结构」):开商店回执在切屏写入行
    之后落窗(sim 实测形态:cs 先翻、回执后落),按发出画面回搜归备战章,
    不按位置落到变更后画面;后续动作(买牌)照常归商店章;开店自身零
    效果写入,买牌的效果写入因果归买牌节。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        # 切屏先落盘(开商店的状态副本推进)
        mkrow('t2', 'current_screen', '货币战争-备战-开商店',
              screen='货币战争-备战-开商店'),
        # 开店回执后落窗,screen = 发出画面(备战)
        receipts_row('t3', receipt('CwOpOpenShop',
                                   screen='货币战争-备战')),
        # 买牌效果写入(切屏后落盘)→ 待认领缓冲
        mkrow('t4', 'gold', 16, screen='货币战争-备战-开商店',
              family='logic_action', actor='CwActionBuyCardOp'),
        receipts_row('t5', receipt('CwActionBuyCardParam',
                                   screen='货币战争-备战-开商店')),
    ]
    report, md = build(rows)
    screens = section_of_kind(report, 'node').screens
    assert [s.title for s in screens] == ['画面-备战', '画面-商店']
    prep, shop = screens[0], screens[1]
    assert [a.op for a in prep.actions] == ['CwOpOpenShop']
    assert [a.op for a in shop.actions] == ['CwActionBuyCardParam']
    assert not prep.actions[0].deltas
    assert [(d.field, d.before, d.after)
            for d in shop.actions[0].deltas] == [('gold', None, 16)]
    assert '#### 1 开店' in md
    assert md.index('#### 1 开店') < md.index('### 节点 1-1 奖励 画面-商店')


def test_legacy_target_screen_receipt_stays_positional():
    """旧数据回退:历史 journal 的开商店回执 screen=目标画面语义
    (货币战争-备战-开商店,与回执落窗时的当前章一致)→ 位置归属照旧
    落商店章,旧局重渲染零回归。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        mkrow('t2', 'current_screen', '货币战争-备战-开商店',
              screen='货币战争-备战-开商店'),
        receipts_row('t3', receipt('CwOpOpenShop',
                                   screen='货币战争-备战-开商店')),
    ]
    report, _ = build(rows)
    screens = section_of_kind(report, 'node').screens
    assert [s.title for s in screens] == ['画面-备战', '画面-商店']
    assert [a.op for a in screens[1].actions] == ['CwOpOpenShop']
    assert not screens[0].actions


def test_retry_chain_across_screen_switch_stays_on_issuing_chapter():
    """重试链跨切屏:受阻开店回执(备战)→ 切屏 → 重试开店回执(备战,
    位置落商店章)→ 合并进备战章的单节——链判据 = 组内最近动作(跨章),
    不再按当前章找链。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        receipts_row('t2', receipt('CwOpOpenShop',
                                   reason='定位缺失(按钮-商店)',
                                   screen='货币战争-备战')),
        mkrow('t3', 'current_screen', '货币战争-备战-开商店',
              screen='货币战争-备战-开商店'),
        receipts_row('t4', receipt('CwOpOpenShop',
                                   screen='货币战争-备战')),
    ]
    report, md = build(rows)
    screens = section_of_kind(report, 'node').screens
    assert [s.title for s in screens] == ['画面-备战', '画面-商店']
    assert [a.op for a in screens[0].actions] == ['CwOpOpenShop']
    assert len(screens[0].actions[0].chain) == 2
    assert not screens[1].actions
    assert '⚠ ' in md  # 受阻样式挂 reason


def test_legacy_applied_key_receipts_render_clean():
    """旧 journal 兼容(历史批回执含 applied/gold_delta 双键):两键不读
    不显(extra 排除表承接,两处排除字面量保留判据),布尔与金差字样
    零显示;合并判据只看 reason(旧受阻条 reason 非空照常并链),重渲染
    零异常。"""
    legacy_blocked = {'op': 'StartBattle', 'applied': False,
                      'reason': '弹窗未关', 'detail': '旧数据'}
    legacy_ok = {'op': 'BuyCard', 'applied': True, 'reason': '',
                 'gold_delta': -3}
    rows = [
        receipts_row('t1', legacy_blocked),
        receipts_row('t2', {'op': 'StartBattle', 'applied': True,
                            'reason': '', 'detail': '出战已点击'}),
        receipts_row('t3', legacy_ok),
    ]
    report, md = build(rows)
    actions = section_of_kind(report, 'node').screens[0].actions
    assert [a.op for a in actions] == ['StartBattle', 'BuyCard']
    assert len(actions[0].chain) == 2  # 旧受阻条 reason 非空 → 照常并链
    assert 'applied' not in md  # 布尔字样零显示
    assert 'gold_delta' not in md  # 退役金差键零显示(extra 排除表承接)


def test_delta_causal_flush_and_cross_node_chain():
    """状态差分因果归属(出处 = skills/sr-od-dev-currency-war/scripts/replay_to_md.py 模块头「渲染结构」
    章内差分规则):logic_action 写入行按写入者分桶,由同名的动作 op 回执认领
    进该动作节——动作的效果写入先于其回执落盘(journal 实测形态:写 v=N,
    回执窗更新 v=N+k),修「效果显影滞后一节」;前值 = 之前最近同 field 写入行
    after(链跨行);组尾无回执认领的挂起写入 → 组尾扫入章内变化块并注记
    来源(防静默丢行)。"""
    rows = [
        # 节点 1-1:gold 首写(无前值)在回执前 → 因果归买牌节
        mkrow('t1', 'gold', 30, screen='货币战争-备战',
              family='logic_action', actor='CwActionBuyCardOp'),
        receipts_row('t2', receipt('CwActionBuyCardParam', screen='货币战争-备战')),
        mkrow('t3', 'gold', 29, screen='货币战争-备战',
              family='logic_action', actor='CwActionBuyCardOp'),
        # 节点 1-2:1-1 组尾的 gold29 无回执认领 → 尾扫 1-1 章内变化块;
        # 1-2 基准节吸收组内待认领写入,前值跨组接链(29)
        mkrow('t4', 'hp', 78, node=(1, 2, 'reward'), screen='货币战争-备战'),
        receipts_row('t5', receipt('CwActionBuyCardParam', screen='货币战争-备战'),
                     node=(1, 2, 'reward')),
        mkrow('t6', 'gold', 27, node=(1, 2, 'reward'),
              screen='货币战争-备战', family='logic_action',
              actor='CwActionBuyCardOp'),
    ]
    report, md = build(rows)
    secs = [s for s in report.sections if s.kind == 'node']
    s11 = secs[0].screens[0]
    assert len(s11.actions) == 1
    # t1 的写入因果归 t2 的 BuyCard 节(不再显示滞后为下一动作的效果)
    assert [(d.field, d.before, d.after) for d in s11.actions[0].deltas] \
        == [('gold', None, 30)]
    # t3 组尾无回执认领 → 章内变化块
    assert [(d.field, d.before, d.after) for d in s11.trailing_changes] \
        == [('gold', 30, 29)]
    s12 = secs[1].screens[0]
    # t6 在 1-2 组内位于回执之后、组尾无回执认领 → 章内变化块;
    # 前值跨组接链(t3 的 29)仍成立,显示随动作节所在章解耦
    assert s12.actions[0].deltas == []
    assert [(d.field, d.before, d.after) for d in s12.trailing_changes] \
        == [('gold', 29, 27)]
    assert '| 金(gold) | (起点) → 30 |' in md
    assert '| 金(gold) | 30 → 29 |' in md


def test_obs_rows_not_in_delta_settlement_to_trailing():
    """obs 道不入状态变化表(观察是读数不是动作效果):非章首 obs 行进
    章尾注;logic_hook 行入变化表且说明列标(效果钩子);settlement 写入行
    例外走章内变化块(render-spec §3 战斗章注册行)。"""
    rows = [
        mkrow('t1', 'hp', 80, screen='货币战争-备战'),
        receipts_row('t2', receipt('BuyCard')),
        # obs → 尾注(独有字段;entry 键如 hp 的回读已被跳过规则吞掉)
        mkrow('t3', 'round_fresh_buys', {'phase': [1, 1], 'names': ['翡翠']},
              screen='货币战争-备战'),
        mkrow('t4', 'node', {'plane': 1, 'round_num': 1, 'kind': 'battle'},
              screen='货币战争-备战', family='logic_hook',
              actor='derive_node_observed'),                     # hook → 变化表
        mkrow('t5', 'settlement', {'hp_after': 84, 'killed': True,
                                   'progress_delta': 2, 'gold': None,
                                   'level': 4, 'xp': [0, 6],
                                   'streak_after': 0},
              screen='货币战争-战斗等待', actor='CwScreenBattleWait'),
    ]
    report, md = build(rows)
    screens = section_of_kind(report, 'node').screens
    prep = screens[0]
    assert [(d.field, d.is_hook) for d in prep.actions[0].deltas] \
        == [('node', True)]
    assert all(d.field != 'round_fresh_buys' for d in prep.actions[0].deltas)
    # obs 回读显示进 0 观察动态段(非注册键观察写入)
    assert '- 本轮新买(round_fresh_buys) phase[1, 1]: 翡翠' in md
    assert not any(a.startswith('观察: round_fresh_buys=')
                   for a in prep.annots)
    # settlement 行(cs=战斗等待)归「画面-战斗」章的章内变化块,不入
    # 动作节 deltas、不入备战章(render-spec §3 战斗章注册行)
    battle = [s for s in screens if s.title == '画面-战斗']
    assert battle and [d.field for d in battle[0].trailing_changes] \
        == ['settlement']
    assert '| 结算(settlement) | (起点) → 胜 血 84 进度 +2 等级 4 经验 0/6 连胜 0 |' in md


@pytest.mark.parametrize('legacy_board_rows', [False, True],
                         ids=['snapshot_only', 'legacy_board_write_rows'])
def test_board_rows_derived_from_snapshot(legacy_board_rows: bool):
    """变化表里的 board 行 = 行间差分的派生行:后值 = 写入行快照的
    values.board,前值 = 基线(流水里上一条带快照的写入行的 board),说明列
    注记「(派生)」(出处 = skills/sr-od-dev-currency-war/scripts/replay_to_md.py
    模块头「渲染结构」;实现 = _BoardDeriver):

    - 派生行紧跟触发它的那条变化行、同表渲染;快照 board 没变的写入行不追加;
    - board 写入行不进变化表。旧形态流水(上阵行的快照还是旧 board,新 board
      首次出现在随后那条非观察族的 board 写入行的快照里):这条挂钩行带来的
      变化,派生行出现在它前面那条上阵写入行后面、同一张表,下一个动作节的
      表里不再出现这次变化;
    - 观察族的 board 写入行不出派生行,但推进基线:它后面第一条进表的写入行
      快照 board 没再变,就不出派生行。
    """
    board_open = {'仙舟': 1}
    board_moved = {'仙舟': 1, '公司': 1}
    board_seen = {'仙舟': 1, '公司': 1, '反击': 1}  # 观察族 board 行读到的值
    board_sold = {'仙舟': 2}
    # 第二次换位之前,上一条带快照的写入行的 board(旧形态被观察族 board 行推进过)
    board_before_sell = board_seen if legacy_board_rows else board_moved
    moved = {'front_slots': [{'char_id': '云璃', 'star': 1},
                             {'char_id': '波提欧', 'star': 1}, None, None],
             'back_slots': [None] * 6}
    sold = {'front_slots': [{'char_id': '波提欧', 'star': 1}, None, None, None],
            'back_slots': [None] * 6}

    def wr(ts: str, f: str, after: Any, board: dict[str, int],
           actor: str, family: str = 'logic_action') -> dict[str, Any]:
        """写入行(快照带 board)。"""
        return mkrow(ts, f, after, screen='货币战争-备战',
                     family=family, actor=actor, values_extra={'board': board})

    def rcpt(ts: str, op: str, board: dict[str, int]) -> dict[str, Any]:
        """回执行(真实流水的每一行都带完整快照,这里同样带 board)。"""
        return receipts_row(ts, receipt(op, screen='货币战争-备战'),
                            values_extra={'board': board})

    rows = [
        # 开备战章:开章快照的 board 进 0 观察
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_open}),
        wr('t02', 'deployed', moved,
           board_open if legacy_board_rows else board_moved,
           'CwActionMoveUnitOp'),
        rcpt('t03', 'CwActionMoveUnitParam', board_moved),
        wr('t04', 'gold', 16, board_moved, 'CwActionBuyCardOp'),
        rcpt('t05', 'CwActionBuyCardParam', board_moved),
        wr('t07', 'gold', 15, board_before_sell, 'CwActionBuyCardOp'),
        rcpt('t08', 'CwActionBuyCardParam', board_before_sell),
        wr('t09', 'deployed', sold,
           board_before_sell if legacy_board_rows else board_sold,
           'CwActionMoveUnitOp'),
        rcpt('t10', 'CwActionMoveUnitParam', board_sold),
    ]
    if legacy_board_rows:
        # 上阵行写完随后落盘的 board 写入行(实测形态:先换上阵行、后写 board);
        # 中间一条是观察族的面板读数:值变了,但只推进基线
        hook = [wr('t02b', 'board', board_moved, board_moved,
                   'CwActionMoveUnitOp'),
                wr('t06', 'board', board_seen, board_seen, 'cw_observation',
                   family='obs'),
                wr('t09b', 'board', board_sold, board_sold,
                   'CwActionMoveUnitOp')]
        rows = sorted(rows + hook, key=lambda r: r['ts'])
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    # 派生行紧跟上阵写入行、同一张表;后面两个买牌节里没有 board 行
    assert [[d.field for d in a.deltas] for a in scr.actions] \
        == [['deployed', 'board'], ['gold'], ['gold'], ['deployed', 'board']]
    # 全是派生行(board 写入行没有混进变化表),前值 = 上一条带快照的写入行
    assert [(d.before, d.after, d.note)
            for a in scr.actions for d in a.deltas if d.field == 'board'] \
        == [(board_open, board_moved, '(派生)'),
            (board_before_sell, board_sold, '(派生)')]
    assert md.count('| 羁绊计数(board) |') == 2
    assert '| 羁绊计数(board) | 仙舟×1 → 仙舟×1、公司×1 | (派生) |' in md


def test_legacy_board_hook_row_of_unregistered_screen_op_not_attached():
    """旧形态流水:未登记画面 op 写的 board 挂钩行不回挂。它的因果行(同一个
    op 写的上阵行)按既有纪律不进变化表,回挂只会把羁绊变化挂到不相干的行
    后面;这次羁绊变化落当前章的章内变化块,说明列注明来源,不丢也不挂错。"""
    actor = 'CwScreenUnregisteredForTest'
    assert mod._is_unregistered_screen_actor(actor)  # 夹具前提:这个写入者算未登记
    board_open = {'仙舟': 1}
    board_moved = {'仙舟': 1, '公司': 1}
    moved = {'front_slots': [{'char_id': '云璃', 'star': 1}, None, None, None],
             'back_slots': [None] * 6}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_open}),
        mkrow('t02', 'deployed', moved, screen='货币战争-备战',
              family='logic_action', actor=actor,
              values_extra={'board': board_open}),
        mkrow('t02b', 'board', board_moved, screen='货币战争-备战',
              family='logic_action', actor=actor,
              values_extra={'board': board_moved}),
        # 未登记 op 之后的一条普通写入:快照 board 与基线相同,不出派生行
        mkrow('t03', 'gold', 16, screen='货币战争-备战',
              family='logic_action', actor='CwActionBuyCardOp',
              values_extra={'board': board_moved}),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert 'board' not in [d.field for a in scr.actions for d in a.deltas]
    assert [(d.before, d.after, d.note) for d in scr.trailing_changes
            if d.field == 'board'] \
        == [(board_open, board_moved, '(派生·未登记写入者)')]
    assert md.count('| 羁绊计数(board) |') == 1


def test_unregistered_screen_op_deployed_row_with_board_change_goes_to_trailing():
    """未登记画面 op 写的上阵行带着羁绊变化:这条行不进变化表(只出缺口注记),
    它带来的羁绊变化落当前章的章内变化块、注明来源;后面的写入行不重复出。"""
    actor = 'CwScreenUnregisteredForTest'
    assert mod._is_unregistered_screen_actor(actor)  # 夹具前提:这个写入者算未登记
    board_open = {'仙舟': 1}
    board_moved = {'仙舟': 1, '公司': 1}
    board_fixed = {'仙舟': 1, '公司': 1, '千星商会': 1}
    moved = {'front_slots': [{'char_id': '云璃', 'star': 1},
                             {'char_id': '托帕&账账', 'star': 2}, None, None],
             'back_slots': [None] * 6}
    fixed = {'front_slots': [{'char_id': '云璃', 'star': 1},
                             {'char_id': '托帕&账账', 'star': 3}, None, None],
             'back_slots': [None] * 6}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_open}),
        mkrow('t02', 'deployed', moved, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_moved}),
        receipts_row('t03', receipt('CwActionMoveUnitParam',
                                    screen='货币战争-备战'),
                     values_extra={'board': board_moved}),
        mkrow('t04', 'deployed', fixed, screen='货币战争-备战',
              family='logic_action', actor=actor,
              values_extra={'board': board_fixed}),
        mkrow('t05', 'gold', 16, screen='货币战争-备战',
              family='logic_action', actor='CwActionBuyCardOp',
              values_extra={'board': board_fixed}),
        receipts_row('t06', receipt('CwActionBuyCardParam',
                                    screen='货币战争-备战'),
                     values_extra={'board': board_fixed}),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [[d.field for d in a.deltas] for a in scr.actions] \
        == [['deployed', 'board'], ['gold']]
    assert [(d.before, d.after, d.note) for d in scr.trailing_changes] \
        == [(board_moved, board_fixed, '(派生·未登记写入者)')]
    assert md.count('| 羁绊计数(board) |') == 2


def test_obs_deployed_row_with_board_change_goes_to_trailing():
    """新形态流水:备战画面 op 观察上报的上阵行(观察族)带着羁绊变化(观察
    结果纠正了成员的星级)。这条行不进变化表,它带来的羁绊变化落当前章的
    章内变化块、注明来源,不丢;后面的写入行不重复出。"""
    board_open = {'仙舟': 1}
    board_moved = {'仙舟': 1, '公司': 1}
    board_fixed = {'仙舟': 1, '公司': 1, '千星商会': 1}
    moved = {'front_slots': [{'char_id': '云璃', 'star': 1},
                             {'char_id': '托帕&账账', 'star': 2}, None, None],
             'back_slots': [None] * 6}
    fixed = {'front_slots': [{'char_id': '云璃', 'star': 1},
                             {'char_id': '托帕&账账', 'star': 3}, None, None],
             'back_slots': [None] * 6}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_open}),
        mkrow('t02', 'deployed', moved, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_moved}),
        receipts_row('t03', receipt('CwActionMoveUnitParam',
                                    screen='货币战争-备战'),
                     values_extra={'board': board_moved}),
        mkrow('t04', 'deployed', fixed, screen='货币战争-备战',
              actor='CwScreenPrep', values_extra={'board': board_fixed}),
        mkrow('t05', 'gold', 16, screen='货币战争-备战',
              family='logic_action', actor='CwActionBuyCardOp',
              values_extra={'board': board_fixed}),
        receipts_row('t06', receipt('CwActionBuyCardParam',
                                    screen='货币战争-备战'),
                     values_extra={'board': board_fixed}),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [[d.field for d in a.deltas] for a in scr.actions] \
        == [['deployed', 'board'], ['gold']]
    assert [(d.before, d.after, d.note) for d in scr.trailing_changes] \
        == [(board_moved, board_fixed, '(派生·观察纠偏)')]
    assert md.count('| 羁绊计数(board) |') == 2


def test_obs_opening_row_does_not_emit_derived_row():
    """开章的第一条行(观察族,快照就是本章的 0 观察)即使快照 board 与上一章
    不同,也不出派生行:它的值已经在 0 观察里。"""
    board_before = {'仙舟': 1}
    board_now = {'仙舟': 1, '公司': 1}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战', values_extra={'board': board_before}),
        mkrow('t02', 'node', {'plane': 1, 'round_num': 2, 'kind': 'reward'},
              node=(1, 2, 'reward'), screen='货币战争-备战', family='logic_hook',
              actor='derive_node_observed', values_extra={'board': board_before}),
        # 新一章的开章行:观察族写的画面切换,快照 board 已经变了
        mkrow('t03', 'current_screen', '货币战争-备战', node=(1, 3, 'reward'),
              screen='货币战争-备战', values_extra={'board': board_now}),
    ]
    report, md = build(rows)
    assert all('board' not in [d.field for d in s.trailing_changes]
               and all(d.field != 'board' for a in s.actions for d in a.deltas)
               for sec in report.sections for s in sec.screens)
    assert '| 羁绊计数(board) |' not in md


def test_same_cell_deployed_row_with_board_change_stays_in_table():
    """上阵行只改了装备(变化表里的单元格名★级前后相同、快照 board 不同):这一行
    不受同值过滤,进变化表并紧跟派生行,羁绊变化只出现一次;内容没再变的上阵行
    照常按同值略掉。"""
    board_a = {'仙舟': 1}
    board_c = {'仙舟': 1, '千星商会': 1}
    plain = {'front_slots': [{'char_id': '云璃', 'star': 1},
                             {'char_id': '托帕&账账', 'star': 2}, None, None],
             'back_slots': [None] * 6}
    worn = {'front_slots': [{'char_id': '云璃', 'star': 1},
                            {'char_id': '托帕&账账', 'star': 2,
                             'equips': ['千星商会星徽']}, None, None],
            'back_slots': [None] * 6}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_a}),
        mkrow('t02', 'deployed', plain, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_a}),
        receipts_row('t03', receipt('CwActionMoveUnitParam',
                                    screen='货币战争-备战'),
                     values_extra={'board': board_a}),
        mkrow('t04', 'deployed', worn, screen='货币战争-备战',
              family='logic_action', actor='CwActionWearEquipOp',
              values_extra={'board': board_c}),
        receipts_row('t05', receipt('CwActionWearEquipParam',
                                    screen='货币战争-备战'),
                     values_extra={'board': board_c}),
        mkrow('t06', 'deployed', worn, screen='货币战争-备战',
              family='logic_action', actor='CwActionCollectOreOp',
              values_extra={'board': board_c}),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [[(d.field, d.note) for d in a.deltas] for a in scr.actions] \
        == [[('deployed', '')],
            [('deployed', '(同值,羁绊变了)'), ('board', '(派生)')]]
    assert scr.trailing_changes == []
    assert scr._same_skipped == 1
    assert md.count('| 羁绊计数(board) |') == 1


@pytest.mark.parametrize('last_row, chapter_title, note', [
    pytest.param('same_value', '画面-备战', '(派生·同值写入)',
                 id='整行标了同值的上阵行带着羁绊变化'),
    pytest.param('opening', '画面-商店', '(派生·观察纠偏)',
                 id='0观察不显示board的章由观察族的行开章'),
])
def test_board_change_falls_back_to_trailing_changes(
        last_row: str, chapter_title: str, note: str):
    """不变量的兜底:写入行的去处自己不出派生行时,羁绊变化落当前章的章内
    变化块并注明来源,不丢。备战章的观察族开章行不在此列(见开章行那条)。"""
    board_a = {'仙舟': 1}
    board_c = {'仙舟': 1, '千星商会': 1}
    plain = {'front_slots': [{'char_id': '云璃', 'star': 1},
                             {'char_id': '托帕&账账', 'star': 2}, None, None],
             'back_slots': [None] * 6}
    worn = {'front_slots': [{'char_id': '云璃', 'star': 1},
                            {'char_id': '托帕&账账', 'star': 2,
                             'equips': ['千星商会星徽']}, None, None],
            'back_slots': [None] * 6}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_a}),
        mkrow('t02', 'deployed', plain, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_a}),
        receipts_row('t03', receipt('CwActionMoveUnitParam',
                                    screen='货币战争-备战'),
                     values_extra={'board': board_a}),
    ]
    if last_row == 'same_value':
        rows.append(mkrow('t04', 'deployed', worn, screen='货币战争-备战',
                          family='logic_action', actor='CwActionWearEquipOp',
                          same_value=True, values_extra={'board': board_c}))
    else:
        rows.append(mkrow('t04', 'current_screen', '货币战争-备战-开商店',
                          screen='货币战争-备战-开商店',
                          values_extra={'board': board_c}))
    report, md = build(rows)
    hits = [s for sec in report.sections for s in sec.screens
            if s.title == chapter_title]
    assert [(d.before, d.after, d.note) for d in hits[0].trailing_changes] \
        == [(board_a, board_c, note)]
    assert md.count('| 羁绊计数(board) |') == 1


def test_match_boundary_resets_baseline_for_next_match_opening():
    """同一份输入里连着两局(对局档案按运行切片、不按局切;裸流水文件整份
    渲染):上一局局终行之后跟着下一局的开局行。新形态下一局从第一行起快照
    就带 board 键、值是空表。局终行之后第一条 board 可知的行是空表时,基准
    先复位成空表——不出「上一局终局羁绊 → (空)」,下一局第一次有人上阵时
    照常出「(空) → 新值」。"""
    final = {'仙舟': 2, '公司': 1}
    first = {'仙舟': 1}
    settled = {'hp_after': 0, 'killed': True, 'progress_delta': 0,
               'gold': None, 'level': 6, 'xp': [0, 6], 'streak_after': 0}
    lineup = {'front_slots': [{'char_id': '云璃', 'star': 1},
                              {'char_id': '云璃', 'star': 2}, None, None],
              'back_slots': [{'char_id': '翡翠', 'star': 1}, None, None, None,
                             None, None]}
    deployed = {'front_slots': [{'char_id': '云璃', 'star': 1}, None, None, None],
                'back_slots': [None] * 6}
    rows = [
        mkrow('t00', 'deployed', lineup, node=(1, 3, 'battle'),
              screen='货币战争-备战', family='logic_action',
              actor='CwActionMoveUnitOp', values_extra={'board': final}),
        mkrow('t01', 'current_screen', '货币战争-战斗等待', node=(1, 3, 'battle'),
              screen='货币战争-战斗等待', values_extra={'board': final}),
        mkrow('t02', 'settlement', settled, node=(1, 3, 'battle'),
              screen='货币战争-战斗等待', actor='CwScreenBattleWait',
              values_extra={'board': final}),
        mkrow('t03', 'match_final', {'result': 'lose'}, node=(1, 3, 'battle'),
              screen='货币战争-结算', actor='CwScreenSettle',
              values_extra={'board': final}),
        mkrow('t04', 'selected_difficulty', '标准博弈', node=None, screen=None,
              family='logic_action', actor='CwLoop'),
        mkrow('t05', 'enemy_affixes', ['首领强化'], node=None,
              screen='货币战争-BOSS简报', family='logic_action',
              actor='CwScreenBriefing', values_extra={'board': {}}),
        mkrow('t06', 'deployed', deployed, node=(1, 1, 'reward'),
              screen='货币战争-备战', family='logic_action',
              actor='CwActionMoveUnitOp', values_extra={'board': first}),
    ]
    report, md = build(rows)
    board_rows = [ln for ln in md.splitlines() if '| 羁绊计数(board) |' in ln]
    # 上一局的开局上阵一行、下一局的第一次上阵一行,各出现一次;没有任何一行是
    # 「终局羁绊 → (空)」
    assert len(board_rows) == 2
    assert sum('(空) → 仙舟×2、公司×1 |' in ln for ln in board_rows) == 1
    assert sum('(空) → 仙舟×1 |' in ln for ln in board_rows) == 1
    assert all('→ (空)' not in ln for ln in board_rows)


def test_match_boundary_keeps_baseline_when_rows_after_final_carry_old_board():
    """局终行之后还有同一局的尾行(旧档案里有:结算之后的收尾写入,快照带着
    终局羁绊):局终行之后第一条 board 可知的行 board 非空,基准不复位,
    不出「(空) → 终局羁绊」。开局上阵那一行没有同来源的回执,落章内变化并
    注记来源。"""
    final = {'仙舟': 2, '公司': 1}
    settled = {'hp_after': 0, 'killed': True, 'progress_delta': 0,
               'gold': None, 'level': 6, 'xp': [0, 6], 'streak_after': 0}
    lineup = {'front_slots': [{'char_id': '云璃', 'star': 1},
                              {'char_id': '云璃', 'star': 2}, None, None],
              'back_slots': [{'char_id': '翡翠', 'star': 1}, None, None, None,
                             None, None]}
    rows = [
        mkrow('t00', 'deployed', lineup, node=(1, 3, 'battle'),
              screen='货币战争-备战', family='logic_action',
              actor='CwActionMoveUnitOp', values_extra={'board': final}),
        mkrow('t01', 'current_screen', '货币战争-战斗等待', node=(1, 3, 'battle'),
              screen='货币战争-战斗等待', values_extra={'board': final}),
        mkrow('t02', 'settlement', settled, node=(1, 3, 'battle'),
              screen='货币战争-战斗等待', actor='CwScreenBattleWait',
              values_extra={'board': final}),
        mkrow('t03', 'match_final', {'result': 'win'}, node=(1, 3, 'battle'),
              screen='货币战争-结算', actor='CwScreenSettle',
              values_extra={'board': final}),
        mkrow('t04', 'gold', 20, node=(1, 3, 'battle'),
              screen='货币战争-结算', family='logic_action', actor='CwScreenSettle',
              values_extra={'board': final}),
    ]
    report, md = build(rows)
    # 只有开局上阵那一行;局终行之后的尾行没有再出「(空) → 终局羁绊」
    board_rows = [ln for ln in md.splitlines() if '| 羁绊计数(board) |' in ln]
    assert board_rows == ['| 羁绊计数(board) | (空) → 仙舟×2、公司×1 | '
                          '(派生) (未认领,来源 CwActionMoveUnitOp) |']


def test_legacy_board_hook_row_without_anchor_goes_to_trailing_changes():
    """旧形态流水:board 挂钩行前面没有进了变化表的写入行(找不到可以回挂的
    位置)时,派生行追加到当前章的章内变化块,不丢。"""
    board_open = {'仙舟': 1}
    board_moved = {'仙舟': 1, '公司': 1}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_open}),
        mkrow('t02', 'board', board_moved, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_moved}),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [(d.field, d.before, d.after, d.note) for d in scr.trailing_changes] \
        == [('board', board_open, board_moved, '(派生)')]
    assert all(d.field != 'board' for a in scr.actions for d in a.deltas)
    assert md.count('| 羁绊计数(board) |') == 1


def test_legacy_board_hook_row_does_not_attach_across_groups():
    """回挂位置不跨章组:上一个章组里最后一条进了变化表的写入行(这里是一行
    结算,落在不会被搬走的章内变化块里),不能当这个章组里挂钩行的回挂位置
    (因果行和挂钩行总在同一组)。本组里找不到可挂的行,派生行落在本组的
    章内变化块。"""
    board_open = {'仙舟': 1}
    board_moved = {'仙舟': 1, '公司': 1}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战', node=(1, 1, 'battle'),
              screen='货币战争-备战', values_extra={'board': board_open}),
        mkrow('t02', 'settlement', {'hp_after': 84, 'killed': True,
                                    'progress_delta': 2, 'gold': None,
                                    'level': 4, 'xp': [0, 6], 'streak_after': 0},
              node=(1, 1, 'battle'), screen='货币战争-战斗等待',
              actor='CwScreenBattleWait', values_extra={'board': board_open}),
        mkrow('t03', 'board', board_moved, node=(1, 2, 'battle'),
              screen='货币战争-备战', family='logic_action',
              actor='CwActionMoveUnitOp', values_extra={'board': board_moved}),
    ]
    report, md = build(rows)
    first, second = (s for s in report.sections if s.kind == 'node')
    first_battle = first.screens[-1]
    assert first_battle.title == '画面-战斗'
    assert [d.field for d in first_battle.trailing_changes] == ['settlement']
    assert [(d.field, d.before, d.after, d.note)
            for d in second.screens[0].trailing_changes] \
        == [('board', board_open, board_moved, '(派生)')]
    assert md.count('| 羁绊计数(board) |') == 1


def test_rows_whose_board_is_unknown_do_not_move_baseline():
    """快照里没有 board 键的写入行,board 不可知:不动基准、不出派生行(一局
    最前面的行、中断接管后到上阵行重新写入之间的行、档案切片带进来的下一局
    开头的行都是这个形态)。缺键如果当空表,表里会出「原有羁绊 → (空)」和
    「(空) → 原有羁绊」两条错误行。"""
    board_open = {'仙舟': 1}
    board_moved = {'仙舟': 1, '公司': 1}
    moved = {'front_slots': [{'char_id': '云璃', 'star': 1}, None, None, None],
             'back_slots': [None] * 6}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_open}),
        mkrow('t02', 'deployed', moved, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_moved}),
        mkrow('t03', 'gold', 18, screen='货币战争-备战',   # 快照没有 board 键
              family='logic_action', actor='CwActionBuyCardOp'),
        mkrow('t05', 'gold', 16, screen='货币战争-备战',
              family='logic_action', actor='CwActionBuyCardOp',
              values_extra={'board': board_moved}),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [d.field for d in scr.trailing_changes] == ['deployed', 'board', 'gold', 'gold']
    assert [(d.before, d.after) for d in scr.trailing_changes
            if d.field == 'board'] == [(board_open, board_moved)]
    assert md.count('| 羁绊计数(board) |') == 1


def test_legacy_consecutive_hook_rows_attach_in_order():
    """旧形态流水:同一个动作后面连续落两条非观察族 board 行,派生行按流水
    顺序排在因果行后面(第二条挂在第一条派生行后面)。"""
    board_open = {'仙舟': 1}
    board_1 = {'仙舟': 1, '公司': 1}
    board_2 = {'仙舟': 1, '公司': 1, '反击': 1}
    moved = {'front_slots': [{'char_id': '云璃', 'star': 1},
                             {'char_id': '波提欧', 'star': 1}, None, None],
             'back_slots': [None] * 6}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_open}),
        mkrow('t02', 'deployed', moved, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_open}),
        mkrow('t02b', 'board', board_1, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_1}),
        mkrow('t02c', 'board', board_2, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_2}),
        receipts_row('t03', receipt('CwActionMoveUnitParam',
                                    screen='货币战争-备战'),
                     values_extra={'board': board_2}),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [d.field for d in scr.actions[0].deltas] == ['deployed', 'board', 'board']
    assert [(d.before, d.after, d.note)
            for d in scr.actions[0].deltas if d.field == 'board'] \
        == [(board_open, board_1, '(派生)'), (board_1, board_2, '(派生)')]
    assert md.count('| 羁绊计数(board) |') == 2


def test_legacy_hook_row_after_cause_claimed_goes_to_trailing_changes():
    """旧形态流水:board 挂钩行排在它的因果行被回执行认领之后(因果行已经
    搬进动作节,可挂的位置失效),派生行追加到挂钩行所在章的章内变化块:不丢,
    也不挂到别的行后面。"""
    board_open = {'仙舟': 1}
    board_moved = {'仙舟': 1, '公司': 1}
    moved = {'front_slots': [{'char_id': '云璃', 'star': 1}, None, None, None],
             'back_slots': [None] * 6}
    rows = [
        mkrow('t01', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': board_open}),
        mkrow('t02', 'deployed', moved, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_open}),
        receipts_row('t03', receipt('CwActionMoveUnitParam',
                                    screen='货币战争-备战'),
                     values_extra={'board': board_open}),
        mkrow('t04', 'board', board_moved, screen='货币战争-备战',
              family='logic_action', actor='CwActionMoveUnitOp',
              values_extra={'board': board_moved}),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [d.field for a in scr.actions for d in a.deltas] == ['deployed']
    assert [(d.field, d.before, d.after, d.note) for d in scr.trailing_changes] \
        == [('board', board_open, board_moved, '(派生)')]
    assert md.count('| 羁绊计数(board) |') == 1


# ---------------------------------------------------------------------------
# 显示规范(render-spec)
# ---------------------------------------------------------------------------


def test_action_word_param_alias_normalized():
    """动作词参数型别名归一(sim 实测形态):CwActionBuyCardParam→买牌 /
    CwActionCollectOreParam→采晶矿;开放词表未命中原样显示(禁猜)。"""
    rows = [
        receipts_row('t1', receipt('CwActionBuyCardParam')),
        receipts_row('t2', receipt('CwActionCollectOreParam')),
        receipts_row('t3', receipt('WeirdFutureOp')),
    ]
    _, md = build(rows)
    assert '#### 1 买牌' in md
    assert '#### 2 采晶矿' in md
    assert '#### 3 WeirdFutureOp' in md  # 未命中原样显示


# ---------------------------------------------------------------------------
# 显示抛光(T-5:渲染同值过滤 / 开局段归属桶 / 观察行规则 / 人读格式)
# ---------------------------------------------------------------------------


def test_same_value_delta_filtered_with_counter_note():
    """渲染同值行(same_value=False 但格式化后前=后)= 零信息 → 不进变化表,
    章尾计数注记(§5 修订);真变化照常渲染。"""
    rows = [
        mkrow('t1', 'hp', 80, node=(1, 1, 'reward'), screen='货币战争-备战'),
        mkrow('t2', 'gold', 15, node=(1, 1, 'reward'), screen='货币战争-备战',
              family='logic_action', actor='SimEngineV2'),
        mkrow('t3', 'gold', 15, node=(1, 1, 'reward'), screen='货币战争-备战',
              family='logic_action', actor='SimEngineV2'),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert scr._same_skipped == 1
    assert '| 金(gold) | (起点) → 15 |' in md
    assert '| 金(gold) | 15 → 15 |' not in md
    assert '- 同值写入 ×1 略(前=后,零信息)' in md


def test_obs_note_rules_skip_dedup_and_route_keys():
    """观察显示规则:空值不渲染;prev_screen/current_screen 路由键跳过;
    非注册键观察写入进 0 观察动态段(首写定帧值),同值回读不重复显示。"""
    rows = [
        mkrow('t1', 'hp', 80, node=(1, 1, 'reward'), screen='货币战争-备战'),
        mkrow('t2', 'prev_screen', '货币战争-战斗等待', node=(1, 1, 'reward'),
              screen='货币战争-备战'),
        mkrow('t3', 'overflow_card', '', node=(1, 1, 'reward'),
              screen='货币战争-备战'),
        # 动态段样本用非 entry 键字段(entry 键整条跳过,见 entry 键跳过测试)
        mkrow('t4', 'node_pos', [1, 1], node=(1, 1, 'reward'),
              screen='货币战争-备战'),
        mkrow('t5', 'node_pos', [1, 1], node=(1, 1, 'reward'),
              screen='货币战争-备战'),
    ]
    _, md = build(rows)
    assert 'prev_screen' not in md
    assert '溢出卡' not in md
    assert md.count('- 节点序位(node_pos) [1,1]') == 1  # 首写进 0 观察,同值回读不重复
    assert '观察: node_pos' not in md


def test_delta_cells_human_formats():
    """差分单元格人读格式(§4.3):bench=名★+空×N、spheres=N 座(色×n)、
    node_path=token 中文链——禁截断 raw JSON。"""
    bench_before = {'slots': [{'kind': 'unit',
                               'unit': {'char_id': '爻光', 'star': 1}}]}
    bench_after = {'slots': [{'kind': 'unit',
                              'unit': {'char_id': '爻光', 'star': 1}},
                             {'kind': 'empty', 'unit': None}]}
    rows = [
        mkrow('t1', 'bench', bench_before, node=(1, 1, 'reward'),
              screen='货币战争-备战'),
        mkrow('t2', 'bench', bench_after, node=(1, 1, 'reward'),
              screen='货币战争-备战', family='logic_action', actor='SimEngineV2'),
        mkrow('t3', 'spheres', {'count': 2, 'colors': ['灰', '灰']},
              node=(1, 1, 'reward'), screen='货币战争-备战'),
        mkrow('t4', 'spheres', {'count': 1, 'colors': ['灰']},
              node=(1, 1, 'reward'), screen='货币战争-备战',
              family='logic_action', actor='SimEngineV2'),
        mkrow('t5', 'node_path',
              {'plane': 1, 'seq': [{'token': None}, {'token': 'reward'},
                                   {'token': 'battle'}]},
              node=(1, 1, 'reward'), screen='货币战争-备战',
              family='logic_action', actor='SimEngineV2'),
    ]
    _, md = build(rows)
    assert '爻光1★(空×1)' in md
    assert '爻光1★' in md
    assert '2 座(灰×2)' in md
    assert '1 座(灰×1)' in md
    assert 'P1: —→奖励→战斗' in md
    assert '"kind":"unit"' not in md  # raw JSON 不再入单元格


def test_action_payload_brief_and_settlement_battle_chapter():
    """action 载荷人读摘要(§4 动作行,T-5);settlement 写入行 = 战斗章开章
    证据(sim 无 current_screen 形态,pipeline §4 修订),本体走章内变化块。"""
    rows = [
        mkrow('t1', 'gold', 10, node=(1, 1, 'reward'),
              family='logic_action', actor='SimEngineV2'),
        receipts_row('t2', receipt(
            'BuyCard',
            action={'card': {'name': '翡翠', 'faction': '公司', 'cost': 1,
                             'slot': 5},
                    'reason': 'dead_gold_press_buy', 'char_id': '藿藿'}),
            node=(1, 1, 'reward')),
        mkrow('t3', 'settlement', {'hp_after': 84, 'killed': True,
                                   'progress_delta': 2},
              node=(1, 1, 'battle')),
    ]
    _, md = build(rows)
    assert '翡翠(公司,1金,槽5)' in md
    assert 'reason=dead_gold_press_buy' in md
    assert '"card":' not in md
    assert '### 节点 1-1 奖励 画面-战斗' in md
    assert '胜 血 84 进度 +2' in md


def test_obs_note_entry_keys_skipped_unique_fields_kept():
    """观察尾注跳过已注册画面 0 观察键(注册表并集)——这些字段必在对应画面
    章 0 观察显示,观察回读是重复显示且时间窗归属会误挂进无关动作;非
    entry 键(pending_loss 等独有信息)保留。"""
    rows = [
        mkrow('t1', 'hp', 80, node=(1, 1, 'reward'), screen='货币战争-备战'),
        mkrow('t2', 'gold', 15, node=(1, 1, 'reward'), screen='货币战争-备战'),
        mkrow('t3', 'pending_loss',
              {'plane': 1, 'round_num': 1, 'node_type': 'battle'},
              node=(1, 1, 'reward'), screen='货币战争-备战'),
    ]
    _, md = build(rows)
    assert '- 观察: 金=15' not in md
    assert '- 败态登记(pending_loss) P1-R1 (battle)' in md


def test_obs_writes_surface_in_screen_observations():
    """0 观察动态段 = 画面 op 观察到什么本章显什么(出处 =
    skills/sr-od-dev-currency-war/scripts/replay_to_md.py 模块头「渲染结构」0 观察规则):非注册键的
    观察写入(实证形态 = 备战帧节点锚定 node_pos)进本章 0 观察,不再
    降级成游离章尾注记(旧形态:注记挂在最后一个动作节下,读起来像动作
    的产物);同值回读不重复,异值回读 → 章尾注记。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        receipts_row('t2', receipt('CwOpOpenShop',
                                   screen='货币战争-备战')),
        mkrow('t3', 'node_pos', [1, 1], screen='货币战争-备战'),
        mkrow('t4', 'node_pos', [1, 1], screen='货币战争-备战'),
        mkrow('t5', 'node_pos', [1, 2], screen='货币战争-备战'),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert scr._obs_entries == {'node_pos': '[1,1]'}  # 首写定帧值
    assert '- 节点序位(node_pos) [1,1]' in md
    assert scr.annots == ['观察: 节点序位(node_pos)=[1,2]']  # 异值回读 → 章尾注记


# ---------------------------------------------------------------------------
# 来源名带 MCP 来源标记的行(渲染器 _actor_of 注)
# ---------------------------------------------------------------------------


def test_source_marked_overlay_logic_action_rows_enter_change_table():
    """来源名带 MCP 来源标记(「@mcp」后缀)的弹层观察器写入照常入变化表:手动局
    的候选名单是动作逻辑族(``logic_action``)渠道的写入,来源名 = 弹层观察器。
    剥掉标记后它按来源名切出弹层章,写进状态的字段落本章的章内变化,不被当成
    未登记画面 op 的行丢掉,也不留缺口。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        mkrow('t2', 'chimera_opts', ['奇美拉甲'], screen='货币战争-备战',
              family='logic_action', actor='CwScreenChimeraSelect@mcp'),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[-1]
    assert scr.title == '画面-奇兽花园选择'
    assert [(d.field, d.before, d.after) for d in scr.trailing_changes] \
        == [('chimera_opts', None, ['奇美拉甲'])]
    assert '| chimera_opts | (起点) → ["奇美拉甲"] |' in md
    assert '缺口' not in md
