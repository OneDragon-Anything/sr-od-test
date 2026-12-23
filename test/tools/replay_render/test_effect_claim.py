"""复盘渲染器:效果行归属(被测 ``_consume_row_into_chapter`` 的待认领分桶与认领规则)。

覆盖:效果写入按写入者分桶、由回执 ``op`` 名推出的动作 op 类名认领(不读回执
来源名,新旧档案一套规则)、同一来源连发不互吸、无同来源回执的行落章内变化并
注记来源、发出点随行字段、例外表与注册表逐行对账。行入章的其余规则见
``test_consume_row.py``;共用装置见同目录 ``harness.py``。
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

from sr_od.application.currency_war.operations.cw_op.cw_action_registry import (
    _REGISTRY,
)

_PREP = '货币战争-备战'
_TOOL_PARAMS = (
    'CwActionFurnaceUseParam', 'CwActionPrivilegeCardUseParam',
    'CwActionWrenchUseParam', 'CwActionPrecisionWrenchUseParam',
    'CwActionStaffProjectorUseParam', 'CwActionPerfectProjectorUseParam',
    'CwActionLuckyTokenUseParam')


def _effect(ts: str, field: str, after: object, actor: str) -> dict:
    """备战章里一行动作效果写入(``logic_action`` 家族)。"""
    return mkrow(ts, field, after, screen=_PREP, family='logic_action',
                 actor=actor)


def _buy(ts: str) -> dict:
    return receipts_row(ts, receipt('CwActionBuyCardParam', screen=_PREP))


def test_effect_rows_claimed_only_by_receipt_of_same_action_op():
    """同组里来源 A(没有回执)→ 来源 B(有回执)的效果写入:A 的行不被 B 的回执
    错认领,落章内变化并注记来源 A;B 的行归 B 的动作节。"""
    rows = [
        mkrow('t0', 'hp', 80, screen=_PREP),
        _effect('t1', 'hp', 79, 'CwReconcile'),
        _effect('t2', 'gold', 48, 'CwActionBuyCardOp'),
        _buy('t3'),
    ]
    report, md = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [[(d.field, d.before, d.after) for d in a.deltas]
            for a in scr.actions] == [[('gold', None, 48)]]
    assert [(d.field, d.before, d.after, d.note) for d in scr.trailing_changes] \
        == [('hp', 80, 79, '(未认领,来源 CwReconcile)')]
    assert '(未认领,来源 CwReconcile)' in md


def test_consecutive_same_actor_actions_do_not_absorb_each_other():
    """同一来源连发两笔「效果1 → 回执1 → 效果2 → 回执2」:效果1 归动作1、效果2
    归动作2(不追加到已落盘的最近动作节)。"""
    rows = [
        mkrow('t0', 'hp', 80, screen=_PREP),
        _effect('t1', 'gold', 48, 'CwActionBuyCardOp'),
        _buy('t2'),
        _effect('t3', 'gold', 46, 'CwActionBuyCardOp'),
        _buy('t4'),
    ]
    report, _ = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [[(d.field, d.before, d.after) for d in a.deltas]
            for a in scr.actions] == [[('gold', None, 48)], [('gold', 48, 46)]]
    assert scr.trailing_changes == []


def test_isolated_effect_row_after_receipt_goes_to_trailing_changes():
    """回执之后才到、后面没有同来源回执的效果行:落章内变化并注记来源,不进前一个
    同来源的动作节。"""
    rows = [
        mkrow('t0', 'hp', 80, screen=_PREP),
        _effect('t1', 'gold', 48, 'CwActionBuyCardOp'),
        _buy('t2'),
        _effect('t3', 'gold', 46, 'CwActionBuyCardOp'),
    ]
    report, _ = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [[(d.field, d.before, d.after) for d in a.deltas]
            for a in scr.actions] == [[('gold', None, 48)]]
    assert [(d.field, d.before, d.after, d.note) for d in scr.trailing_changes] \
        == [('gold', 48, 46, '(未认领,来源 CwActionBuyCardOp)')]


def test_legacy_archive_receipts_written_by_executor_still_claim_buckets():
    """存量档案形态:回执行由执行器代写(来源名 ``PrepActionExecutor``),效果行的
    来源名才是动作 op 类名 → 效果行照常归入该买牌动作节。按回执来源名选桶的话,
    这些效果行会全部无人认领。"""
    shop = {'cards': [{'name': '桂乃芬'}]}
    rows = [
        mkrow('t0', 'hp', 80, screen=_PREP),
        _effect('t1', 'gold', 48, 'CwActionBuyCardOp'),
        _effect('t2', 'shop', shop, 'CwActionBuyCardOp'),
        receipts_row('t3', receipt('CwActionBuyCardParam', screen=_PREP),
                     actor='PrepActionExecutor'),
    ]
    report, _ = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [(d.field, d.before, d.after) for d in scr.actions[0].deltas] \
        == [('gold', None, 48), ('shop', None, shop)]
    assert scr.trailing_changes == []


def test_legacy_op_name_receipts_are_normalized_before_claiming():
    """旧档里 ``op`` 写执行体 op 名的三条映射先归一再认领:收店回执认领取
    ``CwActionCloseShopOp`` 写的效果行。"""
    rows = [
        mkrow('t0', 'hp', 80, screen=_PREP),
        _effect('t1', 'shop', None, 'CwActionCloseShopOp'),
        receipts_row('t2', receipt('CwActionCloseShopOp', screen=_PREP)),
    ]
    report, _ = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [(d.field, d.before, d.after) for d in scr.actions[0].deltas] \
        == [('shop', None, None)]


def test_exception_table_and_rule_names():
    """回执 op 名 → 动作 op 类名的推导:用工具七类与投资两类查例外表;其余去掉
    ``Param`` 后缀,存量类加 ``Op`` 后缀,新建的四个类不加。"""
    for name in _TOOL_PARAMS:
        assert mod._claim_actor_of_receipt({'op': name}) == 'CwActionToolUseOp', name
    for name in ('CwActionPickInvestEnvParam', 'CwActionPickInvestStrategyParam'):
        assert mod._claim_actor_of_receipt({'op': name}) == 'CwActionPickInvestOp', name
    for name in sorted(mod._NEW_STYLE_ACTION_OPS):
        assert mod._claim_actor_of_receipt({'op': f'{name}Param'}) == name, name
    assert mod._claim_actor_of_receipt({'op': 'CwActionBuyCardParam'}) \
        == 'CwActionBuyCardOp'
    assert mod._claim_actor_of_receipt({'op': 'CwOpOpenShop'}) == 'CwActionOpenShopOp'
    # 例外表端到端:拆装扳手的回执认领工具 op 写的效果行
    rows = [
        mkrow('t0', 'hp', 80, screen=_PREP),
        _effect('t1', 'equips', ['量产型装甲'], 'CwActionToolUseOp'),
        receipts_row('t2', receipt('CwActionWrenchUseParam', screen=_PREP)),
    ]
    report, _ = build(rows)
    scr = section_of_kind(report, 'node').screens[0]
    assert [(d.field, d.after) for d in scr.actions[0].deltas] \
        == [('equips', ['量产型装甲'])]


def test_registry_rows_agree_with_claim_rule():
    """注册表每一行:按认领规则从参数类名推出的动作 op 类名 = 该行登记的 op 类名
    (注册表再出现多行指向同一个 op 而例外表没跟上时本条变红)。"""
    assert len(_REGISTRY) >= 30
    wrong = [param.__name__ for param, op in _REGISTRY.items()
             if mod._claim_actor_of_receipt({'op': param.__name__}) != op.__name__]
    assert wrong == []


def test_emit_side_field_follows_next_buy_receipt():
    """发出点随行字段:策略器在发出买牌动作的同一拍写的 ``round_fresh_buys`` 行
    (来源名 ``CwDeployLogic``)随下一条买牌回执进它的动作节;后面没有买牌回执时
    落章内变化,注记的来源 = 表里的动作 op。"""
    def rows(tail: list[dict]) -> list[dict]:
        return [
            mkrow('t0', 'hp', 80, screen=_PREP),
            _effect('t1', 'round_fresh_buys', ['桂乃芬'], 'CwDeployLogic'),
            _effect('t2', 'gold', 48, 'CwActionBuyCardOp'),
            *tail,
        ]

    report, _ = build(rows([_buy('t3')]))
    scr = section_of_kind(report, 'node').screens[0]
    assert [(d.field, d.after) for d in scr.actions[0].deltas] \
        == [('round_fresh_buys', ['桂乃芬']), ('gold', 48)]
    assert scr.trailing_changes == []

    report, _ = build(rows([]))
    scr = section_of_kind(report, 'node').screens[0]
    assert scr.actions == []
    assert [(d.field, d.note) for d in scr.trailing_changes] \
        == [('round_fresh_buys', '(未认领,来源 CwActionBuyCardOp)'),
            ('gold', '(未认领,来源 CwActionBuyCardOp)')]
