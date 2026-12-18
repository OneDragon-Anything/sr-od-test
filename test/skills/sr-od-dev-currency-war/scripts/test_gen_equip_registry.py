"""gen_equip_registry:BWIKI 页面 → 装备表条目的解析和归并(不联网、不读 .debug 缓存,页面源码内联)。

出处 = gen_equip_registry.py 里 parse_equip_templates / current_blocks / bwiki_entries 的注释(单一源)。

锁三件出过的事故形态:
1. 一页里有几个赛季的模板块(欢愉卡带页有「入画奇航」和「零和博弈」两块),只取当前版本那块——
   取错块就把上赛季的效果写进装备表。
2. 值为空的参数(「|获取方式=」)后面紧跟下一行,不能把下一行并进这个空值里——并了下一行的字段就丢了。
3. 按档分页的装备并成一条:一档一行,档位顺序 基础版 → LV.1、LV.2… → +;来处写 bwiki:<名字>;单页的基础属性拆进 props。

另锁一条设计约定(真实注册表对真实图标库):每条装备的模板按规范「模板」一节填,模板指到的图都在图标库里。
共用一张图的几条装备靠模板分组、再按角标选名字,模板填错或图标库缺图,认画面就认错或认不出。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_gen_module():
    """从仓库根定位 skills 脚本并加载(sr-od-test 独立仓,无包路径可达)。"""
    for anc in Path(__file__).resolve().parents:
        path = anc / 'skills' / 'sr-od-dev-currency-war' / 'scripts' / 'gen_equip_registry.py'
        if path.is_file():
            spec = importlib.util.spec_from_file_location('_gen_equip_registry_under_test', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise AssertionError('自 __file__ 向上找不到 gen_equip_registry.py(仓库根?)')


#_: 两季各一块的页面,形状照真实的欢愉卡带页(数值是编的,只看结构)
_TWO_SEASON_PAGE = (
    '{{面包屑|货币战争|装备一览}}\n'
    '==入画奇航==\n'
    '{{装备图鉴\n|名称={{PAGENAME}}\n|类型=骇客改件\n|标签=改件、输出\n|追加羁绊=\n'
    '|基础属性=速度增幅20%\n|赛季=入画奇航<!--零和博弈、入画奇航-->\n'
    '|描述=欢愉度提高40%。\n|介绍=\n|获取方式=\n|获取途径=上场银狼LV.999后随机出现的妙妙小工具\n'
    '|实装版本=4.7\n|适配角色=银狼LV.999\n}}\n'
    '==零和博弈==\n'
    '{{装备图鉴\n|名称={{PAGENAME}}\n|类型=骇客改件\n|基础属性=前台强度40%\n'
    '|描述=装备者加入「欢愉」羁绊。\n|实装版本=4.2\n|适配角色=银狼LV.999、银狼\n}}\n'
)
_PLUS_PAGE = (
    '{{装备图鉴\n|名称={{PAGENAME}}\n|类型=骇客改件\n|基础属性=速度增幅40%\n'
    '|描述=欢愉羁绊+1。\n|实装版本=4.7\n}}\n'
)


def test_multi_season_page_takes_current_block_only() -> None:
    gen = _load_gen_module()
    blocks = gen.parse_equip_templates(_TWO_SEASON_PAGE)
    assert [b['实装版本'] for b in blocks] == ['4.7', '4.2']
    # 嵌在模板里的 {{PAGENAME}} 不能把模板块截断;空值参数后面的「获取途径」要还在
    assert blocks[0]['名称'] == '{{PAGENAME}}' and blocks[0]['获取途径'] == '上场银狼LV.999后随机出现的妙妙小工具'
    assert gen.current_blocks(_TWO_SEASON_PAGE, '4.7', ('骇客改件',)) == [blocks[0]]
    assert gen.current_blocks(_TWO_SEASON_PAGE, '4.3', ('骇客改件',)) == []


def test_level_pages_merge_into_one_entry_with_one_line_each() -> None:
    gen = _load_gen_module()
    pages = {
        '欢愉卡带': _TWO_SEASON_PAGE,
        '欢愉卡带+': _PLUS_PAGE,
        '管理员手⬛？！': (
            '{{装备图鉴\n|名称={{PAGENAME}}\n|类型=骇客改件\n|介绍=<span style="color: #b4b4b4;">响指</span>\n'
            '|获取方式=\n|获取途径=银狼LV.999升至3费后随机出现\n'
            '|基础属性=前台强度99%、速度增幅99%\n|描述=\n|实装版本=4.7\n}}\n'
        ),
    }
    by_name = {e['name']: e for e in gen.bwiki_entries(pages, '4.7', ('骇客改件',))}
    # 装备名照页面名(= 游戏里的叫法)原样落,带符号也不改;别名另走 with_aliases
    assert set(by_name) == {'欢愉卡带', '管理员手⬛？！'}
    tape = by_name['欢愉卡带']
    assert tape['category'] == '骇客改件' and tape['source'] == 'bwiki:欢愉卡带'
    assert tape['effect'] == ('欢愉卡带：欢愉度提高40%。（基础属性 速度增幅20%）\\n'
                              '欢愉卡带+：欢愉羁绊+1。（基础属性 速度增幅40%）')
    hand = by_name['管理员手⬛？！']
    assert hand['source'] == 'bwiki:管理员手⬛？！' and hand['effect'] == ''
    assert hand['props'] == (('前台强度', '99%'), ('速度增幅', '99%'))


def test_aliases_come_from_the_alias_table_by_equipment_name() -> None:
    """别名按装备名查 EQUIP_ALIASES 填;没登记别名的条目别名是空的。"""
    gen = _load_gen_module()
    filled = {e['name']: e['aliases'] for e in gen.with_aliases(
        [{'name': '管理员手⬛？！'}, {'name': '欢愉卡带'}])}
    assert filled == {'管理员手⬛？！': ('管理员手套',), '欢愉卡带': ()}


def test_template_follows_shared_icon_and_alias() -> None:
    """模板:官方数据里图标地址相同的几条共用一张图,都写类别不带角标那一条的自带模板名(有别名用别名);
    没有图标地址的条目用自己的名字。图标核对按模板查:共用的那条不算缺图,模板指到的文件不存在才算。"""
    gen = _load_gen_module()
    filled = {e['name']: e['template'] for e in gen.with_templates([
        {'name': '管理员手⬛？！', 'category': '骇客改件', 'icon': 'u2', 'aliases': ('管理员手套',)},
        {'name': '随便骰子', 'category': '进阶装备', 'icon': 'u1', 'aliases': ()},
        {'name': '随便骰子·特权', 'category': '特权装备', 'icon': 'u1', 'aliases': ()},
        {'name': '精密拆装扳手', 'category': '简易装备', 'aliases': ()},
    ])}
    assert filled == {'管理员手⬛？！': '管理员手套', '随便骰子': '随便骰子',
                      '随便骰子·特权': '随便骰子', '精密拆装扳手': '精密拆装扳手'}


def test_shared_icon_group_without_exactly_one_badgeless_entry_is_rejected() -> None:
    """图标地址相同、却分不出谁是底(两条都不带角标)→ 报错:认画面时分不出这两条,不能写进注册表。"""
    gen = _load_gen_module()
    entries = [{'name': '甲', 'category': '进阶装备', 'icon': 'u1', 'aliases': ()},
               {'name': '乙', 'category': '进阶装备', 'icon': 'u1', 'aliases': ()}]
    try:
        gen.with_templates(entries)
    except ValueError as err:
        assert '甲' in str(err) and '乙' in str(err)
    else:
        raise AssertionError('两条都不带角标却共用一张图,生成器应当报错')


def test_icon_report_goes_by_template(tmp_path) -> None:
    gen = _load_gen_module()
    gen.ICON_DIR = tmp_path
    (tmp_path / '随便骰子.png').write_bytes(b'png')
    (tmp_path / '没人用.png').write_bytes(b'png')
    shared = [{'name': '随便骰子', 'template': '随便骰子', 'aliases': ()},
              {'name': '随便骰子·特权', 'template': '随便骰子', 'aliases': ()}]
    assert gen.icon_report(shared) == (['没人用'], [])
    assert gen.icon_report([{'name': '没有图的装备', 'template': '没有这张图', 'aliases': ()}]) == (
        ['没人用', '随便骰子'], ['没有图的装备'])


def test_strip_tags_drops_trailing_runtime_counter_line() -> None:
    """<variable> 运行时占位剥空后留下的「只剩标签」尾行要收掉(餐品改件「【饭店星级】：」实抓形态);
    正文里的合法「【名】：内容」行不动;换行分隔真换行与字面 \\n 两字串两种口径都收。"""
    gen = _load_gen_module()
    strip = gen._strip_tags
    assert strip('效果甲。<variable name=X format=i>') == '效果甲。'
    assert strip('效果甲。\\n\\n【饭店星级】：<variable name=X format=i>') == '效果甲。'
    assert strip('效果甲。\n\n【饭店星级】：') == '效果甲。'
    assert strip('每局游戏中，总星级计为【饭店星级】。效果甲。') == '每局游戏中，总星级计为【饭店星级】。效果甲。'
    assert strip('【饭店星级】：提升效果。') == '【饭店星级】：提升效果。'


def test_registry_templates_follow_rules_and_match_icon_library() -> None:
    """真实注册表对真实图标库:自己一张图的条目模板 = 第一个别名或装备名;共用一张图的几条里恰好一条类别不带角标、
    其余各带不同的角标,每一条的模板都写那一条的;图标库里的图和注册表的模板一一对应。版本更新重跑生成器以后
    图标地址变了、或图标库缺了图,这条会红。"""
    from sr_od.services.currency_war.currency_war_service import CurrencyWarService

    gen = _load_gen_module()
    cw = CurrencyWarService()

    def own(name: str, aliases: tuple[str, ...]) -> str:
        return aliases[0] if aliases else name

    def badge(category: str) -> str:
        basic = cw.equip_basic_names.get(category)
        return basic.badge if basic is not None else ''

    groups: dict[str, list] = {}
    for e in cw.equipments.values():
        assert e.template, f'{e.name} 没有模板'
        groups.setdefault(e.template, []).append(e)
    for members in groups.values():
        if len(members) == 1:
            assert members[0].template == own(members[0].name, members[0].aliases)
            continue
        base = [e for e in members if not badge(e.category)]
        assert len(base) == 1, f'共用模板 {members[0].template} 的几条里类别不带角标的不是恰好一条: {[e.name for e in members]}'
        badges = [badge(e.category) for e in members if e is not base[0]]
        assert all(badges) and len(set(badges)) == len(badges), [e.name for e in members]
        assert all(e.template == own(base[0].name, base[0].aliases) for e in members)
    # 第一栏恒空:图标库没有注册表不认的图。第二栏只许挂着等实机图标的手工登记件,图标入库后收回两栏都空
    surplus, missing = gen.icon_report([{'name': e.name, 'template': e.template} for e in cw.equipments.values()])
    assert surplus == []
    assert missing == ['金垃圾袋']
