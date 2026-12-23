"""CW 羁绊聚合生成器·对拍闭环与 fail-closed 退出语义锁面。

出处 = skills/sr-od-dev-currency-war/scripts/gen_traits.py 模块头「对拍非零
退出语义」「翻译与成员对拍(查表契约 = 派生形态)」两节(口径单一源)。
对拍三判据:骨架(聚合 trait_name/trait_type vs config 逐键 + 无 layers 覆盖
报警)/全覆盖(条数与 id 集合 = config 过滤 type 0/1/2 后全集)/成员(members
vs 注册表自报派生集合全等)。测试注入构造输入直调对拍函数——.debug 面数据
(gitignored 区)零依赖;main 级用例把生成器落盘常量重定向 tmp_path、断言的
退出路径发生在 wiki 拉取之前,故零网络零子进程零真实落盘。

锁五件事:
1. 骨架对拍闭环:一致构造零 diff;name/type 漂移、无 layers、聚合缺条逐行归位;
2. 全覆盖对拍闭环:config 有聚合缺 / 聚合有 config 无各一行;
3. 成员对拍闭环:官方多出/自报多出差异行含 role_ids 键形;例外清单同名
   全键放行才改写 members,部分裁决 = 未裁决保持差异可见;
4. 翻译 fail-closed:翻不出的 id 进 unknown 不静默丢弃;is_hide 过滤
   (可组队员口径)与同名多档合并(成员是角色非档位);
5. fail-closed 编排闭环:帖 role_ids 含注册表翻不出 id 时 main 以
   SystemExit code=1 非零退出(函数收集 unknown → 编排拦截的完整链路)。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest


def _load_gen_traits_module():
    """从仓库根定位 skills 脚本并加载(sr-od-test 独立仓,无包路径可达)。"""
    for anc in Path(__file__).resolve().parents:
        p = (anc / 'skills' / 'sr-od-dev-currency-war' / 'scripts'
             / 'gen_traits.py')
        if p.is_file():
            spec = importlib.util.spec_from_file_location(
                '_gen_traits_under_test', p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise AssertionError('自 __file__ 向上找不到 gen_traits.py(仓库根?)')


_gt = _load_gen_traits_module()


def _skel(tid: str, name: str, ttype: int = 1) -> dict:
    """config 骨架条目形状(build_skeleton 产物键子集)。"""
    return {'trait_id': tid, 'trait_name': name, 'trait_type': ttype,
            'trait_icon': f'icon:{tid}'}


def _prod(tid: str, name: str, ttype: int = 1, layers: tuple = (2, 4),
          member_ids: tuple = (), members: tuple = ()) -> dict:
    """聚合产物条目形状(aggregate_posts + translate_members 消费面字段)。"""
    return {'trait_id': tid, 'trait_name': name, 'trait_type': ttype,
            'trait_icon': f'icon:{tid}',
            'layers': [{'layer': lay, 'quality': 4, 'trait_desc': f'效果{lay}'}
                       for lay in layers],
            'member_ids': list(member_ids), 'members': list(members),
            'simple_desc': ''}


class TestSkeletonCrosscheck:
    """骨架对拍闭环(判据 = 逐键相等 + 无 layers 覆盖报警)。"""

    def test_consistent_and_broken_matrix(self):
        """一致构造零 diff;四类破坏各产一行:name/type 漂移、基座有而聚合无
        layers(帖子覆盖报警)、基座有而聚合缺条。"""
        skeleton = {'100001': _skel('100001', '持续伤害'),
                    '100002': _skel('100002', '击破'),
                    '100003': _skel('100003', '治疗')}
        ok = {'100001': _prod('100001', '持续伤害'),
              '100002': _prod('100002', '击破'),
              '100003': _prod('100003', '治疗')}
        assert _gt.crosscheck_skeleton(ok, skeleton) == []

        bad = {'100001': {**_prod('100001', '持续伤害'), 'trait_name': '漂移名'},
               '100002': {**_prod('100002', '击破'), 'trait_type': 9,
                          'layers': []}}
        diffs = _gt.crosscheck_skeleton(bad, skeleton)
        assert len(diffs) == 4, diffs
        assert any('trait_name' in d and '100001' in d for d in diffs)
        assert any('trait_type' in d and '100002' in d for d in diffs)
        assert any('100002' in d and 'layers' in d for d in diffs)
        assert any('100003' in d and '基座有而聚合无' in d for d in diffs)


class TestFullCoverageCrosscheck:
    """全覆盖对拍闭环(判据 = 条数与 id 集合 = config 过滤后全集)。"""

    def test_consistent_and_broken_matrix(self):
        """一致零 diff;双向破坏各归其位:config 有聚合缺 / 聚合有 config 无。"""
        cfg = {'trait_info_list': [
            {'trait_id': '100001', 'trait_name': '持续伤害', 'trait_type': 1,
             'trait_icon': 'u'},
            {'trait_id': '400001', 'trait_name': '主角光环', 'trait_type': 3,
             'trait_icon': 'u'},  # type 3 不进本数据域,对拍右源不含
        ]}
        assert _gt.crosscheck_full_coverage(
            {'100001': _prod('100001', '持续伤害')}, cfg) == []

        diffs = _gt.crosscheck_full_coverage(
            {'100002': _prod('100002', '多出条')}, cfg)
        assert len(diffs) == 2, diffs
        assert any('100001' in d and 'config 有而聚合缺' in d for d in diffs)
        assert any('100002' in d and '聚合有而 config 无' in d for d in diffs)


class TestMembersCrosscheck:
    """成员对拍闭环(判据 = members vs 注册表自报派生集合全等)。"""

    @staticmethod
    def _products_one(name: str, member_ids: tuple, members: tuple) -> dict:
        return {'100001': _prod('100001', name, member_ids=member_ids,
                                members=members)}

    def test_consistent_and_two_difference_directions(self):
        """一致零 hard;官方多出(译出名的 role_ids 全集入行)/自报多出
        (该名全部档位 id 入行)两类差异行键形归位。"""
        source_map = {'r1': '甲', 'r2': '乙', 'r3': '丙'}
        hidden_ids: set[str] = set()
        bond_index = {'持续伤害': {'甲'}}
        name_sources = {'甲': ['r1'], '乙': ['r2'], '丙': ['r3']}

        ok = self._products_one('持续伤害', ('r1',), ('甲',))
        info, hard = _gt.crosscheck_members(
            ok, source_map, hidden_ids, bond_index, name_sources)
        assert hard == []
        assert info == []

        official_extra = self._products_one(
            '持续伤害', ('r1', 'r2'), ('甲', '乙'))
        info, hard = _gt.crosscheck_members(
            official_extra, source_map, hidden_ids, bond_index, name_sources)
        assert info == [] and len(hard) == 1, hard
        assert "官方成员 乙" in hard[0] and "['r2']" in hard[0]

        selfreport_extra = self._products_one('持续伤害', ('r1',), ('甲',))
        bond_two = {'持续伤害': {'甲', '丙'}}
        info, hard = _gt.crosscheck_members(
            selfreport_extra, source_map, hidden_ids, bond_two, name_sources)
        assert info == [] and len(hard) == 1, hard
        assert "自报成员 丙" in hard[0] and "['r3']" in hard[0]

    def test_exception_release_requires_full_key_set(self):
        """例外清单放行语义:同名全部档位 id 皆在清单才放行(改写 members +
        理由进 info_rows);部分裁决 = 未裁决,差异保持 hard 可见。"""
        source_map = {'r1': '甲', 'r2': '乙', 'r4': '乙'}
        bond_index = {'持续伤害': {'甲'}}
        name_sources = {'甲': ['r1'], '乙': ['r2', 'r4']}

        products = self._products_one('持续伤害', ('r1', 'r2', 'r4'),
                                      ('甲', '乙'))
        partial = {('100001', 'r2'): '召唤物不算成员(测试裁决)'}
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(_gt, 'MEMBER_EXCEPTIONS', partial)
            info, hard = _gt.crosscheck_members(
                products, source_map, set(), bond_index, name_sources)
        assert info == [] and len(hard) == 1, (info, hard)
        assert "['r2', 'r4']" in hard[0]
        assert products['100001']['members'] == ['甲', '乙']  # 未放行不改写

        products2 = self._products_one('持续伤害', ('r1', 'r2', 'r4'),
                                       ('甲', '乙'))
        full = {('100001', 'r2'): '召唤物不算成员(测试裁决)',
                ('100001', 'r4'): '召唤物不算成员(测试裁决)'}
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(_gt, 'MEMBER_EXCEPTIONS', full)
            info, hard = _gt.crosscheck_members(
                products2, source_map, set(), bond_index, name_sources)
        assert hard == []
        assert len(info) == 1 and '例外放行' in info[0]
        assert products2['100001']['members'] == ['甲']  # 放行即从 members 排除


class TestTranslateMembersFailClosed:
    """翻译段口径:fail-closed 收集 + is_hide 过滤 + 同名多档合并。"""

    def test_unknown_collected_and_filters_applied(self):
        """翻不出的 id 进 unknown(tid → [id])不静默丢弃;is_hide 条目不入
        members(可组队员口径)且记入 hidden_filtered;同名多档 id 合并为
        单一角色名(合并事件进报告句)。"""
        products = {'100001': _prod('100001', '持续伤害',
                                    member_ids=('r1', 'r2', 'h1', 'h2', 'zz'))}
        source_map = {'r1': '甲', 'r2': '甲', 'h1': '腾荒', 'h2': '腾荒'}
        hidden_filtered, unknown, note = _gt.translate_members(
            products, source_map, {'h1', 'h2'})
        assert unknown == {'100001': ['zz']}
        assert products['100001']['members'] == ['甲']  # 多档合并 + 隐藏过滤后
        assert sorted(hidden_filtered) == [
            ('100001', 'h1', '腾荒'), ('100001', 'h2', '腾荒')]
        assert '甲' in note  # r1/r2 两档同名的合并事件可见


class TestCountModeGuard:
    """count_mode 覆盖表双向引文校验与落字段(判据表单一源 = 生成器常量)。"""

    def test_override_guards_and_apply(self):
        """覆盖表每一条过三道守卫,不符各自非零退出:条目不在骨架 / 条目的说明
        缺它那种口径的句式锚;不在覆盖表的羁绊,说明里出现任何一种句式锚都算新
        候选(只数三星 STAR3、恰好 EXACT 各一例);正向落字段:覆盖表条目落自己的
        口径,其余 TOTAL。"""
        skeleton = {'100001': _skel('100001', '千星商会', 2),
                    '100002': _skel('100002', '持续伤害'),
                    '100003': _skel('100003', '少女乐队')}
        star3_anchor = '每上场1位3星【千星商会】角色,将激活1级羁绊效果'
        exact_anchor = '仅在上场恰好1/4名【少女乐队】角色时激活羁绊'
        descs = {'100001': {star3_anchor}, '100003': {exact_anchor}}
        _gt.check_count_mode(skeleton, descs)  # 一致不抛

        with pytest.raises(SystemExit, match='不在骨架'):
            _gt.check_count_mode({'100002': skeleton['100002']}, descs)
        with pytest.raises(SystemExit, match='引文校验失败'):
            _gt.check_count_mode(
                skeleton, {'100001': {'无锚文本'}, '100003': {exact_anchor}})
        with pytest.raises(SystemExit, match='新 STAR3 候选'):
            _gt.check_count_mode(skeleton, {
                **descs,
                '100002': {'每上场1位3星【持续伤害】角色,将激活1级效果'}})
        with pytest.raises(SystemExit, match='新 EXACT 候选'):
            _gt.check_count_mode(skeleton, {
                **descs,
                '100002': {'仅在上场恰好2名【持续伤害】角色时激活羁绊'}})

        products = {'100001': _prod('100001', '千星商会', 2),
                    '100002': _prod('100002', '持续伤害'),
                    '100003': _prod('100003', '少女乐队')}
        _gt.apply_count_mode(products)
        assert [products[tid]['count_mode'] for tid in products] == [
            'STAR3', 'TOTAL', 'EXACT']


class TestMainFailClosedExit:
    """fail-closed 编排闭环:main 级非零退出(main 内部编排 = 生产路径)。"""

    def test_main_exits_nonzero_on_untranslatable_role_id(self, tmp_path,
                                                          monkeypatch,
                                                          capsys):
        """帖 role_ids 含注册表翻不出 id → main 以 SystemExit code=1 退出,
        stdout 报告披露 FAIL-CLOSED 与该 id(禁静默丢弃);落盘常量已重定向
        tmp_path,真实目录零写入。"""
        first_source = sorted(_gt._CW.characters, key=lambda c: c.source)[0].source
        # 计数方式覆盖表里的羁绊(千星商会、少女乐队)都要在骨架里、说明里带各自的句式锚,
        # 否则那道守卫先于本测试要看的失败退出
        cfg = {
            'rpg_game_big_version': '4.7',
            'trait_info_list': [
                {'trait_id': '100001', 'trait_name': '测试羁绊',
                 'trait_type': 1, 'trait_icon': 'u'},
                {'trait_id': '100602', 'trait_name': '千星商会',
                 'trait_type': 2, 'trait_icon': 'u'},
                {'trait_id': '101102', 'trait_name': '少女乐队',
                 'trait_type': 0, 'trait_icon': 'u'},
            ],
            'role_property_list': [],
            'role_list': [{'id': first_source,
                           'trait_details': [{'id': '100602',
                                              'desc': '每上场1位3星【千星商会】角色,'
                                                      '将激活1级羁绊效果'},
                                             {'id': '101102',
                                              'desc': '仅在上场恰好1/4名【少女乐队】'
                                                      '角色时激活羁绊'}]}],
        }
        post = {'created_at': 1, 'tourn_detail': {'role_stages': [{'traits': [
            {'trait_id': '100001', 'trait_name': '测试羁绊', 'trait_type': 1,
             'layers': [{'layer': 2, 'quality': 4, 'trait_desc': '效果'}],
             'role_ids': [first_source, '999999999'], 'simple_desc': ''},
            {'trait_id': '100602', 'trait_name': '千星商会', 'trait_type': 2,
             'layers': [{'layer': 1, 'quality': 4, 'trait_desc': '三星效果'}],
             'role_ids': [first_source], 'simple_desc': ''},
            {'trait_id': '101102', 'trait_name': '少女乐队', 'trait_type': 0,
             'layers': [{'layer': 1, 'quality': 4, 'trait_desc': '效果'}],
             'role_ids': [first_source], 'simple_desc': ''},
        ]}]}}
        cfg_path = tmp_path / 'config_v4.7.json'
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False),
                            encoding='utf-8')
        lineups_path = tmp_path / 'lineups_Hot.jsonl'
        lineups_path.write_text(json.dumps(post, ensure_ascii=False) + '\n',
                                encoding='utf-8')

        monkeypatch.setattr(_gt, 'PLAZA_DIR', tmp_path / 'plaza')
        monkeypatch.setattr(_gt, 'REPORT_SAMPLE_DIR', tmp_path / 'reports')
        monkeypatch.setattr(sys, 'argv', [
            'gen_traits.py', '--config', str(cfg_path),
            '--lineups', str(lineups_path)])
        with pytest.raises(SystemExit) as excinfo:
            _gt.main()
        assert excinfo.value.code == 1
        out = capsys.readouterr().out
        assert 'FAIL-CLOSED' in out and '999999999' in out


class TestMultiSourceParsers:
    """三源解析器核心契约(攻略广场 / BWIKI / 米游社 wiki)。

    出处 = gen_traits.py 模块头「数据源分工」与各解析函数 docstring。
    """

    def test_plaza_render_rich_icon_dedup_and_fill(self):
        """display=icon 缺文字时补属性名(双图标合为前/后台强度),前后已有同名文字不重复。"""
        prop_map = {
            'ExtraFrontPowerAddedRatio1': '前台强度',
            'ExtraBackPowerAddedRatio1': '后台强度',
            'ExtraSpeedAddedRatio1': '速度增幅',
            'ExtraHeight': '身高',
        }
        # 1) 纯图标无紧邻文字 → 补全属性名
        s1, w1 = _gt.render_rich(
            '提供<color=#f29e38ff>40%</color>'
            '<property type=ExtraFrontPowerAddedRatio1 display=icon>'
            '<property type=ExtraBackPowerAddedRatio1 display=icon>'
            '和20%<property type=ExtraSpeedAddedRatio1 display=icon>。',
            prop_map,
        )
        assert w1 == []
        assert s1 == '提供40%前/后台强度和20%速度增幅。'

        # 2) 后缀已有「前/后台强度」、前缀已有「【身高】」→ 不重复
        s2, w2 = _gt.render_rich(
            '20%<property type=ExtraFrontPowerAddedRatio1 display=icon>'
            '<property type=ExtraBackPowerAddedRatio1 display=icon>前/后台强度，'
            '获得1点【身高】<property type=ExtraHeight display=icon>和2点<property type=ExtraHeight display=icon>。',
            prop_map,
        )
        assert w2 == []
        assert s2 == '20%前/后台强度，获得1点【身高】和2点身高。'

    def test_bwiki_season_slice_icon_and_variants(self):
        """BWIKI 先剥注释再切赛季节;图标防重复补名;切换板多块提取全部变体并剔除实时计数行。"""
        wt_single = (
            '<!-- ==入画奇航== 注释里的假标题 -->\n'
            '==入画奇航==\n'
            '{{货币战争/羁绊|测试羁绊|阵营羁绊\n'
            '|描述=获得{{颜色|描述2|10%}}[[文件:货币战争-前台强度.png|link=]][[文件:货币战争-后台强度.png|link=]]。\n'
            '|提示1=【身高】[[文件:货币战争-身高.png|link=]]：每点强化。<br>当前装备数： 0/12\n'
            '|羁绊2级=提供20%[[文件:货币战争-速度增幅.png|link=]]。\n'
            '}}\n'
            '==零和博弈==\n'
            '{{货币战争/羁绊|测试羁绊|阵营羁绊|描述=旧赛季|羁绊2级=旧效果}}\n'
        )
        parsed, warns = _gt.parse_bwiki_trait(wt_single, season='入画奇航')
        assert warns == [] and parsed is not None
        assert parsed['simple_desc'] == '获得10%前/后台强度。'
        assert parsed['layers'] == [{'layer': 2, 'trait_desc': '提供20%速度增幅。'}]
        assert parsed['remarks'] == ['【身高】：每点强化。']  # 实时计数行已剥

        wt_multi = (
            '{{切换板|默认显示|幻月游戏·愿力}}\n'
            '{{切换板|默认折叠|幻月游戏·经验}}\n'
            '{{货币战争/羁绊|幻月游戏|阵营羁绊\n'
            '|描述=规则A\n|羁绊3级=A3\n|羁绊9级=A9\n}}\n'
            '{{货币战争/羁绊|幻月游戏|阵营羁绊\n'
            '|描述=规则B\n|羁绊3级=B3\n|羁绊10级=B10\n}}\n'
        )
        parsed_m, warns_m = _gt.parse_bwiki_trait(wt_multi, season='入画奇航')
        assert warns_m == [] and parsed_m is not None
        assert [v['name'] for v in parsed_m['variants']] == ['幻月游戏·愿力', '幻月游戏·经验']
        assert [ly['layer'] for ly in parsed_m['variants'][0]['layers']] == [3, 9]

    def test_miyoushe_wiki_parser_and_quality_guard(self):
        """米游社 wiki 提取介绍/分级/备注并识别错括号与残缺转义符。"""
        clean_html = (
            '<td class="h3">介绍</td><td><p>总述内容。</p><p><em>备注一。</em></p></td>'
            '<h2>羁绊分级效果</h2>'
            '<p><span>2</span>：二档效果。</p><p><span>4</span>：四档效果。</p>'
            '<p><em>备注二。</em></p>'
        )
        ok = _gt.parse_wiki_entry(clean_html)
        assert ok['simple_desc'] == '总述内容。'
        assert ok['layers'] == [{'layer': 2, 'trait_desc': '二档效果。'},
                                {'layer': 4, 'trait_desc': '四档效果。'}]
        assert ok['remarks'] == ['备注一。', '备注二。']
        assert ok['quality_issues'] == []

        dirty_html = (
            '<td class="h3">介绍</td><td><p>总述</p></td>'
            '<h2>羁绊分级效果</h2>'
            '<p>2：消耗&gt;获得[共舞】。</p>'
        )
        bad = _gt.parse_wiki_entry(dirty_html)
        assert len(bad['quality_issues']) == 2


class TestMergeTraitTexts:
    """多源文案合并:优先级、档位门禁自动降级、显式覆盖表与多规则变体。

    出处 = gen_traits.py 模块头「多源文案合并策略」。
    """

    def test_priority_tier_gate_override_and_variants(self, monkeypatch):
        """验证四条路径:正常选 bwiki;bwiki 档位不符降级到干净的 miyoushe_wiki;
        社区源全不过门禁回落 plaza;显式覆盖表锁定源;多规则写 variants 且保留骨架档位。"""
        products = {
            't_bw': {**_prod('t_bw', '常规甲', layers=(2, 4)),
                     'simple_desc': 'plaza甲', 'remarks': ['p_rem'], 'variants': [], 'desc_source': 'plaza'},
            't_wiki': {**_prod('t_wiki', '常规乙', layers=(1, 2)),
                       'simple_desc': 'plaza乙', 'remarks': [], 'variants': [], 'desc_source': 'plaza'},
            't_plaza': {**_prod('t_plaza', '常规丙', layers=(1, 2)),
                        'simple_desc': 'plaza丙', 'remarks': ['p_c'], 'variants': [], 'desc_source': 'plaza'},
            't_ovr': {**_prod('t_ovr', '指定丁', layers=(1, 2)),
                      'simple_desc': 'plaza丁', 'remarks': [], 'variants': [], 'desc_source': 'plaza'},
            't_var': {**_prod('t_var', '多规则戊', layers=(3, 10)),
                      'simple_desc': '总述戊', 'remarks': [], 'variants': [], 'desc_source': 'plaza'},
        }
        bwiki_parsed = {
            '常规甲': {'simple_desc': 'bw甲', 'layers': [
                {'layer': 2, 'trait_desc': 'bw2'}, {'layer': 4, 'trait_desc': 'bw4'}],
                'remarks': ['bw_rem'], 'variants': []},
            # 档位 1/2/3/4 != plaza 1/2 → 门禁拒绝
            '常规乙': {'simple_desc': '旧bw乙', 'layers': [
                {'layer': n, 'trait_desc': f'旧{n}'} for n in (1, 2, 3, 4)],
                'remarks': [], 'variants': []},
            '常规丙': None,
            '指定丁': {'simple_desc': 'bw丁', 'layers': [
                {'layer': 1, 'trait_desc': 'bw1'}, {'layer': 2, 'trait_desc': 'bw2'}],
                'remarks': [], 'variants': []},
            '多规则戊': {'simple_desc': '', 'layers': [], 'remarks': [], 'variants': [
                {'name': '戊·甲', 'simple_desc': '甲述',
                 'layers': [{'layer': 3, 'trait_desc': '甲3'}, {'layer': 9, 'trait_desc': '甲9'}], 'remarks': []},
                {'name': '戊·乙', 'simple_desc': '乙述',
                 'layers': [{'layer': 3, 'trait_desc': '乙3'}, {'layer': 10, 'trait_desc': '乙10'}], 'remarks': []},
            ]},
        }
        wiki_parsed = {
            '常规乙': {'simple_desc': 'wiki乙', 'layers': [
                {'layer': 1, 'trait_desc': 'w1'}, {'layer': 2, 'trait_desc': 'w2'}],
                'remarks': ['w_rem'], 'quality_issues': []},
            '常规丙': {'simple_desc': 'wiki丙', 'layers': [
                {'layer': 1, 'trait_desc': '[错括号】'}, {'layer': 2, 'trait_desc': 'w2'}],
                'remarks': [], 'quality_issues': ['错括号([…】或【…])']},
        }

        monkeypatch.setattr(_gt, 'DESC_SOURCE_OVERRIDES', {'指定丁': ('plaza', '测试指定')})
        monkeypatch.setattr(_gt, 'MULTI_VARIANT_TRAITS', frozenset({'多规则戊'}))

        rows = _gt.merge_trait_texts(products, bwiki_parsed, wiki_parsed)
        assert len(rows) == 5

        assert products['t_bw']['desc_source'] == 'bwiki'
        assert products['t_bw']['layers'][0]['quality'] == 4  # 保留骨架 quality
        assert products['t_bw']['remarks'] == ['bw_rem']

        assert products['t_wiki']['desc_source'] == 'miyoushe_wiki'
        assert products['t_wiki']['layers'][1]['trait_desc'] == 'w2'

        assert products['t_plaza']['desc_source'] == 'plaza'
        assert products['t_plaza']['simple_desc'] == 'plaza丙'

        assert products['t_ovr']['desc_source'] == 'plaza'
        assert products['t_ovr']['simple_desc'] == 'plaza丁'

        assert products['t_var']['desc_source'] == 'bwiki'
        assert [ly['layer'] for ly in products['t_var']['layers']] == [3, 10]
        assert '(9人档)' in products['t_var']['layers'][1]['trait_desc']
        assert len(products['t_var']['variants']) == 2

