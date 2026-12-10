"""货币战争 主角光环选择画面的读法测试(文件镜像 src cw_aura_select_obs.py)。

锁的设计约定:

- 左右两卡名从「卡-左光环」「卡-右光环」读,各自归一成名单(SPOT_LIGHTS)里的规范名;
  归档帧上两卡读得一字不差,归一走①段精确命中(归一结果和读数一致);
- 卡名 = 卡内剥空白后够最短字长(``AURA_MIN_NAME_TEXT_LEN``)的文本条里中心点最靠上的一条:
  单字文本(徽章被误读成「口」)结构上过不了归一门,取名时排除、不顶掉卡名;
- 名字对不上名单、读空 = 该槽归一失败(''),调用方据此判整帧观察失败;
- 光环卡中心 = 档 area 中心(画面物理序:左, 右);
- 预览槽拖拽源点 = 槽位档 area 中心排表(键 'front'/'back',排内从左到右),读法不加任何
  偏移;布局按后台格数选档(基线 6 / 7 / 9 档已建档;8 档等素材);
  抓点必须落在存档帧的卡片上(框整体偏出卡片 = 拖拽抓空);
- 中央主角槽:先判有没有卡(占用判定),有卡认身份(备战认角色同一条 SIFT 链);空槽读空、
  不得被认成任何角色;有卡帧认出拖进去的角色;
- 给 agent 的结果由同一份读数拼出(纠不回的槽给画面上的原样名);
- 选中态两个读数:哪张卡被选中看光束读区的亮像素占比(这一版只认得出左卡);有没有卡被
  选中看横幅文字(含「光环」= 还没选);八张存档帧逐张对上。

真帧上的文字识别只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import numpy as np
import pytest

from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.obs.cw_aura_select_obs import (
    AURA_SELECT_SCREEN,
    AuraSelectFrameReading,
    back_slot_count,
    read_aura_card_names,
    read_aura_card_selected,
    read_aura_select_frame,
    read_aura_selected_slot,
    read_center_slot,
    read_preview_slot_points,
    standardize_aura_name,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_aura_select_observer import (
    aura_select_extras_of,
)
from sr_od.context.frame_source import offline_frame

if TYPE_CHECKING:
    from cv2.typing import MatLike
    from test.conftest import SrTestContext

    from one_dragon.base.geometry.rectangle import Rect

_READING: AuraSelectFrameReading | None = None


def _require_reading(test_context: SrTestContext) -> AuraSelectFrameReading:
    """加载光环屏存档图、认一遍;读数模块级缓存共用;缺图 skip。"""
    global _READING
    if _READING is not None:
        return _READING
    if not test_context.has_screen(AURA_SELECT_SCREEN, 'default'):
        pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/default.webp')
    _READING = read_aura_select_frame(
        test_context, test_context.load_screen(AURA_SELECT_SCREEN, 'default'))
    return _READING


def test_archive_frame_reads_names_centers_and_points_from_one_reading(
        test_context: SrTestContext) -> None:
    """归档帧(富翁的梦泡/闪耀蓝星双卡,中央槽有卡):两卡名读出来且归一就是原样(读得一字不差,精确命中);
    光环卡中心 = 档 area 中心(左, 右);拖拽源点 = 槽位档排表;中央槽有卡且认出身份。
    给 agent 的结果由同一份读数拼出;测试上下文没有对局,后排那一排是空值。"""
    reading = _require_reading(test_context)

    assert reading.raw_left == '富翁的梦泡' and reading.aura_left == '富翁的梦泡'
    assert reading.raw_right == '闪耀蓝星' and reading.aura_right == '闪耀蓝星'
    assert reading.aura_centers == [(420, 485), (1500, 492)]
    assert reading.preview_points == read_preview_slot_points(test_context)
    assert reading.center_occupied is True and reading.center_char is not None
    extras = aura_select_extras_of(reading)
    expected_slot_points = {
        'front': [{'slot': s, 'cx': pt[0], 'cy': pt[1]}
                  for s, pt in enumerate(reading.preview_points['front'], 1)],
        'back': None,   # 没有对局上下文时后排那一排是空值(back_count_known 假)
    }
    assert extras == {'aura_left': '富翁的梦泡', 'aura_right': '闪耀蓝星',
                      'protagonist': reading.center_char,
                      'slot_points': expected_slot_points,
                      'aura_selected_slot': 1, 'aura_card_selected': True}


_CENTER_READINGS: dict[str, tuple[bool | None, str | None] | None] = {}


def _center_reading(test_context: SrTestContext, state: str) -> tuple[bool | None, str | None]:
    """在光环屏某张存档图上读中央槽(模块级缓存共用,识别只跑一次);缺图 skip。"""
    if state not in _CENTER_READINGS:
        if not test_context.has_screen(AURA_SELECT_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/{state}.webp')
        frame = test_context.load_screen(AURA_SELECT_SCREEN, state)
        _CENTER_READINGS[state] = read_center_slot(test_context, frame)
    return _CENTER_READINGS[state]


def test_center_slot_identifies_dropped_character(
        test_context: SrTestContext) -> None:
    """中央槽有卡:实机帧认出槽里的角色——走备战认角色的同一条 SIFT 链,只认身份。
    两张实机帧槽里是不同的人(op 按 (front,1) 拖的那刻夏;手动从后排拖的长夜月),
    各认各的;认出来的人与预览区对应槽位的人一致。"""
    assert _center_reading(test_context, 'nakexia_selected_left') == (True, '那刻夏')
    assert _center_reading(test_context, 'back9_swap_slot1') == (True, '长夜月')


def test_center_slot_empty_frame_reads_empty(
        test_context: SrTestContext) -> None:
    """中央槽空(拖之前的帧):占用 False、角色 None——空槽不得被认成任何角色。
    ``default`` 存档帧槽里有人(不是空槽),占用 True 且认得出身份。"""
    assert _center_reading(test_context, 'back9_full') == (False, None)
    occupied, char = _center_reading(test_context, 'default')
    assert occupied is True and char is not None


def test_standardize_two_stage_conversion() -> None:
    """归一两段转换:名单里的名字原样通过;形变归一(空白剥离)后精确命中;读错一个字走相似门
    (命中或拒判,禁野值);名单外的名字、空读都是失败 '',不猜。"""
    assert standardize_aura_name('富翁的梦泡') == '富翁的梦泡'
    assert standardize_aura_name('闪耀蓝星') == '闪耀蓝星'
    assert standardize_aura_name(' 富翁的梦泡 ') == '富翁的梦泡'
    # 单字缺损,4 字名 3/4 = 0.75 过阈
    assert standardize_aura_name('富翁的梦') in ('富翁的梦泡', '')
    assert standardize_aura_name('完全不存在的光环名') == ''
    assert standardize_aura_name('') == ''


def test_preview_slot_points_equal_slot_rect_centers(
        test_context: SrTestContext) -> None:
    """拖拽源点排表 = 槽位档矩形的中心,读法不加任何偏移:前排 4 点、后排 6 点
    (基线布局),每点就是存档帧上那张卡的中心;排内从左到右。"""
    assert read_preview_slot_points(test_context) == {
        'front': [(806, 621), (908, 621), (1011, 621), (1114, 621)],
        'back': [(712, 760), (812, 760), (910, 760), (1009, 760), (1108, 760),
                 (1207, 760)],
    }


def test_slot_points_follow_back_layout_and_unarchived_fails(
        test_context: SrTestContext) -> None:
    """后台格数选布局档:无对局上下文 = 6 基线(game state back_layout 开局
    种子同值),读「后排-N」;格数 8 选「后排8槽-」前缀,该档没建档 = 读出
    None,不回退 6 格基线(错档坐标骑真实槽边界,备战基线骑界事故同款)。"""
    assert back_slot_count(test_context) == 6
    assert read_preview_slot_points(test_context, 8) is None


def test_back_slot_count_takes_match_state_only_on_live_frame(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """挂上一局、把它的后排格数写成 8:实时帧下 ``back_slot_count`` 取 8;
    传图片路径读的历史图不看对局状态,还是 6 基线(旧图不属于正在跑的那一局)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    match.gs.observe(match.gs.back_layout, 8,
                     sig=ChannelSig(family='obs', actor='test', mode='read'))

    assert back_slot_count(test_context) == 8
    with offline_frame():
        assert back_slot_count(test_context) == 6


def test_seven_slot_layout_points_land_in_cards(
        test_context: SrTestContext) -> None:
    """后台 7 格档(存档帧 back7):选「后排7槽-」前缀出 7 点,每点 = 该格矩形中心
    (卡片中部);前排仍是 4 点且与 6 档同位(前排布局不随后台格数变)。"""
    if not test_context.has_screen(AURA_SELECT_SCREEN, 'back7'):
        pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/back7.webp')
    pts = read_preview_slot_points(test_context, 7)
    assert pts is not None
    assert pts['front'] == [(806, 621), (908, 621), (1011, 621), (1114, 621)]
    assert pts['back'] == [(664, 760), (762, 760), (860, 760), (960, 760),
                           (1059, 760), (1157, 760), (1256, 760)]


def test_nine_slot_layout_points_land_in_cards(
        test_context: SrTestContext) -> None:
    """后台 9 格档(满员帧 back9_full):选「后排9槽-」前缀出 9 点,每点 = 该格矩形中心
    (卡片中部);前排仍是 4 点且与 6 档同位(前排布局不随后台格数变)。"""
    if not test_context.has_screen(AURA_SELECT_SCREEN, 'back9_full'):
        pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/back9_full.webp')
    pts = read_preview_slot_points(test_context, 9)
    assert pts is not None
    assert pts['front'] == [(806, 621), (908, 621), (1011, 621), (1114, 621)]
    assert pts['back'] == [(565, 760), (664, 760), (762, 760), (860, 760), (960, 760),
                           (1059, 760), (1157, 760), (1256, 760), (1354, 760)]


def _card_span_at(frame, x: int, y: int) -> tuple[int, int]:
    """存档帧上 ``y`` 行附近、含 ``x`` 列的那一段非舞台背景的左右缘。

    舞台背景是卡间的紫色空隙(蓝通道高、蓝红差大、上下均匀);卡片和空槽
    的底色都不是它。返回 (左缘 x, 右缘 x)。"""
    band = frame[y - 10:y + 10, :].astype(np.float32)
    r, g, b = (band[:, :, k].mean(axis=0) for k in range(3))
    is_gap = (b > 132) & ((b - r) > 70) & (band.std(axis=0).mean(axis=1) < 10)
    left = x
    while left > 0 and not is_gap[left - 1]:
        left -= 1
    right = x
    while right < len(is_gap) - 1 and not is_gap[right + 1]:
        right += 1
    return left, right


@pytest.mark.parametrize('state, back_count', [('default', 6), ('back7', 7)])
def test_grab_points_land_on_cards(
        test_context: SrTestContext, state: str, back_count: int) -> None:
    """抓点必须落在卡片上:存档帧上每个抓点所在的那段非背景有卡片那么宽,
    且抓点离左右两缘都留着余量(框整体偏出卡片 = 拖拽抓空)。"""
    if not test_context.has_screen(AURA_SELECT_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/{state}.webp')
    frame = test_context.load_screen(AURA_SELECT_SCREEN, state)
    pts = read_preview_slot_points(test_context, back_count)
    assert pts is not None
    for row, points in pts.items():
        for slot, (cx, cy) in enumerate(points, 1):
            left, right = _card_span_at(frame, cx, cy)
            assert right - left + 1 >= 60, \
                f'{state} {row} 槽 {slot}: 抓点 ({cx}, {cy}) 不在卡片上(非背景段只有 {left}..{right})'
            assert cx - left >= 30 and right - cx >= 30, \
                (f'{state} {row} 槽 {slot}: 抓点 ({cx}, {cy}) 偏离卡片中心'
                 f'(卡片 {left}..{right},左余 {cx - left} 右余 {right - cx})')


#: 八张存档帧的选中态期望 ``(帧名, 被选中的卡位, 有没有卡被选中)``:光束读区只认得出左卡,
#: 三张左卡选中的帧给 1;横幅含「光环」的五帧 False(主角、光环都没选,或缺其一),
#: 主角还没选而光环已选的一帧与横幅消失的两帧 True。
_SELECTION_FRAMES = [
    ('back7', None, False), ('back9_full', None, False),
    ('back9_slot9_picked', None, False), ('back9_swap_slot1', None, False),
    ('both_unselected', None, False), ('default', 1, True),
    ('left_selected_slot_empty', 1, True), ('nakexia_selected_left', 1, True),
]


@pytest.mark.parametrize('state, selected_slot, card_selected', _SELECTION_FRAMES)
def test_selection_readings_on_archive_frames(
        test_context: SrTestContext, state: str, selected_slot: int | None,
        card_selected: bool) -> None:
    """选中态两个读数在八张存档帧上逐张对上:被选中的卡位只有左卡选中的帧给 1
    (光束读区亮像素占比:未选中不到 0.01、选中 0.86 以上);有没有卡被选中看横幅——
    含「光环」是 False,读出了别的字或者整条消失(文字读成空)是 True。"""
    if not test_context.has_screen(AURA_SELECT_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/{state}.webp')
    frame = test_context.load_screen(AURA_SELECT_SCREEN, state)

    assert read_aura_selected_slot(test_context, frame) == selected_slot
    assert read_aura_card_selected(test_context, frame) is card_selected


# ---------- 取名排除过不了归一门的短文本(徽章误读成单字时不顶掉卡名) ----------

#: 故障样本帧(2123:右卡徽章被识别后端误读成单字「口」)的整帧读数,模块级缓存共用(识别只跑一次)。
_BADGE_MISREAD_READING: AuraSelectFrameReading | None = None


def _require_badge_misread_reading(
        test_context: SrTestContext) -> AuraSelectFrameReading:
    """加载故障样本帧、认一遍;读数模块级缓存共用;缺图 skip。"""
    global _BADGE_MISREAD_READING
    if _BADGE_MISREAD_READING is not None:
        return _BADGE_MISREAD_READING
    if not test_context.has_screen(AURA_SELECT_SCREEN, 'right_badge_misread'):
        pytest.skip(
            f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/right_badge_misread.webp')
    _BADGE_MISREAD_READING = read_aura_select_frame(
        test_context,
        test_context.load_screen(AURA_SELECT_SCREEN, 'right_badge_misread'))
    return _BADGE_MISREAD_READING


def test_badge_misread_frame_still_reads_names(
        test_context: SrTestContext) -> None:
    """故障样本帧:右卡顶部徽章被误读成单字「口」,取名排除单字后两卡名照读、照归一(修前右卡读成「口」、整帧作废)。

    判别力依赖本机识别后端把徽章读成单字:别的后端不误读时本用例退化为普通读数用例;
    读成 2 字以上时会变红——那是环境造成的红,不是代码错了,不为此加跳过逻辑。
    """
    reading = _require_badge_misread_reading(test_context)
    assert reading.raw_left == '共生战衣' and reading.aura_left == '共生战衣'
    assert reading.raw_right == '战技精英' and reading.aura_right == '战技精英'


#: 桩用例的文本条 ``(文字, 中心 y)``,中心 y 按证据帧 2123 右卡各文本条从上到下:
#: 徽章「口」311、名字带 433、标签「战技」476、一句效果文字 506。
_EFFECT_LINE: str = '该角色获得30%伤害增幅和'


@pytest.mark.parametrize(
    'items, expected',
    [
        ([('口', 311), ('战技精英', 433), ('战技', 476), (_EFFECT_LINE, 506)],
         '战技精英'),
        ([('口', 311), ('战技', 476), (_EFFECT_LINE, 506)], '战技'),
        ([('口', 311)], ''),
    ],
    ids=['徽章单字不顶掉名字', '名字行没检出', '只有徽章单字'],
)
def test_card_names_skip_texts_below_min_len(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        items: list[tuple[str, int]], expected: str) -> None:
    """桩用例:取名排除剥空白后不足最短字长(=2)的文本条,取剩下文本条里中心点最靠上的一条。

    徽章被误读成单字「口」时它结构上过不了归一门(名单最短名 2 字 × 相似阈值 0.75),
    排除后不顶掉名字;效果文字等更长文本在名字之下,最靠上的仍是名字。
    """
    import sr_od.application.currency_war.obs.cw_aura_select_obs as aura_obs

    def fake_ocr(ctx: SrTestContext, screen: MatLike, rect: Rect | None,
                 crop_first: bool = False) -> list[OcrMatchResult]:
        return [OcrMatchResult(c=0.9, x=1150, y=y - 17, w=160, h=34, data=text)
                for text, y in items]

    monkeypatch.setattr(aura_obs, '_ocr', fake_ocr)
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    assert read_aura_card_names(test_context, frame) == (expected, expected)
