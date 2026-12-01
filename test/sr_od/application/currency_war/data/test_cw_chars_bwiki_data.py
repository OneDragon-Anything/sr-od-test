"""cw_chars_bwiki_data 数据互恰:键集 ⊆ 名册 / 站位相容 / 键集与 GAPS 分打名册 / 抓取日期非空。

出处 = 生成器 gen_bwiki_chars.py 的键/GAPS 语义(数据文件模块头同源);主键为 (规范名, 费用),
与 cw_chars.CHARACTERS 严格对齐(含多费用档角色如星神★阿哈 4/5/7 费),锁的是键集 ∪ GAPS ==
全部注册表 (name, cost) 且互斥,防解析遗漏静默丢档。
"""

from sr_od.application.currency_war.data.cw_chars import CHARACTERS
from sr_od.application.currency_war.data.cw_chars_bwiki_data import (
    BWIKI_CHARS,
    BWIKI_FETCHED_AT,
    GAPS,
)

# 与生成器同口径的站位相容表(gen_bwiki_chars._POSITION_ALLOWED;此处独立复制,防测试依赖脚本加载)
_POSITION_ALLOWED = {'front': ('前台',), 'back': ('后台',), 'common': ('前台', '后台')}


def test_keys_and_gaps_subset_of_roster() -> None:
    roster = {(c.name, c.cost) for c in CHARACTERS}
    assert set(BWIKI_CHARS) <= roster
    assert set(GAPS) <= roster  # GAPS 也必须是规范 (name, cost) 对


def test_keys_and_gaps_partition_roster() -> None:
    """键集 ∪ GAPS == 名册 (name, cost) 且互斥:每条要么有数据要么在 GAPS,不落第三态。"""
    roster = {(c.name, c.cost) for c in CHARACTERS}
    keys = set(BWIKI_CHARS)
    assert not (keys & set(GAPS))
    assert keys | set(GAPS) == roster


def test_sides_nonempty_and_position_compatible() -> None:
    position_by_key = {(c.name, c.cost): c.position for c in CHARACTERS}
    for (name, cost), char in BWIKI_CHARS.items():
        assert char.name == name and char.cost == cost
        assert char.sides, f'{name}({cost}费): 键集条目必须至少一块已填侧(全空 = 该进 GAPS)'
        allowed = _POSITION_ALLOWED[position_by_key[(name, cost)]]
        assert all(s.title in allowed for s in char.sides), \
            f'{name}({cost}费): 已填侧 {sorted({s.title for s in char.sides})} 与注册表站位 {position_by_key[(name, cost)]} 不相容'


def test_fetched_at_nonempty() -> None:
    assert BWIKI_FETCHED_AT
