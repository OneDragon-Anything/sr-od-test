"""parse_region_type 认层类型纯函数的测试。"""

from __future__ import annotations

from sr_od.application.div_uni.operations.run.div_uni_run_utils import parse_region_type


def test_parse_region_type_cleans_progress_and_matches() -> None:
    """认层类型的纯函数:正常串、实机错字串(铸造站立体地名牌压住楼层行,
    读成「第一维面市穿造」,靠「造」字认出铸造)、带空格与全角括号/全角
    空格的串都认出;一个区域名都对不上、没读到字返回 None(不猜)。"""
    assert parse_region_type('(3/13) 第一位面-事件') == '事件'
    assert parse_region_type('(3/13) 第一维面市穿造') == '铸造'
    assert parse_region_type('（11/13）　第三位面-异常') == '异常'
    assert parse_region_type('（13/13）第三位面-储蓄间') == '储蓄间'
    assert parse_region_type('随便一行别的字') is None
    assert parse_region_type('') is None
    assert parse_region_type(None) is None
