"""gen_bwiki_chars 生成器单测:页面解析 / 守卫矩阵 / 赛季与页名解析 / 对拍闭环。

口径单一源 = skills/sr-od-dev-currency-war/scripts/gen_bwiki_chars.py 模块头;
BWIKI 接口与页面形态正本 = sr-od-official-api 的 references/米游社/货币战争.md「BWIKI 的角色页」节。
fixture wikitext = BWIKI 实抓原文(2026-12-01 取证:瓦尔特多行排版 / 佩拉无标题单行排版 /
帕姆王全空脚手架),以模块内字符串常量入库;守卫矩阵用合成模板;测试运行零网络零真实落盘
(落盘常量重定向 tmp_path)。

锁五件事:
1. 真实页解析:瓦尔特两块 sides(前台/后台)逐字段、佩拉单侧无标题分支、帕姆王脚手架空壳;
2. 守卫矩阵:模板计数 / 标题值域 / 已填条空描述 / 剥净残留 / 站位不相容 / 跨源锚三分支 /
   星魂半填,各出违规;动态尾缀「当前…：…」通过且记警告;
3. 赛季节选择:两节取目标节 / 无标题取全文 / 停在旧赛季;剥注释先行(注释态标题不切节);
4. 页名解析:别名命中 / 归一唯一命中 / 零命中=无页面 / 多命中=违规;
5. 对拍闭环:run() 落盘 → --check-only 归零;篡改 → 非零。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_CW = CurrencyWarService()


def _load_gen_module():
    """从仓库根定位 skills 脚本并加载(sr-od-test 独立仓,无包路径可达)。"""
    for anc in Path(__file__).resolve().parents:
        p = anc / 'skills' / 'sr-od-dev-currency-war' / 'scripts' / 'gen_bwiki_chars.py'
        if p.is_file():
            spec = importlib.util.spec_from_file_location('_gen_bwiki_chars_under_test', p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise AssertionError('自 __file__ 向上找不到 gen_bwiki_chars.py(仓库根?)')


_g = _load_gen_module()


def _official_anchor(name: str) -> dict[str, str]:
    """注册表官方角色赋能锚(front_back → desc;与生成器 run() 同构)。"""
    anchor: dict[str, str] = {}
    for char in _CW.characters:
        if char.name == name:
            for sk in char.skills:
                anchor.setdefault(sk.front_back, sk.desc)
    return anchor


def _position_of(name: str) -> str:
    for char in _CW.characters:
        if char.name == name:
            return char.position
    return ''


def _costs_of(name: str) -> set[int]:
    return {c.cost for c in _CW.characters if c.name == name}


def _parse(name: str, wikitext: str, position: str | None = None):
    """按注册表真实锚解析一页(position 缺省取注册表值)。"""
    return _g.parse_page(
        name, name, wikitext, _official_anchor(name),
        _costs_of(name), position if position is not None else _position_of(name))


# ===== 真实页解析 =====


class TestParseRealPages:
    def test_walter_both_sides_with_star_numbers(self) -> None:
        result = _parse('瓦尔特', FIXTURE_WALTER)
        assert result['violations'] == []
        assert result['gap'] is None
        assert len(result['entries']) == 1
        entry = result['entries'][0]
        assert entry['cost'] == 1
        assert result['untitled'] is False
        assert [s['title'] for s in entry['sides']] == ['前台', '后台']
        front = entry['sides'][0]['skills']
        assert [sk['name'] for sk in front] == ['虚空断界', '拟似黑洞', '时空扭曲']
        assert '72%/90%/130%/202%' in front[0]['desc']
        back = entry['sides'][1]['skills']
        assert '行动时施放' in back[0]['situation']
        assert '160%/200%/240%/280%' in back[0]['situation']
        assert '100%/125%/180%/280%' in back[0]['desc']
        assert entry['light_cone_name'] == '以世界之名'
        assert len(entry['eidolons']) == 6  # 星魂住光锥模板(实抓 6 条,首条「施放战技或终结技击中【失重】…」)
        assert '失重' in entry['eidolons'][0]
        assert ('生命增幅', '0%/30%/60%/90%') in entry['stats']
        assert entry['page'] == '瓦尔特'

    def test_peila_untitled_single_side(self) -> None:
        """佩拉页不在注册表:显式锚/站位/费用直调(锚 = 页面技能组描述原文,2026-12-01 实抓)。"""
        result = _g.parse_page(
            '佩拉', '佩拉', FIXTURE_PEILA,
            {'back': '行动时攻击敌人，施放终结技会降低敌人防御。'}, {2}, 'back')
        assert result['violations'] == []
        assert result['untitled'] is True  # 无赛季标题分支
        assert len(result['entries']) == 1
        entry = result['entries'][0]
        assert entry['cost'] == 2
        assert [s['title'] for s in entry['sides']] == ['后台']
        assert len(entry['sides'][0]['skills']) == 2
        assert entry['light_cone_name'] == ''  # 光锥模板有但无「专光名称」参数
        assert len(entry['eidolons']) == 6

    def test_pam_scaffold_is_shell(self) -> None:
        result = _parse('帕姆王', FIXTURE_PAM)
        assert result['violations'] == []
        assert result['gap'] == '空壳'
        assert result['untitled'] is True  # 只有注释态标题,剥注释后无赛季标题
        assert result['entries'] == []

    def test_season_section_shell_is_shell(self) -> None:
        """丹恒•饮月式:目标节在但组全空(半脚手架)→ 空壳,不吃旧赛季数据。"""
        scaffold = (
            '==入画奇航==\n'
            '{{货币战争/角色|某某|费用=5|技能组标题1=\n技能组1=\n}}\n'
            '{{货币战争/角色/详情\n|生命增幅=\n}}\n'
            '==零和博弈==\n'
            '{{货币战争/角色|某某|费用=2|技能组标题1=前台|技能组描述1=旧赛季文字'
            '|技能组1={{货币战争/角色/技能|名称=旧技能|标签=战技|描述=旧效果}}}}\n'
        )
        result = _g.parse_page(
            '丹恒·饮月', '丹恒•饮月', scaffold, _official_anchor('丹恒·饮月'), {5}, 'front')
        assert result['gap'] == '空壳'
        assert result['entries'] == []


# ===== 守卫矩阵 =====


def _main_template(body: str) -> str:
    return '{{货币战争/角色|' + body + '}}'


class TestGuards:
    def test_missing_main_template(self) -> None:
        result = _parse('瓦尔特', '没有任何模板的页面')
        assert any('守卫①' in v for v in result['violations'])

    def test_multi_cost_tiers_parsed_individually(self) -> None:
        """多费用档页(星神★阿哈切换板形态):按主模板起止切块,每档独立产出各自技能与详情属性。"""
        block_4 = (
            _main_template('费用=4|技能组标题1=前台|技能组描述1=文字'
                           '|技能组1={{货币战争/角色/技能|名称=甲|标签=欢愉技|描述=70%伤害}}')
            + '\n{{货币战争/角色/详情|生命增幅=45%/88%/132%}}\n'
        )
        block_7 = (
            _main_template('费用=7|技能组标题1=前台|技能组描述1=文字'
                           '|技能组1={{货币战争/角色/技能|名称=甲|标签=欢愉技|描述=105%/131%/875%伤害}}')
            + '\n{{货币战争/角色/详情|生命增幅=75%/90%/700%}}\n'
        )
        result = _g.parse_page('测试员', '测试员', block_7 + block_4, {'front': '文字'}, {4, 7}, 'front')
        assert result['violations'] == []
        assert [e['cost'] for e in result['entries']] == [4, 7]  # 按费用升序
        assert '70%伤害' in result['entries'][0]['sides'][0]['skills'][0]['desc']
        assert ('生命增幅', '45%/88%/132%') in result['entries'][0]['stats']
        assert '105%/131%/875%伤害' in result['entries'][1]['sides'][0]['skills'][0]['desc']
        assert ('生命增幅', '75%/90%/700%') in result['entries'][1]['stats']

    def test_multi_main_duplicate_or_out_of_range_cost_violates(self) -> None:
        """多主模板页费用重复或不在注册表费用档内 → 守卫①违规,不静默覆盖。"""
        body = '费用=4|技能组标题1=前台|技能组描述1=文字|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}'
        dup = _g.parse_page('测试员', '测试员', _main_template(body) + '\n' + _main_template(body),
                            {'front': '文字'}, {4, 5}, 'front')
        assert any('主模板重复' in v for v in dup['violations'])

        bad_cost = _g.parse_page(
            '测试员', '测试员',
            _main_template(body) + '\n' + _main_template(body.replace('费用=4', '费用=6')),
            {'front': '文字'}, {4, 5}, 'front')
        assert any('不在注册表费用档' in v for v in bad_cost['violations'])

    def test_duplicate_detail_template(self) -> None:
        page = _main_template('费用=1') + '\n{{货币战争/角色/详情|生命增幅=1%}}\n{{货币战争/角色/详情|生命增幅=2%}}'
        result = _parse('瓦尔特', page)
        assert any('详情模板 2 个' in v for v in result['violations'])

    def test_side_title_out_of_domain(self) -> None:
        page = _main_template(
            '费用=1|技能组标题1=前排|技能组描述1=文字|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert any('守卫②' in v for v in result['violations'])

    def test_filled_entry_with_empty_desc(self) -> None:
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=文字|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert any('守卫③' in v for v in result['violations'])

    def test_unrecognized_template_residue(self) -> None:
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=文字'
            '|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述={{未知模板|x}}效果}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert any('剥净残留' in v for v in result['violations'])

    def test_unclosed_link_residue(self) -> None:
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=文字'
            '|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=[[未闭合效果}}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert any('剥净残留' in v for v in result['violations'])

    def test_unclosed_html_tag_residue(self) -> None:
        """未闭合 HTML 标签(<br 无 >)剥不净 → 残留守卫拦下,不静默吞正文。"""
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=文字'
            '|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果<br 未闭合}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert any('剥净残留' in v for v in result['violations'])

    def test_position_incompatible_side(self) -> None:
        """front 角色页面只有后台已填组 → 守卫④。"""
        page = _main_template(
            '费用=1|技能组标题1=后台|技能组描述1=文字|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        result = _g.parse_page('测试员', '测试员', page, {'back': '文字'}, {1}, 'front')
        assert any('守卫④' in v for v in result['violations'])

    def test_anchor_prefix_mismatch(self) -> None:
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=完全不同的文字|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '官方原文'}, {1}, 'common')
        assert any('守卫⑥' in v and '前缀不匹配' in v for v in result['violations'])

    def test_anchor_tail_not_current_type(self) -> None:
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=官方原文 extra:1|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '官方原文'}, {1}, 'common')
        assert any('非「当前…：…」型' in v for v in result['violations'])

    def test_anchor_dynamic_tail_passes_with_warning(self) -> None:
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=官方原文\n当前后台强度提高：0'
            '|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '官方原文'}, {1}, 'common')
        assert result['violations'] == []
        assert len(result['entries']) == 1
        assert any('动态尾缀' in w for w in result['warnings'])

    def test_anchor_base_tail_passes_with_warning(self) -> None:
        """动态尾缀第二形态:「基础【…】：…」型行(星期日页实抓形态)同走白名单。"""
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=官方原文\n基础【连击率】：15%。'
            '|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '官方原文'}, {1}, 'common')
        assert result['violations'] == []
        assert len(result['entries']) == 1
        assert any('动态尾缀' in w for w in result['warnings'])

    def test_anchor_exception_matches_verbatim(self) -> None:
        """守卫⑥出入例外:页面原文与登记例外逐字相等 → 不违规,记例外警告且必须产出该侧(防静默吞侧)。"""
        page_text = '行动时，使前台单体立即行动。为前台单体恢复能量，使其成为【蒙福者】。基础【连击率】：15%。'
        page = _main_template(
            '费用=1|技能组标题1=后台|技能组描述1=' + page_text
            + '|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        official = '行动时，使前台单体立即行动。可为前台单体恢复能量，使其成为【蒙福者】。'
        _g.ANCHOR_DESC_EXCEPTIONS['测试员'] = {'后台': page_text}  # 临时登记,测毕删除
        try:
            result = _g.parse_page('测试员', '测试员', page, {'back': official}, {1}, 'common')
        finally:
            del _g.ANCHOR_DESC_EXCEPTIONS['测试员']
        assert result['violations'] == []
        assert any('出入例外' in w for w in result['warnings'])
        assert len(result['entries']) == 1
        assert [s['title'] for s in result['entries'][0]['sides']] == ['后台']

    def test_anchor_exception_stale_page_still_violates(self) -> None:
        """例外过期:页面文字再变(与登记例外不再逐字相等)→ 守卫⑥违规重裁。"""
        page_text = '行动时，使前台单体立即行动。为前台单体恢复能量，使其成为【蒙福者】。基础【连击率】：15%。'
        page = _main_template(
            '费用=1|技能组标题1=后台|技能组描述1=' + page_text.replace('恢复能量', '回复能量')
            + '|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        official = '行动时，使前台单体立即行动。可为前台单体恢复能量，使其成为【蒙福者】。'
        _g.ANCHOR_DESC_EXCEPTIONS['测试员'] = {'后台': page_text}
        try:
            result = _g.parse_page('测试员', '测试员', page, {'back': official}, {1}, 'common')
        finally:
            del _g.ANCHOR_DESC_EXCEPTIONS['测试员']
        assert any('守卫⑥' in v for v in result['violations'])

    def test_title_variant_key_recovers_with_warning(self) -> None:
        """组标题参数名笔误变体(云璃页「技能组标题输出2」形态):单变体键可确定恢复,记警告。"""
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=文字|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}'
            '|技能组描述2=文字|技能组2={{货币战争/角色/技能|名称=乙|标签=战技|描述=效果}}'
            '|技能组标题输出2=后台')
        result = _g.parse_page('测试员', '测试员', page, {'front': '文字', 'back': '文字'}, {1}, 'common')
        assert result['violations'] == []
        assert len(result['entries']) == 1
        assert [s['title'] for s in result['entries'][0]['sides']] == ['前台', '后台']
        assert any('参数名变体' in w for w in result['warnings'])

    def test_nested_known_template_cleaned_innermost_first(self) -> None:
        """嵌套已知模板由内向外剥净(托帕&账账页实抓坑例):贪婪跨嵌套会留下半截残迹;
        坏形(文案误写进颜色参数1、色名挂尾)剥色名尾缀还原文案与数值,不丢效果正文。"""
        cleaned = _g.clean_rich('使其{{颜色|受到的{{效果说明|追加攻击}}伤害提高描述2|50%}}。')
        assert cleaned == '使其受到的追加攻击伤害提高50%。'
        assert '{{' not in cleaned and '}}' not in cleaned

    def test_color_template_standard_forms_keep_value(self) -> None:
        """标准形(色名参数1)取参数2;单参效果说明取参数;未知色名按标准形取值不猜测。"""
        assert _g.clean_rich('{{颜色|描述2|72%/90%}}') == '72%/90%'
        assert _g.clean_rich('{{颜色|描述|负面状态}}') == '负面状态'
        assert _g.clean_rich('{{颜色|description2|8}}次') == '8次'
        assert _g.clean_rich('{{效果说明|基础概率}}') == '基础概率'
        assert _g.clean_rich('{{颜色|新色名|50%}}') == '50%'

    def test_file_link_restores_property_name_with_suffix_dedup(self) -> None:
        """文件链接按文件名还原属性名(公式变量不丢);后缀已带同名文案时不补,防重复。"""
        assert _g.clean_rich('{{颜色|描述2|15%}}*[[文件:货币战争-身高.png|class=inline-icon|link=]])') == '15%*身高)'
        assert _g.clean_rich('{{颜色|描述2|6%}}*[[文件:货币战争-身高.png|class=inline-icon|link=]]身高)') == '6%*身高)'
        assert _g.clean_rich('的基础[[文件:货币战争-连击率.png|class=inline-icon|link=]]【连击率】。') == '的基础连击率【连击率】。'

    def test_partial_eidolons(self) -> None:
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=文字|星魂1描述=魂一|星魂2描述=魂二'
            '|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert any('守卫⑤' in v for v in result['violations'])

    def test_duplicate_cone_template(self) -> None:
        page = _main_template('费用=1') + '\n{{货币战争/角色/后台星魂光锥|星魂1描述=a|星魂2描述=b|星魂3描述=c|星魂4描述=d|星魂5描述=e|星魂6描述=f}}\n{{货币战争/角色/后台星魂光锥|星魂1描述=a|星魂2描述=b|星魂3描述=c|星魂4描述=d|星魂5描述=e|星魂6描述=f}}'
        result = _parse('瓦尔特', page)
        assert any('星魂光锥模板 2 个' in v for v in result['violations'])

    def test_partial_fill_marks_partial(self) -> None:
        """一已填组 + 一在场但全空组 → partial 标记,只透传已填侧(部分填写口径:已填侧透传、未填组不产出)。"""
        page = _main_template(
            '费用=1'
            '|技能组标题1=前台|技能组描述1=文字|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}'
            '|技能组标题2=后台|技能组2=')
        result = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert result['violations'] == []
        assert result['partial'] is True
        assert len(result['entries']) == 1
        assert [s['title'] for s in result['entries'][0]['sides']] == ['前台']

    def test_violations_collected_across_groups(self) -> None:
        """全量收集:同页两个已填组各自违规(②值域 + ⑥锚)互不吞;违规组不产出。"""
        page = _main_template(
            '费用=1'
            '|技能组标题1=前排|技能组描述1=文字|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}'
            '|技能组标题2=前台|技能组描述2=别的文字|技能组2={{货币战争/角色/技能|名称=乙|标签=战技|描述=效果}}')
        r = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert any('守卫②' in v for v in r['violations'])
        assert any('守卫⑥' in v for v in r['violations'])
        assert r['entries'] == []  # 违规组不产出,已填组清空 → 空壳


# ===== 赛季节选择 =====


class TestSeasonSelect:
    def test_two_seasons_take_target(self) -> None:
        text, branch = _g.select_season_text(FIXTURE_WALTER)
        assert branch == 'season'
        assert '72%/90%/130%/202%' in text  # 入画奇航前台数值
        assert '费用=5' not in text  # 零和博弈节(费用 5)不入选中文本

    def test_untitled_takes_text_before_history(self) -> None:
        text, branch = _g.select_season_text(FIXTURE_PEILA)
        assert branch == 'untitled'
        assert '历史调整' not in text

    def test_commented_heading_does_not_split(self) -> None:
        wikitext = '{{货币战争/角色|费用=1}}\n<!--\n== 零和博弈 ==\n-->\n尾注'
        text, branch = _g.select_season_text(wikitext)
        assert branch == 'untitled'  # 注释态赛季标题不算
        assert '{{货币战争/角色|费用=1}}' in text

    def test_stale_season(self) -> None:
        wikitext = '==零和博弈==\n{{货币战争/角色|费用=5}}\n'
        text, branch = _g.select_season_text(wikitext)
        assert branch == 'stale'
        assert text == ''

    def test_multiple_target_sections_take_first(self) -> None:
        """同页多个目标赛季节取首个(确定性;多节属异常形态)。"""
        wikitext = (
            '==入画奇航==\n{{货币战争/角色|费用=1|技能组标题1=前台|技能组描述1=第一节}}\n'
            '==入画奇航==\n{{货币战争/角色|费用=1|技能组标题1=前台|技能组描述1=第二节}}\n'
        )
        text, branch = _g.select_season_text(wikitext)
        assert branch == 'season'
        assert '第一节' in text
        assert '第二节' not in text


# ===== 页名解析 =====


class TestResolvePageName:
    def test_alias_hit(self) -> None:
        page, err = _g.resolve_page_name('三月七', ['银狼', '三月七•巡猎'])
        assert page == '三月七•巡猎'
        assert err is None

    def test_unique_normalized_hit(self) -> None:
        page, err = _g.resolve_page_name('丹恒·饮月', ['瓦尔特', '丹恒•饮月'])
        assert page == '丹恒•饮月'
        assert err is None

    def test_zero_hit_is_no_page(self) -> None:
        page, err = _g.resolve_page_name('不存在角色', ['瓦尔特'])
        assert page is None and err is None  # 无页面 → 缺口承接,非违规

    def test_multi_hit_is_violation(self) -> None:
        page, err = _g.resolve_page_name('甲·乙', ['甲•乙', '甲・乙'])
        assert page is None
        assert err is not None and '多命中' in err


# ===== 对拍闭环 =====


def _build_snapshot(tmp_path: Path) -> Path:
    snap = tmp_path / 'char_pages_v入画奇航_20261201'
    snap.mkdir()
    (snap / 'manifest.json').write_text(
        json.dumps({'pages': ['瓦尔特'], 'fetched_at': '20261201'}, ensure_ascii=False),
        encoding='utf-8')
    (snap / '瓦尔特.json').write_text(
        json.dumps({'title': '瓦尔特', 'wikitext': FIXTURE_WALTER}, ensure_ascii=False),
        encoding='utf-8')
    return snap


class TestExtractWikitext:
    """parse API 响应形态锁(成功响应无 retcode 字段;正文在 parse.wikitext.*)。

    曾经的 bug:把「无 retcode」当错误 → 61 页快照全存了空串。"""
    def test_success_response_shape(self) -> None:
        assert '==入画奇航==' in _g.extract_wikitext(json.loads(FIXTURE_WALTER_RESPONSE))

    def test_error_response_is_empty(self) -> None:
        assert _g.extract_wikitext({'error': {'code': 'missingtitle'}}) == ''
        assert _g.extract_wikitext({}) == ''


class TestCheckOnlyLoop:
    def test_generate_then_check_roundtrip(self, tmp_path, monkeypatch) -> None:
        snap = _build_snapshot(tmp_path)
        out_file = tmp_path / 'bwiki_chars.json'
        monkeypatch.setattr(_g, 'OUT_JSON', out_file)
        monkeypatch.setattr(_g, 'SNAP_BASE', tmp_path)
        monkeypatch.setattr(_g, 'PAGE_ALIASES', {})  # 别名页不在本快照内;别名解析归 resolve 单测管
        assert _g.run(snap, check_only=False) == 0
        assert out_file.exists()
        data = json.loads(out_file.read_text(encoding='utf-8'))
        assert [c['name'] for c in data['chars']] == ['瓦尔特']
        assert data['chars'][0]['cost'] == 1
        assert data['fetched_at'] == '20261201'  # 快照 manifest 的抓取日期
        # 快照只有瓦尔特一页:其余名册全进缺口承接;gaps = [名, 费] 数组且不含已解析的瓦尔特
        assert data['gaps'] and all(len(g) == 2 for g in data['gaps'])
        assert ('瓦尔特', 1) not in {tuple(g) for g in data['gaps']}
        # 归零
        assert _g.run(snap, check_only=True) == 0
        # 篡改 → 非零
        out_file.write_text(out_file.read_text(encoding='utf-8').replace('瓦尔特', '瓦尔特X'), encoding='utf-8')
        assert _g.run(snap, check_only=True) == 1

    def test_violation_run_writes_no_data(self, tmp_path, monkeypatch) -> None:
        """守卫违规轮:退出码 1 且不落数据文件(键/GAPS 不变式 = 数据文件恒为干净轮产物)。"""
        snap = _build_snapshot(tmp_path)
        bad = json.loads((snap / '瓦尔特.json').read_text(encoding='utf-8'))
        # 组标题改出值域 → 守卫②;只动首个命中(目标赛季节在前,旧赛季节不受影响)
        assert '|技能组标题1=前台' in bad['wikitext']
        bad['wikitext'] = bad['wikitext'].replace('|技能组标题1=前台', '|技能组标题1=前排', 1)
        (snap / '瓦尔特.json').write_text(json.dumps(bad, ensure_ascii=False), encoding='utf-8')
        out_file = tmp_path / 'out.json'
        monkeypatch.setattr(_g, 'OUT_JSON', out_file)
        monkeypatch.setattr(_g, 'SNAP_BASE', tmp_path)
        monkeypatch.setattr(_g, 'PAGE_ALIASES', {})
        assert _g.run(snap, check_only=False) == 1
        assert not out_file.exists()
        assert _g.run(snap, check_only=True) == 1  # 对拍前提被破坏,同样非零

    def test_check_only_requires_snapshot(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(_g, 'OUT_JSON', tmp_path / 'out.json')
        missing = tmp_path / 'not_a_snapshot'
        assert _g.run(missing, check_only=True) != 0  # 缺 manifest → 报错路径(异常被 main 外承接,run 内抛 FileNotFoundError)


# ===== fixture wikitext(BWIKI 实抓原文,2026-12-01 取证) =====

FIXTURE_WALTER = r"""{{面包屑|货币战争|角色一览（货币）}}
==入画奇航==
{{货币战争/角色|瓦尔特<!--角色名-->|费用=1|站位=前后<!--前、后、前后-->|标签=输出、辅助<!--输出、辅助、治疗、护盾-->|羁绊=开拓银轨、群攻|专家顾问=否<!--是、否-->
|赛季=入画奇航<!-- 零和博弈、入画奇航 -->
|推荐装备1=高周波电锯、蓄能帆、永动机
|推荐装备2=反卫星狙击枪、蓄能帆、永动机
|生命值1=3061/3061
|能量1=60/120
|能量2=60/120
|速度2=138
|技能组图标1=瓦尔特-终结技
|技能组图标2=瓦尔特-终结技
|技能组标题1=前台
|技能组名称1=引力黑洞
|技能组标签1=战技、终结技、天赋
|技能组描述1=战技攻击敌方全体并有概率减速；攻击减速敌人时，对所有处于减速状态的敌人造成附加伤害。
|技能组1=
    {{货币战争/角色/技能
    |名称=虚空断界
    |图标=瓦尔特-战技
    |标签=战技
    |描述=对敌方全体造成等同于瓦尔特{{颜色|描述2|72%/90%/130%/202%}}攻击力的虚数属性伤害，并额外造成4次伤害。每次伤害对敌方随机单体造成等同于瓦尔特{{颜色|描述2|72%/90%/130%/202%}}攻击力的虚数属性伤害。攻击命中时有{{颜色|描述2|75%}}的{{效果说明|基础概率}}使受到攻击的敌方目标速度降低{{颜色|描述2|10%}}，持续2回合。
    }}
    {{货币战争/角色/技能
    |名称=拟似黑洞
    |图标=瓦尔特-终结技
    |标签=终结技
    |描述=对敌方全体造成等同于瓦尔特{{颜色|描述2|150%/188%/270%/420%}}攻击力的虚数属性伤害，有{{颜色|描述2|100%}}的{{效果说明|基础概率}}使受到攻击的敌方目标陷入禁锢状态，持续1回合。<br />禁锢状态下，敌方目标{{效果说明|行动延后}}{{颜色|描述2|12.0%}}，速度降低{{颜色|描述2|10%}}。施放终结技后使敌方全体陷入【失重】状态，【失重】状态下的敌方目标受到攻击时{{效果说明|行动延后}}{{颜色|描述2|4.0%}}，该效果每个目标每回合内最多触发{{颜色|描述2|8}}次，【失重】状态持续{{颜色|描述2|2}}回合。
    }}
    {{货币战争/角色/技能
    |名称=时空扭曲
    |图标=瓦尔特-天赋
    |标签=天赋
    |描述=处于【失重】状态下的敌方目标防御力降低{{颜色|描述2|32%/40%/48%/56%}}，速度降低{{颜色|描述2|5%}}。瓦尔特击中处于减速状态的敌方目标时，额外对所有处于减速状态的敌方目标造成1次等同于瓦尔特{{颜色|描述2|100%/125%/180%/280%}}攻击力的虚数属性{{效果说明|附加伤害}}。
    }}
|技能组标题2=后台
|技能组名称2=引力黑洞
|技能组标签2=战技、终结技、天赋
|技能组描述2=行动时施放战技攻击敌方全体并有概率减速；攻击减速敌人时，对所有处于减速状态的敌人造成附加伤害。
|技能组2=
    {{货币战争/角色/技能
    |名称=虚空断界
    |图标=瓦尔特-战技
    |标签=战技
    |状况=行动时施放。瓦尔特以160%/200%/240%/280%的速度行动。
    |描述=对敌方全体造成等同于瓦尔特{{颜色|描述2|100%/125%/180%/280%}}攻击力的虚数属性伤害，并额外造成4次伤害。每次伤害对敌方随机单体造成等同于瓦尔特{{颜色|描述2|100%/125%/180%/280%}}攻击力的虚数属性伤害。施放战技时额外对敌方目标造成1次等同于战技伤害倍率{{颜色|描述2|120%}}的{{效果说明|附加伤害}}。攻击命中时有{{颜色|描述2|65%}}的{{效果说明|基础概率}}使受到攻击的敌方目标速度降低{{颜色|描述2|10%}}，持续2回合。
    }}
    {{货币战争/角色/技能
    |名称=拟似黑洞
    |图标=瓦尔特-终结技
    |标签=终结技
    |状况=满能量时施放，战技恢复30点能量。
    |描述=对敌方全体造成等同于瓦尔特{{颜色|描述2|120%/150%/216%/336%}}攻击力的虚数属性伤害，有{{颜色|描述2|100%}}的{{效果说明|基础概率}}使受到攻击的敌方目标陷入禁锢状态，持续1回合。<br />禁锢状态下，敌方目标{{效果说明|行动延后}}{{颜色|描述2|12.0%}}，速度降低{{颜色|描述2|10%}}。施放终结技后使敌方全体陷入【失重】状态，【失重】状态下的敌方目标受到攻击时{{效果说明|行动延后}}{{颜色|描述2|4.0%}}，该效果每个目标每回合内最多触发{{颜色|描述2|8}}次，【失重】状态持续{{颜色|描述2|2}}回合。
    }}
    {{货币战争/角色/技能
    |名称=时空扭曲
    |图标=瓦尔特-天赋
    |标签=天赋
    |描述=处于【失重】状态下的敌方目标防御力降低{{颜色|描述2|32%/40%/48%/56%}}，速度降低{{颜色|描述2|5%}}。瓦尔特击中处于减速状态的敌方目标时，额外对所有处于减速状态的敌方目标造成1次等同于瓦尔特{{颜色|描述2|100%/125%/180%/280%}}攻击力的虚数属性{{效果说明|附加伤害}}。我方小队攻击【失重】状态下的目标时，造成的伤害提高{{颜色|描述2|10%}}，该效果最多叠加10层，持续2回合。
    }}
}}
{{货币战争/角色/详情
|生命增幅=0%/30%/60%/90%
|基础前台强度=100/160/220/280
|基础后台强度=100/160/220/280
|速度增幅=0%/10%/20%/30%
|基础治疗强度=60/60/60/60
|基础护盾强度=60/60/60/60
}}
{{货币战争/角色/后台星魂光锥<!--仅角色为后台或前后台角色填写-->
|星魂1描述=施放战技或终结技击中【失重】状态下的目标后，额外造成1次等同于终结技伤害倍率40%的虚数属性{{效果说明|附加伤害}}。该效果每个目标每次受到攻击最多触发1次。
|星魂2描述=发动攻击后，瓦尔特恢复12点能量。
|星魂3描述=瓦尔特的独立伤害增幅提高8%。
|星魂4描述=【失重】状态下的敌方目标全属性抗性降低30%。
|星魂5描述=瓦尔特的独立伤害增幅提高8%。
|星魂6描述=施放战技或终结技击中减速状态下的敌方目标时，造成伤害的暴击率提高30%，暴击伤害提高60%。
|专光名称=以世界之名
|专光描述=瓦尔特的独立伤害增幅提高6%/9%/12%/15%/18%。
}}
==零和博弈==
{{货币战争/角色|瓦尔特|费用=5|站位=前|标签=输出、辅助|羁绊=列车同行、星间旅人、减益|推荐装备1=高周波电锯、蓄能帆、永动机
|赛季=零和博弈
|能量=60/120
|技能组图标1=瓦尔特-天赋
|技能组标题1=前台
|技能组名称1=黑洞领域
|技能组标签1=天赋、战技、终结技
|技能组描述1=终结技会延后战斗结束倒计时，战技段数增加。若我方小队使敌人陷入负面状态，敌人会受到附加伤害，并叠加减速与易伤。
|技能组1={{货币战争/角色/技能|名称=无法逃脱|图标=瓦尔特-天赋|标签=天赋|描述=我方任意目标攻击中若使敌人陷入了{{颜色|描述2|负面状态}}，则攻击后瓦尔特会额外对目标造成{{颜色|描述2|150%/187%/750%}}攻击力的虚数附加伤害并附加{{颜色|描述2|1}}层【无法逃脱】。<br />【无法逃脱】：每层使速度降低{{颜色|描述2|4%/5%/6%}}，受到的伤害提高{{颜色|描述2|4%/6%/8%}}，受到来自瓦尔特的伤害额外提高{{颜色|描述2|4%/6%/8%}}，可叠加{{颜色|描述2|5}}层。}}
{{货币战争/角色/技能|名称=虚空断界|图标=瓦尔特-战技|标签=战技|描述=对指定敌方单体造成等同于瓦尔特{{颜色|描述2|210%/262%/1050%}}攻击力的虚数属性伤害，并额外造成4次伤害。每有1个陷入【无法逃脱】的敌人则{{颜色|描述2|额外}}造成1次伤害。每次伤害对敌方随机单体造成等同于瓦尔特{{颜色|描述2|210%/262%/1050%}}攻击力的虚数属性伤害。攻击命中时有{{颜色|描述2|72%}}的{{效果说明|基础概率}}使受到攻击的敌方目标速度降低{{颜色|描述2|10%}}，持续{{颜色|描述2|2}}回合。}}
{{货币战争/角色/技能|名称=拟似黑洞|图标=瓦尔特-终结技|标签=终结技|描述=对敌方全体造成等同于瓦尔特{{颜色|描述2|450%/562%/2250%}}攻击力的虚数属性伤害，使敌方全体陷入{{颜色|描述2|3}}层【无法逃脱】，并使战斗结束的{{颜色|描述2|倒计时延后}}{{颜色|描述2|20/20/100}}行动值，单次战斗内最多使倒计时延后{{颜色|描述2|100/100/999}}行动值。有{{颜色|描述2|100%}}的{{效果说明|基础概率}}使受到攻击的敌方目标陷入禁锢状态，持续1回合。<br />禁锢状态下，敌方目标{{效果说明|行动延后}}{{颜色|描述2|38.0%}}，速度降低{{颜色|描述2|10%}}。<br />施放终结技后使敌方全体陷入【失重】状态，【失重】状态下的敌方目标受到攻击时{{效果说明|行动延后}}{{颜色|描述2|4.0%}}，该效果每个目标每回合内最多触发{{颜色|描述2|8}}次，【失重】状态持续{{颜色|描述2|2}}回合。}}}}
{{货币战争/角色/详情
|生命增幅=60%/108%/500%
|基础前台强度=200/320/2000
|基础后台强度=0/0/0
|速度增幅=45%/60%/300%
|基础治疗强度=60/60/60
|基础护盾强度=60/60/60
}}
=== 历史调整 ===
* 在4.4的货币战争调整中：瓦尔特新增「星间旅人」羁绊。
[[4.4版本货币战争调整公告|其他改动]]"""

FIXTURE_PEILA = r"""{{面包屑|货币战争|角色一览（货币）}}
{{货币战争/角色|佩拉|费用=2|站位=后|标签=辅助、输出|羁绊=贝洛伯格、减益|专家顾问=是
|推荐装备1=武器大师、追逐星辰、闪光手榴弹
|技能组图标1=佩拉-战技
|技能组标题1=后台
|技能组名称1=破甲弹头
|技能组标签1=战技、终结技
|技能组描述1=行动时攻击敌人，施放终结技会降低敌人防御。
|技能组1={{货币战争/角色/技能|名称=低温妨害|图标=佩拉-战技|标签=战技|状况=行动时施放。佩拉以200%/250%/300%/300%的速度行动。|描述=行动时解除指定敌方单体的{{颜色|描述2|1}}个增益效果，同时造成等同于佩拉{{颜色|描述2|300%/375%/540%/840%}}攻击力的冰属性伤害。}}
{{货币战争/角色/技能|名称=领域压制|图标=佩拉-终结技|标签=终结技|状况=满能量时施放。战技恢复30点能量，我方小队其他目标行动时若使敌方目标陷入了负面状态，则行动后佩拉恢复8点能量。|描述=有{{颜色|描述2|100%}}的基础概率使敌方每个单体目标陷入【通解】状态，同时对敌方全体造成等同于佩拉{{颜色|描述2|200%/250%/360%/560%}}攻击力的冰属性伤害。<br />【通解】状态下，敌方目标防御力降低{{颜色|描述2|30%/40%/50%/60%}}，持续{{颜色|描述2|2}}回合。}}}}
{{货币战争/角色/详情
|生命增幅=15%/50%/84%/119%|基础前台强度=100/160/220/280
|基础后台强度=125/200/275/350
|速度增幅=10%/21%/32%/43%
|基础治疗强度=60/60/60/60
|基础护盾强度=60/60/60/60
}}
{{货币战争/角色/后台星魂光锥
|星魂1描述=敌方目标被消灭时，佩拉恢复5点能量。
|星魂2描述=佩拉的速度提高15%。
|星魂3描述=佩拉的独立伤害增幅提高5%，我方小队的独立伤害增幅提高1%。
|星魂4描述=施放战技时，有100%的{{效果说明|基础概率}}使敌方目标冰属性抗性降低12%，持续2回合。
|星魂5描述=佩拉的独立伤害增幅提高5%，我方小队的独立伤害增幅提高1%。
|星魂6描述=施放攻击后，若敌方目标处于{{效果说明|负面效果}}，则对其造成等同于佩拉40%攻击力的冰属性{{效果说明|附加伤害}}。
|专光描述=}}
== 历史调整 ==
* 在4.4的货币战争更新中：变为专家顾问。"""

FIXTURE_PAM = r"""{{施工中}}
{{面包屑|货币战争|角色一览（货币）}}
{{货币战争/角色|帕姆王<!--角色名-->|费用=5|站位=后<!--前、后、前后-->|标签=输出、辅助<!--输出、辅助、治疗、护盾-->|羁绊=开拓银轨|专家顾问=否<!--是、否-->|实装版本=4.7
|赛季=入画奇航<!-- 零和博弈、入画奇航 -->
|推荐装备1=
|技能组图标1=
|技能组标题1=后台
|技能组名称1=
|技能组标签1=
|技能组描述1=
|技能组1=
    {{货币战争/角色/技能
    |名称=
    |图标=
    |标签=
    |描述=
    }}
}}
{{货币战争/角色/详情
|生命增幅=
|基础前台强度=
|基础后台强度=
|速度增幅=
|基础治疗强度=
|基础护盾强度=
}}
{{货币战争/角色/后台星魂光锥<!--仅角色为后台或前后台角色填写-->
|星魂1描述=
|星魂2描述=
|星魂3描述=
|星魂4描述=
|星魂5描述=
|星魂6描述=
|专光描述=
}}
<!--
== 历史调整 ==
* 在<版本号>版本的货币战争更新中：
-->"""

# parse API 成功响应原文(瓦尔特,2026-12-01 实抓;成功响应无 retcode 字段)
FIXTURE_WALTER_RESPONSE = '{"parse":{"title":"\\u8d27\\u5e01\\u6218\\u4e89/\\u74e6\\u5c14\\u7279","pageid":25428,"wikitext":{"*":"{{\\u9762\\u5305\\u5c51|\\u8d27\\u5e01\\u6218\\u4e89|\\u89d2\\u8272\\u4e00\\u89c8\\uff08\\u8d27\\u5e01\\uff09}}\\n==\\u5165\\u753b\\u5947\\u822a==\\n{{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272|\\u74e6\\u5c14\\u7279<!--\\u89d2\\u8272\\u540d-->|\\u8d39\\u7528=1|\\u7ad9\\u4f4d=\\u524d\\u540e<!--\\u524d\\u3001\\u540e\\u3001\\u524d\\u540e-->|\\u6807\\u7b7e=\\u8f93\\u51fa\\u3001\\u8f85\\u52a9<!--\\u8f93\\u51fa\\u3001\\u8f85\\u52a9\\u3001\\u6cbb\\u7597\\u3001\\u62a4\\u76fe-->|\\u7f81\\u7eca=\\u5f00\\u62d3\\u94f6\\u8f68\\u3001\\u7fa4\\u653b|\\u4e13\\u5bb6\\u987e\\u95ee=\\u5426<!--\\u662f\\u3001\\u5426-->\\n|\\u8d5b\\u5b63=\\u5165\\u753b\\u5947\\u822a<!-- \\u96f6\\u548c\\u535a\\u5f08\\u3001\\u5165\\u753b\\u5947\\u822a -->\\n|\\u63a8\\u8350\\u88c5\\u59071=\\u9ad8\\u5468\\u6ce2\\u7535\\u952f\\u3001\\u84c4\\u80fd\\u5e06\\u3001\\u6c38\\u52a8\\u673a\\n|\\u63a8\\u8350\\u88c5\\u59072=\\u53cd\\u536b\\u661f\\u72d9\\u51fb\\u67aa\\u3001\\u84c4\\u80fd\\u5e06\\u3001\\u6c38\\u52a8\\u673a\\n|\\u751f\\u547d\\u503c1=3061/3061\\n|\\u80fd\\u91cf1=60/120\\n|\\u80fd\\u91cf2=60/120\\n|\\u901f\\u5ea62=138\\n|\\u6280\\u80fd\\u7ec4\\u56fe\\u68071=\\u74e6\\u5c14\\u7279-\\u7ec8\\u7ed3\\u6280\\n|\\u6280\\u80fd\\u7ec4\\u56fe\\u68072=\\u74e6\\u5c14\\u7279-\\u7ec8\\u7ed3\\u6280\\n|\\u6280\\u80fd\\u7ec4\\u6807\\u98981=\\u524d\\u53f0\\n|\\u6280\\u80fd\\u7ec4\\u540d\\u79f01=\\u5f15\\u529b\\u9ed1\\u6d1e\\n|\\u6280\\u80fd\\u7ec4\\u6807\\u7b7e1=\\u6218\\u6280\\u3001\\u7ec8\\u7ed3\\u6280\\u3001\\u5929\\u8d4b\\n|\\u6280\\u80fd\\u7ec4\\u63cf\\u8ff01=\\u6218\\u6280\\u653b\\u51fb\\u654c\\u65b9\\u5168\\u4f53\\u5e76\\u6709\\u6982\\u7387\\u51cf\\u901f\\uff1b\\u653b\\u51fb\\u51cf\\u901f\\u654c\\u4eba\\u65f6\\uff0c\\u5bf9\\u6240\\u6709\\u5904\\u4e8e\\u51cf\\u901f\\u72b6\\u6001\\u7684\\u654c\\u4eba\\u9020\\u6210\\u9644\\u52a0\\u4f24\\u5bb3\\u3002\\n|\\u6280\\u80fd\\u7ec41=\\n    {{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u6280\\u80fd\\n    |\\u540d\\u79f0=\\u865a\\u7a7a\\u65ad\\u754c\\n    |\\u56fe\\u6807=\\u74e6\\u5c14\\u7279-\\u6218\\u6280\\n    |\\u6807\\u7b7e=\\u6218\\u6280\\n    |\\u63cf\\u8ff0=\\u5bf9\\u654c\\u65b9\\u5168\\u4f53\\u9020\\u6210\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|72%/90%/130%/202%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027\\u4f24\\u5bb3\\uff0c\\u5e76\\u989d\\u5916\\u9020\\u62104\\u6b21\\u4f24\\u5bb3\\u3002\\u6bcf\\u6b21\\u4f24\\u5bb3\\u5bf9\\u654c\\u65b9\\u968f\\u673a\\u5355\\u4f53\\u9020\\u6210\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|72%/90%/130%/202%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027\\u4f24\\u5bb3\\u3002\\u653b\\u51fb\\u547d\\u4e2d\\u65f6\\u6709{{\\u989c\\u8272|\\u63cf\\u8ff02|75%}}\\u7684{{\\u6548\\u679c\\u8bf4\\u660e|\\u57fa\\u7840\\u6982\\u7387}}\\u4f7f\\u53d7\\u5230\\u653b\\u51fb\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u901f\\u5ea6\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|10%}}\\uff0c\\u6301\\u7eed2\\u56de\\u5408\\u3002\\n    }}\\n    {{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u6280\\u80fd\\n    |\\u540d\\u79f0=\\u62df\\u4f3c\\u9ed1\\u6d1e\\n    |\\u56fe\\u6807=\\u74e6\\u5c14\\u7279-\\u7ec8\\u7ed3\\u6280\\n    |\\u6807\\u7b7e=\\u7ec8\\u7ed3\\u6280\\n    |\\u63cf\\u8ff0=\\u5bf9\\u654c\\u65b9\\u5168\\u4f53\\u9020\\u6210\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|150%/188%/270%/420%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027\\u4f24\\u5bb3\\uff0c\\u6709{{\\u989c\\u8272|\\u63cf\\u8ff02|100%}}\\u7684{{\\u6548\\u679c\\u8bf4\\u660e|\\u57fa\\u7840\\u6982\\u7387}}\\u4f7f\\u53d7\\u5230\\u653b\\u51fb\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u9677\\u5165\\u7981\\u9522\\u72b6\\u6001\\uff0c\\u6301\\u7eed1\\u56de\\u5408\\u3002<br />\\u7981\\u9522\\u72b6\\u6001\\u4e0b\\uff0c\\u654c\\u65b9\\u76ee\\u6807{{\\u6548\\u679c\\u8bf4\\u660e|\\u884c\\u52a8\\u5ef6\\u540e}}{{\\u989c\\u8272|\\u63cf\\u8ff02|12.0%}}\\uff0c\\u901f\\u5ea6\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|10%}}\\u3002\\u65bd\\u653e\\u7ec8\\u7ed3\\u6280\\u540e\\u4f7f\\u654c\\u65b9\\u5168\\u4f53\\u9677\\u5165\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\uff0c\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u4e0b\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u53d7\\u5230\\u653b\\u51fb\\u65f6{{\\u6548\\u679c\\u8bf4\\u660e|\\u884c\\u52a8\\u5ef6\\u540e}}{{\\u989c\\u8272|\\u63cf\\u8ff02|4.0%}}\\uff0c\\u8be5\\u6548\\u679c\\u6bcf\\u4e2a\\u76ee\\u6807\\u6bcf\\u56de\\u5408\\u5185\\u6700\\u591a\\u89e6\\u53d1{{\\u989c\\u8272|\\u63cf\\u8ff02|8}}\\u6b21\\uff0c\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u6301\\u7eed{{\\u989c\\u8272|\\u63cf\\u8ff02|2}}\\u56de\\u5408\\u3002\\n    }}\\n    {{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u6280\\u80fd\\n    |\\u540d\\u79f0=\\u65f6\\u7a7a\\u626d\\u66f2\\n    |\\u56fe\\u6807=\\u74e6\\u5c14\\u7279-\\u5929\\u8d4b\\n    |\\u6807\\u7b7e=\\u5929\\u8d4b\\n    |\\u63cf\\u8ff0=\\u5904\\u4e8e\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u4e0b\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u9632\\u5fa1\\u529b\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|32%/40%/48%/56%}}\\uff0c\\u901f\\u5ea6\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|5%}}\\u3002\\u74e6\\u5c14\\u7279\\u51fb\\u4e2d\\u5904\\u4e8e\\u51cf\\u901f\\u72b6\\u6001\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u65f6\\uff0c\\u989d\\u5916\\u5bf9\\u6240\\u6709\\u5904\\u4e8e\\u51cf\\u901f\\u72b6\\u6001\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u9020\\u62101\\u6b21\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|100%/125%/180%/280%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027{{\\u6548\\u679c\\u8bf4\\u660e|\\u9644\\u52a0\\u4f24\\u5bb3}}\\u3002\\n    }}\\n|\\u6280\\u80fd\\u7ec4\\u6807\\u98982=\\u540e\\u53f0\\n|\\u6280\\u80fd\\u7ec4\\u540d\\u79f02=\\u5f15\\u529b\\u9ed1\\u6d1e\\n|\\u6280\\u80fd\\u7ec4\\u6807\\u7b7e2=\\u6218\\u6280\\u3001\\u7ec8\\u7ed3\\u6280\\u3001\\u5929\\u8d4b\\n|\\u6280\\u80fd\\u7ec4\\u63cf\\u8ff02=\\u884c\\u52a8\\u65f6\\u65bd\\u653e\\u6218\\u6280\\u653b\\u51fb\\u654c\\u65b9\\u5168\\u4f53\\u5e76\\u6709\\u6982\\u7387\\u51cf\\u901f\\uff1b\\u653b\\u51fb\\u51cf\\u901f\\u654c\\u4eba\\u65f6\\uff0c\\u5bf9\\u6240\\u6709\\u5904\\u4e8e\\u51cf\\u901f\\u72b6\\u6001\\u7684\\u654c\\u4eba\\u9020\\u6210\\u9644\\u52a0\\u4f24\\u5bb3\\u3002\\n|\\u6280\\u80fd\\u7ec42=\\n    {{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u6280\\u80fd\\n    |\\u540d\\u79f0=\\u865a\\u7a7a\\u65ad\\u754c\\n    |\\u56fe\\u6807=\\u74e6\\u5c14\\u7279-\\u6218\\u6280\\n    |\\u6807\\u7b7e=\\u6218\\u6280\\n    |\\u72b6\\u51b5=\\u884c\\u52a8\\u65f6\\u65bd\\u653e\\u3002\\u74e6\\u5c14\\u7279\\u4ee5160%/200%/240%/280%\\u7684\\u901f\\u5ea6\\u884c\\u52a8\\u3002\\n    |\\u63cf\\u8ff0=\\u5bf9\\u654c\\u65b9\\u5168\\u4f53\\u9020\\u6210\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|100%/125%/180%/280%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027\\u4f24\\u5bb3\\uff0c\\u5e76\\u989d\\u5916\\u9020\\u62104\\u6b21\\u4f24\\u5bb3\\u3002\\u6bcf\\u6b21\\u4f24\\u5bb3\\u5bf9\\u654c\\u65b9\\u968f\\u673a\\u5355\\u4f53\\u9020\\u6210\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|100%/125%/180%/280%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027\\u4f24\\u5bb3\\u3002\\u65bd\\u653e\\u6218\\u6280\\u65f6\\u989d\\u5916\\u5bf9\\u654c\\u65b9\\u76ee\\u6807\\u9020\\u62101\\u6b21\\u7b49\\u540c\\u4e8e\\u6218\\u6280\\u4f24\\u5bb3\\u500d\\u7387{{\\u989c\\u8272|\\u63cf\\u8ff02|120%}}\\u7684{{\\u6548\\u679c\\u8bf4\\u660e|\\u9644\\u52a0\\u4f24\\u5bb3}}\\u3002\\u653b\\u51fb\\u547d\\u4e2d\\u65f6\\u6709{{\\u989c\\u8272|\\u63cf\\u8ff02|65%}}\\u7684{{\\u6548\\u679c\\u8bf4\\u660e|\\u57fa\\u7840\\u6982\\u7387}}\\u4f7f\\u53d7\\u5230\\u653b\\u51fb\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u901f\\u5ea6\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|10%}}\\uff0c\\u6301\\u7eed2\\u56de\\u5408\\u3002\\n    }}\\n    {{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u6280\\u80fd\\n    |\\u540d\\u79f0=\\u62df\\u4f3c\\u9ed1\\u6d1e\\n    |\\u56fe\\u6807=\\u74e6\\u5c14\\u7279-\\u7ec8\\u7ed3\\u6280\\n    |\\u6807\\u7b7e=\\u7ec8\\u7ed3\\u6280\\n    |\\u72b6\\u51b5=\\u6ee1\\u80fd\\u91cf\\u65f6\\u65bd\\u653e\\uff0c\\u6218\\u6280\\u6062\\u590d30\\u70b9\\u80fd\\u91cf\\u3002\\n    |\\u63cf\\u8ff0=\\u5bf9\\u654c\\u65b9\\u5168\\u4f53\\u9020\\u6210\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|120%/150%/216%/336%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027\\u4f24\\u5bb3\\uff0c\\u6709{{\\u989c\\u8272|\\u63cf\\u8ff02|100%}}\\u7684{{\\u6548\\u679c\\u8bf4\\u660e|\\u57fa\\u7840\\u6982\\u7387}}\\u4f7f\\u53d7\\u5230\\u653b\\u51fb\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u9677\\u5165\\u7981\\u9522\\u72b6\\u6001\\uff0c\\u6301\\u7eed1\\u56de\\u5408\\u3002<br />\\u7981\\u9522\\u72b6\\u6001\\u4e0b\\uff0c\\u654c\\u65b9\\u76ee\\u6807{{\\u6548\\u679c\\u8bf4\\u660e|\\u884c\\u52a8\\u5ef6\\u540e}}{{\\u989c\\u8272|\\u63cf\\u8ff02|12.0%}}\\uff0c\\u901f\\u5ea6\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|10%}}\\u3002\\u65bd\\u653e\\u7ec8\\u7ed3\\u6280\\u540e\\u4f7f\\u654c\\u65b9\\u5168\\u4f53\\u9677\\u5165\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\uff0c\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u4e0b\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u53d7\\u5230\\u653b\\u51fb\\u65f6{{\\u6548\\u679c\\u8bf4\\u660e|\\u884c\\u52a8\\u5ef6\\u540e}}{{\\u989c\\u8272|\\u63cf\\u8ff02|4.0%}}\\uff0c\\u8be5\\u6548\\u679c\\u6bcf\\u4e2a\\u76ee\\u6807\\u6bcf\\u56de\\u5408\\u5185\\u6700\\u591a\\u89e6\\u53d1{{\\u989c\\u8272|\\u63cf\\u8ff02|8}}\\u6b21\\uff0c\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u6301\\u7eed{{\\u989c\\u8272|\\u63cf\\u8ff02|2}}\\u56de\\u5408\\u3002\\n    }}\\n    {{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u6280\\u80fd\\n    |\\u540d\\u79f0=\\u65f6\\u7a7a\\u626d\\u66f2\\n    |\\u56fe\\u6807=\\u74e6\\u5c14\\u7279-\\u5929\\u8d4b\\n    |\\u6807\\u7b7e=\\u5929\\u8d4b\\n    |\\u63cf\\u8ff0=\\u5904\\u4e8e\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u4e0b\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u9632\\u5fa1\\u529b\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|32%/40%/48%/56%}}\\uff0c\\u901f\\u5ea6\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|5%}}\\u3002\\u74e6\\u5c14\\u7279\\u51fb\\u4e2d\\u5904\\u4e8e\\u51cf\\u901f\\u72b6\\u6001\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u65f6\\uff0c\\u989d\\u5916\\u5bf9\\u6240\\u6709\\u5904\\u4e8e\\u51cf\\u901f\\u72b6\\u6001\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u9020\\u62101\\u6b21\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|100%/125%/180%/280%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027{{\\u6548\\u679c\\u8bf4\\u660e|\\u9644\\u52a0\\u4f24\\u5bb3}}\\u3002\\u6211\\u65b9\\u5c0f\\u961f\\u653b\\u51fb\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u4e0b\\u7684\\u76ee\\u6807\\u65f6\\uff0c\\u9020\\u6210\\u7684\\u4f24\\u5bb3\\u63d0\\u9ad8{{\\u989c\\u8272|\\u63cf\\u8ff02|10%}}\\uff0c\\u8be5\\u6548\\u679c\\u6700\\u591a\\u53e0\\u52a010\\u5c42\\uff0c\\u6301\\u7eed2\\u56de\\u5408\\u3002\\n    }}\\n}}\\n{{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u8be6\\u60c5\\n|\\u751f\\u547d\\u589e\\u5e45=0%/30%/60%/90%\\n|\\u57fa\\u7840\\u524d\\u53f0\\u5f3a\\u5ea6=100/160/220/280\\n|\\u57fa\\u7840\\u540e\\u53f0\\u5f3a\\u5ea6=100/160/220/280\\n|\\u901f\\u5ea6\\u589e\\u5e45=0%/10%/20%/30%\\n|\\u57fa\\u7840\\u6cbb\\u7597\\u5f3a\\u5ea6=60/60/60/60\\n|\\u57fa\\u7840\\u62a4\\u76fe\\u5f3a\\u5ea6=60/60/60/60\\n}}\\n{{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u540e\\u53f0\\u661f\\u9b42\\u5149\\u9525<!--\\u4ec5\\u89d2\\u8272\\u4e3a\\u540e\\u53f0\\u6216\\u524d\\u540e\\u53f0\\u89d2\\u8272\\u586b\\u5199-->\\n|\\u661f\\u9b421\\u63cf\\u8ff0=\\u65bd\\u653e\\u6218\\u6280\\u6216\\u7ec8\\u7ed3\\u6280\\u51fb\\u4e2d\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u4e0b\\u7684\\u76ee\\u6807\\u540e\\uff0c\\u989d\\u5916\\u9020\\u62101\\u6b21\\u7b49\\u540c\\u4e8e\\u7ec8\\u7ed3\\u6280\\u4f24\\u5bb3\\u500d\\u738740%\\u7684\\u865a\\u6570\\u5c5e\\u6027{{\\u6548\\u679c\\u8bf4\\u660e|\\u9644\\u52a0\\u4f24\\u5bb3}}\\u3002\\u8be5\\u6548\\u679c\\u6bcf\\u4e2a\\u76ee\\u6807\\u6bcf\\u6b21\\u53d7\\u5230\\u653b\\u51fb\\u6700\\u591a\\u89e6\\u53d11\\u6b21\\u3002\\n|\\u661f\\u9b422\\u63cf\\u8ff0=\\u53d1\\u52a8\\u653b\\u51fb\\u540e\\uff0c\\u74e6\\u5c14\\u7279\\u6062\\u590d12\\u70b9\\u80fd\\u91cf\\u3002\\n|\\u661f\\u9b423\\u63cf\\u8ff0=\\u74e6\\u5c14\\u7279\\u7684\\u72ec\\u7acb\\u4f24\\u5bb3\\u589e\\u5e45\\u63d0\\u9ad88%\\u3002\\n|\\u661f\\u9b424\\u63cf\\u8ff0=\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u4e0b\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u5168\\u5c5e\\u6027\\u6297\\u6027\\u964d\\u4f4e30%\\u3002\\n|\\u661f\\u9b425\\u63cf\\u8ff0=\\u74e6\\u5c14\\u7279\\u7684\\u72ec\\u7acb\\u4f24\\u5bb3\\u589e\\u5e45\\u63d0\\u9ad88%\\u3002\\n|\\u661f\\u9b426\\u63cf\\u8ff0=\\u65bd\\u653e\\u6218\\u6280\\u6216\\u7ec8\\u7ed3\\u6280\\u51fb\\u4e2d\\u51cf\\u901f\\u72b6\\u6001\\u4e0b\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u65f6\\uff0c\\u9020\\u6210\\u4f24\\u5bb3\\u7684\\u66b4\\u51fb\\u7387\\u63d0\\u9ad830%\\uff0c\\u66b4\\u51fb\\u4f24\\u5bb3\\u63d0\\u9ad860%\\u3002\\n|\\u4e13\\u5149\\u540d\\u79f0=\\u4ee5\\u4e16\\u754c\\u4e4b\\u540d\\n|\\u4e13\\u5149\\u63cf\\u8ff0=\\u74e6\\u5c14\\u7279\\u7684\\u72ec\\u7acb\\u4f24\\u5bb3\\u589e\\u5e45\\u63d0\\u9ad86%/9%/12%/15%/18%\\u3002\\n}}\\n==\\u96f6\\u548c\\u535a\\u5f08==\\n{{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272|\\u74e6\\u5c14\\u7279|\\u8d39\\u7528=5|\\u7ad9\\u4f4d=\\u524d|\\u6807\\u7b7e=\\u8f93\\u51fa\\u3001\\u8f85\\u52a9|\\u7f81\\u7eca=\\u5217\\u8f66\\u540c\\u884c\\u3001\\u661f\\u95f4\\u65c5\\u4eba\\u3001\\u51cf\\u76ca|\\u63a8\\u8350\\u88c5\\u59071=\\u9ad8\\u5468\\u6ce2\\u7535\\u952f\\u3001\\u84c4\\u80fd\\u5e06\\u3001\\u6c38\\u52a8\\u673a\\n|\\u8d5b\\u5b63=\\u96f6\\u548c\\u535a\\u5f08\\n|\\u80fd\\u91cf=60/120\\n|\\u6280\\u80fd\\u7ec4\\u56fe\\u68071=\\u74e6\\u5c14\\u7279-\\u5929\\u8d4b\\n|\\u6280\\u80fd\\u7ec4\\u6807\\u98981=\\u524d\\u53f0\\n|\\u6280\\u80fd\\u7ec4\\u540d\\u79f01=\\u9ed1\\u6d1e\\u9886\\u57df\\n|\\u6280\\u80fd\\u7ec4\\u6807\\u7b7e1=\\u5929\\u8d4b\\u3001\\u6218\\u6280\\u3001\\u7ec8\\u7ed3\\u6280\\n|\\u6280\\u80fd\\u7ec4\\u63cf\\u8ff01=\\u7ec8\\u7ed3\\u6280\\u4f1a\\u5ef6\\u540e\\u6218\\u6597\\u7ed3\\u675f\\u5012\\u8ba1\\u65f6\\uff0c\\u6218\\u6280\\u6bb5\\u6570\\u589e\\u52a0\\u3002\\u82e5\\u6211\\u65b9\\u5c0f\\u961f\\u4f7f\\u654c\\u4eba\\u9677\\u5165\\u8d1f\\u9762\\u72b6\\u6001\\uff0c\\u654c\\u4eba\\u4f1a\\u53d7\\u5230\\u9644\\u52a0\\u4f24\\u5bb3\\uff0c\\u5e76\\u53e0\\u52a0\\u51cf\\u901f\\u4e0e\\u6613\\u4f24\\u3002\\n|\\u6280\\u80fd\\u7ec41={{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u6280\\u80fd|\\u540d\\u79f0=\\u65e0\\u6cd5\\u9003\\u8131|\\u56fe\\u6807=\\u74e6\\u5c14\\u7279-\\u5929\\u8d4b|\\u6807\\u7b7e=\\u5929\\u8d4b|\\u63cf\\u8ff0=\\u6211\\u65b9\\u4efb\\u610f\\u76ee\\u6807\\u653b\\u51fb\\u4e2d\\u82e5\\u4f7f\\u654c\\u4eba\\u9677\\u5165\\u4e86{{\\u989c\\u8272|\\u63cf\\u8ff02|\\u8d1f\\u9762\\u72b6\\u6001}}\\uff0c\\u5219\\u653b\\u51fb\\u540e\\u74e6\\u5c14\\u7279\\u4f1a\\u989d\\u5916\\u5bf9\\u76ee\\u6807\\u9020\\u6210{{\\u989c\\u8272|\\u63cf\\u8ff02|150%/187%/750%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u9644\\u52a0\\u4f24\\u5bb3\\u5e76\\u9644\\u52a0{{\\u989c\\u8272|\\u63cf\\u8ff02|1}}\\u5c42\\u3010\\u65e0\\u6cd5\\u9003\\u8131\\u3011\\u3002<br />\\u3010\\u65e0\\u6cd5\\u9003\\u8131\\u3011\\uff1a\\u6bcf\\u5c42\\u4f7f\\u901f\\u5ea6\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|4%/5%/6%}}\\uff0c\\u53d7\\u5230\\u7684\\u4f24\\u5bb3\\u63d0\\u9ad8{{\\u989c\\u8272|\\u63cf\\u8ff02|4%/6%/8%}}\\uff0c\\u53d7\\u5230\\u6765\\u81ea\\u74e6\\u5c14\\u7279\\u7684\\u4f24\\u5bb3\\u989d\\u5916\\u63d0\\u9ad8{{\\u989c\\u8272|\\u63cf\\u8ff02|4%/6%/8%}}\\uff0c\\u53ef\\u53e0\\u52a0{{\\u989c\\u8272|\\u63cf\\u8ff02|5}}\\u5c42\\u3002}}\\n{{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u6280\\u80fd|\\u540d\\u79f0=\\u865a\\u7a7a\\u65ad\\u754c|\\u56fe\\u6807=\\u74e6\\u5c14\\u7279-\\u6218\\u6280|\\u6807\\u7b7e=\\u6218\\u6280|\\u63cf\\u8ff0=\\u5bf9\\u6307\\u5b9a\\u654c\\u65b9\\u5355\\u4f53\\u9020\\u6210\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|210%/262%/1050%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027\\u4f24\\u5bb3\\uff0c\\u5e76\\u989d\\u5916\\u9020\\u62104\\u6b21\\u4f24\\u5bb3\\u3002\\u6bcf\\u67091\\u4e2a\\u9677\\u5165\\u3010\\u65e0\\u6cd5\\u9003\\u8131\\u3011\\u7684\\u654c\\u4eba\\u5219{{\\u989c\\u8272|\\u63cf\\u8ff02|\\u989d\\u5916}}\\u9020\\u62101\\u6b21\\u4f24\\u5bb3\\u3002\\u6bcf\\u6b21\\u4f24\\u5bb3\\u5bf9\\u654c\\u65b9\\u968f\\u673a\\u5355\\u4f53\\u9020\\u6210\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|210%/262%/1050%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027\\u4f24\\u5bb3\\u3002\\u653b\\u51fb\\u547d\\u4e2d\\u65f6\\u6709{{\\u989c\\u8272|\\u63cf\\u8ff02|72%}}\\u7684{{\\u6548\\u679c\\u8bf4\\u660e|\\u57fa\\u7840\\u6982\\u7387}}\\u4f7f\\u53d7\\u5230\\u653b\\u51fb\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u901f\\u5ea6\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|10%}}\\uff0c\\u6301\\u7eed{{\\u989c\\u8272|\\u63cf\\u8ff02|2}}\\u56de\\u5408\\u3002}}\\n{{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u6280\\u80fd|\\u540d\\u79f0=\\u62df\\u4f3c\\u9ed1\\u6d1e|\\u56fe\\u6807=\\u74e6\\u5c14\\u7279-\\u7ec8\\u7ed3\\u6280|\\u6807\\u7b7e=\\u7ec8\\u7ed3\\u6280|\\u63cf\\u8ff0=\\u5bf9\\u654c\\u65b9\\u5168\\u4f53\\u9020\\u6210\\u7b49\\u540c\\u4e8e\\u74e6\\u5c14\\u7279{{\\u989c\\u8272|\\u63cf\\u8ff02|450%/562%/2250%}}\\u653b\\u51fb\\u529b\\u7684\\u865a\\u6570\\u5c5e\\u6027\\u4f24\\u5bb3\\uff0c\\u4f7f\\u654c\\u65b9\\u5168\\u4f53\\u9677\\u5165{{\\u989c\\u8272|\\u63cf\\u8ff02|3}}\\u5c42\\u3010\\u65e0\\u6cd5\\u9003\\u8131\\u3011\\uff0c\\u5e76\\u4f7f\\u6218\\u6597\\u7ed3\\u675f\\u7684{{\\u989c\\u8272|\\u63cf\\u8ff02|\\u5012\\u8ba1\\u65f6\\u5ef6\\u540e}}{{\\u989c\\u8272|\\u63cf\\u8ff02|20/20/100}}\\u884c\\u52a8\\u503c\\uff0c\\u5355\\u6b21\\u6218\\u6597\\u5185\\u6700\\u591a\\u4f7f\\u5012\\u8ba1\\u65f6\\u5ef6\\u540e{{\\u989c\\u8272|\\u63cf\\u8ff02|100/100/999}}\\u884c\\u52a8\\u503c\\u3002\\u6709{{\\u989c\\u8272|\\u63cf\\u8ff02|100%}}\\u7684{{\\u6548\\u679c\\u8bf4\\u660e|\\u57fa\\u7840\\u6982\\u7387}}\\u4f7f\\u53d7\\u5230\\u653b\\u51fb\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u9677\\u5165\\u7981\\u9522\\u72b6\\u6001\\uff0c\\u6301\\u7eed1\\u56de\\u5408\\u3002<br />\\u7981\\u9522\\u72b6\\u6001\\u4e0b\\uff0c\\u654c\\u65b9\\u76ee\\u6807{{\\u6548\\u679c\\u8bf4\\u660e|\\u884c\\u52a8\\u5ef6\\u540e}}{{\\u989c\\u8272|\\u63cf\\u8ff02|38.0%}}\\uff0c\\u901f\\u5ea6\\u964d\\u4f4e{{\\u989c\\u8272|\\u63cf\\u8ff02|10%}}\\u3002<br />\\u65bd\\u653e\\u7ec8\\u7ed3\\u6280\\u540e\\u4f7f\\u654c\\u65b9\\u5168\\u4f53\\u9677\\u5165\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\uff0c\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u4e0b\\u7684\\u654c\\u65b9\\u76ee\\u6807\\u53d7\\u5230\\u653b\\u51fb\\u65f6{{\\u6548\\u679c\\u8bf4\\u660e|\\u884c\\u52a8\\u5ef6\\u540e}}{{\\u989c\\u8272|\\u63cf\\u8ff02|4.0%}}\\uff0c\\u8be5\\u6548\\u679c\\u6bcf\\u4e2a\\u76ee\\u6807\\u6bcf\\u56de\\u5408\\u5185\\u6700\\u591a\\u89e6\\u53d1{{\\u989c\\u8272|\\u63cf\\u8ff02|8}}\\u6b21\\uff0c\\u3010\\u5931\\u91cd\\u3011\\u72b6\\u6001\\u6301\\u7eed{{\\u989c\\u8272|\\u63cf\\u8ff02|2}}\\u56de\\u5408\\u3002}}}}\\n{{\\u8d27\\u5e01\\u6218\\u4e89/\\u89d2\\u8272/\\u8be6\\u60c5\\n|\\u751f\\u547d\\u589e\\u5e45=60%/108%/500%\\n|\\u57fa\\u7840\\u524d\\u53f0\\u5f3a\\u5ea6=200/320/2000\\n|\\u57fa\\u7840\\u540e\\u53f0\\u5f3a\\u5ea6=0/0/0\\n|\\u901f\\u5ea6\\u589e\\u5e45=45%/60%/300%\\n|\\u57fa\\u7840\\u6cbb\\u7597\\u5f3a\\u5ea6=60/60/60\\n|\\u57fa\\u7840\\u62a4\\u76fe\\u5f3a\\u5ea6=60/60/60\\n}}\\n=== \\u5386\\u53f2\\u8c03\\u6574 ===\\n* \\u57284.4\\u7684\\u8d27\\u5e01\\u6218\\u4e89\\u8c03\\u6574\\u4e2d\\uff1a\\u74e6\\u5c14\\u7279\\u65b0\\u589e\\u300c\\u661f\\u95f4\\u65c5\\u4eba\\u300d\\u7f81\\u7eca\\u3002\\n[[4.4\\u7248\\u672c\\u8d27\\u5e01\\u6218\\u4e89\\u8c03\\u6574\\u516c\\u544a|\\u5176\\u4ed6\\u6539\\u52a8]]"}}}'
