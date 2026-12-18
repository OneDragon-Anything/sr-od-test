"""id_mark 准确性 + 碰撞测试(重构自旧 test_get_match_screen_name)。

对 ``screens/`` 中央归档库的代表帧(默认每个画面目录一张 + 例外清单点名的帧,
全扫见 ``SR_TEST_ID_MARK_FULL``),验证每个**有 id_mark 的画面**:

1. **真阳性**:该画面 id_mark 在自家 fixture 全命中(``is_target_screen=True``);
2. **无碰撞**:别家 id_mark 画面**不会**在这张 fixture 全命中(否则两屏都 is_target_screen →
   bot 可能误识别)。

新增 / 改动画面后跑这个,能抓"id_mark 撞车" —— A 的 id_mark 文字 / 模板在 B 画面也全命中
→ A 与 B 撞车。修复:给撞车的屏加更独有的 id_mark(更长关键词 / 独有识别标志 / 第 2 个 id_mark)。

旧版只硬编码 ~16 屏验真阳性(``get_match_screen_name`` 返回正确名),抓不到碰撞;新版自动
发现全部 fixture + 加碰撞检查。

需完整 SR 数据栈(screen_info + 模板 + OCR),CI clean checkout 无 → 本地跑。
"""
import os
from pathlib import Path

import pytest

from one_dragon.base.screen import screen_utils
from test.conftest import SrTestContext

pytestmark = pytest.mark.skipif(
    bool(os.environ.get('CI')),
    reason='需完整 SR 数据栈(screen_info / 模板 / OCR),CI clean checkout 无;本地有数据则跑',
)


def _screens_dir() -> Path:
    """从本测试文件向上找中央归档库(含 ``<screen>/<state>.webp`` 的 ``screens/``)。

    注意:``sr-od-test/test/sr_od/screens/`` 是测试包目录(放 test_shared_screen_fixtures),
    也叫 screens 但没 webp —— 必须用 ``any(glob('*/*.webp'))`` 排除,找到真归档库
    ``sr-od-test/screens/``。
    """
    p = Path(__file__).resolve().parent
    for _ in range(6):
        cand = p / 'screens'
        if cand.is_dir() and any(cand.glob('*/*.webp')):
            return cand
        p = p.parent
    raise RuntimeError('未找到 screens/ 归档库(含 <screen>/<state>.webp)')


def _discover_fixtures() -> list[tuple[str, str]]:
    """自动发现 ``screens/<screen>/<state>.webp`` → (screen, state) 列表。

    screen = 目录名(= screen_info.screen_name);state = 文件名(不带后缀)。
    新建档 fixture 自动进测试,无需维护清单。
    """
    screens_dir = _screens_dir()
    return [
        (p.parent.name, p.stem)
        for p in sorted(screens_dir.glob('*/*.webp'))
    ]


_FIXTURES: list[tuple[str, str]] = _discover_fixtures()

# 默认只跑代表帧(每个画面目录一张 + 例外清单点名的帧):全部存档帧逐张解码、逐张比对占全量约二十秒。
# 加/删识别标志或模板后要全扫,设 SR_TEST_ID_MARK_FULL=1。
_FULL: bool = bool(os.environ.get('SR_TEST_ID_MARK_FULL'))

# 已知错档 fixture(归档目录 ≠ 画面实属屏):strict xfail 记录该缺口,修复后转 XPASS 会响,
# 提示移除本标记。2026-08-15 无名勋礼两张错档已迁移根治(webp 迁 screens/无名勋礼/ +
# 独立屏建档,详见 docs/game/screens/无名勋礼.md)。机制保留,供未来错档登记。
# 2026-08-29:通用「获得物品」弹窗帧错档两例(邮箱/委托领取后截到,标题被弹窗遮罩盖住,
# 帧实属通用获得物品弹窗而非宿主画面)。邮件一张已迁 screens/获得物品/邮件领取后.webp;
# 委托一张因被 test_assignments_app 作 mock 输入引用暂留原位,待获得物品屏建档后统一迁移。
_KNOWN_MISFILED: set[tuple[str, str]] = {
    ('委托', '委托领取弹窗'),
    # 货币战争一张:整页「主角光环与奇遇详情」画面,归在备战目录;被 test_identity_obs 当
    # 金币负例引用,暂留原位
    ('货币战争-备战', 'reward_gold_phase2_neg_ceiling'),
}

# 已知过时 fixture(游戏 UI 改版后元素消失,帧非当前版本典型态):strict xfail,
# 实机补拍后转 XPASS 会响,提示重拍并移除本标记。
_STALE_PENDING_RECAPTURE: set[tuple[str, str]] = set()

# 宿主画面 + 遮蔽态帧:弹窗/整页子态把宿主 id_mark 盖住或替换,宿主对这些帧
# is_precise 不成立属画面事实;弹窗与子态 areas 按建模决定挂宿主 yml(如
# 「标题-材料补全弹窗」被 4 个升级 op 作宿主 area 消费),帧留宿主目录。
# 真屏判定由消费 op 的专属 area 锚负责,不经 screen 匹配竞争。碰撞检查保留。
_HOST_COVERED_STATES: set[tuple[str, str]] = {
    # 材料补全弹窗(白底弹窗压暗行迹页,标题-行迹不可读)
    ('角色-行迹', '材料补全弹窗-一行材料'),
    ('角色-行迹', '材料补全弹窗-两行材料'),
    # 周本编队态 = 整页子态(左上角是「队伍7」,历战余响标题不在场;
    # 编队 areas 挂宿主 yml,消费 op 以队伍标题/开始挑战锚判定)
    ('挑战副本-历战余响', '编队态'),
    # 次数耗尽确认弹窗(通用「提示」弹窗族,宿主标题被模糊蒙层盖住)
    ('挑战副本-历战余响', '次数耗尽弹窗'),
    # 银轨商店开张备战态(位面末 BOSS 前):出战钮形态变体为「选择主角」横幅
    # (备战 id_mark 三锚之一物理不在场),棋盘主体/购买经验区域/前后台区域照常在场
    # —— 帧归备战目录正确,替换属画面事实非识别失败。碰撞面豁免见
    # _ALLOWED_DUAL_HIT 同帧条目。
    ('货币战争-备战', 'rail_badge_capsule_prep_r4'),
    ('货币战争-备战', 'equipped_confidence_injector_refit'),
    # 茶歇对话的选项卡两态(整页子态:对话箭头模板 id_mark 不在场属画面事实——
    # 选项卡子态已独立建档为 货币战争-茶歇对话-选项(身份锚 = 玩家头像∧选项返回),
    # 主循环按分发清单认它并派同一对话 op(入口双锚分流);卡态帧本档零命中、
    # 由选项档认领,设计语义自洽,帧留宿主目录。碰撞半边照跑(豁免见
    # _ALLOWED_DUAL_HIT 同帧条目)。
    ('货币战争-茶歇对话', '选择卡'),
    ('货币战争-茶歇对话', '选择卡确认'),
    # 备战的三张遮蔽态帧:「标识-前台区域」被浮层盖住属画面事实——聘用书选择弹窗
    # (bench_hire_letter_slot7_dialog)、星徽秘典弹窗(bench_star_tome_slot6_selected)、
    # 开拓商店面板(owned_bar_rail_badge);后台区域标志、购买经验区域照常在场。
    # 帧归备战目录正确,真屏判定由浮层画面自己的标志负责(双命中豁免见 _ALLOWED_DUAL_HIT 同帧条目)。
    ('货币战争-备战', 'bench_hire_letter_slot7_dialog'),
    ('货币战争-备战', 'bench_star_tome_slot6_selected'),
    ('货币战争-备战', 'owned_bar_rail_badge'),
    # 敌方信息弹窗(编队屏点首领卡箭头打开的整页子态,盖住宿主左上角标题):
    # 同一弹窗组件被货币战争备战 / 忘却之庭编队 / 末日幻影编队三个入口共用
    # (见 货币战争-敌人信息浮层.md),弹窗帧上入口独有锚(敌人难度横条)不在场,
    # 浮层画面对这些帧不再 is_precise;宿主 id_mark 被盖属画面事实,帧归宿主目录。
    ('忘却之庭-编队', '敌方信息-逐光捡金物竞天择其十'),
    ('末日幻影-编队', '敌方信息-节点一'),
    ('末日幻影-编队', '敌方信息-节点二'),
    # 获得物品页 = 快速通关弹窗点「确认」后的奖励覆盖页,盖住弹窗自己的标题
    # 「快速通关」(id_mark 不在场属画面事实;消费 op 以「点击空白处关闭」area
    # 锚判定本态,不经 screen 匹配竞争,见 虚构叙事-快速通关.md)。碰撞半边照跑。
    ('虚构叙事-快速通关', '获得物品页'),
    # 「无奖励」提示弹窗(通用提示弹窗族):弹出时宿主整页背景被高斯模糊,
    # 右上黄条与规则卡标题(周期演算 id_mark 双锚)不可读属画面事实;弹窗本体
    # 以「提示弹框-无奖励警告」等区域锚判定。碰撞半边照跑。
    ('差分宇宙-周期演算', 'no-reward-dialog'),
    # 对话读完态(箭头换成「选择」按钮):对话推进箭头模板 id_mark 不在场属
    # 画面事实(箭头只在还有未读对话时出现);消费 op 以「按钮-选择」锚判定
    # 本态。碰撞半边照跑。
    ('差分宇宙-事件对话', '读完待选择'),
    # 结算演出中帧(开场动画没放完,「前往结算」/「继续挑战」按钮还没出来,
    # 宿主的识别标志不在场);「这一页在自己的演出中帧上认不出」由
    # test_screen_match.py 的结算关键帧用例锁。
    ('货币战争-结算', '打赢后演出中'),
    ('货币战争-结算-终局', '轮败-点击空白加速'),
    # 开商店锁定态帧(玩家手操锁店,bot 流程不点锁):商店锁定钮变锁定形态,
    # 开商店识别标志之一(按钮-商店锁定,解锁态模板)物理不在场,收起/刷新/
    # 备战阶段三锚照常在场——帧归开商店目录正确,形态替换属画面事实非识别失败。
    ('货币战争-备战-开商店', '已锁定'),
    # 节点条-10局1-9首领当轮三帧(首帧/概要行帧/拾矿后):1-9 首领节点备战态带
    # 强制「选择主角」横幅,占住出战钮位(备战识别标志「按钮-出战」不在场),
    # 数据银行/数据统计/前台区域/后台区域照常在场——横幅变体画面已建档为
    # 货币战争-备战-选择主角,帧归备战目录正确,替换属画面事实非识别失败。
    # 碰撞面豁免见 _ALLOWED_DUAL_HIT 同帧条目。
    ('货币战争-备战', '节点条-10局1-9首领当轮-拾矿后'),
    ('货币战争-备战', '节点条-10局1-9首领当轮-概要行帧'),
    ('货币战争-备战', '节点条-10局1-9首领当轮-首帧'),
}

# 已知合法双命中(fixture 帧上父屏 id_mark 全可见):小型侧边 overlay 不遮父屏
# 任何 id_mark 元素,父屏(货币战争-备战)对这些帧 is_precise 属画面事实,不算撞车。
# (真正的撞车 = 双方都该 is_precise 但语义互斥;这三帧是「父屏 + 小浮窗」叠加态,
# 上层排除由 cw_obs_core.UPPER_SCREENS 两段式门负责,不经 screen 匹配竞争。)
_ALLOWED_DUAL_HIT: dict[tuple[str, str], set[str]] = {
    ('货币战争-备战-装备详情浮窗', 'equip_detail_roller'): {'货币战争-备战'},
    ('货币战争-备战-装备详情浮窗', 'equip_detail_synth_target'): {'货币战争-备战'},
    ('货币战争-备战-角色信息提示', 'char_detail'): {'货币战争-备战'},
    # 同一 overlay 的第二实例(狸猫台词卡帧,原误归备战目录已迁入):浮窗
    # 遮住后台右段但父屏 id_mark(前台区域)仍全可见,叠加态画面事实。
    ('货币战争-备战-角色信息提示', '后排9槽-cap7lv4-浮窗遮挡'): {'货币战争-备战'},
    # 菜单的省略号子菜单是小型 overlay,不遮菜单 id_mark(开拓等级) → 菜单对该帧
    # is_precise 属画面事实;上层排除由导航顺序/运行时上下文负责。
    ('菜单-更多', '展开'): {'菜单'},
    # 银轨胶囊备战态的「选择主角」横幅 = 备战出战钮的形态变体(位面末 BOSS 战前
    # 出战钮变「选择主角」,见画面档「货币战争-备战-选择主角」),非独立浮层 —— 变体屏
    # (货币战争-备战-选择主角)id_mark 对本帧全命中属画面事实;运行时该屏不在
    # CW_DISPATCH_SCREENS(主循环不按它分发,变体态主循环识别为非备战属存量
    # 未接线状态,由备战域后续接线批处置)。
    ('货币战争-备战', 'rail_badge_capsule_prep_r4'): {'货币战争-备战-选择主角'},
    ('货币战争-备战', 'equipped_confidence_injector_refit'): {'货币战争-备战-选择主角'},
    # 节点条-10局1-9首领当轮三帧同 rail_badge_capsule_prep_r4 条目口径:1-9 首领
    # 节点的「选择主角」横幅 = 备战出战钮的形态变体(变体屏 货币战争-备战-选择主角
    # 已建档,识别标志 = 按钮-选择主角 ∧ 前台区域),两锚与本帧同场全命中属画面
    # 事实;真阳性豁免见 _HOST_COVERED_STATES 同帧条目。
    ('货币战争-备战', '节点条-10局1-9首领当轮-拾矿后'): {'货币战争-备战-选择主角'},
    ('货币战争-备战', '节点条-10局1-9首领当轮-概要行帧'): {'货币战争-备战-选择主角'},
    ('货币战争-备战', '节点条-10局1-9首领当轮-首帧'): {'货币战争-备战-选择主角'},
    # 背包筛选面板是右侧抽屉 overlay,不遮父屏(背包-遗器)任何 id_mark
    # (背包/遗器标题在左上、分解按钮在面板外下方,均全可见)→ 父屏对
    # 面板帧 is_precise 属画面事实;运行时消歧:消费 op(SelectBagRelicOp)
    # 以面板自己的「筛选方案」区域命中作锚,不经 screen 匹配竞争。
    ('背包-遗器-筛选', '面板打开'): {'背包-遗器'},
    # 遗器替换页右侧筛选抽屉与背包遗器筛选抽屉同为同一抽屉组件:抽屉屏
    # (遗器-替换-筛选/背包-遗器-筛选)的 id_mark 与宿主标题在抽屉帧上全部
    # 同场,三屏同帧全命中属画面事实。运行时消歧:替换链消费 op 以宿主+
    # 抽屉 area 组合锚定,背包链以「筛选方案」区域命中作锚(见上)。
    ('遗器-替换', '筛选面板开'): {'背包-遗器-筛选', '遗器-替换-筛选'},
    ('遗器-替换', '筛选面板已清'): {'背包-遗器-筛选', '遗器-替换-筛选'},
    ('遗器-替换', '筛选面板带chip筛选后列表'): {'背包-遗器-筛选', '遗器-替换-筛选'},
    # 合成确认浮层 = 右上小浮层(✓/✕ 两钮锚),不遮备战 id_mark 锚:局 B 帧
    # 备战 id_mark 全可见属画面事实;另两帧(位面 1-9)「选择主角」横幅透出,
    # 变体屏 id_mark 同帧全命中同 rail_badge_capsule_prep_r4 条目口径。
    # 运行时消歧:本屏在浮层注册表 active 条目(UPPER_SCREENS 帧态门 +
    # cw_loop 分发分支),不经 screen 匹配竞争。
    ('货币战争-备战-合成确认', '合成确认浮层'): {'货币战争-备战-选择主角'},
    ('货币战争-备战-合成确认', '合成确认浮层-残留'): {'货币战争-备战-选择主角'},
    ('货币战争-备战-合成确认', '合成确认浮层-局B'): {'货币战争-备战'},
    # 虚构叙事选关的通关后整页布局(三星通关后右侧多出「星启模式」面板,三面
    # 纸鹤整体左移):宿主「虚构叙事-选关」的 id_mark(标题+奇珍琳琅)在通关后帧
    # 仍全可见,双命中属画面事实。运行时消歧:消费方以「文本-星启模式」面板锚
    # (通关后屏 id_mark)在场与否区分两布局——画面匹配传不传清单都按画面档
    # 加载序取先命中,不可依赖(已接线:PureFictionApp 进编队节点、backend
    # goto_screen 布局消歧表,见 虚构叙事-选关.md)。
    ('虚构叙事-选关-通关后', '三星通关后'): {'虚构叙事-选关'},
    ('虚构叙事-选关-通关后', '领奖后'): {'虚构叙事-选关'},
    # 忘却之庭选关的通关后整页布局(第 11 关通关后右侧多出「星启模式」面板,水晶带
    # 最右头往左让出面板位,两个水晶区域整体挪进通关后画面档):宿主「逐光捡金」的
    # id_mark(FH_TITLE+标题-混沌回忆行)在通关后帧仍全可见,双命中属画面事实。
    # 运行时消歧:进关 op「认布局」对每个布局画面单独调一次认画面(不依赖加载序);
    # 通用跳转 goto_screen 按布局消歧表把基础画面解析成通关后画面(见 逐光捡金-通关后.md)。
    ('逐光捡金-通关后', '选关屏-物竞天择-水晶带最右'): {'逐光捡金'},
    # 备战目录里的三张「备战 + 浮层」帧:浮层把备战的「前台区域」盖住(宿主 id_mark 不全在场,
    # 见 _HOST_COVERED_STATES 同帧条目),同时浮层自己那个画面的 id_mark 在帧上全可见——
    # 双命中是画面事实。运行时消歧:浮层画面各自在分发清单 / overlay 注册表里,模态优先。
    ('货币战争-备战', 'bench_hire_letter_slot7_dialog'): {'货币战争-备战-聘用书选择'},
    ('货币战争-备战', 'bench_star_tome_slot6_selected'): {'货币战争-星徽秘典弹窗'},
    ('货币战争-备战', 'owned_bar_rail_badge'): {'货币战争-备战-开拓商店'},
    # 茶歇对话目录的两张选项卡态帧与选项步档同帧(同源姬奇猫帧,选项步档独立建档后
    # 亦归档一份):选项档 id_mark(玩家头像∧选项返回)在该帧全命中属画面事实。
    # 运行时消歧:两档都在分发清单,选项步帧由选项档认领(op 入口双锚分流)。
    ('货币战争-茶歇对话', '选择卡'): {'货币战争-茶歇对话-选项'},
    ('货币战争-茶歇对话', '选择卡确认'): {'货币战争-茶歇对话-选项'},
    # 差分宇宙对局探索是在大世界(开放场景)里进行的会话:右上角的背包图标与
    # 大世界-普通同款且在场,父屏 id_mark 对这些帧全命中属画面事实。运行时
    # 消歧:差分宇宙 op 都以「楼层类型」(左上角进度行)锚判对局探索,不经
    # screen 匹配竞争(设计书 14/17:终点验证只用「楼层类型」)。
    ('差分宇宙-探索', '默认'): {'大世界-普通'},
    ('差分宇宙-探索', '战后'): {'大世界-普通'},
    ('差分宇宙-探索', '事件站'): {'大世界-普通'},
    ('差分宇宙-探索', '门口F提示'): {'大世界-普通'},
    ('差分宇宙-探索', '首领站出生点'): {'大世界-普通'},
    ('差分宇宙-探索', '首领战后'): {'大世界-普通'},
    ('差分宇宙-探索', '首领战后-第二位面'): {'大世界-普通'},
    ('差分宇宙-探索', '第二位面战斗站战后'): {'大世界-普通'},
    ('差分宇宙-探索', '挑战倒计时'): {'大世界-普通'},
    # 差分宇宙-挑战说明弹窗是盖在大世界开放场景上的中部横幅弹窗:不盖右上角的
    # 大世界图标与左上角的「楼层类型」行,父屏两家的 id_mark 对这些帧全命中属
    # 画面事实。运行时消歧:关弹窗逻辑以「文本-点击空白处关闭」区域命中按画面
    # 组认它(div_uni_notice_popup 的 NOTICE_SCREENS),不经 screen 匹配竞争。
    ('差分宇宙-挑战说明弹窗', '敲罐子挑战'): {'大世界-普通', '差分宇宙-探索'},
    ('差分宇宙-挑战说明弹窗', '火力倾泻挑战'): {'大世界-普通', '差分宇宙-探索'},
}


def _representative_fixtures() -> set[tuple[str, str]]:
    """代表帧:例外清单点名的帧 + 每个画面目录里按路径排序的第一张。"""
    picked: set[tuple[str, str]] = (
        set(_KNOWN_MISFILED) | set(_HOST_COVERED_STATES) | set(_ALLOWED_DUAL_HIT)
    )
    by_screen: dict[str, list[tuple[str, str]]] = {}
    for fixture in _FIXTURES:
        by_screen.setdefault(fixture[0], []).append(fixture)
    for fixtures in by_screen.values():
        picked.add(fixtures[0])
    return picked


_SELECTED: list[tuple[str, str]] = (
    list(_FIXTURES) if _FULL
    else [fixture for fixture in _FIXTURES if fixture in _representative_fixtures()]
)


@pytest.mark.parametrize(
    'screen,state',
    [
        pytest.param(s, st, marks=pytest.mark.xfail(
            reason='fixture 错档:实为无名勋礼面板屏(菜单识别标志不可见),待迁移+建模',
            strict=True,
        )) if (s, st) in _KNOWN_MISFILED else pytest.param(s, st, marks=pytest.mark.xfail(
            reason='fixture 过时:游戏 UI 改版后元素缺失,待实机补拍',
            strict=True,
        )) if (s, st) in _STALE_PENDING_RECAPTURE else (s, st)
        for s, st in _SELECTED
    ],
    ids=[f'{s}/{st}' for s, st in _SELECTED],
)
def test_id_mark(screen: str, state: str, test_context: SrTestContext) -> None:
    """每张 fixture:自家 id_mark 命中(真阳性)+ 别家 id_mark 不命中(无碰撞)。"""
    try:
        target = test_context.screen_loader.get_screen(screen)
    except Exception:
        # get_screen 对未建模画面抛「未找到画面」而非返 None(孤儿 fixture);
        # 这些屏已知未建模(如差分宇宙,见 docs/game/screens/README.md)→ skip
        pytest.skip(f'无 screen_info:{screen}(仅归档截图,未建 screen_info entry)')
    if target is None:
        pytest.skip(f'无 screen_info:{screen}(仅归档截图,未建 screen_info entry)')
    if not any(a.id_mark for a in target.area_list):
        pytest.skip(f'{screen} 无 id_mark(走模糊 top_n 匹配,不测 id_mark 碰撞)')

    img = test_context.load_screen(screen, state)

    # 1. 真阳性:自家 id_mark 在自家 fixture 全命中。
    #    遮蔽态帧(宿主+弹窗/整页子态)跳过本半边:宿主 id_mark 不在场属画面
    #    事实(见 _HOST_COVERED_STATES),碰撞半边照跑。
    if (screen, state) not in _HOST_COVERED_STATES:
        assert screen_utils.is_target_screen(test_context, img, screen_info=target), (
            f'{screen}/{state}:自家 id_mark 未全命中(真阳性失败 —— id_mark 过严 / '
            'fixture 非该屏典型态?自行核实)'
        )

    # 2. 无碰撞:别家 id_mark 画面不该在这张 fixture 全命中。
    #    能区分靠各屏 id_mark 互不重叠:备战 id_mark 含「前台区域」(overlay 会盖住),
    #    所以带浮层的帧里备战凑不齐 → 备战不是 is_precise → 不撞车;
    #    浮层自己的 id_mark 更独有,只在浮层帧全命中。
    collisions = []
    _exempt = _ALLOWED_DUAL_HIT.get((screen, state), set())
    for info in test_context.screen_loader.screen_info_list:
        if info.screen_name == screen or info.screen_name in _exempt \
                or not any(a.id_mark for a in info.area_list):
            continue
        if screen_utils.is_target_screen(test_context, img, screen_info=info):
            collisions.append(info.screen_name)
    assert not collisions, (
        f'{screen}/{state}:被别家画面 {collisions} 的 id_mark 全命中(撞车)'
        ' → 给本屏或撞车屏加更独有的 id_mark(更长关键词 / 独有识别标志 / 第 2 个 id_mark)'
    )
