"""gen_bwiki_chars 生成器单测:页面解析 / 守卫矩阵 / 赛季与页名解析 / 对拍闭环。

出处 = skills/sr-od-dev-currency-war/scripts/gen_bwiki_chars.py 模块头与 design §2.2/§2.4
(迭代 .temp/changes/active/2026-12-01-cw-bwiki-charskills/design.md;口径单一源)。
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

from sr_od.application.currency_war.data.cw_chars import CHARACTERS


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
    for char in CHARACTERS:
        if char.name == name:
            for sk in char.skills:
                anchor.setdefault(sk.front_back, sk.desc)
    return anchor


def _position_of(name: str) -> str:
    for char in CHARACTERS:
        if char.name == name:
            return char.position
    return ''


def _costs_of(name: str) -> set[int]:
    return {c.cost for c in CHARACTERS if c.name == name}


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
        entry = result['entry']
        assert entry is not None and result['untitled'] is False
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
        entry = result['entry']
        assert entry is not None
        assert [s['title'] for s in entry['sides']] == ['后台']
        assert len(entry['sides'][0]['skills']) == 2
        assert entry['light_cone_name'] == ''  # 光锥模板有但无「专光名称」参数
        assert len(entry['eidolons']) == 6

    def test_pam_scaffold_is_shell(self) -> None:
        result = _parse('帕姆王', FIXTURE_PAM)
        assert result['violations'] == []
        assert result['gap'] == '空壳'
        assert result['untitled'] is True  # 只有注释态标题,剥注释后无赛季标题
        assert result['entry'] is None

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
        assert result['entry'] is None


# ===== 守卫矩阵 =====


def _main_template(body: str) -> str:
    return '{{货币战争/角色|' + body + '}}'


class TestGuards:
    def test_missing_main_template(self) -> None:
        result = _parse('瓦尔特', '没有任何模板的页面')
        assert any('守卫①' in v for v in result['violations'])

    def test_duplicate_main_template(self) -> None:
        body = '模板内容'
        result = _parse('瓦尔特', _main_template(body) + '\n' + _main_template(body))
        assert any('守卫①' in v for v in result['violations'])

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
        assert result['entry'] is not None
        assert any('动态尾缀' in w for w in result['warnings'])

    def test_partial_eidolons(self) -> None:
        page = _main_template(
            '费用=1|技能组标题1=前台|技能组描述1=文字|星魂1描述=魂一|星魂2描述=魂二'
            '|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}')
        result = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert any('守卫⑤' in v for v in result['violations'])

    def test_violations_collected_across_groups(self) -> None:
        """全量收集:同页两个已填组各自违规(②值域 + ⑥锚)互不吞;违规组不产出。"""
        page = _main_template(
            '费用=1'
            '|技能组标题1=前排|技能组描述1=文字|技能组1={{货币战争/角色/技能|名称=甲|标签=战技|描述=效果}}'
            '|技能组标题2=前台|技能组描述2=别的文字|技能组2={{货币战争/角色/技能|名称=乙|标签=战技|描述=效果}}')
        r = _g.parse_page('测试员', '测试员', page, {'front': '文字'}, {1}, 'common')
        assert any('守卫②' in v for v in r['violations'])
        assert any('守卫⑥' in v for v in r['violations'])
        assert r['entry'] is None  # 违规组不产出,已填组清空 → 空壳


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


class TestCheckOnlyLoop:
    def test_generate_then_check_roundtrip(self, tmp_path, monkeypatch) -> None:
        snap = _build_snapshot(tmp_path)
        out_file = tmp_path / 'cw_chars_bwiki_data.py'
        monkeypatch.setattr(_g, 'OUT_DATA', out_file)
        monkeypatch.setattr(_g, 'SNAP_BASE', tmp_path)
        monkeypatch.setattr(_g, 'PAGE_ALIASES', {})  # 别名页不在本快照内;别名解析归 resolve 单测管
        assert _g.run(snap, check_only=False) == 0
        assert out_file.exists()
        assert "'瓦尔特'" in out_file.read_text(encoding='utf-8')
        assert 'GAPS' in out_file.read_text(encoding='utf-8')
        # 归零
        assert _g.run(snap, check_only=True) == 0
        # 篡改 → 非零
        out_file.write_text(out_file.read_text(encoding='utf-8').replace('瓦尔特', '瓦尔特X'), encoding='utf-8')
        assert _g.run(snap, check_only=True) == 1

    def test_check_only_requires_snapshot(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr(_g, 'OUT_DATA', tmp_path / 'out.py')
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
