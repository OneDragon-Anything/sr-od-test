"""复盘渲染器:动作词表(被测 ``action_cn`` / ``ACTION_WORD_MAP``)。

动作 op 自写回执以后,回执的 ``op`` 一律写参数类名:会写回执的参数类名都要有中文词,
否则动作节标题退化成原类名。开放词表未命中原样显示(禁猜)。
"""

from __future__ import annotations

from test.tools.replay_render.harness import mod


def test_action_words_cover_param_class_names_that_write_receipts():
    """会写回执的参数类名逐个有词(选择族的词用玩家文档里的叫法);未命中原样显示。"""
    words = {
        # 选择族(动作 op 自己写回执的参数类)
        'CwActionPickSupplyParam': '补给选择',
        'CwActionPickEncounterParam': '遭遇选择',
        'CwActionPickInvestEnvParam': '投资环境',
        'CwActionPickInvestStrategyParam': '投资策略',
        'CwActionPickChimeraParam': '奇美拉选择',
        'CwActionSetDancePartnersParam': '梦境共舞',
        'CwActionPickModuleParam': '机心模组',
        'CwActionPickPlannerParam': '银狼策划',
        'CwActionPickBoxCardParam': '武装箱选卡',
        'CwActionPickExpertInviteParam': '专家邀请',
        'CwActionPickStarTomeParam': '秘典选卡',
        'CwActionPickAuraParam': '选主角光环',
        'CwActionRefreshChimeraParam': '刷新奇美拉候选',
        # 开拓商店
        'CwActionBuyTrainShopCardParam': '开拓商店买商品',
        'CwActionRefreshTrainShopParam': '开拓商店刷新',
        # 回执 op 从执行体 op 名改成参数类名(旧名的三条映射保留)
        'CwActionOpenShopParam': '开店', 'CwActionCloseShopParam': '收店',
        'CwOpOpenShop': '开店', 'CwActionCloseShopOp': '收店',
        # 存量回执(不改)
        'CwActionBuyCardParam': '买牌', 'CwActionSellBenchParam': '卖备战',
        'CwActionWearEquipParam': '穿装备', 'CwActionLevelUpParam': '升级',
        'CwActionStartBattleParam': '出战', 'CwActionCollectOreParam': '采晶矿',
        'CwActionSynthesisConfirmParam': '确认合成',
        'CwActionSynthesisCancelParam': '取消合成',
    }
    missing = {op: mod.action_cn(op) for op, word in words.items()
               if mod.action_cn(op) != word}
    assert missing == {}, missing
    assert mod.action_cn('WeirdFutureOp') == 'WeirdFutureOp'   # 未命中原样显示
