"""复盘渲染器:切章与登记表(被测 ``_locate_screen`` 与画面登记表
``ACTOR_REGISTRY`` / ``SCREEN_REGISTRY``)。

覆盖:一行落进哪个画面章(快照广播行 / 弹层来源名 / 结算证据 / 占位章)、
相邻同章名合并、来源名带 MCP 来源标记的行,以及画面章 0 观察显示什么(开章
快照 ∩ 登记表键集,加上开章写入者同一轮接着写的键)。行入章与效果归属见
``test_consume_row.py``,行分组见 ``test_build_report.py``,命令行与策略遥测见
``test_cli.py``;共用装置见同目录 ``harness.py``。
"""

from __future__ import annotations

from test.tools.replay_render.harness import (
    build,
    mkrow,
    mod,
    receipt,
    receipts_row,
    section_of_kind,
)

# ---------------------------------------------------------------------------
# 画面章切分(pipeline §4)
# ---------------------------------------------------------------------------


def test_screen_split_group_base_popup_and_unregistered():
    """画面章切分四形态:组首行恒开章(基线=组边界);current_screen 广播
    行同值不开新章;弹层 actor 在该行处开章且后续无证据行挂弹层章;回到底层
    (广播值==快照章 id)续开该快照章;未注册 screen id 按原样 id 开章 + 缺口
    注记(缺口可见性 = 设计目标)。开章行 = current_screen 广播行本体
    (切章证据收窄:快照携带 cs 不再开章,渲染器 _locate_screen 注)。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),                        # 广播行开备战章
        mkrow('t2', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),                        # 同值续章
        mkrow('t3', 'invest_env_opts', ['a'],
              actor='CwScreenInvestEnv'),                        # 弹层章
        mkrow('t4', 'hp', 78),                                   # 挂弹层章
        mkrow('t5', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),                        # 回底层续章
        mkrow('t6', 'current_screen', '货币战争-大厅',
              screen='货币战争-大厅'),                        # 未注册 id
    ]
    report, md = build(rows)
    sec = section_of_kind(report, 'node')
    titles = [s.title for s in sec.screens]
    assert titles == ['画面-备战', '画面-投资环境', '货币战争-大厅']
    assert len(sec.screens[0].entry) >= 0
    assert '缺口: 画面「货币战争-大厅」未注册' in md


def test_placeholder_screen_when_no_evidence_at_group_head():
    """组首行无任何画面证据 → 占位章 + 缺口注记(sim 形态兜底),
    不静默丢章;后续广播行照常开快照章。"""
    rows = [
        mkrow('t1', 'hp', 80, actor='SimEngineV2'),              # 占位章
        mkrow('t2', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),                        # 广播行开快照章
    ]
    report, md = build(rows)
    sec = section_of_kind(report, 'node')
    assert [s.title for s in sec.screens] == ['(未观察)', '画面-备战']
    assert '缺口: 画面证据缺失' in md


# ---------------------------------------------------------------------------
# 切章证据收窄与广播形态(渲染器 _locate_screen/SCREEN_REGISTRY 注:
# 切章基准 = field='current_screen' 写入行本体;相邻合并键 = title)
# ---------------------------------------------------------------------------


def test_stale_snapshot_cs_never_switches_chapter():
    """切章证据收窄:非广播行携带的快照 cs 只作归属,永不作为切章基准——
    结算段陈值 cs=备战(sim 广播节拍下两次广播之间的行全带陈值)不重开
    备战章,挂当前战斗章(幽灵章回归:只看键在场时章数近倍膨胀)。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        # 战斗章由 settlement 开章证据规则承载(pipeline §4 保留)
        mkrow('t2', 'settlement', {'hp_after': 84, 'killed': True},
              node=(1, 1, 'battle'), screen='货币战争-战斗等待',
              actor='CwScreenBattleWait'),
        # 结算段陈值 cs 行:挂战斗章,不重开备战章
        mkrow('t3', 'streak', 1, node=(1, 1, 'battle'),
              screen='货币战争-备战'),
        mkrow('t4', 'gold', 31, node=(1, 1, 'battle'),
              screen='货币战争-备战', family='logic_action',
              actor='SimEngineV2'),
    ]
    report, md = build(rows)
    titles = [s.title for s in section_of_kind(report, 'node').screens]
    assert titles == ['画面-备战', '画面-战斗']
    assert md.count('### 节点 1-1 奖励 画面-备战') == 1


def test_overlay_broadcast_and_actor_rows_merge_single_chapter():
    """overlay 相相邻合并键 = title:cs 广播行先、actor 行后,两者
    screen_id 异源(画面值 vs actor 名)而 title 相同 → 归一单章;
    合并沿用先开章规格。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        mkrow('t2', 'current_screen', '货币战争-备战-武装箱选择',
              screen='货币战争-备战-武装箱选择'),
        mkrow('t3', 'box_card_names', ['以太钻头'],
              screen='货币战争-备战-武装箱选择', actor='CwScreenBoxPick'),
        mkrow('t4', 'gold', 20, screen='货币战争-备战-武装箱选择'),
    ]
    report, _ = build(rows)
    sec = section_of_kind(report, 'node')
    assert [s.title for s in sec.screens] == ['画面-备战', '画面-箱子']
    box = sec.screens[1]
    assert box.screen_id == '货币战争-备战-武装箱选择'  # 合并沿用先开章
    assert not any('缺口' in a for a in box.annots)


def test_same_value_broadcast_does_not_reopen_chapter():
    """同值广播不重开章(kernel 写端落 same_value=true 行,渲染路由
    值==base 续开 base,零副作用)。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        mkrow('t2', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', same_value=True),
        mkrow('t3', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', same_value=True),
    ]
    report, _ = build(rows)
    assert [s.title for s in section_of_kind(report, 'node').screens] \
        == ['画面-备战']


def test_prep_entry_empty_board_shows_empty():
    """备战章 0 观察:空表的 board 显示「(空)」——流水的快照在上阵字段有值
    起就带 board 键,开局与无人上阵的节点章里它是空表。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'board': {}}),
    ]
    _, md = build(rows)
    assert '- 羁绊计数(board) (空)' in md
    assert '羁绊计数(board) {}' not in md


def test_empty_action_screen_keeps_obs_and_eval_only():
    """空动作画面章:只渲染 0 观察 + 章内变化块(若有)+ 策略评价(若决策面);
    非决策面章(战斗)不渲染策略评价节;「复盘者附加」固定空节恒在。"""
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        mkrow('t2', 'current_screen', '货币战争-战斗等待',
              node=(1, 1, 'battle'), screen='货币战争-战斗等待'),
    ]
    _, md = build(rows)
    assert '#### 0 观察' in md
    assert '#### 1 ' not in md  # 无动作节
    assert md.count('#### 策略评价') == 1  # 仅备战章(决策面)
    battle_pos = md.index('画面-战斗')
    eval_pos = md.index('#### 策略评价')
    assert eval_pos < battle_pos  # 策略评价节在备战章内,战斗章无
    assert md.rstrip().endswith('## 复盘者附加')


def test_shop_entry_table_and_probs():
    """商店快照章 0 观察:牌面表(槽/牌名/阵营/费用/星级,槽三态)+ 概率
    档→概率串(render-spec §3 商店行)。开章行 = 广播行形态。"""
    shop = {'cards': [
        {'kind': 'content', 'card': {'name': '爻光', 'faction': '仙舟',
                                     'cost': 1, 'star': 1}},
        {'kind': 'empty', 'card': None},
        {'kind': 'unknown', 'card': None},
    ], 'refresh_probs': {'1': 1.0, '2': 0.0}}
    rows = [mkrow('t1', 'current_screen', '货币战争-备战-开商店',
                  node=None, screen='货币战争-备战-开商店',
                  actor='CwScreenShop',
                  values_extra={'shop': shop, 'gold': 19})]
    report, md = build(rows)
    scr = section_of_kind(report, 'open').screens[0]
    assert scr.title == '画面-商店'
    assert '| 1 | 爻光 | 仙舟 | 1 | 1★ |' in md
    assert '| 2 | 空 |  |  |  |' in md
    assert '| 3 | 识别失败 |  |  |  |' in md
    assert '- 概率(refresh_probs) 1→100%、2→0%' in md


def test_prep_deployed_entry_table_before_bench():
    """备战章 0 观察:deployed 表格化(上阵表:行标签 前排/后排,null → 空,
    列数 = max(前后排槽数),前排不足列补 —),位置紧贴备战席表前,散列
    前排/后排两行不再出现(上阵跟备战席同款表格化)。"""
    deployed = {'front_slots': [{'char_id': '绯英', 'star': 1},
                                None, None, None],
                'back_slots': [{'char_id': '爻光', 'star': 1},
                               None, None, None, None, None]}
    bench = {'slots': [{'kind': 'unit', 'unit': {'char_id': '桑博', 'star': 1}},
                       {'kind': 'empty', 'unit': None}]}
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战', node=(1, 2, 'reward'),
              screen='货币战争-备战',
              values_extra={'deployed': deployed, 'bench': bench}),
    ]
    _, md = build(rows)
    assert '**上阵(deployed)**' in md
    assert '| 排 | 1 | 2 | 3 | 4 | 5 | 6 |' in md
    assert '| 前排 | 绯英1★ | 空 | 空 | 空 | — | — |' in md
    assert '| 后排 | 爻光1★ | 空 | 空 | 空 | 空 | 空 |' in md
    assert '- 前排(front_slots)' not in md
    assert '- 后排(back_slots)' not in md
    assert md.index('**上阵(deployed)**') < md.index('**备战席(bench)**')


def test_prep_deployed_table_all_empty_opening_frame():
    """开局帧前后排全 null 也照常出全「空」上阵表(结构稳定),不回落散列行。"""
    deployed = {'front_slots': [None] * 4, 'back_slots': [None] * 6}
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', values_extra={'deployed': deployed}),
    ]
    _, md = build(rows)
    assert '| 前排 | 空 | 空 | 空 | 空 | — | — |' in md
    assert '| 后排 | 空 | 空 | 空 | 空 | 空 | 空 |' in md
    assert '- 前排(front_slots)' not in md


def test_battle_chapter_deployed_keeps_bullets():
    """战斗章快照虽含 deployed(其注册键集含此键),上阵不表格化——
    非备战章维持散列行现状,上阵表只在与备战席表同章的画面生效。"""
    deployed = {'front_slots': [{'char_id': '绯英', 'star': 1},
                                None, None, None],
                'back_slots': [None] * 6}
    rows = [
        mkrow('t1', 'current_screen', '货币战争-战斗等待',
              node=(1, 1, 'battle'), screen='货币战争-战斗等待',
              values_extra={'deployed': deployed}),
    ]
    _, md = build(rows)
    assert '**上阵(deployed)**' not in md
    assert '- 前排(front_slots) 绯英1★' in md
    assert '- 后排(back_slots) (空)' in md


def test_star_tome_registry_fix_and_box_unchanged():
    """零差异例外清单(落地修订配套):SCREEN_REGISTRY 补星徽秘典
    弹窗广播行(→ 画面-书卡/star_tome_opts);CwScreenBookcard 键集修复
    (box_card_names → star_tome_opts 存量错行);武装箱两行
    (box_card_names)不动。广播行开「画面-书卡」章无缺口注记,0 观察显示
    star_tome_opts;CwScreenBoxPick 章仍「画面-箱子」。"""
    assert mod.SCREEN_REGISTRY['货币战争-星徽秘典弹窗'].title == '画面-书卡'
    assert mod.SCREEN_REGISTRY['货币战争-星徽秘典弹窗'].entry_fields \
        == ('star_tome_opts',)
    assert mod.ACTOR_REGISTRY['CwScreenBookcard'].entry_fields \
        == ('star_tome_opts',)
    assert mod.ACTOR_REGISTRY['CwScreenBoxPick'].entry_fields \
        == ('box_card_names',)
    assert mod.SCREEN_REGISTRY['货币战争-备战-武装箱选择'].entry_fields \
        == ('box_card_names',)
    rows = [
        mkrow('t1', 'current_screen', '货币战争-星徽秘典弹窗',
              screen='货币战争-星徽秘典弹窗',
              values_extra={'star_tome_opts': ['仙舟', '公司']}),
        mkrow('t2', 'current_screen', '货币战争-备战-武装箱选择',
              screen='货币战争-备战-武装箱选择',
              values_extra={'box_card_names': ['以太钻头']}),
    ]
    report, md = build(rows)
    screens = section_of_kind(report, 'node').screens
    assert [s.title for s in screens] == ['画面-书卡', '画面-箱子']
    assert screens[0].entry == [('star_tome_opts', ['仙舟', '公司'])]
    assert screens[1].entry == [('box_card_names', ['以太钻头'])]
    assert '缺口' not in md   # 星徽秘典弹窗已成注册键,不再原样开章
    assert '- 星徽秘典候选(star_tome_opts) ["仙舟","公司"]' in md


# ---------------------------------------------------------------------------
# 来源名带 MCP 来源标记的行(渲染器 _actor_of 注)与登记表补缺
# ---------------------------------------------------------------------------


def test_source_marked_overlay_rows_open_overlay_chapter():
    """来源名带 MCP 来源标记(「@mcp」后缀,手动局的画面观察器写入的行)照常按
    来源名切弹层章。弹层观察器不写 current_screen,画面归属只靠来源名:开局段、
    节点组内、首节点行之后三处都成立——不掉进开局注记桶或未归行清单,也不留
    缺口注记。"""
    rows = [
        # 开局段:首节点行之前
        mkrow('t1', 'plane_bosses', ['bossA'], node=None,
              actor='CwScreenBriefing@mcp'),
        # 节点组内:底层画面章 → 弹层章(快照带的 current_screen 还是底层值,
        # 只作归属)→ 回底层续章
        mkrow('t2', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', actor='cw_observation@mcp'),
        mkrow('t3', 'invest_env_opts', ['环境A'], screen='货币战争-备战',
              actor='CwScreenInvestEnv@mcp'),
        mkrow('t4', 'current_screen', '货币战争-备战',
              screen='货币战争-备战', actor='cw_observation@mcp'),
        # 首节点行之后、不带节点键的弹层行
        mkrow('t5', 'invest_strategy_opts', ['策略A'], node=None,
              actor='CwScreenInvestStrategy@mcp'),
    ]
    report, md = build(rows)
    assert [s.kind for s in report.sections] == ['open', 'node', 'unattached']
    assert not report.annex_unattached
    open_sec = section_of_kind(report, 'open')
    assert [s.title for s in open_sec.screens] == ['画面-BOSS简报']
    assert open_sec.opening_notes == []
    assert [s.title for s in section_of_kind(report, 'node').screens] \
        == ['画面-备战', '画面-投资环境']
    assert [s.title for s in section_of_kind(report, 'unattached').screens] \
        == ['画面-投资策略']
    assert '缺口' not in md


def test_source_marked_screen_op_rows_gap_judged_by_bare_name():
    """来源名带 MCP 来源标记的画面 op 行,缺口判定按剥掉标记后的写入者本名。
    已登记的不报缺口:含快照章形态的备战画面 op(它的来源名不在弹层登记表里,
    行靠 current_screen 归备战章),观察读数照常进 0 观察;真没登记的照报缺口,
    注记里的写入者名不带标记,可以直接对照登记表。"""
    rows = [
        # 开局段里一个没登记的画面 op(代码新写、登记表没跟上)
        mkrow('t1', 'brand_new_payload', {'opts': ['x']}, node=None,
              actor='CwScreenBrandNewPayload@mcp'),
        mkrow('t2', 'current_screen', '货币战争-备战',
              screen='货币战争-备战'),
        mkrow('t3', 'node_pos', [1, 1], screen='货币战争-备战',
              actor='CwScreenPrep@mcp'),
    ]
    report, md = build(rows)
    assert section_of_kind(report, 'open').opening_notes \
        == ['缺口: 未注册写入者 CwScreenBrandNewPayload: '
            'brand_new_payload={"opts":["x"]}']
    scr = section_of_kind(report, 'node').screens[0]
    assert scr.title == '画面-备战'
    assert scr._obs_entries == {'node_pos': '[1,1]'}
    assert not any('缺口' in a for a in scr.annots)
    assert md.count('未注册写入者') == 1


def test_plane_detail_observer_row_opens_plane_chapter_without_gap():
    """位面详情画面的观察器(``PlaneDetailObserver``,MCP 的画面分析经它填首领
    名)写进状态的行有登记:规格同位面情报画面 op 那一行(同画面、同一组字段)。
    它不写 current_screen,当组首行时画面归属只靠来源名——按来源名开「画面-
    位面转场」章、不留缺口;紧跟着位面情报画面 op 的行时并成同一个章。"""
    assert mod.ACTOR_REGISTRY['PlaneDetailObserver'] \
        == mod.ACTOR_REGISTRY['CwScreenPlaneIntel']
    rows = [
        mkrow('t1', 'plane_bosses', ['bossA', None, None],
              family='logic_action', actor='PlaneDetailObserver@mcp'),
        mkrow('t2', 'enemy_affixes', ['首领强化'], actor='CwScreenPlaneIntel'),
    ]
    report, md = build(rows)
    screens = section_of_kind(report, 'node').screens
    assert [s.title for s in screens] == ['画面-位面转场']
    assert screens[0].screen_id == 'PlaneDetailObserver'
    assert '缺口' not in md


def test_aura_replace_confirm_rollback_row_opens_own_chapter():
    """主角光环替换确认弹窗的画面 op(``CwScreenAuraReplaceConfirm``)点「取消」
    时写回旧光环:这一行的来源名如实写画面 op 自己,没有同来源回执。它有登记,
    按来源名单独成章(辅助 op 形态:章名取画面名「画面-主角光环替换确认」、
    无观察键、非决策面),不报缺口;回滚写回的字段落本章的章内变化并注记来源
    (它没有同来源的回执),不挂进任何动作节。"""
    rows = [
        mkrow('t1', 'aura_select_opts', ['光环甲', '光环乙'],
              actor='CwScreenAuraSelect@mcp'),
        mkrow('t2', 'chosen_aura', '光环甲', family='logic_action',
              actor='CwScreenAuraReplaceConfirm@mcp'),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node')
    assert [s.title for s in scr.screens] \
        == ['画面-主角光环', '画面-主角光环替换确认']
    confirm = scr.screens[1]
    assert confirm.screen_id == 'CwScreenAuraReplaceConfirm'
    assert confirm.entry == []
    assert not confirm.has_decision
    assert [(d.field, d.before, d.after, d.note) for d in confirm.trailing_changes] \
        == [('chosen_aura', None, '光环甲',
             '(未认领,来源 CwScreenAuraReplaceConfirm)')]
    assert not any(s.actions for s in scr.screens)
    assert '缺口' not in md
    assert '| 已选(aura) | (起点) → 光环甲 |' in md


def test_train_shop_observer_rows_open_chapter_with_table_and_progress():
    """开拓商店面板(没有画面 op,读数只由 MCP 的画面观察器 ``TrainShopObserver``
    写,来源名带来源标记):按真实行序——先开备战章,再连写开拓力余额、商品池、
    累计消费进度三行,然后是买商品的回执——渲染出开拓商店章,0 观察有开拓力余额、
    帕姆王进度两行和商品池牌面表(槽/名字/标价),买商品的回执成动作节。开章行
    (余额行)的快照里还没有后两个键,由同一写入者后面两行补进 0 观察。买商品是
    零字段写的动作(买后的余额与商品池归下一帧观察),流水里只有回执行。余额与
    进度跨帧存续:之后的备战章照显示。"""
    cards = [
        {'slot': 1, 'kind': 'content',
         'card': {'name': '开拓者', 'faction': '?', 'cost': 15, 'star': None,
                  'trial': False, 'item_type': 'char'}},
        {'slot': 2, 'kind': 'unknown', 'card': None},
        {'slot': 3, 'kind': 'refresh',
         'card': {'name': '全部刷新', 'faction': '?', 'cost': 1, 'star': None,
                  'trial': False, 'item_type': 'other'}},
    ]
    obs = {'family': 'obs', 'actor': 'TrainShopObserver@mcp',
           'node': (1, 2, 'reward')}
    rows = [
        mkrow('t1', 'current_screen', '货币战争-备战', node=(1, 2, 'reward'),
              screen='货币战争-备战', actor='CwScreenPrep',
              values_extra={'gold': 20}),
        mkrow('t2', 'train_shop_balance', 37, **obs,
              values_extra={'train_shop_balance': 37}),
        mkrow('t3', 'train_shop_cards', cards, **obs,
              values_extra={'train_shop_balance': 37, 'train_shop_cards': cards}),
        mkrow('t4', 'train_shop_spent', 136, **obs,
              values_extra={'train_shop_balance': 37, 'train_shop_cards': cards,
                            'train_shop_spent': 136}),
        # 买第 1 槽的商品:回执的 screen 是开拓商店画面,动作节归开拓商店章
        receipts_row(
            't5',
            receipt('CwActionBuyTrainShopCardParam',
                    detail='买开拓商店商品 slot=1 name=开拓者',
                    screen='货币战争-备战-开拓商店'),
            node=(1, 2, 'reward'), screen='货币战争-备战-开拓商店',
            actor='CwActionBuyTrainShopCard'),
        # 收起面板、进了下一个节点:备战章照显示两个跨帧存续的值(商品池已清)
        mkrow('t6', 'current_screen', '货币战争-备战', node=(1, 3, 'encounter'),
              screen='货币战争-备战', actor='CwScreenPrep',
              values_extra={'train_shop_balance': 37, 'train_shop_spent': 136}),
    ]
    report, md = build(rows)
    shop = section_of_kind(report, 'node').screens[1]
    assert shop.title == '画面-开拓商店' and shop.has_decision
    assert shop.screen_id == 'TrainShopObserver'
    assert [f for f, _v in shop.entry] == [
        'train_shop_balance', 'train_shop_cards', 'train_shop_spent']
    assert '- 开拓力余额(train_shop_balance) 37' in md
    assert '- 帕姆王进度(train_shop_spent) 136' in md
    assert '| 槽 | 名字 | 标价 |' in md
    assert '| 1 | 开拓者 | 15 |' in md
    assert '| 2 | 识别失败 |  |' in md
    assert '| 3 | 全部刷新 | 1 |' in md
    assert [(a.op, a.detail, a.screen) for a in shop.actions] == [
        ('CwActionBuyTrainShopCardParam', '买开拓商店商品 slot=1 name=开拓者',
         '货币战争-备战-开拓商店')]
    assert '#### 1 开拓商店买商品' in md
    assert '缺口' not in md
    prep_next = [s for s in report.sections if s.kind == 'node'][1].screens[0]
    assert prep_next.title == '画面-备战'
    assert {f for f, _v in prep_next.entry} == {
        'train_shop_balance', 'train_shop_spent'}
