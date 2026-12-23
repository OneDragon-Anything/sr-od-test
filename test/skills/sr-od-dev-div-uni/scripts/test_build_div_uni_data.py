"""build_div_uni_data 事件表部分的生成器单测。

口径单一源 = skills/sr-od-dev-div-uni/scripts/build_div_uni_data.py 模块头;
变体挑选规则出处 = 该模块 ``_VARIANT_PRIORITY``(乐园漫记 > 人间喜剧与千面英雄共享 >
千面英雄 > 基础)。测试输入是自造的小 wikitext 字符串常量(仿 BWIKI 事件页的
模拟宇宙事件2 / 模拟宇宙事件选项2 模板形态),零网络零真实落盘。

锁三件事:
1. 变体挑选:同槽位乐园漫记变体优先(共享/千面/基础在场也不翻盘)、跨槽位平铺成列表、
   无标注基础变体回退、写了模式却不含任何差分宇宙赛季的基础变体不选、
   模式值里的页面源码注释切分前去掉、也不参与变体挑选的赛季判断、
   同标题合并时一字不差的说明只拼一次、颜色与图标模板清洗进 title/desc;
2. 覆盖表三种事:补录整个事件 / 补一个选项 / 改一条文字(source 与 bwiki_text 落对);
3. 校验与覆盖表定位报错:名称重复(统一写法) / 没有选项 / 空标题行 / 标题行重复 /
   来源枚举 / 补录重名 / 补选项定位不到事件 / 改文字定位不到选项。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_build_module():
    """从仓库根定位 skills 脚本并加载(sr-od-test 独立仓,无包路径可达)。"""
    for anc in Path(__file__).resolve().parents:
        p = anc / 'skills' / 'sr-od-dev-div-uni' / 'scripts' / 'build_div_uni_data.py'
        if p.is_file():
            spec = importlib.util.spec_from_file_location('_build_div_uni_data_under_test', p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise AssertionError('自 __file__ 向上找不到 build_div_uni_data.py(仓库根?)')


_g = _load_build_module()

# 页面 1:同一槽位并置 乐园漫记 / 千面英雄 / 模拟宇宙系三种变体,外加无标注基础槽位
_PAGE_LEYMJ_FIRST = '''{{模拟宇宙事件2
|名称=测试事件
|模式=人间喜剧、千面英雄、乐园漫记
|类型=事件
|实装版本=4.1
|剧情对话=
  {{模拟宇宙事件选项2
  |选项1=基础选项。
  |内容1=基础内容
  |模式1=模拟宇宙、寰宇蝗灾、黄金与机械
  |选项-千面英雄1=千面专属。
  |内容-千面英雄1=千面内容
  |模式-千面英雄1=千面英雄
  |选项-乐园1=乐园专属。
  |内容-乐园1=乐园内容
  |模式-乐园1=乐园漫记
  |选项2=离开。
  |内容2=获得{{图标/奇物|小|测试奇物}}。
  }}
}}
'''

# 页面 2:无乐园漫记标签,共享变体(人间喜剧+千面英雄+乐园漫记)优先于千面专属
_PAGE_SHARED = '''{{模拟宇宙事件2
|名称=共享事件
|模式=人间喜剧、千面英雄、乐园漫记
|类型=事件
|剧情对话=
  {{模拟宇宙事件选项2
  |选项-千面英雄1=千面专属。
  |内容-千面英雄1=千面内容
  |模式-千面英雄1=千面英雄
  |选项-差分1=共享选项。
  |内容-差分1=共享内容
  |模式-差分1=人间喜剧、千面英雄、乐园漫记
  }}
}}
'''

# 页面 3:一个槽位只有写了纯模拟宇宙系模式的基础变体,另一个槽位是无模式标注的基础变体
_PAGE_BASE_PURE_SIM = '''{{模拟宇宙事件2
|名称=兜底过滤事件
|模式=乐园漫记
|类型=事件
|剧情对话=
  {{模拟宇宙事件选项2
  |选项1=纯模拟选项。
  |内容1=纯模拟内容
  |模式1=模拟宇宙、寰宇蝗灾、黄金与机械
  |选项2=无标注选项。
  |内容2=无标注内容
  }}
}}
'''

# 页面 4:变体标签是不可知域,「乐园漫记」只出现在它模式值后面的页面注释里
# (注释行在下个参数出现以前,整段都算模式参数的值,和 BWIKI 页面实际写法一致)
_PAGE_UNKNOWABLE_COMMENT = '''{{模拟宇宙事件2
|名称=注释陷阱事件
|模式=乐园漫记
|类型=事件
|剧情对话=
  {{模拟宇宙事件选项2
  |选项-不可知域1=四处乱蹦，探索隐藏砖块！
  |内容-不可知域1=有80%的概率获得4个随机1星组件。
  |模式-不可知域1=不可知域

  <!-- 乐园漫记 -->
  }}
}}
'''

_RAW = {
    '测试事件': {
        'printouts': {
            '名称': ['测试事件'],
            '模式': ['模拟宇宙', '人间喜剧', '千面英雄', '乐园漫记'],
            '类型': ['事件'],
            '实装版本': ['4.1'],
        },
    },
    '共享事件': {
        'printouts': {
            '名称': ['共享事件'],
            '模式': ['人间喜剧', '千面英雄', '乐园漫记'],
            '类型': ['事件'],
        },
    },
    '兜底过滤事件': {
        'printouts': {
            '名称': ['兜底过滤事件'],
            '模式': ['乐园漫记'],
            '类型': ['事件'],
        },
    },
    '注释陷阱事件': {
        'printouts': {
            '名称': ['注释陷阱事件'],
            '模式': ['乐园漫记'],
            '类型': ['事件'],
        },
    },
}


def _build_events_from_pages() -> list[dict]:
    pages = {
        _g.safe_filename('测试事件'): _PAGE_LEYMJ_FIRST,
        _g.safe_filename('共享事件'): _PAGE_SHARED,
    }
    return _g.build_events(_RAW, pages)


def test_build_events_picks_leymj_variants() -> None:
    """同槽位按变体优先级取乐园漫记口径(乐园 > 差分共享 > 千面,模拟宇宙系不参选);跨槽位平铺;无标注槽位兜底。"""
    events = _build_events_from_pages()
    assert len(events) == 2
    by_name = {e['name']: e for e in events}

    event = by_name['测试事件']
    assert event['category'] == '事件'
    assert event['version'] == '4.1'
    assert event['seasons'] == ['人间喜剧', '千面英雄', '乐园漫记']
    assert event['source'] == 'bwiki'

    options = event['options']
    assert len(options) == 2
    first = options[0]
    assert first['idx'] == 1
    assert first['title'] == '乐园专属。', '同槽位乐园漫记变体优先,不取千面/模拟宇宙系'
    assert first['desc'] == '乐园内容'
    assert first['modes'] == ['乐园漫记']
    assert first['source'] == 'bwiki'
    assert first['bwiki_text'] is None

    second = options[1]
    assert second['idx'] == 2
    assert second['title'] == '离开。', '无标注槽位走基础变体'
    assert second['desc'] == '获得测试奇物。', '图标模板清洗成图标名'
    assert second['modes'] == []

    shared_options = by_name['共享事件']['options']
    assert len(shared_options) == 1
    assert shared_options[0]['title'] == '共享选项。', '无乐园标签时取人间喜剧与千面英雄共享变体'
    assert shared_options[0]['modes'] == ['人间喜剧', '千面英雄', '乐园漫记']


def test_build_events_base_fallback_skips_pure_sim_variant() -> None:
    """基础变体兜底:写了模式却不含任何差分宇宙赛季的不选(槽位丢弃);
    无模式标注的基础变体照常兜底。"""
    pages = {_g.safe_filename('兜底过滤事件'): _PAGE_BASE_PURE_SIM}
    events = _g.build_events({'兜底过滤事件': _RAW['兜底过滤事件']}, pages)
    assert len(events) == 1
    assert [o['title'] for o in events[0]['options']] == ['无标注选项。']


def test_pick_slot_options_strips_html_comment_in_mode() -> None:
    """模式值里的页面源码注释(<!-- -->)切分前去掉,注释里的模式名不混进 modes。"""
    options = _g._pick_slot_options({
        '选项-乐园1': '四处乱蹦，探索隐藏砖块！',
        '内容-乐园1': '隐藏内容',
        '模式-乐园1': '乐园漫记\n\n  <!-- 不可知域 -->',
    })
    assert len(options) == 1
    assert options[0]['modes'] == ['乐园漫记']


def test_build_events_season_in_comment_does_not_select_variant() -> None:
    """变体标签是不可知域、「乐园漫记」只出现在页面注释里的变体:
    去掉注释后不含任何差分宇宙赛季,不参选(槽位丢弃)。"""
    pages = {_g.safe_filename('注释陷阱事件'): _PAGE_UNKNOWABLE_COMMENT}
    events = _g.build_events({'注释陷阱事件': _RAW['注释陷阱事件']}, pages)
    assert len(events) == 1
    assert events[0]['options'] == []


def test_merge_duplicate_options_skips_identical_desc() -> None:
    """同标题选项合并:和已拼进去的一字不差的说明不再重复拼。"""
    options = [
        {'title': '选一个。', 'desc': '甲', 'modes': []},
        {'title': '选一个。', 'desc': '乙', 'modes': []},
        {'title': '选一个。', 'desc': '甲', 'modes': []},
    ]
    merged = _g._merge_duplicate_options(options)
    assert len(merged) == 1
    assert merged[0]['desc'] == '甲 / 乙'


def test_apply_event_overrides_three_kinds() -> None:
    """覆盖表三种事:改文字(source=override + bwiki_text 留原文)、补选项(manual、排尾部)、补录整个事件。"""
    events = _build_events_from_pages()
    events = [e for e in events if e['name'] == '测试事件']
    overrides = {
        'add_events': [
            {
                'name': '补录事件',
                'category': '事件',
                'version': '4.1',
                'seasons': ['乐园漫记'],
                'options': [{'title': '补录选项。', 'desc': '补录内容', 'modes': ['乐园漫记']}],
            },
        ],
        'add_options': [
            {'event': '测试事件', 'title': '补的选项。', 'desc': '补的内容', 'modes': []},
        ],
        'edit_options': [
            {'event': '测试事件', 'bwiki_title': '乐园专属。', 'title': '实机专属。'},
        ],
    }
    problems = _g.apply_event_overrides(events, overrides)
    assert problems == []
    _g.sort_and_number_events(events)

    by_name = {e['name']: e for e in events}
    assert set(by_name) == {'测试事件', '补录事件'}

    edited = by_name['测试事件']
    assert edited['id'] == 1, '补录事件按名称排序一起编号'
    edited_opt = edited['options'][0]
    assert edited_opt['title'] == '实机专属。'
    assert edited_opt['source'] == 'override'
    assert edited_opt['bwiki_text'] == {'title': '乐园专属。', 'desc': '乐园内容'}
    added_opt = edited['options'][-1]
    assert added_opt['title'] == '补的选项。'
    assert added_opt['idx'] == len(edited['options'])
    assert added_opt['source'] == 'manual'
    assert added_opt['bwiki_text'] is None

    manual = by_name['补录事件']
    assert manual['source'] == 'manual'
    assert manual['seasons'] == ['乐园漫记']
    assert manual['options'] == [
        {'idx': 1, 'title': '补录选项。', 'desc': '补录内容', 'modes': ['乐园漫记'],
         'source': 'manual', 'bwiki_text': None},
    ]


def test_validate_and_override_problems() -> None:
    """校验报错与覆盖表定位报错:构造一组坏数据一次校验,各形态各出一条。"""
    events = [
        {'id': 1, 'name': '时间银行（其一）', 'source': 'bwiki', 'options': [
            {'idx': 1, 'title': '取走银行卡。', 'desc': None, 'modes': [], 'source': 'bwiki', 'bwiki_text': None},
            {'idx': 2, 'title': '离开。', 'desc': None, 'modes': [], 'source': 'bwiki', 'bwiki_text': None},
        ]},
        # 与上一条名称统一写法相同(全角/半角括号)
        {'id': 2, 'name': '时间银行(其一)', 'source': 'bwiki', 'options': [
            {'idx': 1, 'title': ' ', 'desc': None, 'modes': [], 'source': 'bwiki', 'bwiki_text': None},
        ]},
        {'id': 3, 'name': '没有选项的事件', 'source': 'bwiki', 'options': []},
        {'id': 4, 'name': '坏来源事件', 'source': 'wiki', 'options': [
            {'idx': 1, 'title': '重复标题。', 'desc': None, 'modes': [], 'source': 'bwiki', 'bwiki_text': None},
            {'idx': 2, 'title': '重复标题。', 'desc': None, 'modes': [], 'source': 'buy', 'bwiki_text': None},
        ]},
    ]
    overrides = {
        'add_events': [{'name': '时间银行（其一）', 'seasons': ['乐园漫记'],
                        'options': [{'title': '任意。'}]}],
        'add_options': [{'event': '不存在的事件', 'title': '任意。'}],
        'edit_options': [{'event': '时间银行（其一）', 'bwiki_title': 'BWIKI 没有的标题。',
                          'title': '新标题。'}],
    }
    problems = _g.apply_event_overrides(events, overrides)
    problems += _g.validate_events(events)
    text = '\n'.join(problems)
    assert '名称重复' in text, '名称统一写法后相同要报重复'
    assert '没有选项' in text
    assert '空标题行' in text
    assert '标题行重复' in text, '同一事件统一写法后相同的标题行要报重复'
    assert '未知来源' in text, '事件与选项的非枚举来源都要报'
    assert '补录事件与已有事件重名' in text
    assert '补选项定位不到事件' in text
    assert '改文字定位不到选项' in text
