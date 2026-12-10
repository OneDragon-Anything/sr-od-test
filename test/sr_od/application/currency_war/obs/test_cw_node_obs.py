"""补给节点读链(``cw_node_obs`` 卡名行三分类 + 归并纯函数)回归 + 遭遇节点一帧读数
(文件镜像 src cw_node_obs.py)。

锁的设计约定:
1. **卡名行文本优先判别**(``_classify_anchor_text``):角色名 roster
   精确命中 = char;含「武装箱」子串 = supply_box(变体分隔符兼容);
   其余 = unknown 保留原文(未知文本禁丢禁猜)。
2. **箱卡组合列**(``_group_supply_columns``):「箱+装备」是一个选项
   两物体(绷带猫奇遇改写形态,实机帧 fixture 锁全读真值)——箱名作
   列骨架识别标志,与角色识别标志同层;char 恒空(char 非空 = 可入席
   角色唯一判据,消费方布尔门天然安全)。
3. **既有角色布局不回归**:常规帧几何(char 卡/char-only)在扩字段后
   输出 char/equip/has_diamond 与旧契约逐值一致,新增 kind/anchor_text
   additive。
4. **遭遇节点一帧读数**(``read_encounter_frame``):难度档从卡标题「遭遇其X」读
   (「一」常被漏读,没数字 = 难度 1),按标题从左到右排;奖励 = 「奖励预览」带里
   离该卡最近的文字;「剩余次数:N」读出次数和文字中心,刷新圆钮 = 文字中心左移固定偏移。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from sr_od.application.currency_war.obs.cw_node_obs import (
    ENCOUNTER_REFRESH_BTN_DX,
    SUPPLY_ANCHOR_KIND_BOX,
    SUPPLY_ANCHOR_KIND_CHAR,
    SUPPLY_ANCHOR_KIND_UNKNOWN,
    EncounterFrameReading,
    _classify_anchor_text,
    _group_supply_columns,
    read_encounter_frame,
    read_invest_refresh_counts,
    read_supply_options,
)
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_CW = CurrencyWarService()

if TYPE_CHECKING:
    from test.conftest import SrTestContext


def test_classify_anchor_text_three_kinds() -> None:
    """三分类判别序:角色 roster 命中 → 武装箱子串 → unknown 保留原文。

    角色名取 roster 现值首条(生成器产物,赛季更新自动跟随,防写死退役名)。
    变体分隔符「阿哈·简易武装箱」(中点)与真值表「阿哈•简易武装箱」(bullet)
    渲染不一,子串判别两者都命中箱卡。
    """
    char_name = _CW.characters[0].name
    assert _classify_anchor_text(char_name) == (SUPPLY_ANCHOR_KIND_CHAR,
                                                char_name)
    # 名字里的间隔号被读成圆点:换成规范间隔号以后查注册表,给的是注册表规范名。
    assert _classify_anchor_text('丹恒•饮月') == (SUPPLY_ANCHOR_KIND_CHAR, '丹恒·饮月')
    assert _classify_anchor_text('丹恒·饮月') == (SUPPLY_ANCHOR_KIND_CHAR, '丹恒·饮月')
    assert _classify_anchor_text('简易武装箱') == (SUPPLY_ANCHOR_KIND_BOX,
                                                  '简易武装箱')
    assert _classify_anchor_text('进阶武装箱') == (SUPPLY_ANCHOR_KIND_BOX,
                                                  '进阶武装箱')
    assert _classify_anchor_text('阿哈·简易武装箱') == (SUPPLY_ANCHOR_KIND_BOX,
                                                       '阿哈·简易武装箱')
    # unknown = 未知效果改写的卡名(如绯绯狐「粉丝礼物」类),原文不丢不猜。
    assert _classify_anchor_text('粉丝礼物') == (SUPPLY_ANCHOR_KIND_UNKNOWN,
                                                '粉丝礼物')
    # 形近兜底:单字替换误读的名单名归位(「爻光」被 OCR 读成「交光」);
    # 名字带里的阵营名不误收(「开拓银轨」长度不等,相似分虽够但不进候选)。
    assert _classify_anchor_text('交光') == (SUPPLY_ANCHOR_KIND_CHAR, '爻光')
    assert _classify_anchor_text('开拓银轨') == (SUPPLY_ANCHOR_KIND_UNKNOWN,
                                                '开拓银轨')


# 210838 实机帧几何真值(绷带猫奇遇改写局:五列全为「简易武装箱+装备」
# 组合卡;坐标 = 1080p 游戏空间,卡名行 y≈565、装备名 y≈700,列距 ~352)。
_BOX_COMBO_ANCHORS: list[tuple[int, str, str]] = [
    (240, SUPPLY_ANCHOR_KIND_BOX, '简易武装箱'),
    (590, SUPPLY_ANCHOR_KIND_BOX, '简易武装箱'),
    (940, SUPPLY_ANCHOR_KIND_BOX, '简易武装箱'),
    (1290, SUPPLY_ANCHOR_KIND_BOX, '简易武装箱'),
    (1640, SUPPLY_ANCHOR_KIND_BOX, '简易武装箱'),
]
_BOX_COMBO_EQUIPS: list[tuple[int, int, str]] = [
    (262, 700, '光能电池'),
    (590, 700, '幸运星'),
    (940, 700, '轮滑鞋'),
    (1300, 700, '折叠小刀'),
    (1660, 700, '以太钻头'),
]


def test_group_supply_columns_box_combo() -> None:
    """箱卡组合列:箱名识别标志定列骨架,装备归簇,列 = 一个选项两物体。

    [索引定义] 断言序 = 画面物理列序(左→右)1 基,与 SupplyOption.slot
    同一坐标系(输入 anchors 已按 x 升序构造)。
    """
    out = _group_supply_columns(_BOX_COMBO_ANCHORS, _BOX_COMBO_EQUIPS)
    assert len(out) == 5
    for slot, (opt, _click_x) in enumerate(out, 1):
        assert opt.slot == slot
        assert opt.kind == SUPPLY_ANCHOR_KIND_BOX
        assert opt.char == ''            # 箱非角色,char 恒空
        assert opt.anchor_text == '简易武装箱'
        assert opt.has_diamond is False
    assert [opt.equip for opt, _ in out] == \
        ['光能电池', '幸运星', '轮滑鞋', '折叠小刀', '以太钻头']
    assert all(opt.extra_equips == () for opt, _ in out)


def test_group_supply_columns_char_layout_regression() -> None:
    """既有角色布局不回归:char 卡/char-only 列扩字段后旧值逐值一致。

    char 卡 → kind='char'、anchor_text 与 char 同值(roster 原文);
    char-only 列(人才储备类)→ equip=''、extra_equips=()。
    """
    char_name = _CW.characters[0].name
    anchors = [(240, SUPPLY_ANCHOR_KIND_CHAR, char_name),
               (590, SUPPLY_ANCHOR_KIND_CHAR, char_name)]
    equips = [(262, 700, '光能电池')]
    out = _group_supply_columns(anchors, equips)
    assert len(out) == 2
    opt0, _ = out[0]
    assert (opt0.kind, opt0.char, opt0.anchor_text, opt0.equip,
            opt0.extra_equips) == (SUPPLY_ANCHOR_KIND_CHAR, char_name,
                                   char_name, '光能电池', ())
    opt1, _ = out[1]
    assert (opt1.kind, opt1.char, opt1.anchor_text, opt1.equip,
            opt1.extra_equips) == (SUPPLY_ANCHOR_KIND_CHAR, char_name,
                                   char_name, '', ())


def test_group_supply_columns_unknown_keeps_text() -> None:
    """unknown 识别标志定列 + 原文保留(此前 roster 校验失败整列丢弃的信息
    损失修复);孤儿簇列(卡名行失读)维持 char='' 降级形。"""
    anchors = [(240, SUPPLY_ANCHOR_KIND_UNKNOWN, '粉丝礼物')]
    equips = [(262, 700, '幸运星')]
    out = _group_supply_columns(anchors, equips)
    assert len(out) == 1
    opt, _ = out[0]
    assert opt.kind == SUPPLY_ANCHOR_KIND_UNKNOWN
    assert opt.char == ''
    assert opt.anchor_text == '粉丝礼物'
    assert opt.equip == '幸运星'


def _require_box_combo_frame(test_context: SrTestContext) -> object:
    """加载箱卡组合帧;缺帧 skip(fixture = screens/货币战争-补给/
    supply_box_combo,绷带猫奇遇改写局实机帧)。"""
    if not test_context.has_screen('货币战争-补给', 'supply_box_combo'):
        pytest.skip('存档截图缺失:screens/货币战争-补给/supply_box_combo.webp')
    return test_context.load_screen('货币战争-补给', 'supply_box_combo')


def test_read_supply_options_box_combo_frame(test_context: SrTestContext) -> None:
    """210838 实机帧端到端(OCR 一次):五列全读为箱卡组合,旧链整列丢失
    → 现在箱名识别标志 + 装备组齐全。

    帧真值 = 亲自看图核对(五张卡同名「简易武装箱」,各带一件装备;
    装备集 = 光能电池/幸运星/轮滑鞋/折叠小刀/以太钻头,无钻)。
    """
    frame = _require_box_combo_frame(test_context)
    opts = read_supply_options(test_context, frame)   # type: ignore[arg-type]
    assert len(opts) == 5
    for slot, (opt, point) in enumerate(opts, 1):
        assert opt.slot == slot
        assert opt.kind == SUPPLY_ANCHOR_KIND_BOX
        assert opt.char == ''
        assert opt.anchor_text == '简易武装箱'
        assert opt.has_diamond is False
        assert point.y == 550   # 卡身点击 y(读链常量,与常规帧同值)
    # 装备按画面列序逐位锁;「折叠小刀」留繁简形变双态(OCR 引擎对「疊/叠」
    # 渲染敏感,实帧读繁体;上报侧归一层 LCS 相似可救回,读链保留原文)。
    equips = [opt.equip for opt, _ in opts]
    assert equips[0] == '光能电池' and equips[1] == '幸运星' \
        and equips[2] == '轮滑鞋' and equips[4] == '以太钻头'
    assert equips[3] in ('折叠小刀', '折疊小刀')


def test_read_supply_options_jiaoguang_frame(test_context: SrTestContext) -> None:
    """爻光样本帧端到端(实机 3-3 局补给十选二,fixture = supply_ten_jiaoguang):
    OCR 把「爻光」形近误读成「交光」,归名相似兜底把它归位成 char=爻光;
    其余九列读数与兜底前逐值一致(回归,真值 = 兜底前实跑 + 亲自看图核对)。
    """
    if not test_context.has_screen('货币战争-补给', 'supply_ten_jiaoguang'):
        pytest.skip('存档截图缺失:screens/货币战争-补给/supply_ten_jiaoguang.webp')
    frame = test_context.load_screen('货币战争-补给', 'supply_ten_jiaoguang')
    opts = read_supply_options(test_context, frame)   # type: ignore[arg-type]
    assert len(opts) == 10, '十选二帧十列全读(角色名行与阵营行各成一列)'
    rows = [(o.kind, o.char, o.equip, o.extra_equips, o.anchor_text)
            for o, _pt in opts]
    assert rows[8] == (SUPPLY_ANCHOR_KIND_CHAR, '爻光', '', (), '爻光'), \
        f'「交光」列应经相似兜底归位成爻光,实际 {rows[8]}'
    assert rows[0] == (SUPPLY_ANCHOR_KIND_CHAR, '白厄', '', (), '白厄')
    assert rows[1] == (SUPPLY_ANCHOR_KIND_UNKNOWN, '', '很硬的甲', (), '黄金大饭店')
    assert rows[2] == (SUPPLY_ANCHOR_KIND_CHAR, '风堇', '', (), '风堇')
    assert rows[3] == (SUPPLY_ANCHOR_KIND_UNKNOWN, '', '反螺旋舞步', (), '奇兽花园')
    assert rows[4] == (SUPPLY_ANCHOR_KIND_CHAR, '雪衣', '', (), '雪衣')
    assert rows[5] == (SUPPLY_ANCHOR_KIND_UNKNOWN, '', '战场进化手册', (), '仙舟舰队')
    assert rows[6] == (SUPPLY_ANCHOR_KIND_CHAR, '姬子·启行', '', (), '姬子·启行')
    assert rows[7] == (SUPPLY_ANCHOR_KIND_UNKNOWN, '', '热血沸腾拳', (), '开拓银轨')
    assert rows[9] == (SUPPLY_ANCHOR_KIND_UNKNOWN, '', '天基轨道炮', (), '千星商会')


def test_read_invest_refresh_counts_rereads_cropped_when_digit_missed(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """整图识别漏掉计数末尾细长的数字(读成「剩余次数：」,没有数字)时,对同一块区域先裁剪再识别
    补读一次,取读到的条数多的那次;整图识别读够了就不补(平时不多花时间)。"""
    calls: list[bool] = []

    def _stub(*, image, rect, color_range=None, crop_first=False):
        calls.append(crop_first)
        # 先裁剪再识别才读出末尾的数字;整图路径只有「剩余次数：」。
        text = '剩余次数：1' if crop_first else '剩余次数：'
        return [OcrMatchResult(c=1.0, x=701, y=966, w=137, h=33, data=text)]

    monkeypatch.setattr(test_context.ocr_service, 'get_ocr_result_list', _stub)

    assert [c for c, _x, _y in read_invest_refresh_counts(test_context, object(), 'env')] == [1]
    assert calls == [False, True]

    calls.clear()
    monkeypatch.setattr(test_context.ocr_service, 'get_ocr_result_list',
                        lambda **kw: calls.append(kw['crop_first'])
                        or [OcrMatchResult(c=1.0, x=701, y=966, w=137, h=33, data='剩余次数：2')])

    assert [c for c, _x, _y in read_invest_refresh_counts(test_context, object(), 'env')] == [2]
    assert calls == [False]


_ENCOUNTER_READING: EncounterFrameReading | None = None


def test_read_encounter_frame_two_cards_and_refresh_count(
    test_context: SrTestContext) -> None:
    """遭遇节点归档帧(screens/货币战争-遭遇节点/default.webp,真值 = 亲自看图核对):
    左卡「遭遇其一」奖励「金币」、右卡「遭遇其二」奖励「员工投影仪」;底行「剩余次数:1」。
    文字中心落在那一行文字上,刷新点落在它左边的圆钮上。真帧文字识别只跑一次(模块级缓存)。"""
    global _ENCOUNTER_READING
    if _ENCOUNTER_READING is None:
        if not test_context.has_screen('货币战争-遭遇节点', 'default'):
            pytest.skip('存档截图缺失:screens/货币战争-遭遇节点/default.webp')
        _ENCOUNTER_READING = read_encounter_frame(
            test_context, test_context.load_screen('货币战争-遭遇节点', 'default'))
    r = _ENCOUNTER_READING
    assert [(o.slot, o.difficulty, o.rewards) for o in r.options] == [
        (1, 1, ['金币']), (2, 2, ['员工投影仪'])]
    assert r.difficulty_unread == frozenset(), \
        '存档帧上两张卡的标题数字都读到了,没读出的集合是空'
    assert r.refresh_left == 1
    assert r.refresh_point is not None
    rx, ry = r.refresh_point
    assert 730 <= rx <= 845 and 880 <= ry <= 915, \
        f'文字中心应落在「剩余次数」那一行,实际 {r.refresh_point}'
    assert 655 <= rx + ENCOUNTER_REFRESH_BTN_DX <= 690, \
        f'刷新点应落在圆钮上,实际 x={rx + ENCOUNTER_REFRESH_BTN_DX}'
