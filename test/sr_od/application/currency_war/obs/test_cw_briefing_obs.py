"""简报 boss 读数归一(``clean_boss_names_by_lcs`` 两段转换)回归
(文件镜像 src cw_briefing_obs.py)。

锁的设计约定:**规范注册名走①段精确命中原样透传,不进 LCS 相似段**。
回归背景:图鉴 20 公司集外的新赛季公司(深渊育种科技)未注册时,
读数落入②段 LCS 相似匹配,因共享词素(深×科技)被误归一为
深穹智械科技——错名直写状态容器并进线分 boss 分量。注册后须精确
透传(注册面 = ``cw_enemy_data.BOSS_MECHANICS``)。

奇遇伙伴名读数(``read_oddity_partner_name``)用归档帧端到端锁
(area 从 screen_info 真读 + OCR rect 过滤 + 滤噪,契约 = src docstring)。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sr_od.application.currency_war.obs.cw_briefing_obs import (
    clean_boss_names_by_lcs,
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
