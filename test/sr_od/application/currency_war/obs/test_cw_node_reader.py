"""boss 大图标 SIFT 模板库 fixture 回归(文件镜像 src cw_node_reader.py)。

锁的设计约定:
- **库覆盖 = 实机帧命中**:cw_boss_avatar 统一模板库(21 公司目录制,
  raw.png = 原尺度模板 alpha 合成实机底色)加载后,对含该公司大图标的实机帧
  按生产同款 area rect(screen_info「区域-boss大图标」,坐标单一源)裁片跑
  ``match_boss_sift`` → 命中该公司且好匹配达断层门
  (``BOSS_SIFT_MIN_GOOD``/``BOSS_SIFT_RATIO``)。回归背景:图鉴 20 公司
  集外的新赛季公司(深渊育种科技)曾整库未命中致位面情报采集响亮失败;
- **模板 × 双识别域兼容**:同一公司模板须在两个生产裁片域同时过断层门——
  大图标域(~105px)与节点条域(``classify_node_row`` boss 圆 ~56px patch,
  备战条/位面条共用;位面详情彩色渲染态)。节点条上的小图裁片先放大再比
  (``BOSS_SMALL_PATCH_SCALES``),认不出时保守拒判 ``NodeSlot.boss=None``。
  回归背景:不死者联盟旧模板为图鉴 60px 小图,在大图标域被同尺度实机大模板
  抢分(好匹配 7 vs 5,断层门不过)致位面情报采集响亮失败;
- **非 boss 图标位不误命中**:语料帧详情条图标位为补给/战斗图标(非 boss
  节点)时,模板不得成为命中结果——零误报是统一模板批的实验验收口径
  (补给族出现过第一名 10:10 平分,靠断层门 tie 拦截拦下);
- **新模板不抢他司命中**:已识别公司的实机帧(深渊育种科技)与库外
  变体帧(纹章风头像)上,后补模板不得成为命中结果——抢分会破坏
  他司断层门(同尺度模板互相抬次名分,即本批回归的成因形态);
- **备战节点行的未来格认图标**:当前版本的备战帧上,未来格的图标用官方节点图标库认对
  (``classify_node_row``);菱形 = 带投资策略选择的战斗格(类型 = battle);最右一格的首领头像不撞任何图标;
- **红标记格不抢当前槽**:走过未杀光的战斗格带红色标记(高饱和),其 S 与金色当前格
  互有胜负,当前槽判据须取资格门内 V 峰——回归背景:全败局备战帧实机概要行把
  current 标到红标记格上,真当前格的节点名标签被位置门正确拒覆盖,概要行污染成 ``current:None``;
- **未到 boss 的亮首领头像不抢当前槽**:首领槽红色头像框把窗内 S 抬过金格资格门,V 是
  静态头像亮度,亮首领(金血 V≈117.8)正落金格 V 带内与真当前格逐帧赛跑,cur_idx 曾错落
  最右首领槽致实机概要行整局 ``current:None[boss=…]``——首领槽参选须另过当轮资格线
  ``BOSS_CURRENT_GOLD_RATIO``(金色装饰框占比),未到 boss 时退赛;
- **首领当轮当前槽落最右首领槽**:当轮时游戏给首领头像画金色装饰框+星光,占比判据
  过线让首领槽参选;旧 V 绝对线(140)对暗首领当轮(增熵 V 123.0、深穹 V 134.7)系统性
  偏高,首领槽曾退赛、当前格被过金格门的红环遭遇格接走(第 10 局实机概要行错标第 7 格);

fixture(货币战争-位面详情/):位面1选中-深渊育种科技(实机决策帧归档,
帧内 boss = 深渊育种科技·堕神之血·亚婆离)、位面1选中-棋盘格纹理
(图标位 = 宝箱)、位面2选中-不死者联盟(实机决策帧归档,帧内 boss =
不死者联盟·极乐颠倒·邪愿莲华主)、位面详情-纹章风头像-run30(库外变体
渲染,无库命中);语料帧 6 张(实机决策帧归档,私有大语料的持久化子集:
正 = 深渊育种科技/不死者联盟大图标各 1,负 = 补给图标 ×3 + 战斗图标 ×1
的 boss 图标位占位帧);货币战争-备战/:节点条-8局2-5、节点条-8局3-2、
节点条-5局3-4(走过格带红标记/红环,真当前格 = 金色格)、节点条-8局3-4
(红标记在场而 S 恰好未抢峰的对局样本)、节点条-5局1-1(开局无走过格);
货币战争-备战/:节点条-9局1-1/1-2/1-3/1-6/1-8(金血首领局亮首领头像竞争形态,
真当前格 V 114.6~117.7 输头像静态 V 117.8 或以 ≤0.9 裕度穿越)、节点条-9局1-9首领当轮
(boss 当轮形态,首领槽 V 156.9)、节点条-9局2-2(暗首领形态,P2 深穹 upcoming
首领槽 V 92.6)、节点条-10局1-9首领当轮-首帧/概要行帧/拾矿后(增熵当轮三形态,
旧 V 线判别)、节点条-10局1-8(增熵未到,首领前一格)、节点条-9局2-7首领当轮
(深穹当轮,旧 V 线对它红)。缺帧/缺模板目录 → skip。
"""
from __future__ import annotations

from functools import cache
from pathlib import Path

import cv2
import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.utils.file_utils import get_project_root
from sr_od.application.currency_war.obs.cw_node_reader import (
    BOSS_SIFT_MIN_GOOD,
    match_boss_sift,
)
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_CW = CurrencyWarService()

_PD = '货币战争-位面详情'
#: 新公司名(模板 stem = SIFT 命中返回名 = cw_enemy_data.BOSS_MECHANICS 规范名)
_NEW_COMPANY = '深渊育种科技'
#: 位面2 boss(第七跑补采批:实机大图标裁片替换图鉴小图,见上「模板 × 双识别域兼容」)
_P2_COMPANY = '不死者联盟'


def _screens_dir() -> Path:
    """向上定位中央归档库 ``screens/``(同 test_identity_obs 手法)。"""
    p = Path(__file__)
    while p != p.parent:
        cand = p / 'screens'
        if cand.is_dir() and (any(cand.glob('*/*.webp')) or any(cand.glob('*/*.png'))):
            return cand
        p = p.parent
    raise RuntimeError('未找到 screens/ 归档库')


@cache
def _load_frame(state: str) -> np.ndarray | None:
    """读 fixture 帧(RGB 口径,框架截图同口径);缺失 → None。"""
    d = _screens_dir()
    for suffix in ('.webp', '.png'):
        f = d / _PD / f'{state}{suffix}'
        if f.is_file():
            img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
            return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    return None


def _require_frame(state: str) -> np.ndarray:
    img = _load_frame(state)
    if img is None:
        pytest.skip(f'存档截图缺失:screens/{_PD}/{state}.webp')
    return img


@cache
def _boss_templates() -> dict:
    """生产同款模板库加载;目录缺失/为空 → skip(库面归数据批管)。"""
    from sr_od.application.currency_war.obs.cw_node_reader import load_boss_templates
    base = get_project_root() / 'assets' / 'template' / 'cw_boss_avatar'
    if not base.is_dir():
        pytest.skip(f'模板库目录缺失:{base}')
    tpls = load_boss_templates(base)
    if not tpls:
        pytest.skip(f'模板库为空:{base}')
    return tpls


def _detail_icon_rect(ctx: SrTestContext):
    """大图标裁片 rect(screen_info 单一源;area 缺失 → skip)。"""
    from sr_od.application.currency_war.kernel.cw_obs_core import _area_rect
    r = _area_rect(ctx, '区域-boss大图标', _PD)
    if r is None:
        pytest.skip(f'screen_info 缺 area:{_PD}.区域-boss大图标')
    return r


def test_new_company_big_icon_hits_on_live_frame(
        test_context: SrTestContext) -> None:
    """实机帧 boss 大图标 → 命中补采公司且过断层门(生产 area rect 同款裁片)。"""
    frame = _require_frame('位面1选中-深渊育种科技')
    r = _detail_icon_rect(test_context)
    patch = frame[r.y1:r.y2, r.x1:r.x2]
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    hit = match_boss_sift(gray, _boss_templates())
    assert hit is not None, f'实机帧大图标应命中{_NEW_COMPANY}(库覆盖回归)'
    name, good = hit
    assert name == _NEW_COMPANY, f'命中名应为{_NEW_COMPANY},实际 {name}'
    assert good >= BOSS_SIFT_MIN_GOOD, f'好匹配 {good} 应达断层门 {BOSS_SIFT_MIN_GOOD}'


def test_non_boss_icon_slot_not_matched_by_new_template(
        test_context: SrTestContext) -> None:
    """非 boss 图标位(宝箱)帧:新模板不得成为命中结果(负样本保险)。"""
    frame = _require_frame('位面1选中-棋盘格纹理')
    r = _detail_icon_rect(test_context)
    patch = frame[r.y1:r.y2, r.x1:r.x2]
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    hit = match_boss_sift(gray, _boss_templates())
    assert hit is None or hit[0] != _NEW_COMPANY, \
        f'宝箱图标位不应命中{_NEW_COMPANY},实际 {hit}'


def test_p2_boss_big_icon_hits_on_live_frame(
        test_context: SrTestContext) -> None:
    """位面2 实机帧大图标 → 命中不死者联盟且过断层门(模板替换回归)。"""
    frame = _require_frame('位面2选中-不死者联盟')
    r = _detail_icon_rect(test_context)
    patch = frame[r.y1:r.y2, r.x1:r.x2]
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    hit = match_boss_sift(gray, _boss_templates())
    assert hit is not None, f'实机帧大图标应命中{_P2_COMPANY}(双域兼容回归)'
    name, good = hit
    assert name == _P2_COMPANY, f'命中名应为{_P2_COMPANY},实际 {name}'
    assert good >= BOSS_SIFT_MIN_GOOD, f'好匹配 {good} 应达断层门 {BOSS_SIFT_MIN_GOOD}'


def test_band_boss_slot_hits_same_template(
        test_context: SrTestContext) -> None:
    """节点条域 boss 圆(classify 同款 56px patch)→ 同一模板仍命中(双域锁)。

    fixture 节点条 = 位面详情选中未来位面的彩色渲染态;备战条锁灰态无
    fixture,本条锁的是「模板 × 节点条裁片尺度」这一兼容性(模板重裁时
    最易破坏的面),渲染态差异由生产识别链的重试账兜底。
    """
    frame = _require_frame('位面2选中-不死者联盟')
    from sr_od.application.currency_war.obs.cw_node_icon_matcher import (
        load_node_icon_templates,
    )
    from sr_od.application.currency_war.obs.cw_node_reader import classify_node_row
    icons = load_node_icon_templates()
    assert icons, '官方节点图标库缺失:assets/template/cw_plane_node_icons'
    from sr_od.application.currency_war.kernel.cw_obs_core import _area_rect
    r = _area_rect(test_context, '区域-节点条', _PD)
    if r is None:
        pytest.skip(f'screen_info 缺 area:{_PD}.区域-节点条')
    slots = classify_node_row(frame[r.y1:r.y2, r.x1:r.x2], icons,
                              boss_templates=_boss_templates())
    assert slots, '节点条应检出节点圆(fixture 帧实测 7 圆)'
    assert slots[-1].boss == _P2_COMPANY, \
        f'节点条最右 boss 槽应命中{_P2_COMPANY}(双域兼容锁),实际 {slots[-1].boss}'


_PREP = '货币战争-备战'


def _prep_row(test_context: SrTestContext, state: str):
    """备战存档帧的节点行裁图(RGB),矩形取备战画面档的「区域-节点条」。"""
    if not test_context.has_screen(_PREP, state):
        pytest.skip(f'存档截图缺失:screens/{_PREP}/{state}.webp')
    from sr_od.application.currency_war.kernel.cw_obs_core import _area_rect
    r = _area_rect(test_context, '区域-节点条', _PREP)
    if r is None:
        pytest.skip(f'screen_info 缺 area:{_PREP}.区域-节点条')
    frame = test_context.load_screen(_PREP, state)
    return frame[r.y1:r.y2, r.x1:r.x2]


def test_prep_row_upcoming_icons_on_current_version_frames(
        test_context: SrTestContext) -> None:
    """当前版本的备战帧上,未来格的图标用官方图标库认对;菱形格类型 = 战斗;首领头像不撞图标。

    帧上的图标(备战画面顶部节点条,从左到右):
    - equipped_flame_read(3-1):当前格交叉剑;未来格 = 菱形、购物袋、交叉剑、三个箭头、宝箱、首领头像;
    - owned_bar_aha_bond(3-5):未来格 = 宝箱、首领头像。
    图标是什么类型以同一批帧上当前格下面的节点名标签为准(交叉剑 = 战斗、三个箭头 = 遭遇、宝箱 = 奖励)。
    """
    from sr_od.application.currency_war.obs.cw_node_icon_matcher import (
        ICON_TM_THR,
        load_node_icon_templates,
    )
    from sr_od.application.currency_war.obs.cw_node_reader import classify_node_row
    icons = load_node_icon_templates()
    assert icons, '官方节点图标库缺失:assets/template/cw_plane_node_icons'

    slots = classify_node_row(_prep_row(test_context, 'equipped_flame_read'), icons)

    assert [s.state for s in slots] == ['current'] + ['upcoming'] * 6, [s.state for s in slots]
    upcoming = slots[1:]
    assert [s.icon for s in upcoming] == ['diamond', 'supply', 'battle', 'encounter', 'reward', None], \
        [s.icon for s in upcoming]
    assert [s.node_type for s in upcoming] == ['battle', 'supply', 'battle', 'encounter', 'reward', None], \
        '菱形 = 战斗(带投资策略选择);首领头像对不上任何图标,类型只由头像比对定'
    assert all(s.icon_dist is not None and s.icon_dist <= 1 - ICON_TM_THR for s in upcoming[:5]), \
        '认出来的格子匹配距离 = 1 − 匹配分,匹配分 ≥ 阈值'

    late = classify_node_row(_prep_row(test_context, 'owned_bar_aha_bond'), icons)

    assert [s.state for s in late] == ['past'] * 4 + ['current'] + ['upcoming'] * 2, [s.state for s in late]
    assert [(s.icon, s.node_type) for s in late[5:]] == [('reward', 'reward'), (None, None)]


def test_prep_row_boss_avatar_needs_upscaled_comparison(test_context: SrTestContext) -> None:
    """节点条上的首领头像只有 56 像素宽:裁片放大以后再比,才认得出、才认得对。

    - equipped_flame_read(3-1):最右一格首领头像认出深穹智械科技;
    - 奇兽花园横幅-后台9格满编:原尺寸比一次会认成虫人兵器(4 比 2,错),两个放大倍数都认出金血记忆体联盟。
      名字是对着模板图亲眼核过的(头像裁片和认中的那张模板是同一个头像)。
    两个倍数认出的名字必须一致:原尺寸和放大 2 倍在这张帧上名字不一致,不算命中。
    """
    from sr_od.application.currency_war.obs.cw_node_icon_matcher import (
        load_node_icon_templates,
    )
    from sr_od.application.currency_war.obs.cw_node_reader import (
        BOSS_SMALL_PATCH_SCALES,
        classify_node_row,
        detect_node_circles,
    )
    icons = load_node_icon_templates()
    assert icons, '官方节点图标库缺失:assets/template/cw_plane_node_icons'
    tpls = _boss_templates()

    assert classify_node_row(_prep_row(test_context, 'equipped_flame_read'), icons, tpls)[-1].boss \
        == '深穹智械科技'

    row = _prep_row(test_context, '奇兽花园横幅-后台9格满编')
    assert classify_node_row(row, icons, tpls)[-1].boss == '金血记忆体联盟'
    gray = cv2.cvtColor(row, cv2.COLOR_RGB2GRAY)
    cx, cy, _r = detect_node_circles(gray)[-1]
    patch = gray[cy - 28:cy + 28, cx - 28:cx + 28]
    assert match_boss_sift(patch, tpls, (1, 2)) is None, '两个倍数认出的名字不一致:不算命中'
    hit = match_boss_sift(patch, tpls, BOSS_SMALL_PATCH_SCALES)
    assert hit is not None and hit[0] == '金血记忆体联盟', hit


#: 红标记形态用例组:(存档态, 期望槽态布局)。current 在布局里的位置 = cur_idx。
_RED_MARK_CASES = [
    ('节点条-8局2-5', ['past'] * 4 + ['current'] + ['upcoming'] * 2),
    ('节点条-8局3-2', ['past'] + ['current'] + ['upcoming'] * 5),
    ('节点条-5局3-4', ['past'] * 3 + ['current'] + ['upcoming'] * 3),
    ('节点条-8局3-4', ['past'] * 3 + ['current'] + ['upcoming'] * 3),
    ('节点条-5局1-1', ['current'] + ['upcoming'] * 8),
]


@pytest.mark.parametrize('state, expected_states', _RED_MARK_CASES)
def test_prep_row_current_slot_not_stolen_by_red_marked_slots(
        test_context: SrTestContext, state: str, expected_states: list[str]) -> None:
    """走过未杀光的战斗格带红色标记(高饱和)时,当前槽仍落在金色当前格上。

    红标记格的 S 与金色当前格同量级互有胜负,cur_idx 须取资格门内 V 峰——
    回归背景:8局2-5/8局3-2 实机概要行曾把 current 标到 slot 0 红标记格上、
    5局3-4 离线复现标到 slot 1 红环格上(真当前格的节点名标签被位置门正确
    拒覆盖,概要行污染成 ``current:None``)。无走过格的开局帧(5局1-1)与
    S 恰好未抢峰的对局样本(8局3-4)作不回归组。
    """
    from sr_od.application.currency_war.obs.cw_node_icon_matcher import (
        load_node_icon_templates,
    )
    from sr_od.application.currency_war.obs.cw_node_reader import classify_node_row
    icons = load_node_icon_templates()
    assert icons, '官方节点图标库缺失:assets/template/cw_plane_node_icons'

    slots = classify_node_row(_prep_row(test_context, state), icons)

    assert [s.state for s in slots] == expected_states, \
        f'{state}: 红标记格在场时当前槽应落在金色当前格(布局里 current 的位置)'


#: 亮首领头像形态用例组(第 9 局金血首领局):前五帧真当前格 V 114.6~117.7 与首领头像
#: 静态 V 117.8 逐帧赛跑(输 0.1~3.2 或穿越);1-9 = boss 当轮(首领槽 V 156.9,布局不回归);
#: 2-2 = 暗首领形态(P2 深穹 upcoming 首领槽 V 92.6,退赛不回归)。
_ELITE_AVATAR_CASES = [
    ('节点条-9局1-1', ['current'] + ['upcoming'] * 8),
    ('节点条-9局1-2', ['past'] + ['current'] + ['upcoming'] * 7),
    ('节点条-9局1-3', ['past'] * 2 + ['current'] + ['upcoming'] * 6),
    ('节点条-9局1-6', ['past'] * 5 + ['current'] + ['upcoming'] * 3),
    ('节点条-9局1-8', ['past'] * 7 + ['current'] + ['upcoming']),
    ('节点条-9局1-9首领当轮', ['past'] * 8 + ['current']),
    ('节点条-9局2-2', ['past'] + ['current'] + ['upcoming'] * 5),
]


@pytest.mark.parametrize('state, expected_states', _ELITE_AVATAR_CASES)
def test_prep_row_current_slot_not_stolen_by_upcoming_boss_avatar(
        test_context: SrTestContext, state: str, expected_states: list[str]) -> None:
    """亮首领头像(未到 boss 的首领槽 V 落金格 V 带内)在场时当前槽仍落金色当前格;
    boss 当轮帧当前槽保持最右槽;暗首领头像(P2 深穹)形态不回归。

    首领槽红色头像框把窗内 S 抬过金格资格门、V 是静态头像亮度——金血 V≈117.8
    正落金格 V 带内与真当前格逐帧赛跑(1-1/1-2/1-3/1-6/1-8),实机概要行整局把
    current 标到最右首领槽(idx 8)上。首领槽参选另过当轮资格线
    ``BOSS_CURRENT_GOLD_RATIO``(金色装饰框占比;金格资格线与红标记判据零改动)。
    取值依据:未到首领槽占比 0.000~0.063(四首领样本)全部退赛。
    """
    from sr_od.application.currency_war.obs.cw_node_icon_matcher import (
        load_node_icon_templates,
    )
    from sr_od.application.currency_war.obs.cw_node_reader import classify_node_row
    icons = load_node_icon_templates()
    assert icons, '官方节点图标库缺失:assets/template/cw_plane_node_icons'

    slots = classify_node_row(_prep_row(test_context, state), icons)

    assert [s.state for s in slots] == expected_states, \
        f'{state}: 亮首领头像在场时当前槽应落金色当前格(boss 当轮保持最右槽)'


#: 首领当轮金色装饰框形态用例组:n_slots = 帧上节点圆数(布局 = past×(n−1) + current)。
_BOSS_TURN_CASES = [
    ('节点条-10局1-9首领当轮-首帧', 9),
    ('节点条-10局1-9首领当轮-概要行帧', 9),
    ('节点条-10局1-9首领当轮-拾矿后', 9),
    ('节点条-9局2-7首领当轮', 7),
]


@pytest.mark.parametrize('state, n_slots', _BOSS_TURN_CASES)
def test_prep_row_boss_turn_gold_frame_current_is_boss_slot(
        test_context: SrTestContext, state: str, n_slots: int) -> None:
    """首领当轮帧:当前槽落最右首领槽(过金格门的红环遭遇格不接走),首领槽金色占比过线。

    判据 = ``boss_gold_ratio``(R28 patch 内金色像素 S≥100 且色相 15~35 的占比)
    ≥ ``BOSS_CURRENT_GOLD_RATIO``;布局断言同时含红环遭遇格(第 10 局 slot6,
    V 72.5 过金格门)是过去态——旧 V 绝对线(140)下暗首领当轮退赛(增熵当轮
    V 123.0、深穹当轮 V 134.7 均不过线),cur_idx 曾被红环格接走致实机概要行
    current 错标第 7 格。占比样本(探针实测):当轮 0.428~0.574 对未到
    0.000~0.063 零重叠,当轮最小值为未到最大值的 6.8 倍。
    """
    from sr_od.application.currency_war.obs.cw_node_icon_matcher import (
        load_node_icon_templates,
    )
    from sr_od.application.currency_war.obs.cw_node_reader import (
        BOSS_CURRENT_GOLD_RATIO,
        boss_gold_ratio,
        classify_node_row,
    )
    icons = load_node_icon_templates()
    assert icons, '官方节点图标库缺失:assets/template/cw_plane_node_icons'

    row = _prep_row(test_context, state)
    slots = classify_node_row(row, icons, _boss_templates())

    assert len(slots) == n_slots, f'{state}: 节点圆数应为 {n_slots},实际 {len(slots)}'
    assert [s.state for s in slots] == ['past'] * (n_slots - 1) + ['current'], \
        f'{state}: 首领当轮帧当前槽应落最右首领槽(红环遭遇格是过去态)'
    ratio = boss_gold_ratio(row, slots[-1].cx, slots[-1].cy)
    assert ratio >= BOSS_CURRENT_GOLD_RATIO, \
        f'{state}: 首领槽金色占比 {ratio:.3f} 应过当轮资格线 {BOSS_CURRENT_GOLD_RATIO}'


def test_prep_row_boss_upcoming_frame_layout_and_avatar(test_context: SrTestContext) -> None:
    """首领前一格帧(增熵未到):金格当选不回归,首领槽退赛且头像可认名(未到态 SIFT 留证)。

    第 10 局 1-8 实机概要行 ``7:current:reward, 8:upcoming:None[boss=增熵能源集团/6]``:
    金色当前格 V 115.9 过金格门当选;首领槽金色占比 0.004 退赛,头像 SIFT 认出
    增熵能源集团(好匹配 6,压线样本,断言只锁认出名与过断层门,不锁具体数值)。
    """
    from sr_od.application.currency_war.obs.cw_node_icon_matcher import (
        load_node_icon_templates,
    )
    from sr_od.application.currency_war.obs.cw_node_reader import classify_node_row
    icons = load_node_icon_templates()
    assert icons, '官方节点图标库缺失:assets/template/cw_plane_node_icons'

    slots = classify_node_row(_prep_row(test_context, '节点条-10局1-8'), icons,
                              boss_templates=_boss_templates())

    assert [s.state for s in slots] == ['past'] * 7 + ['current'] + ['upcoming'], \
        [s.state for s in slots]
    boss = slots[-1]
    assert boss.boss == '增熵能源集团', f'首领未到态头像应认名,实际 {boss.boss}'
    assert (boss.boss_good or 0) >= BOSS_SIFT_MIN_GOOD, \
        f'好匹配应过断层门 {BOSS_SIFT_MIN_GOOD},实际 {boss.boss_good}'


def test_new_template_not_hijacking_other_company_icons(
        test_context: SrTestContext) -> None:
    """后补模板不抢他司/变体/非boss位的命中(断层门次名保护)。"""
    r = _detail_icon_rect(test_context)
    for state in ('位面1选中-深渊育种科技',      # 已识别公司(生产命中 = 深渊育种科技)
                  '位面详情-纹章风头像-run30',    # 库外变体渲染(生产 = 未识别缺口)
                  '位面1选中-棋盘格纹理'):        # 非 boss 图标位(宝箱)
        frame = _require_frame(state)
        patch = frame[r.y1:r.y2, r.x1:r.x2]
        gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
        hit = match_boss_sift(gray, _boss_templates())
        assert hit is None or hit[0] != _P2_COMPANY, \
            f'{state} 不应命中{_P2_COMPANY},实际 {hit}'


def test_boss_library_matches_boss_registry() -> None:
    """库面目录制契约 × 敌情注册表一致性(库公司全量可加载)。

    锁:①库公司目录集合 ⊆ ``cw_enemy_data.BOSS_MECHANICS`` 规范名集合——
    SIFT 命中名直接作 boss 读数与机制 tag 查表键,命中名不在注册表 = 进不了
    机制 tag 面(反向不锁:注册表可先于头像模板库收录新公司,简报读数链
    只消费注册表键集;缺库公司登记在下方待补名单,补模板入库时同步清名单);
    ②库经生产 ``load_boss_templates`` 装载后目录齐全且全部过特征门槛
    (特征 <4 的公司会被装载器静默丢弃,此处显式暴露);③每公司目录三件套
    齐全(raw = 识别消费 / mask = 透明通道掩码备后续忽略透明通道匹配 /
    src = 原始透明底素材存档)。
    """
    # 注册表已收录、头像模板库尚缺的公司(机制待实采;缺模板 = 节点条/位面
    # 详情大图标 SIFT 认不出该公司,简报读数链不受影响)。当前无缺库公司,
    # 名单留空占位——后续新公司先注册机制表、头像后补时在此登记。
    pending_templates: frozenset[str] = frozenset()
    base = get_project_root() / 'assets' / 'template' / 'cw_boss_avatar'
    tpls = _boss_templates()
    assert set(tpls) | pending_templates == set(_CW.boss_mechanics), \
        (f'库公司集 + 待补名单应覆盖 BOSS_MECHANICS 规范名集;'
         f'缺 {set(_CW.boss_mechanics) - set(tpls) - pending_templates},'
         f'名单过期(库已有) {pending_templates & set(tpls)},'
         f'库外未登记 {set(tpls) - set(_CW.boss_mechanics)}')
    for company in tpls:
        for fname in ('raw.png', 'mask.png', 'src.png'):
            assert (base / company / fname).is_file(), \
                f'{company} 目录缺三件套文件:{fname}'


@pytest.mark.parametrize('state, company', [
    ('位面boss图标-深渊育种科技-语料帧', '深渊育种科技'),
    ('位面boss图标-不死者联盟-语料帧', '不死者联盟'),
])
def test_corpus_positive_frames_hit(test_context: SrTestContext,
                                    state: str, company: str) -> None:
    """语料正样本帧(大语料持久化子集)→ 命中真值公司且过断层门。"""
    frame = _require_frame(state)
    r = _detail_icon_rect(test_context)
    patch = frame[r.y1:r.y2, r.x1:r.x2]
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    hit = match_boss_sift(gray, _boss_templates())
    assert hit is not None, f'语料帧 {state} 应命中{company}(库覆盖)'
    name, good = hit
    assert name == company, f'语料帧 {state} 命中名应为{company},实际 {name}'
    assert good >= BOSS_SIFT_MIN_GOOD, f'好匹配 {good} 应达断层门 {BOSS_SIFT_MIN_GOOD}'


@pytest.mark.parametrize('state', [
    '位面boss图标位-补给图标-语料帧A',
    '位面boss图标位-补给图标-语料帧B',
    '位面boss图标位-补给图标-语料帧C',
    '位面boss图标位-战斗图标-语料帧',
])
def test_corpus_negative_frames_rejected(test_context: SrTestContext,
                                         state: str) -> None:
    """语料负样本帧(boss 图标位为补给/战斗图标)→ 拒判 None(零误报口径)。"""
    frame = _require_frame(state)
    r = _detail_icon_rect(test_context)
    patch = frame[r.y1:r.y2, r.x1:r.x2]
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    hit = match_boss_sift(gray, _boss_templates())
    assert hit is None, f'非 boss 图标位帧 {state} 应拒判,实际 {hit}'
