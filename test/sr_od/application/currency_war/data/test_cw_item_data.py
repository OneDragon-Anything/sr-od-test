"""cw_item_data 道具注册表一致性。

出处 = cw_item_data.py 模块 docstring 与字段注释(分类/作用范围/来源的口径与
全集)+ cw_invest_data.py 注册表(投资策略/投资环境规范名)。

锁注册表自身一致与来源可溯源(静态数据跨表互恰校验,归测试不入 import 期):
1. 规范名不重复;别名不与任何规范名重复——别名撞名会让精确查询歧义;
2. category / scope 落在字段注释声明的全集内;
3. sources 引用的投资策略/投资环境名在 PLAZA_AUGMENTS / PLAZA_PORTALS
   在册——保证来源条目能反查到官方 config 口径的名字;
4. 每件道具登记的来源 = 官方效果全文里提到它的全部投资策略和投资环境——投资数据
   重跑以后来源变了,这里会红,提醒同步 cw_item_data.py。
"""

from sr_od.application.currency_war.data.cw_invest_data import (
    PLAZA_AUGMENTS,
    PLAZA_PORTALS,
)
from sr_od.application.currency_war.data.cw_item_data import ITEMS, Item

_CATEGORIES: frozenset[str] = frozenset({'消耗品', '武装箱', '邀请函', '聘用书', '秘典'})
_SCOPES: frozenset[str] = frozenset({'通用', '仅【开拓银轨】角色', '仅阿哈装备'})


def test_item_registry_consistency() -> None:
    """规范名唯一、别名不撞规范名、字段值在全集内、来源名可在投资注册表反查。"""
    names = {it.name for it in ITEMS}
    assert len(ITEMS) == len(names), '规范名重复'

    augment_names = {a.name for a in PLAZA_AUGMENTS}
    portal_names = {p.name for p in PLAZA_PORTALS}
    for it in ITEMS:
        assert it.category in _CATEGORIES, (it.name, it.category)
        assert it.scope in _SCOPES, (it.name, it.scope)
        for alias in it.aliases:
            assert alias not in names, (it.name, alias, '别名与规范名重复')
        for source in it.sources:
            if source.startswith('投资策略「'):
                assert source[len('投资策略「'):-1] in augment_names, (it.name, source)
            elif source.startswith('投资环境「'):
                assert source[len('投资环境「'):-1] in portal_names, (it.name, source)
            else:
                assert source.startswith('羁绊「'), (it.name, source)


def _norm(text: str) -> str:
    """去掉圆点和空格,配置效果文字和道具名的写法才对得上。"""
    for ch in ('•', '·', ' '):
        text = text.replace(ch, '')
    return text


def _mentions(effect: str, item: Item) -> bool:
    """官方效果文字有没有提到这件道具。

    先把比它名字更长的别的道具名换成占位符:「拆装扳手」才不会在「精密拆装扳手」
    「阿哈•拆装扳手」里被当成提到了。
    """
    text = _norm(effect)
    key = _norm(item.name)
    for other in ITEMS:
        other_key = _norm(other.name)
        if len(other_key) > len(key):
            text = text.replace(other_key, '□')
    return key in text


def test_item_sources_match_invest_registry() -> None:
    """登记的来源和官方效果全文对得上:两边的投资策略、投资环境名单完全一致。"""
    entries = [('投资策略', a.name, a.effect) for a in PLAZA_AUGMENTS]
    entries += [('投资环境', p.name, p.effect) for p in PLAZA_PORTALS]
    for it in ITEMS:
        expected = {f'{kind}「{name}」' for kind, name, effect in entries if _mentions(effect, it)}
        actual = {s for s in it.sources if not s.startswith('羁绊「')}
        assert actual == expected, (it.name, sorted(expected - actual), sorted(actual - expected))
