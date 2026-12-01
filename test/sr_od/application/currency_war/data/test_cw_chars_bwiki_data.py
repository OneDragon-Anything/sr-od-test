"""cw_chars_bwiki_data 数据互恰:键集 ⊆ 名册 / 站位相容 / 键集与 GAPS 分打名册 / 抓取日期非空。

出处 = 迭代 2026-12-01-cw-bwiki-charskills design §2.4;锁的是查询返回 `bwiki=None`
的语义承诺「名单见 GAPS」的全集性(键集 ∪ GAPS == 名册且互斥,防解析遗漏静默丢名)。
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
    roster = {c.name for c in CHARACTERS}
    assert set(BWIKI_CHARS) <= roster
    assert set(GAPS) <= roster  # GAPS 也必须是规范名(查角色按名 join)


def test_keys_and_gaps_partition_roster() -> None:
    """键集 ∪ GAPS == 名册且互斥:每个规范名要么有数据要么在 GAPS,不落第三态。"""
    roster = {c.name for c in CHARACTERS}
    keys = set(BWIKI_CHARS)
    assert not (keys & set(GAPS))
    assert keys | set(GAPS) == roster


def test_sides_nonempty_and_position_compatible() -> None:
    position_by_name: dict[str, str] = {}
    for c in CHARACTERS:
        position_by_name.setdefault(c.name, c.position)
    for name, char in BWIKI_CHARS.items():
        assert char.sides, f'{name}: 键集条目必须至少一块已填侧(全空 = 该进 GAPS)'
        allowed = _POSITION_ALLOWED[position_by_name[name]]
        assert all(s.title in allowed for s in char.sides), \
            f'{name}: 已填侧 {sorted({s.title for s in char.sides})} 与注册表站位 {position_by_name[name]} 不相容'


def test_fetched_at_nonempty() -> None:
    assert BWIKI_FETCHED_AT
