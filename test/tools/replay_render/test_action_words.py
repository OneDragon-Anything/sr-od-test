"""复盘渲染器:动作词表(被测 ``action_cn`` / ``ACTION_WORD_MAP``)。

动作 op 自写回执以后,回执的 ``op`` 一律写参数类名:动作 op 注册表里的每一个参数类
都要有中文词,否则动作节标题退化成原类名。开放词表未命中原样显示(禁猜)。
"""

from __future__ import annotations

from test.tools.replay_render.harness import mod


def test_action_words_cover_param_class_names_that_write_receipts():
    """参数类名的中文词逐个对(选择族的词用玩家文档里的叫法,开件与工具用游戏里的道具名);
    未命中原样显示。"""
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
        'CwActionPickHireLetterParam': '聘用书选卡',
        # 开拓商店
        'CwActionBuyTrainShopCardParam': '开拓商店买商品',
        'CwActionRefreshTrainShopParam': '开拓商店刷新',
        # 回执 op 从执行体 op 名改成参数类名(旧名的映射保留给旧档案)
        'CwActionOpenShopParam': '开店', 'CwActionCloseShopParam': '收店',
        'CwOpOpenShop': '开店', 'CwActionCloseShopOp': '收店',
        'CwActionDeployMoveParam': '换位', 'CwActionMoveUnitParam': '换位',
        # 备战与商店域的其余动作
        'CwActionBuyCardParam': '买牌', 'CwActionSellBenchParam': '卖备战',
        'CwActionSellDeployedParam': '卖上阵', 'CwActionRefreshShopParam': '刷新商店',
        'CwActionWearEquipParam': '穿装备', 'CwActionLevelUpParam': '升级',
        'CwActionStartBattleParam': '出战', 'CwActionCollectOreParam': '采晶矿',
        'CwActionOpenBoxParam': '开武装箱', 'CwActionOpenTomeParam': '开秘密典籍',
        'CwActionOpenBookcardParam': '开书册卡',
        'CwActionFurnaceUseParam': '用冶金炉', 'CwActionLuckyTokenUseParam': '用好运令牌',
        'CwActionSynthesisConfirmParam': '确认合成',
        'CwActionSynthesisCancelParam': '取消合成',
    }
    missing = {op: mod.action_cn(op) for op, word in words.items()
               if mod.action_cn(op) != word}
    assert missing == {}, missing
    assert mod.action_cn('WeirdFutureOp') == 'WeirdFutureOp'   # 未命中原样显示


def test_action_words_cover_every_registered_param_class():
    """词表覆盖动作 op 注册表的每一个参数类:注册表再添一行而词表没跟上时测试红。"""
    from sr_od.application.currency_war.operations.cw_op.cw_action_registry import (
        _REGISTRY,
    )

    missing = sorted(cls.__name__ for cls in _REGISTRY
                     if mod.action_cn(cls.__name__) == cls.__name__)
    assert missing == [], f'这些参数类没有中文词,动作节标题会退化成原类名: {missing}'
