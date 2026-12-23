"""parse_station_progress 认站数纯函数的测试。"""

from __future__ import annotations

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    parse_station_progress,
)


def test_parse_station_progress_rules() -> None:
    """认站数的纯函数(设计见 docs/develop/sr_od/application/div_uni/run-game.md
    的「认层」一节):正常串、全角括号/
    全角斜杠、带空格的都读出(当前站, 总站);斜杠被文字识别读坏的两种
    样子按「当前站连着固定总站」的形状反推,切法恰好一种才算——「1113」
    切成(11,13)与(1,13)都合法,分不清回空;总站不是一局站数、当前站越界、
    没括号也没数字、没读到字都回空。"""
    assert parse_station_progress('(3/13) 第一位面-事件') == (3, 13)
    assert parse_station_progress('（3／13）') == (3, 13)
    assert parse_station_progress(' ( 11 / 13 ) 第三位面-战斗') == (11, 13)
    # 斜杠没了:当前站连着总站
    assert parse_station_progress('(113)') == (1, 13)
    assert parse_station_progress('(1313)') == (13, 13)
    # 斜杠被读成 1:当前站、1、总站三段连着
    assert parse_station_progress('(13113)') == (13, 13)
    assert parse_station_progress('(11113)') == (11, 13)
    assert parse_station_progress('(1113)') is None
    assert parse_station_progress('第三位面-战斗') is None
    assert parse_station_progress('(第三位面-战斗)') is None
    assert parse_station_progress('(14/13)') is None
    assert parse_station_progress('(3/18)') is None
    assert parse_station_progress('') is None
    assert parse_station_progress(None) is None
