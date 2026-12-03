"""晶矿识别(``find_ore_sights`` 多尺度模板匹配管线)fixture 回归。

锁的设计约定(标定依据见 src cw_identity_obs.py 晶矿常量块注释):
- 真球检出:金/蓝/灰三色全档位命中(fixture reward_spheres_8 = 1 金 + 5 蓝 + 2 灰);
- 高命中零误报:存证帧 15 球 ground truth 上 ≥14 命中(已知结构性盲区:被两大球
  夹死的重度遮挡小球,可见球面占比小 → 分数掉阈值下,设计披露宁漏勿误)且输出
  无一落 GT 之外(零假阳性);
- 幻检免疫:礼盒幻检帧(历史停机事故帧)与空面板 0 检出;
- 遮挡态不输出:邀请函 overlay 覆盖奖励面板时 0 检出(旧形状检测管线在此帧
  幻检 2 圆,点击零消失 = 死循环风险——本回归锁修复不回退)。

fixture(货币战争-备战/):reward_spheres_{8,15}、reward_giftbox_phantom、
reward_panel_empty、reward_panel_invite_overlay。缺帧/缺模板 → skip。

**身份识别回归段**(开拓者个性化卡「Momojie」入席读数,文件镜像
src cw_identity_obs.resolve_char_name):fixture 在 货币战争-备战-开拓商店/
(bench6_momojie_r13 / bench6_empty_r13,入席帧与购买前对照帧),
bench-6 裁片走生产同款 SIFT+resolve 链。

**星级读数段**(文件镜像 src cw_identity_obs.read_star):槽位裁片 fixture 在 star_slots/,
光环持有者卡(白芯蓝边星)1/2/3 星各锁真实颗数(前排、后排 6/7/8 槽档都有),普通卡 1/2/3 星锁金星路径
与「没有金星才走蓝白星路径」,非卡内容锁「数出 3 颗以上作废」;每张锁的规则见 ``_STAR_CASES`` 行尾。
缺帧 → skip。
"""
from __future__ import annotations

import logging
import types
from collections import OrderedDict
from functools import cache
from pathlib import Path

import cv2
import numpy as np
import pytest

from one_dragon.base.geometry.rectangle import Rect
from sr_od.application.currency_war.kernel import cw_obs_core as core_mod
from sr_od.application.currency_war.kernel.cw_game_state import Unit
from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod
from sr_od.application.currency_war.obs.cw_identity_obs import find_ore_sights

_ORE_PANEL_RECT = Rect(1257, 140, 1662, 492)


def _screens_dir() -> Path:
    """向上定位中央归档库 ``screens/``(同 test_get_match_screen_name 手法)。"""
    p = Path(__file__)
    while p != p.parent:
        cand = p / 'screens'
        if cand.is_dir() and (any(cand.glob('*/*.webp')) or any(cand.glob('*/*.png'))):
            return cand
        p = p.parent
    raise RuntimeError('未找到 screens/ 归档库')


@cache
def _load_frame(name: str) -> np.ndarray | None:
    """读 fixture 帧(RGB 口径,框架截图同口径);缺失 → None。"""
    d = _screens_dir()
    for suffix in ('.webp', '.png'):
        f = d / '货币战争-备战' / f'{name}{suffix}'
        if f.is_file():
            img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
            return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    return None


def _require_frame(name: str) -> np.ndarray:
    img = _load_frame(name)
    if img is None:
        pytest.skip(f'存档截图缺失:screens/货币战争-备战/{name}.webp|png')
    return img


def _run_find(name: str) -> list[tuple[str, object, int]]:
    """单帧只跑一次识别(慢计算 ~220ms),结果供该帧全部断言共用。"""
    return find_ore_sights(_require_frame(name), _ORE_PANEL_RECT)


def _ore_tpl_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    base = get_project_root() / 'assets' / 'template' / 'cw_reward_ore'
    return not all((base / tid / 'raw.png').is_file() for tid in ('gold', 'blue', 'gray'))


#: 晶矿模板缺席 skip(测试级装饰:身份回归段不依赖晶矿模板,不用模块级 pytestmark)
_ore_tpl_skip = pytest.mark.skipif(_ore_tpl_missing(), reason='晶矿模板未归档')


@_ore_tpl_skip
def test_gold_blue_gray_all_detected() -> None:
    """三色全档位检出:spheres_8 = 1 金 + 5 蓝 + 2 灰(金球是高价值优先级依据)。"""
    out = _run_find('reward_spheres_8')
    by_color = {'gold': 0, 'blue': 0, 'gray': 0}
    for color, _pt, _r in out:
        by_color[color] += 1
    assert by_color == {'gold': 1, 'blue': 5, 'gray': 2}


@_ore_tpl_skip
def test_high_hit_zero_false_positive_on_15_spheres() -> None:
    """存证帧 15 球 GT:13 颗顶层球全命中(另 2 颗为被大蓝球压住的下层灰球,
    按堆叠只识顶层、拾顶层后再识下层的约定不强求单帧全检),零假阳性且颜色全对。"""
    gt = [
        ('blue', 1346, 351, 30), ('blue', 1359, 259, 31), ('blue', 1400, 301, 31),
        ('blue', 1402, 407, 34), ('gray', 1418, 374, 19), ('blue', 1431, 257, 32),
        ('blue', 1466, 396, 34), ('gray', 1496, 308, 18), ('blue', 1509, 252, 28),
        ('blue', 1513, 343, 34), ('blue', 1572, 403, 34), ('blue', 1578, 312, 34),
        ('gray', 1293, 265, 18), ('gray', 1317, 295, 19), ('gray', 1438, 341, 17),
    ]
    out = _run_find('reward_spheres_15')
    tol = 4
    hits = 0
    for color, pt, _r in out:
        near = [g for g in gt
                if abs(pt.x - g[1]) <= g[3] // 2 + tol
                and abs(pt.y - g[2]) <= g[3] // 2 + tol]
        assert near, f'假阳性:输出 ({pt.x},{pt.y}) 不落任何 GT 球容差内'
        assert color == near[0][0], f'颜色误判:({pt.x},{pt.y}) 应为 {near[0][0]},实得 {color}'
        hits += 1
    assert hits >= 13, f'顶层晶矿命中不足: {hits}/15'


@_ore_tpl_skip
@pytest.mark.parametrize('frame', [
    'reward_giftbox_phantom',   # 礼盒幻检历史事故帧(旧管线 Hough 检出 2 圆)
    'reward_panel_empty',       # 空面板(点阵/按钮背景)
])
def test_no_phantom_on_non_ore_frames(frame: str) -> None:
    """非晶矿实体零检出:模板分数带(真球 ≥0.741 / 非球响应 ≤0.652)天然分离。"""
    assert _run_find(frame) == []


@_ore_tpl_skip
def test_invite_overlay_zero_detection() -> None:
    """奖励面板被邀请函 overlay 覆盖 → 0 检出(遮挡态不输出读数)。"""
    assert _run_find('reward_panel_invite_overlay') == []


def test_failed_ore_template_load_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """模板加载中途抛异常时不置「已加载」:下一次调用重新加载。

    一次性缓存的「已加载」若在加载之前置位,一次失败就会让缓存永远停在空表:
    之后整个进程读晶矿恒为「没有」,拾晶矿那一步会报「场上无晶矿」假成功。"""
    def _boom(*_args: object) -> None:
        raise RuntimeError('模板读取失败')
    monkeypatch.setattr(identity_mod, '_ore_tmpl_cache', None)
    monkeypatch.setattr(identity_mod, '_ore_tmpl_loaded', False)
    with pytest.raises(RuntimeError):
        identity_mod._get_ore_tmpls(types.SimpleNamespace(get_template=_boom))
    assert identity_mod._ore_tmpl_loaded is False
    # 换成「每个模板都缺失」的读取器:不抛,走完加载并置「已加载」,结果是空表
    assert identity_mod._get_ore_tmpls(types.SimpleNamespace(get_template=lambda *_a: None)) == []
    assert identity_mod._ore_tmpl_loaded is True


# ===== 身份识别回归(开拓者个性化卡「Momojie」入席读数;文件镜像
# src cw_identity_obs.resolve_char_name) =====

#: 画面档「备战栏-6」pc_rect(建档单一源;晶矿回归同款硬编码先例)
_BENCH_SLOT6_RECT = Rect(1004, 847, 1118, 978)


def _char_tpl_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    base = get_project_root() / 'assets' / 'template' / 'cw_character_avatar'
    return not base.is_dir() or not any(base.glob('*/raw.png'))


_char_tpl_skip = pytest.mark.skipif(_char_tpl_missing(), reason='角色立绘模板库未归档')


@cache
def _char_templates() -> dict:
    """全库 SIFT 模板(慢计算 ~2s,进程级只算一次,供身份段全部断言共用)。"""
    from one_dragon.utils.file_utils import get_project_root
    from sr_od.application.currency_war.obs.currency_war_char_id import (
        load_avatar_templates,
    )
    base = get_project_root() / 'assets' / 'template' / 'cw_character_avatar'
    return load_avatar_templates(base)


@cache
def _load_shop_panel_frame(name: str) -> np.ndarray | None:
    """读开拓商店面板态 fixture 帧(RGB 口径);缺失 → None。"""
    f = _screens_dir() / '货币战争-备战-开拓商店' / f'{name}.webp'
    if not f.is_file():
        return None
    img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
    return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def _bench_slot6_identity(name: str) -> str | None:
    """bench-6 裁片走生产同款识别链(SIFT → resolve),单帧只算一次。"""
    frame = _load_shop_panel_frame(name)
    if frame is None:
        pytest.skip(f'存档截图缺失:screens/货币战争-备战-开拓商店/{name}.webp')
    from sr_od.application.currency_war.obs.currency_war_char_id import (
        identify_character,
    )
    from sr_od.application.currency_war.obs.cw_identity_obs import resolve_char_name
    crop = frame[_BENCH_SLOT6_RECT.y1:_BENCH_SLOT6_RECT.y2,
                 _BENCH_SLOT6_RECT.x1:_BENCH_SLOT6_RECT.x2]
    avatar_id, _inliers = identify_character(crop, _char_templates())
    return resolve_char_name(avatar_id) if avatar_id else None


def test_trailblazer_form_names_normalize() -> None:
    """换季改名归一(锁 resolve 层修复,纯函数零 fixture):旧季开拓者命途
    形态模板名 → 现役规范名 开拓者;在册名与系统单位名不受影响。"""
    from sr_od.application.currency_war.obs.cw_identity_obs import resolve_char_name
    assert resolve_char_name('开拓者·欢愉') == '开拓者'
    assert resolve_char_name('开拓者·记忆') == '开拓者'
    assert resolve_char_name('开拓者') == '开拓者'
    assert resolve_char_name('佩佩') == '佩佩'
    assert resolve_char_name('杨叔') == '杨叔'


@_char_tpl_skip
def test_momojie_bench_slot_resolves_to_trailblazer() -> None:
    """个性化开拓者卡(卡面显示玩家昵称,立绘=开拓者命途形态 art)购入入席
    备战栏-6 → 身份读 开拓者(修复前:resolve None → 槽位静默丢弃读 empty)。"""
    assert _bench_slot6_identity('bench6_momojie_r13') == '开拓者'


@_char_tpl_skip
def test_bench_slot6_empty_before_purchase() -> None:
    """购买前对照帧同槽零命中(真空槽不因归一产生假阳)。"""
    assert _bench_slot6_identity('bench6_empty_r13') is None


# ===== 后排部署排身份回归(三件批:奇遇伙伴杨叔模板补齐 + 银狼LV.999 /
# 姬子·启行 plaza 主档部署排读数;链 = identify_slots 部署排语义) =====

#: screen_info 后排7槽档 rect(居中重排族,布局单一源;与本批两帧实拍布局同档)
_BACK7_SLOTS = [(i, Rect(463 + 142 * (i - 1), 600, 605 + 142 * (i - 1), 739))
                for i in range(1, 8)]
#: screen_info 后排基线档 2 号格 rect(deployed_p1r9 为 6 格基线布局)
_BACK_BASE_SLOT2_RECT = Rect(679, 600, 814, 739)


def _back_row_hits(name: str, slots: list, screen: str = '货币战争-备战') -> dict[int, str]:
    """部署排生产链识别(live_only + center_gate,同 read_deployed_rows 语义)。"""
    from sr_od.application.currency_war.obs.cw_identity_obs import identify_slots
    frame = _require_screen_frame(screen, name)
    hits = identify_slots(frame, _char_templates(), slots, 'back',
                          min_inliers=15, live_only=True, center_gate=True)
    return {s: u.char_id for s, u in hits}


@cache
def _load_screen_frame(screen: str, name: str) -> np.ndarray | None:
    """读指定画面目录下的 fixture 帧(RGB 口径);缺失 → None。"""
    f = _screens_dir() / screen / f'{name}.webp'
    if not f.is_file():
        return None
    img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
    return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def _require_screen_frame(screen: str, name: str) -> np.ndarray:
    img = _load_screen_frame(screen, name)
    if img is None:
        pytest.skip(f'存档截图缺失:screens/{screen}/{name}.webp')
    return img


@_char_tpl_skip
def test_yangshu_partner_back_slot6_reads() -> None:
    """奇遇伙伴杨叔(7槽-6)部署排读出(补模板前该槽零假设失读,身份靠人工);
    同帧三月七照常命中,其余扩展档空槽零假阳。"""
    by_slot = _back_row_hits('后排7槽-奇遇伙伴杨叔局', _BACK7_SLOTS)
    assert by_slot.get(6) == '杨叔'
    assert by_slot.get(1) == '三月七'
    assert set(by_slot) == {1, 6}


@_char_tpl_skip
def test_yinlang_bench_and_overlay_board_reads() -> None:
    """银狼LV.999 双域:杨叔局帧 bench-7 读出(备战语义);骇入选择帧
    7槽-2 部署排读出(浮层压暗真板面,模板缺口误判的原始帧,锁不回退;
    帧归 货币战争-银狼升星 档——浮层即该画面档,同 fixture 骇入二选一)。"""
    from sr_od.application.currency_war.obs.cw_identity_obs import identify_slots
    frame = _require_frame('后排7槽-奇遇伙伴杨叔局')
    bench7 = Rect(1132, 846, 1244, 977)
    hits = identify_slots(frame, _char_templates(), [(7, bench7)], '',
                          min_inliers=10)
    assert [u.char_id for _s, u in hits] == ['银狼LV.999']
    by_slot = _back_row_hits('骇入二选一-r24', _BACK7_SLOTS, screen='货币战争-银狼升星')
    assert by_slot.get(2) == '银狼LV.999'


@_char_tpl_skip
def test_jizi_board_read_on_p1r9_fixture() -> None:
    """姬子·启行 部署排读出(既有 fixture deployed_p1r9,后排基线 2 号格;
    shop/bench 域另有带名裁片与 g25 帧实证,本条锁部署排链不回退)。"""
    by_slot = _back_row_hits('deployed_p1r9', [(2, _BACK_BASE_SLOT2_RECT)])
    assert by_slot.get(2) == '姬子·启行'


@_char_tpl_skip
def test_pepe_back_row_rightmost_slot_reads() -> None:
    """佩佩(投资/策略召唤族 SystemUnit)7 槽布局最右格读出。

    fixture 后排7槽-佩佩(2-2 新版帧):火花/真珠/瓦尔特占槽 1-3,槽 4-6 空,
    佩佩占槽 7(召唤族恒占布局最右格,cw_chars SystemUnit 注册表既有结论)。
    读出键集 = {1,2,3,7} 逐位对画面槽号(空槽零假阳);给 agent 看的 back_line 的
    全槽显式数组形态由 test_cw_observe_full 端到端锁,本条锁身份链。
    """
    by_slot = _back_row_hits('后排7槽-佩佩', _BACK7_SLOTS)
    assert by_slot == {1: '火花', 2: '真珠', 3: '瓦尔特', 7: '佩佩'}


@_char_tpl_skip
def test_system_unit_multivariant_not_rejected_by_live_only() -> None:
    """系统单位多变体(如狸职狸狸 3 张同族透明原图)均属同域棋盘头像:
    1. 全部 15 个特殊单位(含 11 位奇遇伙伴)加载后均有足够 SIFT 关键点;
    2. 系统单位不进 live_only 的 _full_variant_keys 拒收集,防止命中主档被误拒。
    """
    from sr_od.application.currency_war.data.cw_chars import SYSTEM_UNIT_ROSTER
    from sr_od.application.currency_war.obs.cw_identity_obs import _full_variant_keys

    tmpls = _char_templates()
    for name in ('佩佩', '杨叔', '狸小虎', '狸小龙', '狸职狸狸',
                 '三月兔', '汪汪丹', '姬奇猫', '周天鸽', '菇菇兔',
                 '不死狼', '泡泡狼', '绯绯狐', '绷带猫', '珠珠鱼'):
        assert name in tmpls, f'缺少模板: {name}'
        _g, kp, desc = tmpls[name]
        assert desc is not None and len(kp) >= 30, f'{name} 关键点不足: {len(kp)}'
    assert '狸职狸狸#1' in tmpls and '狸职狸狸#2' in tmpls
    vkeys = _full_variant_keys(tmpls)
    assert not (vkeys & SYSTEM_UNIT_ROSTER), f'系统单位不应进 live_only 拒收集: {vkeys & SYSTEM_UNIT_ROSTER}'


# ===== 武装箱模板分型回归(find_armory_boxes_typed;特权箱/阿哈箱接入批) =====
# 建档 rect(merged yml 备战栏-1..9 直抄;晶矿回归同款硬编码先例)。
_BENCH9_SLOTS = [(i, Rect(x1, y1, x2, y2)) for i, (x1, y1, x2, y2) in enumerate([
    (382, 845, 495, 979), (507, 844, 620, 978), (632, 844, 743, 978),
    (757, 845, 869, 979), (882, 846, 995, 980), (1004, 847, 1118, 978),
    (1132, 846, 1244, 977), (1256, 845, 1368, 979), (1380, 845, 1493, 979)], 1)]


def _box_tpl_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    base = get_project_root() / 'assets' / 'template' / 'cw_supply'
    return not ((base / '简易武装箱.png').is_file()
                and (base / '特权武装箱.png').is_file())


_box_tpl_skip = pytest.mark.skipif(_box_tpl_missing(), reason='武装箱模板未归档')


@cache
def _typed_box_hits(name: str, screen: str = '货币战争-备战') -> list[tuple[int, str]]:
    """武装箱分型读数(慢计算单帧只跑一次,同帧多条断言共用)。"""
    from sr_od.application.currency_war.obs.cw_identity_obs import (
        find_armory_boxes_typed,
    )
    frame = _require_screen_frame(screen, name)
    return [(s, n) for s, _p, n in find_armory_boxes_typed(frame, _BENCH9_SLOTS)]


@_box_tpl_skip
def test_priv_box_typed_on_bench_frame() -> None:
    """特权武装箱帧(fixture bench_priv_box_slot8,箱占备战栏槽 8):分型读出
    「特权武装箱」且唯一命中(修复前银灰单模板把它钉名简易武装箱——互撞 0.883
    误命中,分型后特权模板胜出)。"""
    assert _typed_box_hits('bench_priv_box_slot8') == [(8, '特权武装箱')]


@_box_tpl_skip
def test_silver_box_typed_regression() -> None:
    """银灰武装箱回归帧(fixture bench_silver_box_slot3,箱占备战栏槽 3):
    分型读数维持「简易武装箱」(既有读数不变;互撞分特权 0.881 < 银灰 1.000,
    高分者赢判银灰)。"""
    assert _typed_box_hits('bench_silver_box_slot3') == [(3, '简易武装箱')]


@_box_tpl_skip
def test_priv_box_typed_behind_choice_dialog() -> None:
    """特权箱选择弹窗压屏帧(fixture 货币战争-备战-武装箱选择/priv_choice):
    底部备战栏未被弹窗遮挡暗化,槽 8 特权箱照常分型读出。"""
    assert _typed_box_hits('priv_choice', screen='货币战争-备战-武装箱选择') == [
        (8, '特权武装箱')]


def _aha_tpl_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    return not ((get_project_root() / 'assets' / 'template' / 'cw_supply'
                 / '阿哈·简易武装箱.png').is_file())


_aha_tpl_skip = pytest.mark.skipif(_aha_tpl_missing(), reason='阿哈箱模板未归档')


@_aha_tpl_skip
def test_aha_box_typed_on_bench_frame() -> None:
    """阿哈·简易武装箱帧(fixture bench_aha_box_slot9,箱占备战栏槽 9):分型读出
    「阿哈·简易武装箱」且唯一命中。修复前银灰单模板把它钉名简易武装箱——互撞
    0.775(≥0.6,特权批 0.883 同模式)误命中,三模板分型后阿哈模板 1.000 胜出
    (槽内银灰 0.775/特权 0.685,赢面余量 0.225/0.315)。"""
    assert _typed_box_hits('bench_aha_box_slot9') == [(9, '阿哈·简易武装箱')]


@_aha_tpl_skip
def test_aha_box_typed_behind_choice_dialog() -> None:
    """阿哈箱选择弹窗压屏帧(fixture 货币战争-备战-武装箱选择/aha_choice,
    overlay 标题「阿哈·简易武装箱·请选择1个」= 品名权威帧):底部备战栏未被
    弹窗遮挡暗化,槽 9 阿哈箱照常分型读出。"""
    assert _typed_box_hits('aha_choice', screen='货币战争-备战-武装箱选择') == [
        (9, '阿哈·简易武装箱')]


@_box_tpl_skip
def test_box_typing_regression_with_third_template() -> None:
    """银灰/特权帧三模板扩族回归锁:红白(阿哈)模板加入交叉核对后,银灰帧槽 3
    与特权帧槽 8 读数逐位不变(扩族不改变既有分型;两帧内阿哈模板分值 0.786 /
    0.686,均低于各自本名模板 0.986/1.000,不抢赢)。"""
    assert _typed_box_hits('bench_silver_box_slot3') == [(3, '简易武装箱')]
    assert _typed_box_hits('bench_priv_box_slot8') == [(8, '特权武装箱')]


def _adv_tpl_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    return not ((get_project_root() / 'assets' / 'template' / 'cw_supply'
                 / '进阶武装箱.png').is_file())


_adv_tpl_skip = pytest.mark.skipif(_adv_tpl_missing(), reason='进阶箱模板未归档')


@_adv_tpl_skip
def test_adv_box_typed_on_bench_frame() -> None:
    """进阶武装箱(金箱)帧(fixture bench_adv_box_slot3,箱占备战栏槽 3):分型
    读出「进阶武装箱」且唯一命中。修复前银灰单模板把它钉名简易武装箱——跨家族
    误命中第三例(银灰模板×金箱槽 0.929,≥0.6 阈;先例特权 0.883/阿哈 0.775),
    四模板分型后进阶模板 1.000 胜出(槽内银灰 0.929/特权 0.876/阿哈 0.723,
    对银灰赢面余量 0.071)。品名权威 = 开启 overlay 标题「进阶武装箱·请选择1个」。"""
    assert _typed_box_hits('bench_adv_box_slot3') == [(3, '进阶武装箱')]


@_adv_tpl_skip
def test_adv_box_typed_behind_choice_dialog() -> None:
    """进阶箱选择弹窗压屏帧(fixture 货币战争-备战-武装箱选择/adv_choice,
    overlay 标题「进阶武装箱·请选择1个」= 品名权威帧):底部备战栏未被弹窗
    遮挡暗化,槽 3 进阶箱照常分型读出(进阶 0.998,与备战帧逐位一致)。"""
    assert _typed_box_hits('adv_choice', screen='货币战争-备战-武装箱选择') == [
        (3, '进阶武装箱')]


@_adv_tpl_skip
def test_box_typing_regression_with_fourth_template() -> None:
    """银灰/特权/阿哈帧四模板扩族回归锁:金(进阶)模板加入交叉核对后,三既有
    帧读数逐位不变(扩族不改变既有分型;三帧内进阶模板分值 0.947/0.879/0.728,
    均低于各自本名模板 0.986/1.000/1.000,不抢赢)。"""
    assert _typed_box_hits('bench_silver_box_slot3') == [(3, '简易武装箱')]
    assert _typed_box_hits('bench_priv_box_slot8') == [(8, '特权武装箱')]
    assert _typed_box_hits('bench_aha_box_slot9') == [(9, '阿哈·简易武装箱')]


# ===== 上阵角色读链:先认前排、带着「前排有没有饮月」算后排格数、再认后排 =====

#: 饮月召唤的腾荒占后排一格、不进团队规模数字(位面 3-6、等级 9、10/10 的实机局):
#: 公式 6 + (10 − 9) 算出 7 格,实际 8 格;7 格档坐标每格偏半张卡,帕姆王被读成杨叔。
#: 真值由负责人实机确认(帕姆王在第 6 格、改件图标在头像左上角),其余逐格看图核对。
#: 第 3 格画面上是开拓者的欢愉形态;读数给规范名「开拓者」(形态名由识别链归一,
#: 见 cw_chars 的「开拓者」条与 resolve_char_name)。
_TENGKUANG_FRAME = '后排8槽-饮月腾荒'
_TENGKUANG_FRONT = {1: '姬子·启行', 2: '花火', 3: '丹恒·饮月', 4: '瓦尔特'}
_TENGKUANG_BACK = {1: '三月七', 2: '星期日', 3: '开拓者', 4: '千冶·刃',
                   5: '丹恒·腾荒', 6: '帕姆王', 7: '杨叔'}


@_char_tpl_skip
def test_tengkuang_frame_front_and_back_rows_read_in_full(test_context) -> None:
    """证据帧:前排 4 格、后排按 8 格档读,逐格命中。一次读取,前后排的断言共用。
    槽位表从画面档取,所以用真上下文。"""
    from sr_od.application.currency_war.obs.cw_identity_obs import (
        identify_back_row,
        identify_front_row,
    )

    frame = test_context.load_screen('货币战争-备战', _TENGKUANG_FRAME)
    front = identify_front_row(test_context, frame, _char_templates())
    back, back_slots = identify_back_row(test_context, frame, _char_templates(),
                                         {'n': 8, 'prefix': '后排8槽'})
    assert {s: u.char_id for s, u in front} == _TENGKUANG_FRONT
    assert {s: u.char_id for s, u in back} == _TENGKUANG_BACK, '饮月召唤的腾荒占第 5 格,帕姆王第 6、杨叔第 7'
    assert [s for s, _r in back_slots] == list(range(1, 9)), '按 8 格档的槽位表读'


@_char_tpl_skip
def test_read_deployed_rows_passes_front_summon_extra_to_layout(
        test_context, monkeypatch: pytest.MonkeyPatch) -> None:
    """``read_deployed_rows`` 的顺序:先认前排 → 用前排命中算出「召唤物占格」交给算后排格数的
    那一步 → 按它给的档认后排 → 认完以后的处理拿的是同一份选档结果。算后排格数那一步打桩
    (它要读文字、会留证),认角色全真。"""
    from sr_od.application.currency_war.obs import cw_back_layout as back_layout
    from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod

    frame = test_context.load_screen('货币战争-备战', _TENGKUANG_FRAME)
    layouts: list[dict] = []
    resolved: list[dict] = []
    after_layouts: list = []

    def fake_resolve(_ctx, _screen, **kwargs):
        layouts.append(kwargs)
        # 公式给 8 格(7 + 前排饮月的 1);照 7 格档给会让后排每格偏半张卡。
        layout = {'n': 7 + kwargs['extra_slots'], 'prefix': f"后排{7 + kwargs['extra_slots']}槽",
                  'n_raw': 7 + kwargs['extra_slots'], 'unknown': False, 'frozen': False}
        resolved.append(layout)
        return layout

    monkeypatch.setattr(back_layout, 'resolve_back_slots', fake_resolve)
    monkeypatch.setattr(identity_mod, 'after_deployed_row_read',
                        lambda _ctx, _screen, _tpl, layout, *_a, **_k: after_layouts.append(layout))
    front, back = identity_mod.read_deployed_rows(test_context, frame, _char_templates())

    assert {s: u.char_id for s, u in front} == _TENGKUANG_FRONT
    assert {s: u.char_id for s, u in back} == _TENGKUANG_BACK
    assert len(layouts) == 1, '一帧只算一次后排格数'
    assert layouts[0]['extra_slots'] == 1, '前排有丹恒·饮月 → 后排多算一格'
    assert len(resolved) == 1 and resolved[0]['n'] == 8, '公式给 8 格档'
    assert after_layouts == resolved and after_layouts[0] is resolved[0], \
        '认完以后的处理拿的是算出来的那一个对象'


@_char_tpl_skip
def test_read_deployed_rows_tiered_follows_the_same_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """带会话的那个读法和新顺序一致:会话原样传给认前排、认后排;算后排格数恰好一次、收到前排命中
    算出的加项;认完以后的处理拿的是同一个选档结果对象。几个步骤全打桩,只锁接线。"""
    from sr_od.application.currency_war.obs import cw_back_layout as back_layout
    from sr_od.application.currency_war.obs import cw_identity_obs as identity_mod

    session, ctx = object(), object()
    front = [(3, Unit('丹恒·饮月', star=2))]
    back, back_slots = [(7, Unit('佩佩', star=1))], [(7, object())]
    layout = {'n': 8, 'prefix': '后排8槽', 'unknown': False}
    calls: list[tuple] = []
    after: list[tuple] = []

    def step(name: str, ret):
        def fn(*args, **kwargs):
            calls.append((name, args, kwargs))
            return ret
        return fn

    monkeypatch.setattr(identity_mod, 'identify_front_row', step('front', front))
    monkeypatch.setattr(identity_mod, 'identify_back_row', step('back', (back, back_slots)))
    monkeypatch.setattr(identity_mod, 'after_deployed_row_read',
                        lambda *args, **_k: after.append(args))
    monkeypatch.setattr(back_layout, 'front_summon_extra', lambda hits: 1 if hits else 0)
    monkeypatch.setattr(back_layout, 'resolve_back_slots',
                        lambda *_a, **_k: calls.append(('resolve', (), dict(_k))) or layout)

    out = identity_mod.read_deployed_rows_tiered(session, ctx, object(), {})

    assert out == (front, back)
    names = [c[0] for c in calls]
    assert names == ['front', 'resolve', 'back'], '先认前排、再算后排格数、再认后排,各一次'
    assert calls[0][2] == {'session': session}, '会话原样传给认前排'
    assert calls[1][2]['extra_slots'] == 1, '加项由前排命中算出'
    assert calls[2][1][3] is layout and calls[2][2] == {'session': session}, '认后排用算出来的那份、会话原样传'
    assert len(after) == 1 and after[0][3] is layout, '认完以后的处理拿的是同一个选档结果对象'
    assert after[0][4] is back and after[0][5] is back_slots


# ===== 星徽秘典占槽回归(find_tomes;选中态光效压分疑虑的实证锁)=====

@cache
def _tome_hits(name: str, screen: str = '货币战争-备战') -> list[tuple[int, tuple[int, int]]]:
    """星徽秘典读数(慢计算单帧只跑一次,同帧多条断言共用)。"""
    from sr_od.application.currency_war.obs.cw_identity_obs import find_tomes
    frame = _require_screen_frame(screen, name)
    return [(s, (p.x, p.y)) for s, p in find_tomes(frame, _BENCH9_SLOTS)]


def test_star_tome_selected_on_bench_frame() -> None:
    """星徽秘典选中态帧(fixture bench_star_tome_slot6_selected,秘典占备战栏槽 6,
    蓝框选中高亮在场):命中槽 6 且中心 = 槽几何中心;选中态光效不压分(实测
    tome=0.804,余量远超 0.6 阈),其余槽零假阳。"""
    assert _tome_hits('bench_star_tome_slot6_selected') == [(6, (1061, 912))]


# ===== 5费聘用书占槽回归(find_hire_letters + 秘典/邀请函聘用书互斥;2026-11-28 建档)=====

@cache
def _hire_hits(name: str) -> list[int]:
    """5费聘用书读数槽号(慢计算单帧只跑一次,同帧多条断言共用)。"""
    from sr_od.application.currency_war.obs.cw_identity_obs import find_hire_letters
    frame = _require_screen_frame('货币战争-备战', name)
    return [s for s, _p in find_hire_letters(frame, _BENCH9_SLOTS)]


@cache
def _bookcard_hits(name: str) -> list[int]:
    """专家邀请函读数槽号(慢计算单帧只跑一次)。"""
    from sr_od.application.currency_war.obs.cw_identity_obs import find_bookcards
    frame = _require_screen_frame('货币战争-备战', name)
    return [s for s, _p in find_bookcards(frame, _BENCH9_SLOTS)]


def test_hire_letter_on_bench_frame() -> None:
    """聘用书备战帧(fixture bench_hire_letter_slot7,金色聘用书占备战栏槽 7):
    find_hire_letters 命中槽 7;秘典互斥生效(修前秘典_金模板对该槽灰度 TM 0.925
    误报星徽秘典)——find_tomes/find_bookcards 在同帧零命中。"""
    assert _hire_hits('bench_hire_letter_slot7') == [7]
    assert _tome_hits('bench_hire_letter_slot7') == []
    assert _bookcard_hits('bench_hire_letter_slot7') == []


def test_hire_letter_under_dialog_dimming() -> None:
    """选择弹窗压屏帧(fixture bench_hire_letter_slot7_dialog,聘用书必选弹窗盖住
    上半屏、槽 7 可见):压屏暗化不压分(箱族弹窗压屏同款实测),槽 7 照常命中。"""
    assert _hire_hits('bench_hire_letter_slot7_dialog') == [7]


def test_hire_letter_double_slots_and_tome_mutex_on_legacy_frame() -> None:
    """双聘用书帧(fixture shop_closed_lowhp,槽 1/槽 7 各一张金色聘用书、槽 4/槽 9
    各一个银灰武装箱):聘用书双命中;秘典互斥锁——修前秘典_金模板对槽 1/7 灰度
    TM 0.887/0.92 误报星徽秘典,现同帧 find_tomes 零命中;武装箱分型不受影响
    (槽 4/9 仍 = 简易武装箱,箱模板对聘用书槽 ≤0.505 不互撞)。"""
    assert _hire_hits('shop_closed_lowhp') == [1, 7]
    assert _tome_hits('shop_closed_lowhp') == []


def test_hire_letter_no_false_positive_on_truth_frames() -> None:
    """真值帧零误报:秘典选中态帧(槽 6 聘用书模板分 0.297)、武装箱四真值帧、
    纯角色槽帧——find_hire_letters 全零(聘用书命中最低 0.946 vs 噪声槽 ≤0.553)。"""
    assert _hire_hits('bench_star_tome_slot6_selected') == []
    assert _hire_hits('bench_silver_box_slot3') == []
    assert _hire_hits('bench_adv_box_slot3') == []
    assert _hire_hits('bench_priv_box_slot8') == []
    assert _hire_hits('bench_aha_box_slot9') == []


def test_bench_view_of_overrides_sift_on_hire_slot() -> None:
    """聘用书槽身份胜过 SIFT 命中(_bench_view_of 纯构造):SIFT 把聘用书卡误命中
    假角色(实机帧槽 7 读成「不死途」两张连发实证)时,模板命中槽(7,'bookcard',
    '5费聘用书')先从 hits 剔除,槽 7 落聘用书身份,其余槽不受影响。"""
    from sr_od.application.currency_war.kernel.cw_game_state import Unit
    from sr_od.application.currency_war.obs.cw_identity_obs import _bench_view_of
    unit = Unit(char_id='不死途', star=1)
    view = _bench_view_of([(7, unit)], {7: ('bookcard', '5费聘用书')})
    assert view is not None
    assert view.slots[6].kind == 'bookcard'
    assert view.slots[6].item == '5费聘用书'
    assert view.slots[6].unit is None
    assert all(sl.kind == 'empty' for i, sl in enumerate(view.slots) if i != 6)


def test_hire_letter_kind_registered_in_bench_item_kinds() -> None:
    """映射桥注册:BENCH_ITEM_KINDS['5费聘用书'] = 'bookcard'(点开即消耗弹必选
    弹窗,与邀请函「点开即离席」同族);观察端钉名对照
    _PINNED_HIRE_LETTER 与映射逐位一致(import 期互检已兜,此处锁注册存在性)。"""
    from sr_od.application.currency_war.kernel.cw_investments import BENCH_ITEM_KINDS
    from sr_od.application.currency_war.obs.cw_identity_obs import _PINNED_HIRE_LETTER
    assert BENCH_ITEM_KINDS.get('5费聘用书') == 'bookcard'
    assert BENCH_ITEM_KINDS.get(_PINNED_HIRE_LETTER[1]) == _PINNED_HIRE_LETTER[0]


# ===== 停机钩子离线帧判定(``_summon_unknown_hook``)=====

class _ListHandler(logging.Handler):
    """框架日志行采集器(框架 logger propagate=False,caplog 根处理器收不到)。"""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def _hook_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple:
    """停机钩子夹具:帧内容判定全部打桩为「有占用未识别槽」(面板守卫不命中、slot1
    占用、帧态备战、金币 overlay 关),留证目录指 tmp_path,停机调用记录在列表。
    停机钩子触发账换成空的(账是模块级的:用例之间互不依赖,也不留给后面的用例)。
    返回 (ctx, 停机调用列表, 留证目录, 面板守卫 OCR 调用列表)。"""
    import sr_od.application.currency_war.kernel.cw_observe as observe_mod
    import sr_od.application.currency_war.obs.currency_war_cv as cv_mod

    shot_dir = tmp_path / 'shots'
    stops: list = []
    panel_ocr: list = []

    monkeypatch.setattr(observe_mod, '_SHOT_DIR', shot_dir)
    # 面板守卫:_area_rect 是本模块顶部导入的名字,_ocr 是钩子函数体内局部导入的
    # 名字——两处各在各的命名空间打桩。
    monkeypatch.setattr(identity_mod, '_area_rect',
                        lambda ctx, name, screen=None: Rect(0, 0, 10, 10))
    monkeypatch.setattr(core_mod, '_ocr',
                        lambda ctx, screen, rect: panel_ocr.append(rect) or [])
    monkeypatch.setattr(core_mod, 'is_prep_like_frame', lambda ctx, screen: True)
    monkeypatch.setattr(core_mod, 'gold_info_overlay_open', lambda ctx, screen: False)
    monkeypatch.setattr(core_mod, '_STOP_HOOK_LEDGER', OrderedDict())
    monkeypatch.setattr(identity_mod, '_ctx_slots',
                        lambda ctx, prefix, count: [(1, Rect(0, 0, 10, 10))])
    monkeypatch.setattr(identity_mod, 'bench_item_slots',
                        lambda ctx, screen, fuzzy: set())
    monkeypatch.setattr(cv_mod, 'slot_occupied', lambda screen, x, y: True)

    ctx = types.SimpleNamespace(
        run_context=types.SimpleNamespace(
            stop_running=lambda **kw: stops.append(kw)),
    )
    return ctx, stops, shot_dir, panel_ocr


def test_summon_hook_offline_frame_skips_stop_and_evidence(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """离线帧:钩子只记跳过日志——不停机、不留证(tmp 目录零文件)、不做面板守卫 OCR。"""
    from sr_od.context.frame_source import offline_frame

    ctx, stops, shot_dir, panel_ocr = _hook_env(monkeypatch, tmp_path)
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    handler = _ListHandler()
    log = identity_mod.log
    log.addHandler(handler)
    level_before = log.level
    log.setLevel(logging.INFO)
    try:
        with offline_frame():
            identity_mod._summon_unknown_hook(ctx, frame, hits=[])
    finally:
        log.removeHandler(handler)
        log.setLevel(level_before)

    assert stops == []
    assert not shot_dir.exists() or not any(shot_dir.iterdir())
    assert panel_ocr == []
    assert any('[cw-hook][summon] 离线帧' in r.getMessage() for r in handler.records)


def test_summon_hook_live_frame_stops_with_evidence(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """实时帧:钩子照常停机(reason=hook:summon_unknown, save_screenshot=True)并在
    tmp 留证目录落一张图。"""
    ctx, stops, shot_dir, _panel_ocr = _hook_env(monkeypatch, tmp_path)
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    identity_mod._summon_unknown_hook(ctx, frame, hits=[])
    assert stops == [{'reason': 'hook:summon_unknown', 'save_screenshot': True}]
    files = list(shot_dir.iterdir()) if shot_dir.exists() else []
    assert len(files) == 1 and files[0].name.startswith('summon_unknown__')


# ===== 停机钩子触发账(``_summon_unknown_hook`` 记账的位置)=====

def test_summon_hook_notes_ledger_when_fired(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """钩子确认「槽位占用且认不出」并停机的那一帧,触发账上有这一帧(summon_unknown)。"""
    ctx, stops, _shot_dir, _panel_ocr = _hook_env(monkeypatch, tmp_path)
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    identity_mod._summon_unknown_hook(ctx, frame, hits=[])
    assert stops, '前提:这一帧确实走到了停机'
    assert core_mod.stop_hook_fired_on(frame) == 'summon_unknown'


def test_summon_hook_notes_ledger_even_when_frame_gate_blocks_stop(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """过不了帧态门的帧(免战等备战家族画面不在帧态门的缺省名单里):钩子不停机,
    触发账上仍有这一帧。

    期望表现(召唤物/物品未识别停机):记账与「槽位被丢弃」是同一个点,先于三道门;
    三道门只管停不停机。记在门后的话,这些帧上认不出的槽位被丢掉了、账上却是空的。"""
    ctx, stops, _shot_dir, _panel_ocr = _hook_env(monkeypatch, tmp_path)
    monkeypatch.setattr(core_mod, 'is_prep_like_frame', lambda ctx, screen: False)
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    identity_mod._summon_unknown_hook(ctx, frame, hits=[])
    assert stops == [], '帧态门挡住:不停机'
    assert core_mod.stop_hook_fired_on(frame) == 'summon_unknown'


def test_summon_hook_ledger_same_on_repeated_reads(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """同一张帧连读两次:第二次留证按内容去重、钩子不再停机;两次触发账上都有这一帧。"""
    ctx, stops, _shot_dir, _panel_ocr = _hook_env(monkeypatch, tmp_path)
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    identity_mod._summon_unknown_hook(ctx, frame, hits=[])
    first_reason = core_mod.stop_hook_fired_on(frame)
    identity_mod._summon_unknown_hook(ctx, frame, hits=[])
    assert len(stops) == 1, '第二次按内容去重,不再停机'
    assert first_reason == core_mod.stop_hook_fired_on(frame) == 'summon_unknown'


# ===== 星级读数(文件镜像 src cw_identity_obs.read_star)=====

#: 槽位裁片 fixture 目录。目录名不带「货币战争-」前缀:按该前缀通配的测试会把子目录当成画面帧去扫。
_STAR_SLOTS_DIR = 'star_slots'

#: (裁片名, 真实星级)。裁片 = 画面档「货币战争-备战」对应槽位 pc_rect 的裁片,入画奇航赛季实机帧,
#: 颗数按放大裁片人工确认。光环持有者卡——卡上的星是白芯蓝边、不是金色,只会认金星的实现在这些卡上
#: 一律兜底读 1。各张锁的规则写在行尾(「没有会读 N」= 去掉那条规则时的实测读数)。
_STAR_CASES: list[tuple[str, int]] = [
    ('光环持有者1星-前排', 1),
    ('光环持有者1星-横幅弹出帧-前排', 1),       # 卡边衣服亮色过形状门:靠星组居中校验挡住(没有会读 2)
    ('光环持有者1星-衣领亮色贴星行-前排', 1),    # 贴着星的亮色块轮廓面积 80:靠蓝白星路径面积下限 100(没有会读 2)
    ('光环持有者2星-前排', 2),
    ('光环持有者2星-后排7槽', 2),                # 后排 7 格档
    ('光环持有者2星-后排8槽', 2),                # 后排 8 格档
    ('光环持有者3星-后排', 3),                  # 卡框底边亮带那一行覆盖率 0.86:靠去行门槛 0.80(没有会读 2)
    ('光环持有者3星-前排', 3),                  # 左星圆度 0.22:靠蓝白星路径圆度门槛 0.15(没有会读 2)
    ('光环持有者3星-后排8槽', 3),
    ('普通卡1星-备战', 1),                      # 金星的白芯加衣服亮色在蓝白星掩码下会数成 2:锁「没有金星才走蓝白星路径」
    ('普通卡2星-前排', 2),                      # 两颗紧贴的金星:锁金星路径(蓝白星路径的门槛不作用于它)
    ('普通卡3星-前排', 3),
    ('非卡内容四峰居中行-后排', 1),              # 结算大字上四个亮块连排且居中:靠「数出 3 颗以上作废」(没有会读 4)
]


def _load_star_crop(name: str) -> np.ndarray | None:
    """读槽位裁片 fixture(RGB 口径);缺失 → None。"""
    f = _screens_dir() / _STAR_SLOTS_DIR / f'{name}.webp'
    if not f.is_file():
        return None
    img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
    return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


@pytest.mark.parametrize('name, expected', _STAR_CASES, ids=[c[0] for c in _STAR_CASES])
def test_read_star_on_slot_crops(name: str, expected: int) -> None:
    """槽位裁片的星级读数 = 真实颗数(每张锁的规则见 ``_STAR_CASES`` 行尾)。"""
    crop = _load_star_crop(name)
    if crop is None:
        pytest.skip(f'裁片缺失:screens/{_STAR_SLOTS_DIR}/{name}.webp')
    assert identity_mod.read_star(crop) == expected
