"""货币战争 主角光环选择画面的读法测试(文件镜像 src cw_aura_select_obs.py)。

锁的设计约定:

- 左右两卡名从「卡-左光环」「卡-右光环」读,各自逐格归一成名单(SPOT_LIGHTS)里的规范名;
  归档帧上两卡读得一字不差,归一走①段精确命中(归一结果和读数一致);
- 卡名 = 卡内文本条按 y 中心排序交 ``resolve_slot_texts`` 定名:逐条过归一门
  (``resolve_aura_name``)取首个成功者——徽章被整张识别误检出的「口」「01」这类文本
  结构上过不了门,不顶掉真卡名;都过不去、拼起来能归一才算拼名;仍不中 = 该格认不出
  (逐格结果 ``canon`` 是 ``CANDIDATE_UNKNOWN``,原文留最靠上的一条供失败诊断),
  名单照读,不再整帧作废;
- 光环卡中心 = 档 area 中心(画面物理序:左, 右);
- 预览槽拖拽源点 = 槽位档 area 中心排表(键 'front'/'back',排内从左到右),读法不加任何
  偏移;布局按后台格数选档(基线 6 / 7 / 9 档已建档;8 档等素材);
  抓点必须落在存档帧的卡片上(框整体偏出卡片 = 拖拽抓空);
- 中央主角槽:先判有没有卡(占用判定),有卡认身份(备战认角色同一条 SIFT 链);空槽读空、
  不得被认成任何角色;有卡帧认出拖进去的角色;
- 给 agent 的结果由同一份读数拼出(规范名,过不了门的槽给原样名,读不到的槽给空);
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
    CANDIDATE_UNKNOWN,
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SLOT_APPROX,
    SLOT_EXACT,
    SLOT_UNKNOWN,
)
from sr_od.application.currency_war.obs.cw_aura_select_obs import (
    AURA_SELECT_SCREEN,
    AuraSelectFrameReading,
    back_slot_count,
    read_aura_card_names,
    read_aura_card_selected,
    read_aura_card_slots,
    read_aura_select_frame,
    read_aura_selected_slot,
    read_center_slot,
    read_preview_slot_points,
    resolve_aura_name,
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
    assert [(r.canon, r.tier, r.raw) for r in reading.resolved] == [
        ('富翁的梦泡', SLOT_EXACT, '富翁的梦泡'), ('闪耀蓝星', SLOT_EXACT, '闪耀蓝星')]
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
                      'aura_selected_slot': 1, 'aura_card_selected': True,
                      'gold': 34}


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


def test_resolve_aura_name_three_tiers() -> None:
    """逐格归一的三档结果:精确命中 = exact、canon = 名单规范名;读错字过相似门 = approx;
    名单外 / 空读 = 认不出(canon 是 ``CANDIDATE_UNKNOWN``,原文回传供失败诊断)。"""
    exact = resolve_aura_name('富翁的梦泡')
    assert (exact.canon, exact.tier, exact.raw) == ('富翁的梦泡', SLOT_EXACT, '富翁的梦泡')
    assert resolve_aura_name(' 富翁的梦泡 ').tier == SLOT_EXACT
    approx = resolve_aura_name('富翁的梦')
    assert (approx.tier, approx.canon) == (SLOT_APPROX, '富翁的梦泡')
    assert approx.raw == '富翁的梦'
    unknown = resolve_aura_name('完全不存在的光环名')
    assert (unknown.canon, unknown.tier, unknown.raw) == \
        (CANDIDATE_UNKNOWN, SLOT_UNKNOWN, '完全不存在的光环名')
    empty = resolve_aura_name('')
    assert (empty.canon, empty.tier, empty.raw) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN, '')


def test_unread_slot_resolves_unknown_with_empty_raw(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """整卡没读到字(一条文本都没有):该格认不出——逐格结果 canon 是 ``CANDIDATE_UNKNOWN``、
    原文空串(与「读到了但过不了门」同判认不出,只是原文空)。"""
    import sr_od.application.currency_war.obs.cw_aura_select_obs as aura_obs

    def fake_ocr(ctx: SrTestContext, screen: MatLike, rect: Rect | None,
                 crop_first: bool = False) -> list[OcrMatchResult]:
        return []

    monkeypatch.setattr(aura_obs, '_ocr', fake_ocr)
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    assert [(s.canon, s.tier, s.raw)
            for s in read_aura_card_slots(test_context, frame)] == \
        [(CANDIDATE_UNKNOWN, SLOT_UNKNOWN, '')] * 2


def test_card_names_join_fragments_resolve_to_registry_name(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """卡名被拆成几条、逐条都过不了门、拼起来精确命中 = 拼出来的名字
    (:func:`resolve_slot_texts` 的拼名分支,主角光环现役逐条读照旧)。"""
    import sr_od.application.currency_war.obs.cw_aura_select_obs as aura_obs

    def fake_ocr(ctx: SrTestContext, screen: MatLike, rect: Rect | None,
                 crop_first: bool = False) -> list[OcrMatchResult]:
        return [OcrMatchResult(c=0.9, x=1150, y=y - 17, w=160, h=34, data=text)
                for text, y in [('富翁的', 311), ('梦泡', 433)]]

    monkeypatch.setattr(aura_obs, '_ocr', fake_ocr)
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    assert read_aura_card_names(test_context, frame) == ('富翁的梦泡', '富翁的梦泡')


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


# ---------- 取名逐个过归一门(徽章误检「口」「01」不顶掉卡名) ----------

#: 取名判别力的七帧(出处:探索报告 `.temp/tracking/currency-war/autonomous/2026-12-06-cw-scene1-agent-live/
#: 货币战争-主角光环选择-3/explore.md` §3.1 判别力预演):``(帧名, 期望左卡名, 期望右卡名)``。
#: 「01」形态帧旧逻辑取名取到徽章误检、右卡读成「01」整帧不写,逐个过门后读出真名;
#: 其余六帧是判别力对照(徽章没被误检的帧,新旧行为一致)。
_NAME_FRAMES: list[tuple[str, str, str]] = [
    ('right_badge_misread_01', '收割者', '社交大师'),
    ('left_cost_bar', '心灵激励师', '信心激励'),
    ('second_select_pair', '收割者', '毒药专家'),
    ('refresh6_pair', '收割者', '全勤底薪'),
    ('default', '富翁的梦泡', '闪耀蓝星'),
    ('both_unselected', '幸运勇者', '四维狂潮'),
    ('right_badge_misread', '共生战衣', '战技精英'),
]

#: 每帧的取名读数 ``(raw_left, raw_right)``,模块级缓存共用(识别只跑一次)。
_NAME_READINGS: dict[str, tuple[str, str]] = {}


@pytest.mark.parametrize('state, expect_left, expect_right', _NAME_FRAMES,
                         ids=[f[0] for f in _NAME_FRAMES])
def test_card_names_on_discriminator_frames(
        test_context: SrTestContext, state: str,
        expect_left: str, expect_right: str) -> None:
    """取名判别力七帧:两卡名照读、照归一——「口」「01」形态帧里徽章误检过不了归一门,
    逐个过门后顶掉它的旧逻辑红(右卡读成「01」整帧不写)、新逻辑绿(读出真名)。

    判别力依赖本机识别后端对徽章的误检形态:别的后端不误检时故障帧退化为普通读数用例,
    误检成别的过不了门的文本时用例照绿;误检恰好撞上名单里的名字才红——那是环境造成的红,
    不是代码错了。
    """
    if state not in _NAME_READINGS:
        if not test_context.has_screen(AURA_SELECT_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/{state}.webp')
        frame = test_context.load_screen(AURA_SELECT_SCREEN, state)
        _NAME_READINGS[state] = read_aura_card_names(test_context, frame)
    raw_left, raw_right = _NAME_READINGS[state]

    assert (raw_left, raw_right) == (expect_left, expect_right)
    assert (standardize_aura_name(raw_left),
            standardize_aura_name(raw_right)) == (expect_left, expect_right)


#: 桩用例的文本条 ``(文字, 中心 y)``,中心 y 按证据帧右卡各文本条从上到下:
#: 徽章「口」311、徽章「01」336、名字带 433、标签「战技」476、一句效果文字 506、
#: 代价条「敌人难度+5」705。
_EFFECT_LINE: str = '该角色获得30%伤害增幅和'


# ---------- 持有金币(右下角「持有 N」) ----------

#: 金币真帧期望 ``(帧名, 期望金币数)``:两种条位(6 格后排档在左、7/9 格档整条右移)
#: 与一、两位数都盖。每帧的期望值 = 读法裁片(读链同款裁法)人工核对过的画面数字。
_GOLD_FRAMES: list[tuple[str, int]] = [
    ('default', 34), ('both_unselected', 2), ('refresh6_pair', 6),
    ('left_cost_bar', 1), ('right_badge_misread_01', 11), ('second_select_pair', 12),
    ('back7', 86), ('back9_full', 1), ('nakexia_selected_left', 1),
]

#: 金币真帧的整帧读数,模块级缓存共用(每帧认一遍只跑一次)。
_GOLD_READINGS: dict[str, AuraSelectFrameReading] = {}


@pytest.mark.parametrize('state, expect_gold', _GOLD_FRAMES,
                         ids=[f[0] for f in _GOLD_FRAMES])
def test_gold_on_archive_frames(
        test_context: SrTestContext, state: str, expect_gold: int) -> None:
    """存档帧的持有金币读数逐张对上:金币读数走备战读金币的同一条链
    (带掩码模板找图标 → 图标本体右缘起只裁数字 → 放大识别 → 整串纯数字才采),
    本画面的图标搜索框/数字区挂在自己的画面档上;两种条位同一套区域都读得到。"""
    if state not in _GOLD_READINGS:
        if not test_context.has_screen(AURA_SELECT_SCREEN, state):
            pytest.skip(f'存档截图缺失:screens/{AURA_SELECT_SCREEN}/{state}.webp')
        frame = test_context.load_screen(AURA_SELECT_SCREEN, state)
        _GOLD_READINGS[state] = read_aura_select_frame(test_context, frame)
    assert _GOLD_READINGS[state].gold == expect_gold


def test_gold_none_when_icon_not_found(
        test_context: SrTestContext) -> None:
    """图标不在(搜索框里的图标区域涂掉,模拟被面板盖住/画面在过渡的帧)→ None:
    不换裁法补读、不补默认值,文字识别一次都不调。"""
    frame = test_context.load_screen(AURA_SELECT_SCREEN, 'back9_full')
    covered = frame.copy()
    covered[926:980, 1296:1514] = 0

    assert read_aura_select_frame(test_context, covered).gold is None


@pytest.mark.parametrize(
    'items, expected',
    [
        ([('01', 336), ('社交大师', 433), ('输出', 475), (_EFFECT_LINE, 506),
          ('敌人难度+5', 705)], '社交大师'),
        ([('口', 311), ('战技精英', 433), ('战技', 476), (_EFFECT_LINE, 506)],
         '战技精英'),
        ([('口', 311), ('战技', 476), (_EFFECT_LINE, 506)], '口'),
        ([('口', 311)], '口'),
    ],
    ids=['徽章二字误检不顶掉名字', '徽章单字不顶掉名字', '名字行没检出回退最靠上',
         '只有徽章单字回退原样'],
)
def test_card_names_take_first_gate_passing_text(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        items: list[tuple[str, int]], expected: str) -> None:
    """桩用例:卡内文本条按 y 中心升序逐个过归一门,取首个成功者当名字;
    全部过不了门时回退取最靠上的原文(供失败诊断;归一门在归一一步照样拒,整帧 fail-clean 不变)。

    徽章误检出的「口」「01」结构上过不了归一门(名单全中文无数字,2 字误读只有与 2 字名
    精确相等才过),不顶掉卡名;效果文字、标签、代价条在名字之下,轮到它们之前名字已命中。
    """
    import sr_od.application.currency_war.obs.cw_aura_select_obs as aura_obs

    def fake_ocr(ctx: SrTestContext, screen: MatLike, rect: Rect | None,
                 crop_first: bool = False) -> list[OcrMatchResult]:
        return [OcrMatchResult(c=0.9, x=1150, y=y - 17, w=160, h=34, data=text)
                for text, y in items]

    monkeypatch.setattr(aura_obs, '_ocr', fake_ocr)
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    assert read_aura_card_names(test_context, frame) == (expected, expected)
