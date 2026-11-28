"""银轨商店入口识别（``find_rail_shop_train`` 带内模板匹配 + ``parse_rail_shop_banner``
横幅解析 + 可买解析）、幻月游戏面板识别（``find_moon_game_panel`` +
``parse_moon_game_level``）与欢愉横幅识别（``find_elation_banner``）fixture 回归;
文字读数都按**锚相对偏移带**取。

锁的设计约定（标定依据见 src battle_prep_recognizer.py 偏移常量块注释）：
- 在场判定：横幅左段**列车图案**带内 TM 命中（开拓银轨商店开张的备战态帧），
  命中中心落建档带内且跨帧稳定（同布局存档帧中心恒 (416,297)——位置稳定性回归）；
  商店未开张（开拓银轨<2）帧带内不命中（实测最高分 0.26 << 阈值 0.7）；
  横幅被欢愉横幅顶到下方的新布局（欢愉横幅-三横幅同屏）也命中——多尺度扫描
  在该局恢复 0.88（固定单尺度 0.68 < 阈值，是本帧暴露的回归，已修）；
- 开拓商店面板开启态帧**不命中**：面板盖住横幅、仅左缘窄条露出——锁这个物理事实
  防模板误配（该画面不产 extras，识别面无消费；收店走徽记锚，见 cw_toggle_shop_panel）；
- 横幅解析：锚「打开商店」文本条目 → (余额, 开店点击点)；单行 / 两行渲染均可达；
  锚缺失 → 三元组全 None；锚在场数字缺失 → 余额 None 但点击点独立产出；
- 胶囊在场性解析：「有商品可购买」锚命中 → True；未读到 → None
  （False 不产出；⚠️ 游戏语义未收敛,见 src ``_parse_rail_shop_buyable`` docstring ——
  测试只锁识别行为,不锁游戏触发语义）；
- 锚相对带：横幅浮到哪文字带跟到哪——偏移带四界落在相邻元素之间（纯几何锁：带内含
  目标文字行、不含邻行），端到端在两种堆叠布局的存档帧上回归：横幅单独在场
  （rail_badge_*_r4）、幻月面板压在横幅上方（幻月愿力面板-银轨横幅同屏）；
- 幻月面板：左段**面板图案**带内 TM 命中（present + 锚中心 + 「等级 N/M」读数）；
  面板不在场的备战族存档帧不命中（实测带内最高 0.412 << 阈值 0.7）。只有【愿力】
  规则的面板有样本；
- 欢愉横幅：左段**红面具脸图案**带内 TM 命中（present + 锚中心；无文字读数）。
  出现条件 = 用户口述「激活欢愉（3 档）后出现」——正样本帧是三横幅同屏局
  （幻月面板 + 欢愉横幅 + 银轨横幅），负样本帧取同局 2-2（欢愉未激活，左栈两条）。
  图案渲染尺度局间微变与列车图案同源，同样多尺度扫描。

fixture：rail_badge_prep_r4、rail_badge_consumed_r4、rail_badge_absent_r2、
幻月愿力面板-银轨横幅同屏、欢愉横幅-三横幅同屏、后排7槽-佩佩 在货币战争-备战/；
rail_badge_shop_open_r4 实属开拓商店面板开启态画面（建档「货币战争-备战-开拓商店」
id_mark 双锚实测 is_precise），归档在货币战争-备战-开拓商店/（test_id_mark 真阳性
口径的画面身份归档）。缺帧/缺模板 → skip。
"""
from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np
import pytest

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer import (
    _BANNER_TM_SCALES,
    _ELATION_BANNER_TM_THR,
    _MOON_LEVEL_OFF,
    _MOON_PANEL_TM_THR,
    _RAIL_BANNER_OFF,
    _RAIL_CAPSULE_OFF,
    _parse_rail_shop_buyable,
    _read_elation_banner,
    _read_moon_game,
    _read_rail_shop,
    anchor_relative_rect,
    find_elation_banner,
    find_moon_game_panel,
    find_rail_shop_train,
    find_tm_multiscale,
    parse_moon_game_level,
    parse_rail_shop_banner,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext

#: 列车图案搜索带 = 画面档「标识-银轨商店列车图案」pc_rect（建档单一源；晶矿回归同款硬编码先例）
_RAIL_TRAIN_RECT = Rect(325, 250, 500, 480)

#: 幻月面板图案搜索带 = 画面档「标识-幻月游戏面板图案」pc_rect（同上，建档单一源的测试侧镜像）
_MOON_PANEL_RECT = Rect(325, 170, 530, 480)

#: 欢愉横幅图案搜索带 = 画面档「标识-欢愉横幅图案」pc_rect（同上，与幻月面板同域）
_ELATION_BANNER_RECT = Rect(325, 170, 530, 480)

#: 端到端帧：三横幅同屏局备战帧（真值人工核图 + 离线实跑双确认：幻月面板图案锚中心
#: (441,224)、「等级3 79/80」、欢愉横幅图案锚中心 (427,299)、列车图案锚中心
#: (400,372)（被欢愉横幅顶下 38px）、「打开商店」中心约 (539,357)、余额 50、胶囊在场）
_ELATION_FRAME = '欢愉横幅-三横幅同屏'

#: 端到端帧：幻月面板压在横幅上方的愿力局备战帧（真值人工核图确认：面板图案锚中心、
#: 「等级10/18」、横幅「打开商店」中心约 (545,321)、余额 25、胶囊在场）
_MOON_FRAME = '幻月愿力面板-银轨横幅同屏'


def _screens_dir() -> Path:
    """向上定位中央归档库 ``screens/``（同 test_identity_obs 手法）。"""
    p = Path(__file__)
    while p != p.parent:
        cand = p / 'screens'
        if cand.is_dir() and (any(cand.glob('*/*.webp')) or any(cand.glob('*/*.png'))):
            return cand
        p = p.parent
    raise RuntimeError('未找到 screens/ 归档库')


#: 帧查找目录序：备战本体 + 开拓商店面板态（帧按画面身份归档,本测试按名字跨目录取）
_FRAME_DIRS: tuple[str, ...] = ('货币战争-备战', '货币战争-备战-开拓商店')


@cache
def _load_frame(name: str) -> np.ndarray | None:
    """读 fixture 帧（RGB 口径，框架截图同口径）；缺失 → None。"""
    d = _screens_dir()
    for dir_name in _FRAME_DIRS:
        for suffix in ('.webp', '.png'):
            f = d / dir_name / f'{name}{suffix}'
            if f.is_file():
                img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
                return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    return None


def _require_frame(name: str) -> np.ndarray:
    img = _load_frame(name)
    if img is None:
        pytest.skip(f'存档截图缺失：screens/货币战争-备战[|开拓商店]/{name}.webp|png')
    return img


@cache
def _run_find(name: str) -> tuple[float, int, int] | None:
    """单帧只跑一次识别，结果供该帧全部断言共用。"""
    return find_rail_shop_train(_require_frame(name), _RAIL_TRAIN_RECT)


@cache
def _run_find_moon(name: str) -> tuple[float, int, int] | None:
    """幻月面板图案单帧只跑一次识别，结果供该帧全部断言共用。"""
    return find_moon_game_panel(_require_frame(name), _MOON_PANEL_RECT)


def _rail_tpl_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    p = (get_project_root() / 'assets' / 'template'
         / 'cw_rail_shop_train' / 'cw_rail_shop_train' / 'raw.webp')
    return not p.is_file()


def _moon_tpl_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    p = (get_project_root() / 'assets' / 'template'
         / 'cw_moon_game_panel' / 'cw_moon_game_panel' / 'raw.webp')
    return not p.is_file()


pytestmark = pytest.mark.skipif(_rail_tpl_missing(), reason='银轨商店列车图案模板未归档')

#: 幻月面板用例的缺模板跳过（列车模板的跳过是模块级 pytestmark，两者互不连带）
needs_moon_tpl = pytest.mark.skipif(_moon_tpl_missing(), reason='幻月游戏面板图案模板未归档')


def _elation_tpl_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    p = (get_project_root() / 'assets' / 'template'
         / 'cw_elation_banner' / 'cw_elation_banner' / 'raw.webp')
    return not p.is_file()


#: 欢愉横幅用例的缺模板跳过（与列车/幻月互不连带）
needs_elation_tpl = pytest.mark.skipif(_elation_tpl_missing(), reason='欢愉横幅图案模板未归档')


@pytest.mark.parametrize('frame', [
    'rail_badge_prep_r4',        # 备战态：横幅在场
    'rail_badge_consumed_r4',    # 消费后回备战：横幅在场
    'rail_badge_capsule_prep_r4',  # 备战态（胶囊在场局）：横幅在场
])
def test_train_present_in_prep_states(frame: str) -> None:
    """备战态帧列车图案带内命中：score ≥ 阈值、中心恒 (416,297) 且落建档带内。

    中心等值锁 = 同布局存档帧的位置稳定性回归（识别锚漂移即红）。"""
    out = _run_find(frame)
    assert out is not None, f'{frame} 列车图案应命中（备战态横幅在场）'
    score, cx, cy = out
    assert score >= 0.7
    assert (cx, cy) == (416, 297), f'中心漂移: ({cx},{cy}) != (416,297)'
    assert 325 <= cx <= 500, f'cx={cx} 超出建档带 x [325,500]'
    assert 250 <= cy <= 480, f'cy={cy} 超出建档带 y [250,480]'


def test_train_miss_when_shop_closed() -> None:
    """商店未开张（开拓银轨<2）帧带内不命中（实测缺席帧带内最高分 0.167 << 阈值 0.7）。"""
    assert _run_find('rail_badge_absent_r2') is None


def test_train_miss_on_pioneer_panel_open() -> None:
    """开拓商店面板开启态帧不命中：面板盖住横幅、仅左缘窄条露出（实测最高分
    0.518 < 0.7）——锁「开启态横幅被盖」的物理事实防模板误配;该画面不产 extras,
    收店点击走徽记锚（cw_toggle_shop_panel）,本 miss 无生产消费面。"""
    assert _run_find('rail_badge_shop_open_r4') is None


@needs_moon_tpl
def test_moon_panel_anchor_above_rail_banner() -> None:
    """幻月面板压在横幅上方时两块面板各认各的锚：面板图案锚命中（中心 = 裁模板时的图案
    中心），列车图案锚同帧命中且被面板顶到下方（比横幅单独在场的 (416,297) 低 37px）
    ——横幅换了 y 也定位得到，是锚相对读数的前提。"""
    moon = _run_find_moon(_MOON_FRAME)
    assert moon is not None, '幻月面板图案应命中（面板在场）'
    score, cx, cy = moon
    assert score >= _MOON_PANEL_TM_THR
    assert (cx, cy) == (434, 259), f'面板图案锚中心漂移: ({cx},{cy}) != (434,259)'
    train = _run_find(_MOON_FRAME)
    assert train is not None and (train[1], train[2]) == (409, 334), \
        f'横幅被幻月面板顶到下方,列车图案锚应在 (409,334): {train}'


@needs_moon_tpl
@pytest.mark.parametrize('frame', [
    'rail_badge_prep_r4',        # 横幅单独在场的备战态
    'rail_badge_absent_r2',      # 商店未开张的备战态
    'rail_badge_shop_open_r4',   # 开拓商店面板开启态
])
def test_moon_panel_miss_when_absent(frame: str) -> None:
    """面板不在场的备战族帧带内不命中（存档帧实测带内最高 0.412 << 阈值 0.7）。"""
    assert _run_find_moon(frame) is None


# ===== 欢愉横幅(羁绊「欢愉」激活后左栏出现的横幅)与列车图案多尺度 =====

@needs_elation_tpl
def test_elation_banner_present_on_triple_banner_frame() -> None:
    """三横幅同屏帧:欢愉横幅图案带内命中,锚中心 = 裁模板帧的图案中心 (427,299)。"""
    img = _require_frame(_ELATION_FRAME)
    out = find_elation_banner(img, _ELATION_BANNER_RECT)
    assert out is not None, '欢愉横幅图案应命中(欢愉激活局三横幅同屏)'
    score, cx, cy = out
    assert score >= _ELATION_BANNER_TM_THR
    assert (cx, cy) == (427, 299), f'欢愉横幅图案锚中心漂移: ({cx},{cy}) != (427,299)'


@needs_elation_tpl
@pytest.mark.parametrize('frame', [
    '后排7槽-佩佩',               # 同局 2-2(欢愉未激活,左栈只有幻月+银轨)
    'rail_badge_prep_r4',        # 另一局备战态(横幅堆只有幻月缺席的两条)
    '幻月愿力面板-银轨横幅同屏',   # 幻月面板压横幅上方布局(无欢愉横幅)
])
def test_elation_banner_miss_when_absent(frame: str) -> None:
    """欢愉横幅不在场的帧带内不命中(存档帧族实测带内最高 0.52 << 阈值 0.7)。"""
    assert find_elation_banner(_require_frame(frame), _ELATION_BANNER_RECT) is None


def test_train_present_when_pushed_down_by_elation() -> None:
    """欢愉横幅插入局:银轨横幅被顶下 ~38px,列车图案仍带内命中——多尺度扫描
    在该局恢复 0.88(修前固定单尺度 0.68 < 阈值 0.7,识别退化成 present=False,
    而横幅在场;本用例即该回归的锁)。中心 (400,372) = 离线实跑核图确认。"""
    out = find_rail_shop_train(_require_frame(_ELATION_FRAME), _RAIL_TRAIN_RECT)
    assert out is not None, '欢愉插入局列车图案应命中(多尺度扫描修复)'
    score, cx, cy = out
    assert score >= 0.7
    assert (cx, cy) == (400, 372), f'中心漂移: ({cx},{cy}) != (400,372)'


def test_tm_multiscale_contract() -> None:
    """``find_tm_multiscale`` 纯函数契约:分数取全档最高;裁片小于模板 → None;
    同分取先扫描到档(元组序)。"""
    import numpy as np
    rng = np.random.default_rng(42)
    hay = rng.random((60, 80)).astype(np.float32)
    tpl = np.ascontiguousarray(hay[20:40, 30:58])
    out = find_tm_multiscale(hay, tpl, _BANNER_TM_SCALES)
    assert out is not None
    # 完整含模板的画面,1.0 档应取满分区且中心 = 模板中心
    assert out[0] > 0.99 and out[1:] == (30 + 14, 20 + 10)
    assert find_tm_multiscale(np.zeros((10, 10), np.float32), tpl, _BANNER_TM_SCALES) is None


# ===== 锚相对偏移带:横幅 / 面板浮到哪,文字带跟到哪 =====

def _inside(band: Rect, box: tuple[int, int, int, int]) -> bool:
    """文字行外接框 (x1,y1,x2,y2) 是否整行落在带内。"""
    return band.x1 <= box[0] and box[2] <= band.x2 and band.y1 <= box[1] and box[3] <= band.y2


def _outside(band: Rect, box: tuple[int, int, int, int]) -> bool:
    """文字行外接框是否与带完全不相交。"""
    return box[2] <= band.x1 or box[0] >= band.x2 or box[3] <= band.y1 or box[1] >= band.y2


#: 两种堆叠布局下各文字行的外接框（1080p 绝对坐标,存档帧带内 OCR 实测）:
#: (列车锚中心, 打开商店行, 余额行, 胶囊行, 列车图案右缘 x)
_RAIL_LAYOUTS: list[tuple] = [
    # 横幅单独在场（rail_badge_prep_r4 / rail_badge_capsule_prep_r4）
    ((416, 297), (505, 274, 595, 294), (511, 300, 592, 321), (382, 340, 532, 366), 480),
    # 幻月面板压在横幅上方（幻月愿力面板-银轨横幅同屏）
    ((409, 334), (499, 311, 589, 331), (540, 337, 588, 359), (374, 378, 531, 405), 482),
]


@pytest.mark.parametrize(
    ('anchor', 'open_row', 'balance_row', 'capsule_row', 'train_right'), _RAIL_LAYOUTS,
    ids=['横幅单独在场', '幻月面板压在横幅上方'])
def test_rail_bands_follow_banner_anchor(anchor: tuple[int, int], open_row: tuple, balance_row: tuple,
                                         capsule_row: tuple, train_right: int) -> None:
    """横幅文字带 / 胶囊带跟着列车图案锚走（纯几何锁,数据 = 两种布局的实测文字行外接框）:
    横幅带整行含「打开商店」与余额两行、不含列车图案与其下方的胶囊行;胶囊带整行含胶囊行、
    不含横幅自己的余额行。带偏到邻行上 = 读进别的数字,这条即红。"""
    ax, ay = anchor
    banner = anchor_relative_rect(ax, ay, _RAIL_BANNER_OFF)
    capsule = anchor_relative_rect(ax, ay, _RAIL_CAPSULE_OFF)
    assert banner.x1 > train_right, '横幅带左界须排除列车图案'
    assert _inside(banner, open_row) and _inside(banner, balance_row)
    assert _outside(banner, capsule_row)
    assert _inside(capsule, capsule_row)
    assert _outside(capsule, balance_row)


def test_moon_level_band_follows_panel_anchor() -> None:
    """幻月「等级」带跟着面板图案锚走（同上,数据 = 幻月布局帧的实测文字行外接框）:
    整行含「等级 N/M」行,不含左侧的面板图案与其下压着的横幅「打开商店」行。
    搜索框越界时夹回画面内（越界框在先裁路径会裁出错区域）。"""
    # 面板图案锚中心 (434,259)、图案右缘 x=486;「等级」行 / 其下横幅「打开商店」行外接框
    level_row = (504, 274, 603, 294)
    open_row = (499, 311, 589, 331)
    band = anchor_relative_rect(434, 259, _MOON_LEVEL_OFF)
    assert band.x1 > 486
    assert _inside(band, level_row) and _outside(band, open_row)
    clamped_x = anchor_relative_rect(5, 300, _RAIL_CAPSULE_OFF).x1    # 5 - 45 < 0
    clamped_y = anchor_relative_rect(300, 5, _RAIL_BANNER_OFF).y1     # 5 - 32 < 0
    assert (clamped_x, clamped_y) == (0, 0), '搜索框越界应夹回画面内'


@pytest.mark.parametrize(('texts', 'expected'), [
    (['等级10/18'], (10, 18)),       # 整行读出
    (['等级', '0/18'], (0, 18)),     # 被拆成两条时取带「数字/数字」的那条
    (['等级1'], None),               # 没有数字对 → None,不拿单个数字顶替
], ids=['整行', '拆成两条', '只有单个数字'])
def test_moon_level_parse(texts: list[str], expected: tuple[int, int] | None) -> None:
    """幻月「等级」解析只认「数字/数字」形态的条目。拆成两条那例说明解析层发现不了
    首位数字丢失——所以读链不让这条文字走先裁路径（见 src ``_MOON_LEVEL_OFF`` 注释）。"""
    assert parse_moon_game_level(texts) == expected


def _ocr_item(x: int, y: int, w: int, h: int, data: str) -> OcrMatchResult:
    """构造带绝对坐标与文本的 OCR 结果（框架 OcrMatchResult 同构）。"""
    return OcrMatchResult(c=0.9, x=x, y=y, w=w, h=h, data=data)


def test_banner_parse_single_line_anchor() -> None:
    """单行渲染「打开商店 ×N」：锚条目自带数字直接取,点击点 = 锚 bbox 中心。"""
    balance, cx, cy = parse_rail_shop_banner(
        [_ocr_item(505, 274, 90, 21, '打开商店 ×330')])
    assert balance == 330
    assert (cx, cy) == (550, 284)


def test_banner_parse_two_line_anchor() -> None:
    """两行渲染（「打开商店」/「×N」分行）：余额取锚后第一条数字,点击点 = 锚中心。"""
    balance, cx, cy = parse_rail_shop_banner([
        _ocr_item(505, 274, 90, 21, '打开商店'),
        _ocr_item(560, 300, 33, 20, '×330'),
    ])
    assert balance == 330
    assert (cx, cy) == (550, 284)


def test_banner_parse_anchor_without_number_keeps_click_point() -> None:
    """锚在场但无数字（OCR 丢数字行）：余额 None 不伪造,开店点击点独立产出。"""
    balance, cx, cy = parse_rail_shop_banner(
        [_ocr_item(505, 274, 90, 21, '打开商店')])
    assert balance is None
    assert (cx, cy) == (550, 284)


def test_banner_parse_no_anchor_returns_all_none() -> None:
    """无锚（横幅不在场/被面板盖住）→ (None, None, None) 正确降级。"""
    assert parse_rail_shop_banner([]) == (None, None, None)
    assert parse_rail_shop_banner(
        [_ocr_item(109, 437, 180, 27, '羁绊面板行')]) == (None, None, None)


def test_banner_parse_noise_before_anchor() -> None:
    """锚前有带内噪声条目不干扰:仍锚「打开商店」条目取值。"""
    balance, cx, cy = parse_rail_shop_banner([
        _ocr_item(109, 437, 180, 27, '2/4/6/8/10'),
        _ocr_item(505, 274, 90, 21, '打开商店'),
        _ocr_item(560, 300, 33, 20, '×20'),
    ])
    assert balance == 20
    assert (cx, cy) == (550, 284)


def test_buyable_present_and_absent() -> None:
    """胶囊在场性：读到锚 → True；未读到 → None（False 不产出，见 src 口径裁定）。"""
    assert _parse_rail_shop_buyable(['有商品可购买']) is True
    assert _parse_rail_shop_buyable(['打开商店', '×330']) is None
    assert _parse_rail_shop_buyable([]) is None


# ===== 锚相对带端到端(经测试上下文跑真 OCR;一帧一次读链,断言聚合) =====

def _load_ctx_frame(test_context: SrTestContext, name: str) -> np.ndarray:
    """端到端用帧:经测试上下文的存档读取(RGB;缺帧 skip)。"""
    if not test_context.has_screen('货币战争-备战', name):
        pytest.skip(f'存档截图缺失:screens/货币战争-备战/{name}.webp')
    return test_context.load_screen('货币战争-备战', name)


@needs_moon_tpl
def test_moon_layout_frame_reads_both_panels(test_context: SrTestContext) -> None:
    """幻月面板压在横幅上方的帧,两块面板的读数都读对（真值人工核图确认）:幻月域
    present + 图案锚中心 + 「等级 N/M」;银轨域横幅被顶到下方,仍读出开店点击点
    （落在「打开商店」文字上）、余额与胶囊在场。"""
    frame = _load_ctx_frame(test_context, _MOON_FRAME)
    assert _read_moon_game(test_context, frame) == {
        'present': True, 'cx': 434, 'cy': 259, 'level': (10, 18)}
    rail = _read_rail_shop(test_context, frame)
    assert rail['present'] is True and (rail['cx'], rail['cy']) == (409, 334), rail
    assert abs(rail['open_cx'] - 545) <= 3 and abs(rail['open_cy'] - 321) <= 3, rail
    assert (rail['balance'], rail['buyable']) == (25, True), rail


@pytest.mark.parametrize(('frame', 'balance', 'buyable'), [
    ('rail_badge_prep_r4', 330, None),          # 备战态,无胶囊
    ('rail_badge_capsule_prep_r4', 95, True),   # 胶囊在场局
], ids=['备战态', '胶囊在场'])
def test_plain_layout_rail_readings_follow_banner_anchor(
        test_context: SrTestContext, frame: str, balance: int, buyable: bool | None) -> None:
    """幻月面板不在场的普通布局(锚相对带改造前就有的读数,不得变):银轨域读出开店点击点 /
    余额 / 胶囊;幻月域 present=False、其余字段 None(面板不在场短路 OCR)。"""
    img = _load_ctx_frame(test_context, frame)
    rail = _read_rail_shop(test_context, img)
    assert rail['present'] is True and (rail['cx'], rail['cy']) == (416, 297), rail
    assert abs(rail['open_cx'] - 550) <= 3 and abs(rail['open_cy'] - 284) <= 3, rail
    assert (rail['balance'], rail['buyable']) == (balance, buyable), rail
    assert _read_moon_game(test_context, img) == {
        'present': False, 'cx': None, 'cy': None, 'level': None}


@needs_elation_tpl
def test_elation_frame_reads_all_three_banners(test_context: SrTestContext) -> None:
    """三横幅同屏帧(真值人工核图 + 离线实跑双确认):三块面板的读数都读对——

    - 欢愉横幅域 present + 图案锚中心 (427,299);
    - 银轨域横幅被顶到下方,仍读出开店点击点(落在「打开商店」文字上)、余额与胶囊;
      这是多尺度修复的端到端锁(修前 present=False 而横幅在场);
    - 幻月域 present + 面板图案锚中心 + 「等级 N/M」读数(欢愉横幅在同带下方出现,
      幻月图案锚不误配)。"""
    frame = _load_ctx_frame(test_context, _ELATION_FRAME)
    assert _read_elation_banner(test_context, frame) == {
        'present': True, 'cx': 427, 'cy': 299}
    rail = _read_rail_shop(test_context, frame)
    assert rail['present'] is True and (rail['cx'], rail['cy']) == (400, 372), rail
    assert abs(rail['open_cx'] - 539) <= 3 and abs(rail['open_cy'] - 357) <= 3, rail
    assert (rail['balance'], rail['buyable']) == (50, True), rail
    assert _read_moon_game(test_context, frame) == {
        'present': True, 'cx': 441, 'cy': 224, 'level': (79, 80)}


@needs_elation_tpl
def test_elation_banner_absent_readings(test_context: SrTestContext) -> None:
    """欢愉未激活帧(同局 2-2):欢愉域 present=False、其余字段 None(不在场短路)。"""
    frame = _load_ctx_frame(test_context, '后排7槽-佩佩')
    assert _read_elation_banner(test_context, frame) == {
        'present': False, 'cx': None, 'cy': None}


# ===== 阶段读数(工具面):与流程侧同口径,不做数字回退 =====

def _phase_env(monkeypatch: pytest.MonkeyPatch, tokens: list[tuple[str, int, int]]) -> None:
    """``_read_phase_round_pure`` 桩环境:识别器模块内的 ``_ocr`` / ``_area_rect`` 打桩,
    不跑识别。"""
    import types

    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr
    monkeypatch.setattr(bpr, '_ocr', lambda *_a, **_k: [
        types.SimpleNamespace(data=d, w=w, h=h) for d, w, h in tokens])
    monkeypatch.setattr(bpr, '_area_rect', lambda *_a, **_k: None)


@pytest.mark.parametrize(('tokens', 'expected'), [
    # 开商店态入场首帧:短横线漏检,两个数字记号——修前数字回退产出值域内假值 (2,2)
    ([('备战阶段', 81, 25), ('2', 17, 22), ('6', 17, 21)], None),
    ([('备战阶段', 81, 25), ('2-6', 53, 34)], (2, 6)),
    ([('备战阶段', 81, 25), ('1-3', 56, 34), ('0', 9, 6)], (1, 3)),
])
def test_read_phase_round_pure(monkeypatch: pytest.MonkeyPatch, tokens, expected) -> None:
    """``_read_phase_round_pure``:读数只认完整「X-Y」,杂散小记号不进拼接,读不到返 None
    (契约 = 该函数 docstring)。"""
    from sr_od.application.currency_war.obs.recognizers import battle_prep_recognizer as bpr
    _phase_env(monkeypatch, tokens)
    assert bpr._read_phase_round_pure(object(), None) == expected


@pytest.mark.parametrize(('screen', 'state', 'expected'), [
    ('货币战争-备战', '阶段杂散小记号-1-1', (1, 1)),          # 修前读成 1-10 → 值域外 → None
    ('货币战争-备战-开商店', '2-6入场首帧', None),            # 修前数字回退 → 假值 (2, 2)
])
def test_phase_sample_frames(test_context: SrTestContext, screen: str, state: str,
                             expected) -> None:
    """两张阶段样本帧整帧读数(契约 = ``_read_phase_round_pure`` docstring)。缺帧 skip。"""
    from sr_od.application.currency_war.obs.recognizers import battle_prep_recognizer as bpr
    if not test_context.has_screen(screen, state):
        pytest.skip(f'存档截图缺失:screens/{screen}/{state}.webp')
    assert bpr._read_phase_round_pure(test_context, test_context.load_screen(screen, state)) \
        == expected


# ===== ``read_prep_extras`` 的按键口径(识别链全打桩,只锁接线) =====

def _skeleton_env(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """``read_prep_extras`` 骨架环境:除合成确认浮层识别外,读数全部打桩成「读不到」,
    只留 ``read_equips_cached`` 为计数桩;返回它的调用记录(每次调用追加 1)。

    模板库桩成**已加载**(``ensure_equip_sift_templates`` 返回非 None),否则
    ``full_read=True`` 时也走不到 ``read_equips_cached``,「商店收起时照读」那半边测不到。
    合成确认浮层识别(``read_synthesis_overlay``,纯函数)留真:它只读帧与模板,
    画面档矩形经 ``_area_rect`` 真读,所以 ctx 要传真实的测试上下文。
    """
    import sr_od.application.currency_war.obs.cw_back_layout as back_layout
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    read_equips_calls: list[int] = []
    stubs: dict[str, object] = {
        '_ocr': lambda *_a, **_k: [],
        '_read_phase_round_pure': lambda *_a, **_k: None,
        'read_level': lambda *_a, **_k: 1,
        'read_gold': lambda *_a, **_k: 0,
        'read_streak': lambda *_a, **_k: None,
        'read_level_up_cost': lambda *_a, **_k: None,
        'read_hp_opt': lambda *_a, **_k: None,
        'read_deployed_count': lambda *_a, **_k: None,
        'read_deploy_cap': lambda *_a, **_k: None,
        'read_armory_boxes': lambda *_a, **_k: [],
        'read_front_aura_slot': lambda *_a, **_k: None,
        'read_ore_sights': lambda *_a, **_k: [],
        'read_bench_view': lambda *_a, **_k: None,
        'read_deployed_rows': lambda *_a, **_k: ([], []),
        'read_row_equipped': lambda *_a, **_k: {},
        '_read_rail_shop': lambda *_a, **_k: None,
        '_read_moon_game': lambda *_a, **_k: None,
        '_read_elation_banner': lambda *_a, **_k: None,
        'ensure_portrait_templates': lambda *_a, **_k: {},
        'ensure_equip_tm_templates': lambda *_a, **_k: {},
        'ensure_equip_sift_templates': lambda *_a, **_k: {},
        'read_equips_cached': lambda *_a, **_k: read_equips_calls.append(1) or [],
    }
    for name, stub in stubs.items():
        monkeypatch.setattr(bpr, name, stub)
    monkeypatch.setattr(back_layout, 'select_back_layout', lambda *_a, **_k: (None, ''))
    return read_equips_calls


#: 合成确认浮层读数的键集(与 game state ``synthesis_overlay`` 字段的结构一致)
_OVERLAY_KEYS: set[str] = {'ok_xy', 'cancel_xy', 'panel_rect', 'inputs', 'product'}


def test_shop_open_skips_reading_owned_equips(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """商店开着时不读右侧装备栏(用户裁定:商店开的画面不识别右侧装备)。

    同一张帧调两次 ``read_prep_extras``:``full_read=False``(开商店识别器传入)时
    ``read_equips_cached`` 未被调用、返回里没有 ``owned_equips`` 键;``full_read=True`` 时
    被调用、键在——后一半防止跳过的范围扩大到商店收起的时候。
    """
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    calls = _skeleton_env(monkeypatch)
    frame = test_context.load_screen('货币战争-备战', 'deployed_2star')

    shop_open = bpr.read_prep_extras(test_context, frame, full_read=False)
    assert calls == [] and 'owned_equips' not in shop_open

    shop_closed = bpr.read_prep_extras(test_context, frame, full_read=True)
    assert calls == [1] and 'owned_equips' in shop_closed


@pytest.mark.parametrize('full_read', [True, False], ids=['备战画面', '开商店画面'])
def test_extras_carry_moon_game_in_both_shop_states(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, full_read: bool) -> None:
    """备战读数带 ``moon_game`` 键,值原样来自幻月面板域读链;开商店画面(省略一批遮挡
    不可靠的键)也照常带这个键——口径同 ``rail_shop``:左侧面板域不进省略清单。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    reading = {'present': True, 'cx': 434, 'cy': 259, 'level': (10, 18)}
    monkeypatch.setattr(bpr, '_read_moon_game', lambda *_a, **_k: reading)

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'), full_read=full_read)
    assert data['moon_game'] == reading


@pytest.mark.parametrize('full_read', [True, False], ids=['备战画面', '开商店画面'])
def test_extras_carry_elation_banner_in_both_shop_states(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, full_read: bool) -> None:
    """备战读数带 ``elation_banner`` 键,值原样来自欢愉横幅域读链;开商店画面也照常带
    这个键——口径同 ``rail_shop``:左侧面板域不进省略清单(三条横幅都在商店态可见的左栏)。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    reading = {'present': True, 'cx': 427, 'cy': 299}
    monkeypatch.setattr(bpr, '_read_elation_banner', lambda *_a, **_k: reading)

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'), full_read=full_read)
    assert data['elation_banner'] == reading


@pytest.mark.parametrize(('screen_dir', 'state', 'is_present'), [
    ('货币战争-备战-合成确认', '合成确认浮层', True),
    ('货币战争-备战', 'deployed_2star', False),
], ids=['浮层帧', '干净帧'])
def test_extras_synthesis_overlay_matches_frame(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        screen_dir: str, state: str, is_present: bool) -> None:
    """备战读数里的合成确认浮层键(识别留真):浮层帧 = 读数结构(两件原料 + 产物预览
    + 两个按钮的点击坐标),干净帧 = None(= 无浮层);字段说明里有这个键。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    data = bpr.read_prep_extras(
        test_context, test_context.load_screen(screen_dir, state), full_read=True)

    assert 'synthesis_overlay' in bpr.PREP_EXTRAS_DOC
    reading = data['synthesis_overlay']
    if not is_present:
        assert reading is None
        return
    assert set(reading) == _OVERLAY_KEYS
    assert len(reading['inputs']) == 2 and set(reading['product']) == {'name', 'conf', 'cx', 'cy'}


def test_shop_open_extras_omit_synthesis_overlay_without_reading(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """商店开着时不识别合成确认浮层:键整项省略(不是 null),识别函数未被调用。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    calls: list[int] = []
    monkeypatch.setattr(bpr, 'read_synthesis_overlay', lambda *_a, **_k: calls.append(1))

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战-合成确认', '合成确认浮层'),
        full_read=False)
    assert calls == [] and 'synthesis_overlay' not in data


@pytest.mark.parametrize('state', ['unpaired', 'ambiguous'], ids=['配不成对', '有歧义'])
def test_unreadable_overlay_omits_key_and_warns(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture, state: str) -> None:
    """按钮候选配不成对 / 有歧义:读不出可靠的浮层框,键省略(不给 null——那等于
    告诉调用方「无浮层」),并记一条带候选明细的警告。"""
    import logging

    import sr_od.application.currency_war.obs.cw_synthesis_overlay_obs as overlay_mod
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    monkeypatch.setattr(bpr, 'read_synthesis_overlay', lambda *_a, **_k: overlay_mod.SynthesisOverlayResult(
        state=state, reading=None, ok_candidates=(), cancel_candidates=(), pairs=()))

    with caplog.at_level(logging.WARNING, logger='OneDragon'):
        data = bpr.read_prep_extras(
            test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'), full_read=True)
    assert 'synthesis_overlay' not in data
    assert len([r for r in caplog.records
                if r.levelno >= logging.WARNING and '合成确认浮层读不准' in r.getMessage()]) == 1


@pytest.mark.parametrize(('front', 'back', 'expected'), [
    # 2 星的托帕&账账:计数不看星级,「千星商会」照计
    ([(1, '托帕&账账', 2), (2, '克拉拉', 3)], [],
     {'千星商会': 1, '追击': 1, '星间旅人': 1, '反击': 1, '机心巧匠': 1}),
    # 前排空、后排有人:front_line 是 None,board 照常算、含后排单位
    ([], [(1, '托帕&账账', 3)], {'千星商会': 1, '追击': 1}),
], ids=['前后排都有人', '前排空后排有人'])
def test_extras_board_computed_from_read_rows(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        front: list, back: list, expected: dict[str, int]) -> None:
    """备战读数的 ``board`` = 用本帧读出的上阵行(前排 + 后排)算出的羁绊计数。

    行读数全部打桩,只锁接线;算法口径由 ``test_cw_bond_equips`` 锁。
    后一个参数防「拿 front_line 是不是 None 判读没读」——那样会把前排空误判成没读。
    """
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr
    from sr_od.application.currency_war.kernel.cw_game_state import Unit

    def rows(spec: list) -> list:
        return [(slot, Unit(char_id, star=star)) for slot, char_id, star in spec]

    _skeleton_env(monkeypatch)
    monkeypatch.setattr(bpr, 'read_deployed_rows', lambda *_a, **_k: (rows(front), rows(back)))

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'))
    assert data['board'] == expected


@pytest.mark.parametrize('full_read', [True, False], ids=['头像模板没加载', '商店开着'])
def test_extras_board_follows_front_line_presence(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        full_read: bool) -> None:
    """``board`` 键跟 ``front_line`` 同进退:商店开着(不读上阵行)时整键省略;
    头像模板没加载时键在、值为 None。两种形态都与同一返回里 ``front_line`` 一致。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    if full_read:
        monkeypatch.setattr(bpr, 'ensure_portrait_templates', lambda *_a, **_k: None)

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'),
        full_read=full_read)

    if full_read:
        assert data['board'] is None and data['front_line'] is None
    else:
        assert 'board' not in data and 'front_line' not in data


# ===== 真帧端到端回归(extras 全槽显式数组形态 + 武装箱分型 extras) =====
# 读链全真(OCR/SIFT/布局选档/TM 都不打桩),只锁 rows/boxes 两域的读数形态;
# 期望值 = 离线实跑 + 人工核图双确认(2026-11-28 实机帧)。

_ARMORY_E2E_FRAME = 'bench_priv_box_slot8'
_PEPE_E2E_FRAME = '后排7槽-佩佩'


def _char_tpl_dir_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    base = get_project_root() / 'assets' / 'template' / 'cw_character_avatar'
    return not base.is_dir() or not any(base.glob('*/raw.png'))


_needs_char_tpl = pytest.mark.skipif(_char_tpl_dir_missing(),
                                     reason='角色立绘模板库未归档')


def _e2e_frame(test_context: SrTestContext, name: str) -> np.ndarray:
    if not test_context.has_screen('货币战争-备战', name):
        pytest.skip(f'存档截图缺失：screens/货币战争-备战/{name}.webp')
    return test_context.load_screen('货币战争-备战', name)


@_needs_char_tpl
def test_pepe_frame_extras_full_slot_rows(test_context: SrTestContext) -> None:
    """佩佩帧(2-2,cap 7)端到端:front_line/back_line = 全槽显式数组
    (用户裁定 2026-11-28 形态;同构先例 BenchSlot)。

    - front_line 恒 4 元素:槽 1-3 = 绯英/星期日/开拓者(unit dict 带
      char_id/star/equips/uid),槽 4 空槽显式(kind='empty', unit=null);
    - back_line 7 元素(= 布局档位数):槽 1-3 = 火花/真珠/瓦尔特,
      槽 4-6 空槽显式,槽 7 = 佩佩(召唤族恒占最右格)——空槽显式后
      「佩佩在槽 7」直接可读,不再有压缩列表「第 4 位」歧义;
    - 布局未知帧语义不在本条锁域(仍整键 None,由布局域测试覆盖)。
    """
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    data = bpr.read_prep_extras(test_context, _e2e_frame(test_context, _PEPE_E2E_FRAME),
                                full_read=True)
    fl = data['front_line']
    bl = data['back_line']
    assert [e['slot'] for e in fl] == [1, 2, 3, 4]
    assert [(e['kind'], e['unit']['char_id']) for e in fl[:3]] == [
        ('unit', '绯英'), ('unit', '星期日'), ('unit', '开拓者')]
    assert fl[3]['kind'] == 'empty' and fl[3]['unit'] is None
    assert [e['slot'] for e in bl] == [1, 2, 3, 4, 5, 6, 7]
    assert [(e['kind'], e['unit']['char_id']) for e in bl[:3]] == [
        ('unit', '火花'), ('unit', '真珠'), ('unit', '瓦尔特')]
    assert all(e['kind'] == 'empty' and e['unit'] is None for e in bl[3:6])
    assert bl[6]['kind'] == 'unit' and bl[6]['unit']['char_id'] == '佩佩'


def _box_tpl_file_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    base = get_project_root() / 'assets' / 'template' / 'cw_supply'
    return not ((base / '简易武装箱.png').is_file()
                and (base / '特权武装箱.png').is_file())


@pytest.mark.skipif(_box_tpl_file_missing(), reason='武装箱模板未归档')
def test_priv_frame_armory_boxes_extras_typed(test_context: SrTestContext) -> None:
    """特权箱帧端到端:extras.armory_boxes 元素带 name 分型字段
    ({slot,name,cx,cy}),箱帧读 [slot8 特权武装箱](修复前被银灰模板
    误钉名简易武装箱;cx/cy = 槽 rect 几何中心)。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    data = bpr.read_prep_extras(test_context, _e2e_frame(test_context, _ARMORY_E2E_FRAME),
                                full_read=True)
    assert data['armory_boxes'] == [
        {'slot': 8, 'name': '特权武装箱', 'cx': 1312, 'cy': 912}]
