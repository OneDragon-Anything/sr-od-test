"""简报 boss 读数归一(``clean_boss_names_by_lcs`` 两段转换)回归
(文件镜像 src cw_briefing_obs.py)。

锁的设计约定:**规范注册名走①段精确命中原样透传,不进 LCS 相似段**。
回归背景:图鉴 20 公司集外的新赛季公司(深渊育种科技)未注册时,
读数落入②段 LCS 相似匹配,因共享词素(深×科技)被误归一为
深穹智械科技——错名直写状态容器并进线分 boss 分量。注册后须精确
透传(注册面 = ``cw_enemy_data.BOSS_MECHANICS``)。

奇遇伙伴名读数(``read_oddity_partner_name``)用归档帧端到端锁
(area 从 screen_info 真读 + OCR rect 过滤 + 滤噪,契约 = src docstring)。

词缀禁用态读数(``read_affixes_with_pos`` 禁用过滤)用归档帧端到端锁:
词缀章叠红斜杠 = 被吸星魔王禁用,读数不报;红底徽章(侵蚀·系负面词缀)
是红底态常态渲染,不得被禁用判别误杀。

词缀名前面的图标字符要去掉:文字识别把词缀左边的图标认成符号或数字粘在名字前面
(「1忽快忽慢」「￥灼热轰炸」),带数字的还会被筛整条丢掉。期望写游戏里的真名,逐字比——
名字干不干净是读法自己的约定,不靠相似度放宽。

词缀名纠名(``clean_affix_names_by_lcs`` 两段:精确 / LCS 相似)与 boss 名归一同一套门:
读错字的样本归回名单里的原名,名单外、近分歧义的整批判失败。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from one_dragon.utils.str_utils import find_by_lcs
from sr_od.application.currency_war.obs.cw_briefing_obs import (
    clean_affix_names_by_lcs,
    clean_boss_names_by_lcs,
    is_disabled_affix_box,
    read_affixes_with_pos,
    read_briefing_frame,
    read_oddity_partner_name,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_briefing_observer import (
    BRIEFING_EXTRAS_DOC,
    briefing_extras_of,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext


def test_registered_new_season_company_passthrough_exact() -> None:
    """已注册规范名(含新赛季补注册公司)①段精确透传,禁 LCS 误归一。"""
    assert clean_boss_names_by_lcs(
        ['深渊育种科技', '赤月狩猎集团', '金筹博弈资本',
         '铁盾安保集团', '钢铁意志集团']) == \
        ['深渊育种科技', '赤月狩猎集团', '金筹博弈资本',
         '铁盾安保集团', '钢铁意志集团']


def _require_briefing_frame(test_context: SrTestContext) -> bytes:
    """加载简报归档帧;缺帧 skip(fixture = screens/货币战争-简报/default)。"""
    if not test_context.has_screen('货币战争-简报', 'default'):
        pytest.skip('存档截图缺失:screens/货币战争-简报/default.webp')
    return test_context.load_screen('货币战争-简报', 'default')


def _require_briefing_state_frame(test_context: SrTestContext, state: str) -> bytes:
    """按子态名加载简报归档帧;缺帧 skip(fixture = screens/货币战争-简报/<state>)。"""
    if not test_context.has_screen('货币战争-简报', state):
        pytest.skip(f'存档截图缺失:screens/货币战争-简报/{state}.webp')
    return test_context.load_screen('货币战争-简报', state)


def test_read_oddity_partner_name_from_archive(test_context: SrTestContext) -> None:
    """归档简报帧读「读区-奇遇名」:读出本局奇遇伙伴名「周天鸽」。

    读区矩形只含名牌行(上避开标签行、下避开说明行),标签「本局奇遇」
    与说明行不得混入读数。"""
    frame = _require_briefing_frame(test_context)
    assert read_oddity_partner_name(test_context, frame) == '周天鸽'


def test_briefing_frame_reading_and_extras_from_archive(test_context: SrTestContext) -> None:
    """认一遍:归档简报帧读出词缀、首领、敌人难度、奇遇伙伴名;给 agent 的结果由同一份读数拼出,
    键集和字段说明一致。首领给的是归一后的规范名(本帧「金筹博弈资本」已注册,整帧归一成功)。"""
    frame = _require_briefing_frame(test_context)

    reading = read_briefing_frame(test_context, frame)
    extras = briefing_extras_of(reading)

    assert [n for n, _ in reading.affixes_pos] == ['第二位面强化', '额外打击']
    assert reading.affixes_canonical == ['第二位面强化', '额外打击']
    assert len(reading.bosses) == 3
    assert reading.bosses == ['金筹博弈资本', '冷锋兵器工业', '增熵能源集团']
    # 「金筹博弈资本」注册后①段精确命中,整帧归一成功(此前未注册时本帧
    # bosses_canonical 为 None,简报观察整帧失败回主循环 = 简报屏死循环形态)。
    assert reading.bosses_canonical == reading.bosses
    assert reading.enemy_difficulty == 35
    assert find_by_lcs('周天鸽', reading.oddity_partner_name, percent=0.8)
    assert set(extras) == set(BRIEFING_EXTRAS_DOC)
    assert extras['affixes'] == ['第二位面强化', '额外打击'] and extras['bosses'] == reading.bosses
    assert extras['enemy_difficulty'] == 35 and extras['oddity_partner_name'] == reading.oddity_partner_name


def test_unlisted_name_sharing_two_chars_is_not_forced_onto_a_listed_one() -> None:
    """注册名之间共享词素不互相误归(「金筹博弈资本」与「猎星资本」共用「资本」):
    两个都是注册名,①段各自精确透传;名单外的名字两段皆不中,整批判失败;
    名单里的名字读错一个字,照常归回原名。"""
    assert clean_boss_names_by_lcs(['金筹博弈资本', '猎星资本']) == \
        ['金筹博弈资本', '猎星资本']
    assert clean_boss_names_by_lcs(['冷锋兵口工业', '增熵能源集团']) == ['冷锋兵器工业', '增熵能源集团']
    assert clean_boss_names_by_lcs(['根本没这公司']) is None


def test_stuck_frame_briefing_bosses_resolve(test_context: SrTestContext) -> None:
    """卡死帧回归(自动局简报屏死循环现场帧):三名首领全部归一成功。

    帧内「金筹博弈资本」为名单外新公司时,本帧观察整帧失败、画面 op 回主循环
    重读不止 = 简报屏死循环;注册后同一帧整帧归一通过。"""
    frame = _require_briefing_state_frame(test_context, '卡死帧-首领含金筹博弈资本')
    reading = read_briefing_frame(test_context, frame)
    assert reading.bosses == ['金筹博弈资本', '深穹智械科技', '绘师家族产业']
    assert reading.bosses_canonical == reading.bosses


def test_chiyue_frame_briefing_bosses_resolve(test_context: SrTestContext) -> None:
    """「赤月狩猎集团」帧(另一位新赛季公司):三名首领全部归一成功。"""
    frame = _require_briefing_state_frame(test_context, '首领含赤月狩猎集团')
    reading = read_briefing_frame(test_context, frame)
    assert reading.bosses == ['猎星资本', '赤月狩猎集团', '深穹智械科技']
    assert reading.bosses_canonical == reading.bosses


def test_clean_affix_names_exact_and_real_misreads() -> None:
    """词缀读数纠名:名单里的名字(含「侵蚀·」带点全名)①段精确透传;实机读错样本
    (繁体「強」/形近「仕」/近义「柔软」)②段归回名单里的原名;顺序原样保留。"""
    assert clean_affix_names_by_lcs(
        ['随从强化', '侵蚀·随从强化', '供不应求']) == ['随从强化', '侵蚀·随从强化', '供不应求']
    assert clean_affix_names_by_lcs(
        ['随从強化', '第一位面强仕', '柔软无力']) == ['随从强化', '第一位面强化', '软弱无力']


def test_clean_affix_names_rejects_unlisted_and_ambiguous() -> None:
    """纠名失败语义:名单外的名字(「熄火」是几个「之熄火」词缀的公共尾截,
    「根本没这个词缀」名单外)两段皆不中 → 整批失败;「高费审美」读坏成与
    「低费审美」同分(「中费审美」两边都 0.75)时近分歧义,同判失败,禁取最高分。"""
    assert clean_affix_names_by_lcs(['供不应求', '熄火']) is None
    assert clean_affix_names_by_lcs(['根本没这个词缀']) is None
    assert clean_affix_names_by_lcs(['中费审美']) is None


def test_disabled_affix_box_overlap_semantics() -> None:
    """禁用判定的框相交语义:token 框与任一禁止符 x 区间相交、或贴着区间(6 像素内)即禁用,离得远放行。

    禁止符盖住字时,文字识别会把同一枚词缀章的字拆成左右两块,贴着符的沿(实测左块的右缘
    正好是区间的左端),所以贴着也算;相邻两枚词缀章之间隔着几十像素,不会被放宽误并。
    空区间恒放行。"""
    assert is_disabled_affix_box(390, 410, [(387, 413)])
    assert is_disabled_affix_box(405, 450, [(387, 413)])     # 部分相交也算
    assert is_disabled_affix_box(344, 387, [(387, 413)])     # 右缘贴左端 = 被拆出的左块
    assert is_disabled_affix_box(413, 430, [(387, 413)])     # 左缘贴右端同理
    assert not is_disabled_affix_box(425, 470, [(387, 413)])  # 离符 12 像素 = 另一枚词缀章
    assert not is_disabled_affix_box(390, 410, [])


def test_read_affixes_excludes_red_slash_disabled(test_context: SrTestContext) -> None:
    """词缀章叠红斜杠 = 被吸星魔王禁用 → 读数只报未禁词缀(fixture 词缀两禁一正常)。

    该帧左/中两枚(第二位面强化/霸占舞台)叠斜杠、右枚吸星魔王无斜杠;
    斜杠盖字致 OCR 丢字(「第面强化」「霸舞台」),锁「禁用判别不依赖名字
    完整性、被禁词缀整条退出读数」(extras/状态容器上游同一读链)。"""
    frame = _require_briefing_state_frame(test_context, '词缀两禁一正常')
    assert [n for n, _ in read_affixes_with_pos(test_context, frame)] == ['吸星魔王']


def test_read_affixes_reports_all_when_none_disabled(test_context: SrTestContext) -> None:
    """全未禁用帧(深底、三枚无斜杠)读数三枚俱全,禁用判别零误杀(fixture 词缀全未禁用)。
    「霸凌弱者」左边的图标被认成一个符号:名字里不带它。"""
    frame = _require_briefing_state_frame(test_context, '词缀全未禁用')
    names = [n for n, _ in read_affixes_with_pos(test_context, frame)]
    assert names == ['随从强化', '霸凌弱者', '库藏生锈']


def test_read_affixes_strips_icon_glued_to_name(test_context: SrTestContext) -> None:
    """本赛季的帧(fixture 词缀三枚-图标粘连):三个词缀都读出来,名字不带图标字符;
    三个首领都在名单里,归一成功。

    这一帧上中间那个词缀的图标被认成数字「1」,右边那个被认成「￥」;名字里的图标字符
    带着数字的,会被「名字不含数字」那条筛掉。"""
    frame = _require_briefing_state_frame(test_context, '词缀三枚-图标粘连')
    reading = read_briefing_frame(test_context, frame)
    assert [n for n, _ in reading.affixes_pos] == ['第三位面强化', '忽快忽慢', '灼热轰炸']
    assert reading.bosses == ['火花网络传媒', '凛冬经贸联合体', '深穹智械科技']
    assert reading.bosses_canonical == reading.bosses
    assert reading.enemy_difficulty == 51


def test_read_affixes_red_badge_not_excluded(test_context: SrTestContext) -> None:
    """红底徽章(侵蚀·系负面词缀常态渲染)不得被禁用判别误杀(fixture 词缀红底徽章-侵蚀)。

    红底徽章的亮红碎片与禁止符同色同量级,锁环带纯暗门(禁止符环带全深底、
    红底碎片环带含红底)把两者分开;两枚词缀读数俱全。"""
    frame = _require_briefing_state_frame(test_context, '词缀红底徽章-侵蚀')
    names = [n for n, _ in read_affixes_with_pos(test_context, frame)]
    assert any('侵蚀·随从强化' in n for n in names)
    assert any('前台熄火' in n for n in names)
