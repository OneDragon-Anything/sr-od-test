"""位面详情画面的读法测试(镜像 cw_plane_detail_obs.py)。

锁的设计约定(标定依据见 src 常量注释与模板库 assets/template/cw_plane_node_icons/README.md):
- 节点条按官方图标模板匹配:七节点(位面 2/3,间距 181)和九节点(位面 1,间距 136)两种网格都读对;
  末位一格按位置恒为首领(首领节点在画面上是头像加星芒框,图标模板对不上;被贴纸遮住也一样);
  每格的点击坐标是 1080p 上的绝对坐标;
- 认一遍在存档帧上读出:正在看的位面(查看态白环优先于当前位面金环)、详情条节点编号里的位面号
  (只认落在位面数字位置的那一段,轮次数字不算)、详情条类型名、首领大图标、词缀横条、敌人难度;
- 首领大图标只在类型名读到「首领」时才认:选中的不是首领节点时,大图标位置上的图案能低分撞上
  某个首领,也不报首领名;
- 词缀横条最左边的模式名「标准博弈」不算词缀;职级和敌人难度带数字,也不算。

存档帧 = 测试仓 ``screens/货币战争-位面详情/``。只有 png 版本的帧自己读(测试设施自带的读法只读 webp)。
词缀名只在文字识别读得和画面一字不差的帧上断言;读错字的纠名另议。
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from test.conftest import SrTestContext

import sr_od.application.currency_war.obs.cw_plane_detail_obs as mod
from one_dragon.utils import cv2_utils

if TYPE_CHECKING:
    from cv2.typing import MatLike

_PD: str = '货币战争-位面详情'

#: 七节点帧(位面 2;末位首领被奇遇伙伴贴纸遮住图标 → 按位置落 boss)
_SEVEN: list[tuple[int, str]] = [
    (1, 'battle'), (2, 'diamond'), (3, 'supply'), (4, 'battle'),
    (5, 'encounter'), (6, 'tea_break'), (7, 'boss')]
#: 九节点帧(位面 1;1-1 奖励为当前节点,带金环高亮)
_NINE: list[tuple[int, str]] = [
    (1, 'reward'), (2, 'reward'), (3, 'diamond'), (4, 'battle'), (5, 'supply'),
    (6, 'battle'), (7, 'encounter'), (8, 'tea_break'), (9, 'boss')]
#: 七节点奖励变体帧(位面 2 的另一种排布:第 6 格是奖励节点)
_SEVEN_REWARD: list[tuple[int, str]] = [
    (1, 'battle'), (2, 'diamond'), (3, 'supply'), (4, 'battle'),
    (5, 'encounter'), (6, 'reward'), (7, 'boss')]

#: 认一遍在存档帧上的真值:(帧, 正在看第几个位面, 详情条节点编号里的位面号, 详情条类型名, 首领大图标认出的
#: 首领名, 敌人难度, 词缀名, 纠名)。编号里的位面号 None = 这张帧的文字识别没读出位面数字(只读出轮次数字时,
#: 它落在位面数字位置的右边,不能当位面号);词缀名 None = 这张帧的文字识别读错了字,不断言;
#: 纠名 None = 词缀读得一字不差,纠名应和读数一致,给出列表 = 读错了字,断言纠名归回的规范名。
#: 「位面2查看态-白环」「位面2选中-不死者联盟」的编号「2-1」「2-7」整段读出,位面号是 2。
_FRAME_TRUTH: tuple[tuple[str, int | None, int | None, str, str | None, int, list[str] | None, list[str] | None], ...] = (
    ('位面1查看态-开场', 1, 1, '首领节点', '深渊育种科技', 35, ['随从强化', '霸凌弱者'], None),
    ('位面1选中-棋盘格纹理', 1, 1, '奖励节点', None, 35, ['随从强化', '霸凌弱者'], None),
    ('位面1选中-深渊育种科技', 1, 1, '首领节点', '深渊育种科技', 35, ['随从强化', '霸凌弱者'], None),
    # 敌人难度画面上写的是「45+4」,读法只取加号前面的数
    ('位面2-七节点-幕后茶歇', 2, 2, '战斗节点', None, 45, None, None),
    ('位面2查看态-白环', 2, 2, '战斗节点', None, 35, ['随从强化', '霸凌弱者'], None),
    ('位面2选中-不死者联盟', 2, 2, '首领节点', '不死者联盟', 35, ['侵蚀·随从强化', '供不应求'], None),
    ('位面详情全屏', 1, 1, '奖励节点', None, 108, None, None),
    # 入画奇航赛季实机帧(难度 51):三个位面的查看态与首领选中态各一张;
    # 「強」是文字识别的繁体形变,纠名应归回「随从强化」
    ('位面1查看态-补给阶段', 1, 1, '补给阶段', None, 51, ['随从強化', '软弱无力', '同步行动'],
     ['随从强化', '软弱无力', '同步行动']),
    ('位面1选中-绘师家族产业', 1, 1, '首领节点', '绘师家族产业', 51,
     ['随从强化', '软弱无力', '同步行动'], None),
    ('位面2查看态-战斗节点', 2, 2, '战斗节点', None, 51,
     ['随从强化', '软弱无力', '同步行动'], None),
    ('位面2选中-金血记忆体联盟', 2, 2, '首领节点', '金血记忆体联盟', 51,
     ['随从强化', '软弱无力', '同步行动'], None),
    ('位面3查看态-战斗节点', 3, 3, '战斗节点', None, 51, ['随从強化', '软弱无力', '同步行动'],
     ['随从强化', '软弱无力', '同步行动']),
    ('位面3选中-凛冬经贸联合体', 3, 3, '首领节点', '凛冬经贸联合体', 51,
     ['随从強化', '软弱无力', '同步行动'], ['随从强化', '软弱无力', '同步行动']),
)


def _frame(test_context: SrTestContext, state: str) -> MatLike:
    """加载一张 webp 存档帧(每次给一份新拷贝,避开识别缓存);缺图 skip。"""
    if not test_context.has_screen(_PD, state):
        pytest.skip(f'存档截图缺失:screens/{_PD}/{state}.webp')
    return test_context.load_screen(_PD, state).copy()


def _png_frame(state: str) -> MatLike:
    """加载一张只有 png 版本的存档帧;缺图 skip。"""
    path = Path(__file__).parents[5] / 'screens' / _PD / f'{state}.png'
    if not path.is_file():
        pytest.skip(f'存档截图缺失:{path}')
    return cv2_utils.read_image(str(path))


def _assert_grid(nodes: list[dict], expected: list[tuple[int, str]], spacing: int) -> None:
    assert [(n['slot'], n['type']) for n in nodes] == expected
    assert set(nodes[0]) == {'slot', 'type', 'cx', 'cy'}
    assert all(isinstance(n[k], int) for n in nodes for k in ('slot', 'cx', 'cy'))
    cys = {n['cy'] for n in nodes}
    assert max(cys) - min(cys) <= 6, '节点排成一行'
    xs = [n['cx'] for n in nodes]
    assert all(440 <= x <= 1535 for x in xs), '节点圆心落在节点条里'
    assert all(abs(b - a - spacing) <= 3 for a, b in zip(xs, xs[1:], strict=False)), '等距网格'


def test_node_bar_on_seven_node_frame(test_context: SrTestContext) -> None:
    """七节点帧(位面 2):全序列按游戏内名读出;末位首领被贴纸遮住图标,仍按位置落 boss。"""
    nodes = mod.read_plane_node_bar(test_context, _frame(test_context, '位面2-七节点-幕后茶歇'))
    assert nodes is not None
    _assert_grid(nodes, _SEVEN, 181)


def test_node_bar_on_nine_node_frame(test_context: SrTestContext) -> None:
    """九节点帧(位面 1):变间距网格;当前节点带金环高亮(匹配分最低的形态)照常读出。"""
    nodes = mod.read_plane_node_bar(test_context, _png_frame('位面boss图标位-补给图标-语料帧A'))
    assert nodes is not None
    _assert_grid(nodes, _NINE, 136)


def test_node_bar_on_seven_node_reward_variant(test_context: SrTestContext) -> None:
    """七节点的另一种排布:第 6 格是奖励节点,不和幕后茶歇混。"""
    nodes = mod.read_plane_node_bar(test_context, _png_frame('位面boss图标位-战斗图标-语料帧'))
    assert nodes is not None
    _assert_grid(nodes, _SEVEN_REWARD, 181)


@pytest.mark.parametrize(('state', 'plane', 'number_plane', 'label', 'boss', 'difficulty',
                          'affixes', 'canon'), _FRAME_TRUTH)
def test_read_plane_detail_frame_on_corpus_frames(
        test_context: SrTestContext, state: str, plane: int, number_plane: int | None, label: str,
        boss: str | None, difficulty: int, affixes: list[str] | None,
        canon: list[str] | None) -> None:
    """认一遍:正在看的位面、节点编号里的位面号、详情条类型名、首领大图标、敌人难度、词缀;末位一格恒为首领。

    「位面2查看态-白环」那张同时带位面 2 的白环和位面 1 的金环,读的是 2(白环优先);它选中的是战斗节点,
    大图标位置上的图案能低分撞上别的首领,类型名不是「首领」就不认,首领名是空。
    """
    reading = mod.read_plane_detail_frame(test_context, _frame(test_context, state))

    assert (reading.viewing_plane, reading.detail_plane, reading.node_type_label,
            reading.boss_icon_name, reading.difficulty_ref) == (plane, number_plane, label, boss, difficulty)
    assert reading.nodes is not None and reading.nodes[-1]['type'] == 'boss'
    if affixes is not None:
        assert reading.affixes == affixes
        # 读得一字不差的帧纠名走①段精确命中(和读数一致);读错字的帧断言纠名归回的规范名
        assert reading.affixes_canonical == (canon if canon is not None else affixes)
    else:
        assert '标准博弈' not in reading.affixes


@pytest.mark.parametrize(('hits', 'expected'), [
    # 横条从左到右:模式名、职级、敌人难度都滤掉,词缀名留下;文字识别给的先后不保证,按横坐标排
    ([('供不应求', 860), ('标准博弈', 90), ('随从强化', 660), ('A5', 180), ('紫金4', 230),
      ('敌人难度', 330), ('35', 470)], ['随从强化', '供不应求']),
    # 词缀名左边的图标被认成汉字以外的符号时去掉;带「·」的词缀名原样保留
    ([('!随从强化', 100), ('侵蚀·供不应求', 200)], ['随从强化', '侵蚀·供不应求']),
])
def test_affix_names_filter_and_order(hits, expected) -> None:
    results = [SimpleNamespace(data=t, center=SimpleNamespace(x=x)) for t, x in hits]
    assert mod._affix_names_in(results) == expected


@pytest.mark.parametrize(('number', 'expected'), [
    # 编号「1-9」被拆成两段:位面数字在左,轮次数字在右,取左边那段
    ([('1', 157), ('9', 177)], 1),
    # 只认出轮次数字(落在位面数字位置的右边),不当位面号
    ([('1', 178)], None),
    # 整段读出来「1-1」;带着个点的「1.」也算;给的先后乱,按横坐标取最左的
    ([('1-1', 152)], 1),
    ([('9', 181), ('1.', 155)], 1),
    ([], None),
])
def test_plane_of_node_number(number, expected) -> None:
    """详情条节点编号 → 位面号:只认落在位面数字位置、以数字开头的那一段。"""
    results = [SimpleNamespace(data=t, x=x) for t, x in number]
    assert mod._plane_of_node_number(results) == expected
