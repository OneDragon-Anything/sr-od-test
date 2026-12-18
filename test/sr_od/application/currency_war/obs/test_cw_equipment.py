"""装备识别回归：穿戴装备小图标读链（``cw_equipment.read_equipped_below``）与装备栏读数（``read_equips_cached``）。

**穿戴装备小图标读链**（流程与判据见 src ``cw_equipment.py``「穿戴装备识别」块注释）。一张样本一测：整帧按排各识别一次、
逐槽断言，没列出的槽位都必须不在结果里（读空）。

- 干净图标：第一读直接读出名字——前排 1 件与 2 件（``equipped_front_one_and_two_badge`` 的 F1、F4 左件）、
  后排 1 件两个位置（``equipped_back_one``）。
- 挡法补读（图标被压住一角时，只拿模板上固定的一小块重比）：图标左下角叠着数量数字（``…two_badge`` 的 F4 右件；
  ``equipped_front_three`` 的后排 1 号位，两位数字）；火光横穿图标上沿（``equipped_flame_read`` 的后排 3 号位，读出 3 件）。
- 3 件布局：``equipped_front_three`` 的 F3（左件被大号数字「0」压着一角，第一读读出）。
- 图标全被盖住、又没有数量数字的格子读空，不报 ``EQUIP_UNKNOWN``（``test_covered_without_digit_reads_empty``，
  样本 ``equipped_flame_no_icon`` 的后排 3 号位）——这种格子没有线索可报；带火光的卡片下角色可能一件装备都没穿，火光不能当线索。
- 读不清：格子带数量数字却读不出图标，整格报 ``EQUIP_UNKNOWN``（``equipped_flame_badge_unknown`` 的后排 3 号位）；
  第一读峰分不到可信线的位置也报 ``EQUIP_UNKNOWN``（``equipped_low_score_unknown`` 的 F4，卡片带高亮框）。
- 底板占用兜底：两读读不出、又没有数量数字、但图标底板在（无火光）的格子也报 ``EQUIP_UNKNOWN`` 不读空
  （``test_below_plate_fallback_reports_unknown_without_live_template``；火光不算线索的读空语义由
  ``test_covered_without_digit_reads_empty`` 守着）。
- 实机裁片模板：信心注入器官方平面图满底无透明边距，below ~32px 小图标 TM 结构性错配读空——below 链经
  ``merge_below_icon_tmpl`` 用 cw_others 实机裁片（``equip_below_confidence_injector``）同键替换官方图
  （``test_read_row_equipped_confidence_injector_via_live_template``，两张 ``equipped_confidence_injector*`` 样本；
  装备栏与合成浮层仍用官方图）。
- 关注日志可以延后写（``test_deferred_logs_are_written_later_unchanged``）：传了攒记录的列表，读的时候不写日志、
  不存证据图；回主线程写出去的和不传时逐条相同、顺序不变。

真值来源：八个实机对局的备战画面（截图文件名时间 ``20261118_035012`` / ``20261118_035035`` / ``20261118_035201`` /
``20261123_131741`` / ``20261123_155407`` / ``20261123_190355`` / ``20261125_200121`` / ``20261128_160825``），逐槽看图核对；
``equipped_confidence_injector*`` 两张来自 2026-12-10 的对局实机帧（逐槽看图核对）。
装备栏样本另见 ``_BAR_EXPECT``（同样逐件看图核对）。

``test_read_row_equipped`` 另锁调用方按排前缀传「图标顶边行号」这一处接线——挡法补读按它定 5 个候选位置在哪一带找。

**进阶装备和它的特权版共用一张图**（注册表 ``template`` 相同），按图标右下角的白勾分出是哪一条：

- 角色卡片下（样本 ``后排7槽-佩佩`` 前排 1 中间那件，真特权装备 → ``永动机·特权``，见 ``_EXPECT``）。白勾被宽数字框压住时报
  ``EQUIP_UNKNOWN``；一位数字的框贴在图标左下角、压不到白勾，不碍事（``test_worn_shared_icon_resolved_by_check_and_blocked_by_wide_digit``，合成）。
- 装备栏（``test_owned_bar_resolves_shared_icon_by_check``，合成：贴白勾 → ``虫洞掘进钻头·特权``、角标白勾；装备栏里带白勾的格子还没有实机样本）。

**搜索区的水平中心**跟着装备图标走，不照抄头像框中线：棋盘画成斜面、卡片上窄下宽，头像框按卡片中部登记而图标在卡片最底下，
所以离画面中轴越远的槽位越往外推。后排槽数不固定（画面档里 ``后排`` / ``后排 N 槽`` 各一套前缀），系数按前缀开头匹配。
``test_search_strip_centre_follows_icons`` 锁这条映射；``test_read_row_equipped_outer_slots`` 锁调用方把排前缀传进去，
样本 ``equipped_back_outer_slots``（后排 7 槽）：1 号位 3 件（离头像框中线偏左 9.5 像素，不推的话最左一件落在搜索区外）、
2 号位左件压着白色方块角标（不推的话挡法补读在错的位置上找不到它）。

**装备栏读数**（右侧 owned；流程见 src ``cw_equipment.py``「装备区固定网格」块注释）。锁四件事：

- 先认右上角的「装备追踪中」标签再选网格：有标签用下移网格，没有用原位网格。标签后面跟着头像时文字整体左移，建档区域要盖得住
  （样本 ``owned_bar_tracking_label_avatars``，三个头像；标签后不带头像的形态暂无样本）。期望读数（``_BAR_EXPECT``）是这几张
  样本上逐件核对过的结果：名字，和每格中心相差不超过 3 像素的位置。它锁的是「选对网格、逐格读得出」。
- 两套网格是写死的常量：下移网格的每一格 = 原位网格同一格往下 24 像素。表里写错一个数，带标签的样本上会把一行读两遍、
  漏掉末行（每格的裁片只有 56 像素半宽，够不着错位的那一格）。
- 同一张图、同一份模板只识别一次；换了图、或者换了模板的内容，要重新识别。
- 图标右下角带白色角标的格子：先盖掉角标再认名字，名字的分数不被角标压低；认出的是哪个角标逐格报出来（``_BAR_BADGE_EXPECT``）。
  角标按角标名报：阿哈装备的白色笑脸面具报「欢愉」，白色方块报「星核猎手」，列车改件的报「三瓣形」，骇客改件的报「月牙」。
- 模板库里有、原先认不出的骇客改件三件认得出名字（``owned_bar_hacker_cassette`` / ``_shield`` / ``_chip``：
  数据拷贝仪、病毒防火墙、破解芯片，都带月牙角标）。
- 模板库里没有的装备认不出名字，但认出角标的格子照样报出来（把表外装备的模板拿掉再读上面两张，``_BAR_UNNAMED_EXPECT``）：
  名字是 ``EQUIP_UNKNOWN``、位置是网格给的格心——不报的话这一格当成空的，它后面的格子都读不到。
- 靠角标才知道有东西的格子，盖掉角标后碰上的名字要领先第二名才算认出来（盾牌那格拿掉模板后碰上「光能盾牌」：
  领先不到 0.07，不认，报 ``EQUIP_UNKNOWN``）。

模板从主仓 ``assets/template/cw_equip`` 现读并按下方写死的已入库名单过滤——目录里可能有他批在飞件,
否定断言（没列出的槽位不在返回里）对每张模板都敏感。缺样本 / 缺模板 → skip。
模板比对贵：只读断言槽位的样本和装备栏样本用缩窄的模板库（期望读数里出现的名字加若干件诱饵，见 ``_narrowed``）；
整帧全读的那张样本、``_NEEDS_FULL_LIBRARY`` 点名的两张、表外装备那两条、白勾分辨那条仍用全库，「读空不误报」对全库的检查由它们承担。

**材料带道具与穿着状态的骇客改件**：材料带槽 1..3 认道具注册表里的工具（模板住 ``assets/template/cw_others``，
匹配池不经装备注册表；两种投影仪共用一张模板、按颜色分名字）；穿在角色身上的骇客改件画在卡片左上角，
不占卡片下面的装备位、不混进 ``read_row_equipped`` 的名单——由 ``read_row_corner_equips`` 单独一份读数
（槽位映射与后排隔离由它的镜像用例 ``cw_identity_obs/test_read_row_corner_equips.py`` 守着）。
模板读不到 → skip。
"""
from __future__ import annotations

from collections.abc import Iterator
from functools import cache
from pathlib import Path

import numpy as np
import pytest
import yaml
from test.conftest import SrTestContext

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.utils import cv2_utils
from one_dragon.utils.file_utils import get_project_root
from sr_od.application.currency_war.obs import cw_equipment as ce
from sr_od.application.currency_war.obs.cw_identity_obs import (
    avatar_to_below,
    read_row_corner_equips,
    read_row_equipped,
)
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_SCREEN_NAME = '货币战争-备战'
_SCREEN_DIR = '货币战争-备战'

#: 已入库模板名单 = ``git -c core.quotepath=false ls-files assets/template/cw_equip``。
#: 后续入库的模板要补进来。
_TRACKED_TMPL: tuple[str, ...] = (
    '仙舟舰队星徽', '以太钻头', '信心注入器', '光能电池', '光能盾牌', '光速螺旋桨', '冷笑话引擎', '击云掣电',
    '击破星徽', '动能激发剑', '千星商会星徽', '反击星徽', '反卫星狙击枪', '反螺旋舞步', '反重力皮靴', '召唤星徽',
    '和平手枪', '垃圾袋', '天基轨道炮', '奇兽花园星徽', '守护星徽', '小小巨人星徽', '幸运星', '幻月游戏星徽',
    '幻造巨铠', '开拓的鸣笛', '开拓银轨星徽', '很硬的甲', '战场进化手册', '折叠小刀', '持续伤害星徽', '掩体生成枪',
    '救世烩面', '斩首行动', '无名的证明', '明星苏乐达', '星核猎手星徽', '星航履', '星间旅人星徽', '未唱名面具',
    '杀红眼', '梦境交织星徽', '欢愉星徽', '欢聚套餐', '武器大师', '永动机', '治疗星徽', '流星飞翼', '火力风暴潮',
    '热血沸腾拳', '物质分解液', '生命之环', '生命之花', '电磁弹射器', '痛觉阻断芯片', '碎星斩舰刀', '红烧狮子头',
    '红钻', '绝对热量', '群攻星徽', '翻飞之币', '胜利之旗', '能量星徽', '蓄能帆', '蓝钻', '虫洞掘进钻头', '蝶豆糕',
    '行星钻地弹', '财富宝钻', '轮滑鞋', '连击星徽', '迷境烤红薯', '追击星徽', '追逐星辰', '量产型装甲', '闪光手榴弹',
    '随便骰子', '领航旗帜', '高周波电锯', '黄金大饭店星徽',
    # 骇客改件 9 件 + 列车改件里只给帕姆王穿的 2 件
    '数据拷贝仪', '病毒防火墙', '破解芯片', '炫酷墨镜', '扑满病毒', '欢愉卡带', '星核猎手卡带',
    '幻月游戏卡带', '管理员手套', '超载能源模块', '进化改装模块',
)

#: 官方装备表里没有的 11 件的模板文件名（9 件骇客改件来自 BWIKI，2 件手工登记）。
#: 「管理员手套」是「管理员手⬛？！」的别名：装备名带符号，图标文件按别名命名，加载模板时键换成装备名。
_EXTRA_TMPL: frozenset[str] = frozenset((
    '数据拷贝仪', '病毒防火墙', '破解芯片', '炫酷墨镜', '扑满病毒', '欢愉卡带', '星核猎手卡带',
    '幻月游戏卡带', '管理员手套', '超载能源模块', '进化改装模块',
))

#: 样本 → (后排槽数, 期望读数, 是否把整帧全部槽位都读一遍)。槽位键:``F2`` = 前排 2 号位,``B3`` = 后排 3 号位。
#: 整帧全读的样本同时断言「没列出的槽位都不在返回里」(读空);其余样本只读断言到的槽位——整帧模板匹配贵,
#: 读空的断言由一张样本承担就够。
_EXPECT: dict[str, tuple[int, dict[str, list[str]], bool]] = {
    'equipped_front_one_and_two_badge': (6, {'F1': ['和平手枪'], 'F4': ['幸运星', '火力风暴潮']}, True),
    'equipped_back_one': (6, {'B2': ['光能电池'], 'B3': ['量产型装甲']}, False),
    'equipped_low_score_unknown': (7, {'F1': ['折叠小刀'], 'F4': [ce.EQUIP_UNKNOWN]}, False),
    'equipped_flame_no_icon': (6, {'F4': ['火力风暴潮']}, False),
    'equipped_flame_badge_unknown': (6, {'F4': ['火力风暴潮'], 'B3': [ce.EQUIP_UNKNOWN]}, False),
    'equipped_flame_read': (6, {'B3': ['生命之花', '星航履', '永动机']}, False),
    'equipped_front_three': (6, {'F3': ['火力风暴潮', '星航履', '高周波电锯'], 'B1': ['翻飞之币']}, False),
    # 前排 1 中间那件是特权装备：永动机的图，右下角多一个白色的勾（用户口述，逐件看图核对过）。
    '后排7槽-佩佩': (7, {'F1': ['火力风暴潮', '永动机·特权', '轮滑鞋']}, False),
}


#: 读数取决于「期望里没写出名字的模板」的样本,仍用全库:``equipped_low_score_unknown`` 的 F4 报读不清,
#: 靠的是角色穿着的那几件模板在场却读不可信;``后排7槽-佩佩`` 的特权装备和进阶装备共用一张图,靠两件同在库才分得开。
_NEEDS_FULL_LIBRARY: set[str] = {'equipped_low_score_unknown', '后排7槽-佩佩'}

#: 缩窄时补进来的诱饵件数:否定断言（没列出的槽位读空）仍然对着一批无关模板。
_NARROW_DECOYS: int = 24


def _narrowed(templates: dict[str, object], used: set[str]) -> dict[str, object]:
    """缩窄的模板库:``used`` 里的名字加上按名字排序的前若干件诱饵。"""
    kept = (used & set(templates)) | set(sorted(set(templates) - used)[:_NARROW_DECOYS])
    return {n: t for n, t in templates.items() if n in kept}


def _screens_dir() -> Path:
    return get_project_root() / 'sr-od-test' / 'screens' / _SCREEN_DIR


@pytest.fixture(scope='module')
def equip_templates() -> dict[str, object]:
    """装备栏读数用的模板（``load_equip_templates`` 结果，按已入库名单过滤）；整模块只加载一次。"""
    base = get_project_root() / 'assets' / 'template' / 'cw_equip'
    if not base.is_dir():
        pytest.skip('装备模板目录缺失')
    templates = ce.load_equip_templates(base)
    return {n: t for n, t in templates.items() if n in _TRACKED_TMPL}


def _load(name: str) -> object | None:
    for suffix in ('.webp', '.png'):
        f = _screens_dir() / f'{name}{suffix}'
        if f.is_file():
            return cv2_utils.read_image(str(f))
    return None


@pytest.fixture(scope='module')
def tmpl_grays() -> dict[str, object]:
    """模板的解码 + 灰度转换整模块只做一次,全部样本共用。"""
    base = get_project_root() / 'assets' / 'template' / 'cw_equip'
    if not base.is_dir():
        pytest.skip('装备模板目录缺失')
    grays = ce.load_equip_tm_grays(base)
    return {n: g for n, g in grays.items() if n in _TRACKED_TMPL}


@pytest.fixture(autouse=True)
def _stub_cw_io(monkeypatch: pytest.MonkeyPatch) -> None:
    """读链只记日志 / 截图名;打桩保证测试零真实副作用。"""
    monkeypatch.setattr(ce, 'cw_log', lambda *args, **kwargs: None)
    monkeypatch.setattr(ce, 'cw_shot', lambda image, name: name)


@pytest.fixture(autouse=True)
def _isolated_grid_cache() -> Iterator[None]:
    """每条测试前后都清空装备栏读数缓存。缓存是模块级的,一条测试写进去的结果不能被另一条拿去用。"""
    ce.clear_equip_grid_cache()
    yield
    ce.clear_equip_grid_cache()


@cache
def _avatar_rects() -> dict[str, Rect]:
    """画面档里备战画面全部槽位头像的 rect(合并缓存整份只解析一次)。"""
    merged = get_project_root() / 'assets' / 'game_data' / 'screen_info' / '_od_merged.yml'
    data = yaml.safe_load(merged.read_text(encoding='utf-8'))
    screen = next(s for s in data if s.get('screen_name') == _SCREEN_NAME)
    return {a['area_name']: Rect(*a['pc_rect']) for a in screen['area_list'] if 'pc_rect' in a}


def _row_of(prefix: str, count: int) -> tuple[str, dict[int, Rect]]:
    """一排的槽位键前缀(F / B)与各槽位的 below-avatar 搜索区(头像 rect → ``avatar_to_below``,和产品入口同样的算法),后者键 = 槽位序号。"""
    areas = _avatar_rects()
    row_key = 'F' if prefix == '前排' else 'B'
    return row_key, {i: avatar_to_below(areas[f'{prefix}-{i}'], prefix) for i in range(1, count + 1)}


@pytest.mark.parametrize('name', sorted(_EXPECT))
def test_read_equipped_below(name: str, tmpl_grays: dict[str, object]) -> None:
    img = _load(name)
    if img is None:
        pytest.skip(f'样本缺失 {name}')
    back_n, expect, read_all = _EXPECT[name]
    grays = tmpl_grays
    if not read_all and name not in _NEEDS_FULL_LIBRARY:
        grays = _narrowed(tmpl_grays, {equip for equips in expect.values() for equip in equips})
    rows = (('前排', 4), ('后排' if back_n == 6 else f'后排{back_n}槽', back_n))
    out: dict[str, list[str]] = {}
    for prefix, count in rows:
        row_key, rects = _row_of(prefix, count)
        if not read_all:
            rects = {i: rect for i, rect in rects.items() if f'{row_key}{i}' in expect}
        equipped = ce.read_equipped_below(img, grays, list(rects.items()), icon_top_y=ce.equip_icon_top_y(prefix))
        out.update({f'{row_key}{idx}': equips for idx, equips in equipped.items()})
    assert out == expect, name


def test_read_row_equipped(test_context: SrTestContext, tmpl_grays: dict[str, object]) -> None:
    """调用方按排前缀传图标顶边行号(前排 / 后排各一个值):挡法补读按它定 5 个候选位置在哪一带找。

    行号传成别的排的值时,这张样本的后排 3 号位会把最左边那件读成别的装备——所以整排读出来必须正好是三件、名字全对。
    """
    img = _load('equipped_flame_read')
    if img is None:
        pytest.skip('样本缺失 equipped_flame_read')
    equipped = read_row_equipped(test_context, img, _narrowed(
        tmpl_grays, {'生命之花', '星航履', '永动机'}), '后排', 6)
    assert equipped == {3: ['生命之花', '星航履', '永动机']}


def test_read_row_equipped_outer_slots(test_context: SrTestContext, tmpl_grays: dict[str, object]) -> None:
    """调用方把排前缀传给搜索区,两端的格子才读得全:1 号位 3 件、2 号位压着角标的左件都读出名字。

    只看这两格(这排其余 4 格的读法由别的样本守着)。前缀没传进去的话,1 号位报 ``EQUIP_UNKNOWN``、2 号位左件读不出。
    """
    img = _load('equipped_back_outer_slots')
    if img is None:
        pytest.skip('样本缺失 equipped_back_outer_slots')
    equipped = read_row_equipped(test_context, img, _narrowed(
        tmpl_grays, {'随便骰子', '虫洞掘进钻头', '冷笑话引擎', '信心注入器', '幻月游戏星徽'}), '后排7槽', 7)
    assert equipped.get(1) == ['随便骰子', '虫洞掘进钻头', '冷笑话引擎']
    assert equipped.get(2) == ['信心注入器', '幻月游戏星徽']


def test_read_row_equipped_confidence_injector_via_live_template(
        test_context: SrTestContext, tmpl_grays: dict[str, object]) -> None:
    """信心注入器卡下小图标换用实机裁片模板(cw_others ``equip_below_confidence_injector``,经
    ``merge_below_icon_tmpl`` 同键替换官方平面图):两张实机帧的后排 1 号位都读出「信心注入器」,
    同帧其他穿戴件照旧、空槽照旧不在返回里。

    官方平面图满底无透明边距,below ~32px 小图标 TM 结构性错配——这两格修复前全库最高峰 0.491、
    尖锐度 0.170,过不了 0.58 / 0.20 双门,读空。实机裁片判别力:同件异帧 1.000、跨排 0.801、异件格最高 0.518。
    """
    expect = {
        'equipped_confidence_injector': {1: ['信心注入器'], 2: ['和平手枪'], 3: ['光能电池'], 4: ['永动机']},
        'equipped_confidence_injector_refit': {1: ['信心注入器'], 2: ['和平手枪'], 4: ['永动机']},
    }
    for name, row_expect in expect.items():
        img = _load(name)
        if img is None:
            pytest.skip(f'样本缺失 {name}')
        equipped = read_row_equipped(test_context, img, _narrowed(
            tmpl_grays, {'信心注入器', '和平手枪', '光能电池', '永动机'}), '后排7槽', 7)
        assert equipped == row_expect, name


def test_below_plate_fallback_reports_unknown_without_live_template(tmpl_grays: dict[str, object]) -> None:
    """底板占用兜底:两读都读不出、又没有数量数字,但图标底板在(无火光)的格子报 ``EQUIP_UNKNOWN``,不读空。

    用官方平面图库直读 ``equipped_confidence_injector`` 整排(实机模板不参与,等同「模板库没有这件」的未来场景):
    1 号位从读空变成 ``EQUIP_UNKNOWN``,其余照旧——穿戴件读出名、真空槽不在返回里;火光盖住又无数字的格子
    仍读空,由 ``test_covered_without_digit_reads_empty`` 守着(火光不算线索,守卫在场才敢兜底)。
    """
    img = _load('equipped_confidence_injector')
    if img is None:
        pytest.skip('样本缺失 equipped_confidence_injector')
    _row_key, rects = _row_of('后排7槽', 7)
    equipped = ce.read_equipped_below(img, tmpl_grays, list(rects.items()),
                                      icon_top_y=ce.equip_icon_top_y('后排7槽'))
    assert equipped == {1: [ce.EQUIP_UNKNOWN], 2: ['和平手枪'], 3: ['光能电池'], 4: ['永动机']}


def test_merge_below_icon_tmpl_replaces_same_key_only(
        test_context: SrTestContext, tmpl_grays: dict[str, object]) -> None:
    """``merge_below_icon_tmpl`` 只对库里已有的键做替换:整库里信心注入器的灰度换成实机裁片(34×34,
    官方图 128×128),其余键原样;缩窄库里没有这个键就不新加(维持调用方的缩窄口径);传入的库不被原地改
    (它是 ctx 缓存对象,合成浮层等别的消费方共用同一份)。模板缺失时替换表为空,原样返回。"""
    if not ce.ensure_below_icon_tmpl(test_context):
        pytest.skip('below 图标实机模板缺失')
    merged = ce.merge_below_icon_tmpl(test_context, tmpl_grays)
    assert merged['信心注入器'].shape == (34, 34), '实机裁片替换了官方平面图'
    assert tmpl_grays['信心注入器'].shape == (128, 128), '传入的库没被原地改'
    assert all(merged[n] is t for n, t in tmpl_grays.items() if n != '信心注入器'), '其余键原样'
    narrowed = {'和平手枪': tmpl_grays['和平手枪']}
    merged_narrowed = ce.merge_below_icon_tmpl(test_context, narrowed)
    assert list(merged_narrowed) == ['和平手枪'], '缩窄库没有被加键'


def _strip_centre(rect: Rect, row_prefix: str) -> int:
    below = avatar_to_below(rect, row_prefix)
    return (below.x1 + below.x2) // 2


def test_search_strip_centre_follows_icons() -> None:
    """搜索区的水平中心跟着装备图标走,不照抄头像框中线:后排离画面中轴越远越往外推;中轴上和备战栏不推。

    棋盘画成斜面、卡片上窄下宽:头像框按卡片中部登记,图标在卡片最底下,离中轴每远一位差 2 到 3 像素。
    后排 1 号位实测卡片底部中心 597.7,头像框中线 604——不推的话三件装备最外面一件会被搜索区切掉
    (读数由 ``test_read_row_equipped_outer_slots`` 守着)。

    后排槽数不固定:画面档里是 ``后排`` / ``后排 N 槽`` 各一套前缀,没登记过的槽数也要按后排的系数推,
    所以系数按前缀开头匹配,不按整套前缀。
    """
    areas = _avatar_rects()
    left = areas['后排-1']
    pushed = _strip_centre(left, '后排')
    assert pushed == 597
    other_counts = ('后排7槽', '后排8槽', '后排9槽', '后排12槽')
    assert [_strip_centre(left, prefix) for prefix in other_counts] == [pushed] * len(other_counts)
    assert _strip_centre(areas['后排7槽-4'], '后排7槽') == 960
    bench = areas['备战栏-1']
    assert _strip_centre(bench, '备战栏') == (bench.x1 + bench.x2) // 2


def test_covered_without_digit_reads_empty(tmpl_grays: dict[str, object]) -> None:
    """图标全被盖住、又没有数量数字的格子读空,不报 ``EQUIP_UNKNOWN``。

    这张样本的图标被很旺的火光盖住,两读都读不出任何一个,也认不出数量数字——没有线索能证明角色穿了装备(带火光的
    卡片下,角色可能一件都没穿)。带数量数字的同类格子报 ``EQUIP_UNKNOWN``,由 ``equipped_flame_badge_unknown`` 那张样本守着。
    """
    img = _load('equipped_flame_no_icon')
    if img is None:
        pytest.skip('样本缺失 equipped_flame_no_icon')
    _row_key, rects = _row_of('后排', 6)
    equipped = ce.read_equipped_below(img, tmpl_grays, [(3, rects[3])], icon_top_y=ce.equip_icon_top_y('后排'))
    assert equipped == {}


def test_deferred_logs_are_written_later_unchanged(
        tmpl_grays: dict[str, object], monkeypatch: pytest.MonkeyPatch) -> None:
    """传了 ``deferred_logs``:读的时候不写日志、不存证据图,只攒记录;回主线程调 ``write_equipped_logs`` 以后,
    写出去的日志和证据图跟不传时一模一样——内容相同,顺序跟着传进去的槽位顺序。

    同一个读不清的格子按两个槽号各读一次(先 3 后 1),所以顺序对不对看得出来。
    """
    img = _load('equipped_flame_badge_unknown')
    if img is None:
        pytest.skip('样本缺失 equipped_flame_badge_unknown')
    _row_key, rects = _row_of('后排', 6)
    below = [(3, rects[3]), (1, rects[3])]
    top_y = ce.equip_icon_top_y('后排')

    logs: list = []
    shots: dict[str, np.ndarray] = {}

    def fake_shot(image: np.ndarray, name: str) -> str:
        shots[name] = np.array(image, copy=True)
        return name

    monkeypatch.setattr(ce, 'cw_log', lambda *a, **k: logs.append((a, k)))
    monkeypatch.setattr(ce, 'cw_shot', fake_shot)

    records: list[ce.EquippedLog] = []
    out = ce.read_equipped_below(img, tmpl_grays, below, icon_top_y=top_y, deferred_logs=records)
    assert logs == [] and shots == {}, '读的时候不写日志、不存证据图'
    assert set(out) == {3, 1} and [r.shot_name for r in records] == ['unknown_slot3', 'unknown_slot1']

    ce.write_equipped_logs(records)
    deferred_logs, deferred_shots = logs, shots

    logs, shots = [], {}
    ce.read_equipped_below(img, tmpl_grays, below, icon_top_y=top_y)
    assert logs == deferred_logs, '写出去的日志(参数、顺序)和不传时相同'
    assert list(shots) == list(deferred_shots), '证据图名的顺序和不传时相同'
    for name in shots:
        assert np.array_equal(shots[name], deferred_shots[name]), name


# ===== 装备栏读数（右侧 owned） =====

#: 样本 → (该用的网格, 期望读数 ``[(名字, 格心 x, 格心 y)]``)。坐标是 1080p 画面上的位置；格心允许差几像素。
_BAR_EXPECT: dict[str, tuple[object, tuple[tuple[str, int, int], ...]]] = {
    'deployed_2star': (ce._EQUIP_GRID_NORMAL, (
        ('生命之花', 1845, 248), ('轮滑鞋', 1845, 325), ('量产型装甲', 1845, 401))),
    'owned_bar_tracking_label_avatars': (ce._EQUIP_GRID_TRACKING, (('和平手枪', 1845, 272),)),
    # 最下面那件是阿哈装备：以太钻头的图，粉色框，右下角白色面具角标。
    'owned_bar_aha_bond': (ce._EQUIP_GRID_NORMAL, (
        ('幸运星', 1845, 248), ('折叠小刀', 1845, 325), ('折叠小刀', 1845, 402), ('和平手枪', 1845, 478),
        ('以太钻头', 1846, 555))),
    # 最下面那件是领航旗帜（列车改件，金色框，右下角白色三瓣形角标）。
    'owned_bar_rail_badge': (ce._EQUIP_GRID_NORMAL, (
        ('和平手枪', 1845, 248), ('光能电池', 1845, 325), ('生命之花', 1845, 402), ('折叠小刀', 1845, 478),
        ('领航旗帜', 1845, 555))),
    # 最下面那件是数据拷贝仪（骇客改件，紫色卡带图案，带月牙角标）：先盖掉角标再认出名字。
    'owned_bar_hacker_cassette': (ce._EQUIP_GRID_NORMAL, (
        ('生命之花', 1845, 248), ('量产型装甲', 1845, 325), ('轮滑鞋', 1845, 402), ('斩首行动', 1845, 478),
        ('数据拷贝仪', 1845, 555))),
    # 最下面那件是病毒防火墙（骇客改件，画着蓝色小鸟的盾牌，带月牙角标）。上一格虫洞掘进钻头带星核猎手角标。
    'owned_bar_hacker_shield': (ce._EQUIP_GRID_NORMAL, (
        ('生命之花', 1845, 248), ('轮滑鞋', 1845, 325), ('光能电池', 1846, 401), ('虫洞掘进钻头', 1845, 478),
        ('病毒防火墙', 1845, 555))),
    # 最下面那件是破解芯片（骇客改件，粉色卡片图案，带月牙角标）。它上面一格虫洞掘进钻头没带角标，再上面天基轨道炮带星核猎手角标。
    'owned_bar_hacker_chip': (ce._EQUIP_GRID_NORMAL, (
        ('生命之花', 1845, 248), ('以太钻头', 1846, 325), ('量产型装甲', 1845, 401), ('天基轨道炮', 1845, 478),
        ('虫洞掘进钻头', 1845, 555), ('破解芯片', 1845, 632))),
}

#: 样本 → {装备名: 图标右下角认出的角标}；没列出的样本里所有格子都没认出角标。
_BAR_BADGE_EXPECT: dict[str, dict[str, str]] = {
    'owned_bar_aha_bond': {'以太钻头': '欢愉'},
    'owned_bar_rail_badge': {'领航旗帜': '三瓣形'},
    'owned_bar_hacker_cassette': {'斩首行动': '星核猎手', '数据拷贝仪': '月牙'},
    'owned_bar_hacker_shield': {'虫洞掘进钻头': '星核猎手', '病毒防火墙': '月牙'},
    'owned_bar_hacker_chip': {'天基轨道炮': '星核猎手', '破解芯片': '月牙'},
}

#: 模板库里没有表外装备时（把它们的模板拿掉），两张骇客改件样本的期望读数：带月牙角标的那格照样报出来，
#: 名字是 ``EQUIP_UNKNOWN``、位置是网格给的格心。
_BAR_UNNAMED_EXPECT: dict[str, tuple[tuple[str, int, int], ...]] = {
    'owned_bar_hacker_cassette': (
        ('生命之花', 1845, 248), ('量产型装甲', 1845, 325), ('轮滑鞋', 1845, 402), ('斩首行动', 1845, 478),
        (ce.EQUIP_UNKNOWN, 1843, 547)),
    # 盖掉角标以后这一格会碰上「光能盾牌」、分数 0.65 刚过占用线，但只比第二名高 0.06——名字要领先第二名才认，
    # 所以报 EQUIP_UNKNOWN，不报光能盾牌。
    'owned_bar_hacker_shield': (
        ('生命之花', 1845, 248), ('轮滑鞋', 1845, 325), ('光能电池', 1846, 401), ('虫洞掘进钻头', 1845, 478),
        (ce.EQUIP_UNKNOWN, 1843, 547)),
}


def _items_of(hits: list) -> list[tuple[str, int, int]]:
    return sorted((name, cx, cy) for name, (cx, cy), _score, _badge, _may_be in hits)


def _same_items(got: list[tuple[str, int, int]], expect: tuple[tuple[str, int, int], ...]) -> bool:
    return len(got) == len(expect) and all(
        g[0] == e[0] and abs(g[1] - e[1]) <= 3 and abs(g[2] - e[2]) <= 3
        for g, e in zip(got, sorted(expect), strict=True))


@pytest.mark.parametrize('name', sorted(_BAR_EXPECT), ids=sorted(_BAR_EXPECT))
def test_owned_bar_follows_tracking_label(test_context: SrTestContext, equip_templates: dict[str, object],
                                          name: str) -> None:
    """右上角有「装备追踪中」标签 → 用下移网格读，没有 → 用原位网格读；读数见 ``_BAR_EXPECT``。"""
    img = _load(name)
    if img is None:
        pytest.skip(f'样本缺失 {name}')
    grid, expect = _BAR_EXPECT[name]
    hits = ce.read_equips_cached(
        test_context, img, _narrowed(equip_templates, {entry[0] for entry in expect}))
    assert ce.equip_grid_of(test_context, img) is grid
    assert _same_items(_items_of(hits), expect), name
    assert sorted((name_, badge) for name_, _pos, _score, badge, _may_be in hits if badge) \
        == sorted(_BAR_BADGE_EXPECT.get(name, {}).items()), name
    if name == 'owned_bar_aha_bond':
        # 角标盖掉以后名字的分数不被压低:带着角标认只有 66,贴着占用线 62。
        assert {h[0]: h[2] for h in hits}['以太钻头'] >= 85


@pytest.mark.parametrize('name', sorted(_BAR_UNNAMED_EXPECT), ids=sorted(_BAR_UNNAMED_EXPECT))
def test_owned_bar_reports_badged_cell_without_name(test_context: SrTestContext, equip_templates: dict[str, object],
                                                    name: str) -> None:
    """模板库里没有那件装备的时候,带角标的格子照样报出来:名字是 ``EQUIP_UNKNOWN``、位置是网格给的格心、角标照报——
    不报的话这一格当成空的,它后面的格子都读不到。靠角标才知道有东西的格子,盖掉角标后碰上的名字要领先第二名才算认出来。"""
    img = _load(name)
    if img is None:
        pytest.skip(f'样本缺失 {name}')
    without = {n: t for n, t in equip_templates.items() if n not in _EXTRA_TMPL}
    hits = ce.read_equips_cached(test_context, img, without)
    assert _same_items(_items_of(hits), _BAR_UNNAMED_EXPECT[name]), name
    assert [(h[0], h[3]) for h in hits if h[0] == ce.EQUIP_UNKNOWN] == [(ce.EQUIP_UNKNOWN, '月牙')], name


def _check_shape(width: int):
    """白勾角标图缩到 ``width`` 像素宽的二值形状(和识别用的是同一份形状模板)。"""
    shapes = ce._corner_badge_shapes(ce._EQUIP_CORNER_WIDTHS)['白勾']
    return next(shape for w, shape in shapes if w == width) >= 0.5


def _paste_check(img, cx: int, cy: int, width: int, right: int, bottom: int):
    """把白勾贴到 ``img`` 的副本上:勾的右缘、下缘落在离 (cx, cy) ``right`` / ``bottom`` 像素处。"""
    shape = _check_shape(width)
    th, tw = shape.shape
    out = img.copy()
    x0, y0 = cx + right - tw + 1, cy + bottom - th + 1
    out[y0:y0 + th, x0:x0 + tw][shape] = (255, 255, 255)
    return out


def test_worn_shared_icon_resolved_by_check_and_blocked_by_wide_digit(tmpl_grays: dict[str, object],
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """进阶装备和它的特权版共用一张图,角色卡片下按图标右下角的白勾分出是哪一条。

    样本 ``后排7槽-佩佩`` 前排 1 中间那件是真特权装备(期望见 ``_EXPECT``)。这里锁另外两件事,都在这件上做:
    - 白勾被宽的数字框压住(合成:把白勾抹掉,数量数字的框换成压到白勾那一块的一个宽框) → 这一件报 ``EQUIP_UNKNOWN``,
      不报成普通进阶装备;框压到那一块时即使白勾还看得见也不认(压上来的东西里白色的部分可能凑出角标的样子)。
    - 一位数字的框贴在图标左下角,压不到白勾那一块,不碍事(合成:只抹掉白勾,数字框照画面上真实的认) → 报普通进阶装备。
    """
    img = _load('后排7槽-佩佩')
    if img is None:
        pytest.skip('样本缺失 后排7槽-佩佩')
    rect = _row_of('前排', 4)[1][1]
    # 白勾的白色部分在全图 x 743–754、y 487–497,图标中心全图 (741, 484);换成搜索区坐标
    erased = img.copy()
    erased[486:499, 742:756] = (12, 10, 20)
    wide_box = (723 - rect.x1, 486 - rect.y1, 755 - rect.x1, 503 - rect.y1)
    read = lambda frame: ce.read_equipped_below(  # noqa: E731
        frame, tmpl_grays, [(1, rect)], icon_top_y=ce.equip_icon_top_y('前排'))[1]
    assert read(erased) == ['火力风暴潮', '永动机', '轮滑鞋']
    monkeypatch.setattr(ce, '_find_count_badges', lambda _crop: [wide_box])
    assert [read(frame) for frame in (erased, img)] == [
        ['火力风暴潮', ce.EQUIP_UNKNOWN, '轮滑鞋'], ['火力风暴潮', ce.EQUIP_UNKNOWN, '轮滑鞋']]


def test_owned_bar_resolves_shared_icon_by_check(test_context: SrTestContext, equip_templates: dict[str, object]) -> None:
    """装备栏里进阶装备和它的特权版共用一张图,同样按白勾分:在 ``owned_bar_hacker_chip`` 的虫洞掘进钻头(普通进阶,没带角标)
    那一格上贴一个白勾 → 读出 ``虫洞掘进钻头·特权``、角标白勾;不贴时读数不变。装备栏里带白勾的格子还没有实机样本。"""
    img = _load('owned_bar_hacker_chip')
    if img is None:
        pytest.skip('样本缺失 owned_bar_hacker_chip')
    before = ce.read_equips_cached(test_context, img, equip_templates)
    cell = next(h for h in before if h[0] == '虫洞掘进钻头')
    assert cell[3:] == ('', ())
    hits = ce.read_equips_cached(test_context, _paste_check(img, cell[1][0], cell[1][1], 22, 31, 31), equip_templates)
    same_cell = next(h for h in hits if abs(h[1][0] - cell[1][0]) <= 3 and abs(h[1][1] - cell[1][1]) <= 3)
    assert same_cell[0] == '虫洞掘进钻头·特权' and same_cell[3:] == ('白勾', ())
    assert [(h[0], h[3]) for h in hits if h is not same_cell] == [(h[0], h[3]) for h in before if h is not cell]


# ===== 材料带道具(消耗品)与穿着状态的骇客改件 =====

#: 材料带用例的装备模板诱饵:一件和这几张样本无关的装备(它们只承担「否定断言对一批无关模板也成立」)。
_CORNER_DECOY: str = '垃圾袋'


def test_tool_band_templates_are_consumables(test_context: SrTestContext) -> None:
    """材料带道具模板交回的名字恰好是四件工具,且都在道具注册表里、类别是「消耗品」——
    它们不是装备(不进装备注册表与图标库),匹配池的名字源是道具注册表。"""
    tools = ce.ensure_tool_band_templates(test_context)
    if tools is None:
        pytest.skip('材料带道具模板缺失')
    assert set(tools) == {'员工投影仪', '冶金炉', '拆装扳手', '精密拆装扳手'}
    items = {i.name: i for i in CurrencyWarService().items}
    for name in tools:
        item = items.get(name)
        assert item is not None and item.category == '消耗品', name


@pytest.mark.parametrize('sample, expect', [
    ('材料带-拆装扳手和冶金炉两格', ((1, '拆装扳手', 1842, 151), (2, '冶金炉', 1767, 151))),
    ('shop_closed_lowhp', ((1, '精密拆装扳手', 1846, 152), (2, '完美投影仪', 1769, 152))),
    ('reward_spheres_4', ((1, '拆装扳手', 1842, 151), (2, '冶金炉', 1767, 151), (3, '员工投影仪', 1692, 152))),
], ids=['两件普通工具', '金框投影仪报完美投影仪', '蓝框投影仪还报员工投影仪'])
def test_owned_band_tools(test_context: SrTestContext, equip_templates: dict[str, object],
                          sample: str, expect: tuple) -> None:
    """材料带逐格认出道具:名字、格心坐标(允许差 3 像素)、期望之外的槽不在返回里。
    两种投影仪只有一张模板,金框靠颜色定名、蓝框还报员工投影仪。"""
    img = _load(sample)
    if img is None:
        pytest.skip(f'样本缺失 {sample}')
    tools = ce.ensure_tool_band_templates(test_context)
    if tools is None:
        pytest.skip('材料带道具模板缺失')
    decoy = {_CORNER_DECOY: equip_templates[_CORNER_DECOY]}
    cells = ce.read_equip_cells_cached(test_context, img, decoy, tools)
    got = {c.slot: c for c in cells}
    assert {s for s in got if s <= 3} == {slot for slot, *_ in expect}, sample
    for slot, name, x, y in expect:
        assert got[slot].name == name, sample
        assert abs(got[slot].cx - x) <= 3 and abs(got[slot].cy - y) <= 3, sample


def test_owned_band_cache_key_includes_tool_templates(test_context: SrTestContext,
                                                      equip_templates: dict[str, object]) -> None:
    """读数缓存的键带道具模板的指纹:同一张图,带道具模板那遍材料带读出两件,不带那遍槽 1 到 3 全空——
    不带的那遍不能拿走带的那遍的缓存结果;槽 4 起(只由装备模板决定)两遍相同;再带一遍回到带的结果。"""
    img = _load('材料带-拆装扳手和冶金炉两格')
    if img is None:
        pytest.skip('样本缺失 材料带-拆装扳手和冶金炉两格')
    tools = ce.ensure_tool_band_templates(test_context)
    if tools is None:
        pytest.skip('材料带道具模板缺失')
    decoy = {_CORNER_DECOY: equip_templates[_CORNER_DECOY]}
    with_tools = ce.read_equip_cells_cached(test_context, img, decoy, tools)
    got = {c.slot: c for c in with_tools}
    assert got[1].name == '拆装扳手' and got[2].name == '冶金炉' and 3 not in got
    without = ce.read_equip_cells_cached(test_context, img, decoy)
    assert not [c for c in without if c.slot <= 3], '不带道具模板那遍拿到了带的那遍的缓存结果'
    tail_with = [(c.slot, c.name, c.cx, c.cy) for c in with_tools if c.slot >= 4]
    tail_without = [(c.slot, c.name, c.cx, c.cy) for c in without if c.slot >= 4]
    assert tail_with == tail_without, '槽 4 起两遍应当相同'
    again = ce.read_equip_cells_cached(test_context, img, decoy, tools)
    assert [(c.slot, c.name, c.cx, c.cy) for c in again if c.slot <= 3] == \
        [(c.slot, c.name, c.cx, c.cy) for c in with_tools if c.slot <= 3], '带道具模板那遍拿到了不带的那遍的缓存结果'


@pytest.mark.parametrize('sample, hack_name', [
    ('骇客改件-银狼带数据拷贝仪卡下三件', '数据拷贝仪'),
    ('骇客改件-银狼带炫酷墨镜', '炫酷墨镜'),
], ids=['数据拷贝仪', '炫酷墨镜'])
def test_worn_hack_mod_in_row_equipped(test_context: SrTestContext, tmpl_grays: dict[str, object],
                                       sample: str, hack_name: str) -> None:
    """穿在角色身上的骇客改件(卡片左上角)不进 ``read_row_equipped`` 的名单:名单只含卡片下面
    装备位里的装备——名单侧靠 ``hack_grays`` 参数已删的结构保证;再用含骇客改件模板的全装备模板池
    读同一帧断言名单里没有它:这两帧卡下本有别的装备、全池读数非空,池里又有骇客改件的模板,
    左上角读数若混进名单,这条断言会红。左上角那份读数由镜像用例
    ``cw_identity_obs/test_read_row_corner_equips.py`` 锁;不传模板时左上角读空。"""
    img = _load(sample)
    if img is None:
        pytest.skip(f'样本缺失 {sample}')
    hack = ce.ensure_worn_hack_templates(test_context)
    if hack is None:
        pytest.skip('穿着状态骇客改件模板缺失')
    below = read_row_equipped(test_context, img, tmpl_grays, '前排', 4)
    assert not any(hack_name in names for names in below.values()), \
        f'{sample}:名单里没有左上角件(卡下装备位不含它)'
    assert read_row_corner_equips(test_context, img, None, '前排', 4) == {}, '不传模板左上角读空'


def test_fixed_grids() -> None:
    """两套网格是写死的常量；写错一个数的后果见模块说明「装备栏读数」第二条。"""
    tools = ((0, 2, 1843, 160), (0, 1, 1768, 160), (0, 0, 1693, 160))
    equips = tuple((row, col, x, 247 + 75 * (row - 1))
                   for col, x in ((2, 1843), (1, 1768)) for row in range(1, 7))
    shifted = tuple((r, c, x, y + 24) for r, c, x, y in equips)
    assert (tools, equips) == ce._EQUIP_GRID_NORMAL
    shifted_tools = tuple((r, c, x, y + 24) for r, c, x, y in tools)
    assert (shifted_tools, shifted) == ce._EQUIP_GRID_TRACKING


def _grid_slot_points(grid: ce.EquipGrid) -> dict[int, tuple[int, int]]:
    """网格常量 → ``{槽位号: 名义格心}``(材料带槽 1..3、装备区槽 4..15,填充序与识别一致)。"""
    points: dict[int, tuple[int, int]] = {}
    for slots, start in zip(grid, (1, 4), strict=True):
        for offset, (_row, _col, cx, cy) in enumerate(slots):
            points[start + offset] = (cx, cy)
    return points


@pytest.mark.parametrize('sample, used', [
    ('deployed_2star', {'生命之花', '轮滑鞋', '量产型装甲'}),
    ('owned_bar_tracking_label_avatars', {'和平手枪'}),
], ids=['原位网格', '追踪下移网格'])
def test_owned_bar_cells_carry_grid_points(test_context: SrTestContext,
                                           equip_templates: dict[str, object],
                                           sample: str, used: set[str]) -> None:
    """逐格读数带名义格心:每个格子元素的 ``grid_cx/grid_cy`` 精确等于网格常量给这一格定的格心
    (追踪网格含「装备追踪中」标签的下移量),``cx/cy`` 仍是模板峰心(峰心随匹配位移浮,
    读链自己容纳 ±~20 像素格心抖动,这里按同一容差锁它没串到隔壁格——格距 75)。
    对局状态 ``owned_equip_cells`` 的动作落点取名义格心,这里锁它与网格常量一致。"""
    img = _load(sample)
    if img is None:
        pytest.skip(f'样本缺失 {sample}')
    grid = ce.equip_grid_of(test_context, img)
    cells = ce.read_equip_cells_cached(test_context, img, _narrowed(equip_templates, used))
    assert cells, sample
    slot_points = _grid_slot_points(grid)
    for c in cells:
        assert (c.grid_cx, c.grid_cy) == slot_points[c.slot], sample
        assert abs(c.cx - c.grid_cx) <= 20 and abs(c.cy - c.grid_cy) <= 20, sample


def test_owned_bar_read_once_per_frame(test_context: SrTestContext, equip_templates: dict[str, object],
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """同一张图、同一份模板读两次只识别一次（同一帧被读两次时第二次走缓存）；换了图要重新识别；
    换成名字相同、内容不同的模板也要重新识别（不拿按旧模板读的结果）。"""
    img, other = _load('deployed_2star'), _load('后排8槽-饮月腾荒')
    if img is None or other is None:
        pytest.skip('样本缺失 deployed_2star / 后排8槽-饮月腾荒')
    reads: list[int] = []
    real = ce.read_equip_grid
    templates = _narrowed(equip_templates, {'生命之花', '轮滑鞋', '量产型装甲'})
    monkeypatch.setattr(ce, 'read_equip_grid',
                        lambda screen, templates_, grid, tool_scaled_: reads.append(1) or real(screen, templates_, grid, tool_scaled_))
    first = ce.read_equips_cached(test_context, img, templates)
    again = ce.read_equips_cached(test_context, img.copy(), templates)
    assert len(first) == 3 and again == first and len(reads) == 1
    ce.read_equips_cached(test_context, other, templates)
    assert len(reads) == 2
    retinted = {name: (np.ascontiguousarray(t[0][:, ::-1]), t[1], t[2])
                for name, t in templates.items()}
    ce.read_equips_cached(test_context, img, retinted)
    assert len(reads) == 3


def test_read_equips_requires_grid() -> None:
    """``read_equips`` 读默认的装备区必须由调用方给网格：它不认标签，不给网格就报错，不猜一套。"""
    img = _load('deployed_2star')
    if img is None:
        pytest.skip('样本缺失 deployed_2star')
    with pytest.raises(ValueError):
        ce.read_equips(img, {})


def test_ensure_templates_dir_self_consistency() -> None:
    """运行时 ensure 加载函数的目录常量必须解析到真实模板库(2026-11-26-cw-equip-template-wave3 任务 1.4)。

    本文件其余测试都直构目录路径绕过 ensure 函数——运行时常量拼写错会静默返回 None、实机全 unknown
    而测试不设防。空缓存 ctx 对象只被两函数当属性缓存用,直调断言非 None;贵加载整模块两次,实测 ≥2s
    已登记 slow_marks。
    """

    class _FreshCtx:
        """空属性缓存对象——ensure 函数对它的全部用法是 getattr/setattr。"""

    ctx = _FreshCtx()
    assert ce.ensure_equip_tm_templates(ctx) is not None
    assert ce.ensure_equip_sift_templates(ctx) is not None
    assert getattr(ctx, 'cw_equip_tm_grays', None) is not None
    assert getattr(ctx, 'cw_equip_sift_templates', None) is not None


def test_read_equip_icon_flattens_transparent_background(tmp_path: Path) -> None:
    """图标库里放的是原图,带透明通道的原样存;读图时透明处压平在 ``_EQUIP_ICON_BACKGROUND`` 上、不透明处原样。

    直接丢掉透明通道的话,露出的是文件里透明处碰巧存的底色(存成白的,整张图就成了白底),和实机格子对不上。
    """
    import cv2

    bgra = np.zeros((8, 8, 4), np.uint8)
    bgra[..., :3] = (255, 255, 255)          # 透明处,文件里存的底色是白色
    bgra[2:6, 2:6] = (10, 200, 30, 255)      # 中间一块不透明(BGR)
    path = tmp_path / 'icon.png'
    cv2.imencode('.png', bgra)[1].tofile(str(path))

    rgb = ce.read_equip_icon(path)

    assert rgb.shape == (8, 8, 3)
    assert tuple(int(v) for v in rgb[0, 0]) == ce._EQUIP_ICON_BACKGROUND
    assert tuple(int(v) for v in rgb[2, 2]) == (30, 200, 10)
