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
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.obs.cw_briefing_obs import (
    clean_boss_names_by_lcs,
    is_disabled_affix_box,
    read_affixes_with_pos,
    read_oddity_partner_name,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext


def test_registered_new_season_company_passthrough_exact() -> None:
    """已注册规范名(含新赛季补注册公司)①段精确透传,禁 LCS 误归一。"""
    assert clean_boss_names_by_lcs(
        ['深渊育种科技', '铁盾安保集团', '钢铁意志集团']) == \
        ['深渊育种科技', '铁盾安保集团', '钢铁意志集团']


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


def test_briefing_extras_contain_oddity_partner_name(test_context: SrTestContext) -> None:
    """简报识别器 extras 含 ``oddity_partner_name`` 且归档帧读出「周天鸽」;
    extras_doc 有该键(extras 契约面,同 test_screen_recognizer_scan 键集口径)。"""
    from sr_od.application.currency_war.kernel.cw_obs_core import BRIEFING_SCREEN
    from sr_od.application.currency_war.obs.recognizers.briefing_recognizer import (
        BriefingRecognizer,
    )

    frame = _require_briefing_frame(test_context)
    recognizer = BriefingRecognizer()
    extras = recognizer.recognize(
        test_context, frame, test_context.screen_loader.get_screen(BRIEFING_SCREEN))
    assert extras['oddity_partner_name'] == '周天鸽'
    assert 'oddity_partner_name' in BriefingRecognizer.extras_doc


def test_disabled_affix_box_overlap_semantics() -> None:
    """禁用判定的框相交语义:token 框与任一禁止符 x 区间相交即禁用,不相交放行。

    区间端点为排他端(token 左缘 == 区间右端 = 不相交);空区间恒放行。"""
    assert is_disabled_affix_box(390, 410, [(387, 413)])
    assert is_disabled_affix_box(405, 450, [(387, 413)])     # 部分相交也算
    assert not is_disabled_affix_box(413, 430, [(387, 413)])  # 左缘贴右端 = 不相交
    assert not is_disabled_affix_box(390, 410, [])


def test_read_affixes_excludes_red_slash_disabled(test_context: SrTestContext) -> None:
    """词缀章叠红斜杠 = 被吸星魔王禁用 → 读数只报未禁词缀(fixture 词缀两禁一正常)。

    该帧左/中两枚(第二位面强化/霸占舞台)叠斜杠、右枚吸星魔王无斜杠;
    斜杠盖字致 OCR 丢字(「第面强化」「霸舞台」),锁「禁用判别不依赖名字
    完整性、被禁词缀整条退出读数」(extras/状态容器上游同一读链)。"""
    frame = _require_briefing_state_frame(test_context, '词缀两禁一正常')
    assert [n for n, _ in read_affixes_with_pos(test_context, frame)] == ['吸星魔王']


def test_read_affixes_reports_all_when_none_disabled(test_context: SrTestContext) -> None:
    """全未禁用帧(深底、三枚无斜杠)读数三枚俱全,禁用判别零误杀(fixture 词缀全未禁用)。"""
    frame = _require_briefing_state_frame(test_context, '词缀全未禁用')
    names = [n for n, _ in read_affixes_with_pos(test_context, frame)]
    assert len(names) == 3
    assert any('随从强化' in n for n in names)
    assert any('霸凌弱者' in n for n in names)
    assert any('库藏生锈' in n for n in names)


def test_read_affixes_red_badge_not_excluded(test_context: SrTestContext) -> None:
    """红底徽章(侵蚀·系负面词缀常态渲染)不得被禁用判别误杀(fixture 词缀红底徽章-侵蚀)。

    红底徽章的亮红碎片与禁止符同色同量级,锁环带纯暗门(禁止符环带全深底、
    红底碎片环带含红底)把两者分开;两枚词缀读数俱全。"""
    frame = _require_briefing_state_frame(test_context, '词缀红底徽章-侵蚀')
    names = [n for n, _ in read_affixes_with_pos(test_context, frame)]
    assert any('侵蚀·随从强化' in n for n in names)
    assert any('前台熄火' in n for n in names)
