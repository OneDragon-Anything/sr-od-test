"""cw_obs_core 测试:is_prep_like_frame 帧态门的合成确认浮层段、画面名名单参数,
+ lcs_resolve_strict 读到的名字比归到的名单名长时的判法,
+ 未知格的过门(prep_frame_block_reason)与人数证据(false_candidates_by_count),
+ 候选名单逐格归一的基础件(SlotResolve / resolve_slot_texts / place_by_area /
demote_duplicate_slots)。

is_prep_like_frame 的画面名名单(``prep_names`` / ``shop_names``):缺省名单只收普通
备战与开商店两个画面名,缺省调用的结果逐类帧锁住、不随加参变化;传备战家族名单
(``PREP_FAMILY_SCREENS``)时,家族画面都算备战、合成确认浮层那一段对家族画面都查。
真帧用例一条只读一张帧,两次调用共用同一帧的全图 OCR 缓存。
"""

from __future__ import annotations

import types
from collections import OrderedDict

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.base.screen import screen_utils
from sr_od.application.currency_war.kernel import cw_obs_core
from sr_od.application.currency_war.kernel.cw_game_state import CANDIDATE_UNKNOWN
from sr_od.application.currency_war.kernel.cw_obs_core import (
    PREP_FAMILY_SCREENS,
    SLOT_APPROX,
    SLOT_EXACT,
    SLOT_UNKNOWN,
    SlotResolve,
    candidates_over_deploy_count,
    demote_duplicate_slots,
    false_candidates_by_count,
    is_prep_like_frame,
    lcs_resolve_strict,
    place_by_area,
    prep_frame_block_reason,
    resolve_slot_texts,
)
from sr_od.application.currency_war.obs import cw_synthesis_overlay_obs as overlay_mod

# ===== is_prep_like_frame 帧态门:合成确认浮层段 =====

#: 实机浮层帧(浮层的最高档):✓ 按钮的位置高出旧画面档固定搜索框的上沿,两段式判定
#: 得到的屏名是「货币战争-备战」——本用例判否只能来自浮层这一段。
_OVERLAY_FRAME: tuple[str, str] = ('货币战争-备战', 'rail_badge_absent_r2')
#: 商店面板展开帧(两段式判定的屏名 = 「货币战争-备战-开商店」)。
_SHOP_OPEN_FRAME: tuple[str, str] = ('货币战争-备战-开商店', 'shop_open')


def test_overlay_frame_is_not_prep_like(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """浮层帧判非备战帧:屏名认成备战、合成确认浮层在场 → False。

    浮层在场的帧装备栏读数已知失真,不该当备战帧放行(读数链里的留证采集会跳过它)。同一帧再判
    一次(一帧内多个调用方各调一次)结果相同,识别只算一次——按帧缓存。"""
    if not test_context.has_screen(*_OVERLAY_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_OVERLAY_FRAME[0]}/{_OVERLAY_FRAME[1]}.webp')
    frame = test_context.load_screen(*_OVERLAY_FRAME)
    # 「识别只算一次」要数识别次数,前提是这一帧此前没被别的用例放进过按帧缓存
    # (缓存是模块级的)。换成本用例自己的空缓存:用例之间互不依赖,也不把这一帧
    # 留给后面的用例。
    monkeypatch.setattr(cw_obs_core, '_SYNTHESIS_OVERLAY_CACHE', OrderedDict())
    real_read = overlay_mod.read_synthesis_overlay_of
    reads: list[int] = []

    def _counting_read(ctx, screen):
        reads.append(1)
        return real_read(ctx, screen)

    monkeypatch.setattr(overlay_mod, 'read_synthesis_overlay_of', _counting_read)

    assert is_prep_like_frame(test_context, frame) is False, \
        '合成确认浮层在场的帧应判非备战帧'
    assert is_prep_like_frame(test_context, frame) is False, \
        '同一帧再判一次结果应相同'
    assert len(reads) == 1, f'同一帧的浮层识别应只算一次,实际算了 {len(reads)} 次'


def test_shop_open_frame_skips_overlay_check_and_stays_prep_like(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """屏名是开商店的帧不识别浮层、仍判备战帧。

    商店开着的画面不读右侧装备(用户口径):识别函数换成触碰即炸的桩,被调用就红;
    判定结果仍是备战帧——留证采集在这种帧上照常可跑。"""
    if not test_context.has_screen(*_SHOP_OPEN_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_SHOP_OPEN_FRAME[0]}/{_SHOP_OPEN_FRAME[1]}.webp')
    frame = test_context.load_screen(*_SHOP_OPEN_FRAME)

    def _must_not_read(ctx, screen):
        raise AssertionError('商店开着的帧不应识别合成确认浮层(不读右侧装备)')

    monkeypatch.setattr(overlay_mod, 'read_synthesis_overlay_of', _must_not_read)

    assert is_prep_like_frame(test_context, frame) is True, \
        '开商店帧不识别浮层,应照现有两段式判定为备战帧'


# ===== is_prep_like_frame 的画面名名单:缺省名单不变、备战家族名单 =====

#: (归档帧, 缺省名单下的结果, 备战家族名单下的结果)。缺省名单下的期望值 = 判据只收
#: 普通备战与开商店两个画面名时的结果——现役调用方用的就是缺省名单,加名单参数不改它。
#: 选择主角形态没有干净的归档帧,不在表里;浮层开着的那张帧认出来的画面正是选择主角。
_NAME_LIST_FRAMES: list[tuple[tuple[str, str], bool, bool]] = [
    (('货币战争-备战', 'deployed_p1r9'), True, True),            # 干净的普通备战帧
    (('货币战争-备战-开商店', 'shop_open'), True, False),         # 开商店帧:家族名单不收它
    (('货币战争-备战-免战', '跳过态'), False, True),              # 免战帧
    (('货币战争-备战-茶歇预告', '茶歇预告态'), False, True),       # 茶歇预告帧
    (('货币战争-备战-角色详情', 'char_detail_equipped'), False, False),  # 上层画面在场
    (('货币战争-备战-合成确认', '合成确认浮层'), False, False),    # 浮层在场
]
_NAME_LIST_IDS: list[str] = [
    '干净备战', '开商店', '免战', '茶歇预告', '上层画面在场', '浮层在场']


@pytest.mark.parametrize(('frame', 'default_result', 'family_result'),
                         _NAME_LIST_FRAMES, ids=_NAME_LIST_IDS)
def test_is_prep_like_frame_follows_name_lists(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        frame: tuple[str, str], default_result: bool, family_result: bool) -> None:
    """同一张帧两次判定:缺省名单的结果逐类帧不变;传备战家族名单时家族画面都算备战。

    期望表现(干净备战帧的判据):免战帧在缺省名单下不算备战帧(第二段名单里没有它),
    传家族名单才算;上层画面在场、合成确认浮层在场的帧两种名单下都不算。"""
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    image = test_context.load_screen(*frame)
    # 浮层识别按帧缓存,缓存是模块级的:换成本用例自己的空缓存,不依赖别的用例、不留给后面的用例。
    monkeypatch.setattr(cw_obs_core, '_SYNTHESIS_OVERLAY_CACHE', OrderedDict())

    assert is_prep_like_frame(test_context, image) is default_result
    assert is_prep_like_frame(
        test_context, image, prep_names=PREP_FAMILY_SCREENS, shop_names=()) is family_result


@pytest.mark.parametrize('frame', [
    ('货币战争-备战-免战', '跳过态'),
    ('货币战争-备战-茶歇预告', '茶歇预告态'),
], ids=['免战', '茶歇预告'])
def test_overlay_check_covers_every_family_screen(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        frame: tuple[str, str]) -> None:
    """合成确认浮层那一段对备战家族的每个画面都查:浮层在场的免战 / 茶歇预告帧 → False。

    查浮层的条件是「画面名在 prep_names 里」。只认普通备战一个名字的话,这两个画面会被
    直接放行,而观察器在这两个画面上也写状态。归档帧造不出「这两个画面 + 浮层在场」的图,
    浮层识别换成计数桩:缺省名单下这一帧在第二段就判否、不查浮层;家族名单下查一次。"""
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    image = test_context.load_screen(*frame)
    monkeypatch.setattr(cw_obs_core, '_SYNTHESIS_OVERLAY_CACHE', OrderedDict())
    reads: list[int] = []

    def _overlay_present(ctx, screen):  # noqa: ANN001
        reads.append(1)
        return types.SimpleNamespace(state=overlay_mod.STATE_PRESENT)

    monkeypatch.setattr(overlay_mod, 'read_synthesis_overlay_of', _overlay_present)

    assert is_prep_like_frame(test_context, image) is False
    assert reads == [], '缺省名单不含这张画面,第二段就该判否,不查浮层'
    assert is_prep_like_frame(
        test_context, image, prep_names=PREP_FAMILY_SCREENS, shop_names=()) is False
    assert reads == [1], '家族名单含这张画面,应查一次浮层'


# ===== 名字归一的最长公共子序列匹配 =====

def test_lcs_resolve_strict_refuses_reading_longer_than_a_name_with_a_longer_kin() -> None:
    """读到的比归到的名单名长、名单里还有更长的名字把它整个包含在内:分不清,不归。

    期望表现(观察标准化门第二段):分数按名单名长度算,读数多出来的字不扣分;
    「特战资金」和「特战资金+」都在名单时,「特战资金口」(加号读错)对「特战资金」是满分。
    多出来的那个字分不清是噪声还是更长那个名字的一部分,必须转换失败——不然带加号的
    策略会被悄悄记成不带加号的那个。名单里没有更长的名字包含它时,多一个噪声字照常归回
    (读对了的名字走第一段的精确匹配,不进这个函数)。"""
    family = ['特战资金', '特战资金+']

    assert lcs_resolve_strict('特战资金口', family, threshold=0.75, ambiguity_margin=0.15) == ''
    assert lcs_resolve_strict('特战资金口', ['特战资金'], threshold=0.75, ambiguity_margin=0.15) == '特战资金'


# ===== 角色名形近兜底(canonical_char_name 第三段) =====

def test_canonical_char_name_similar_fallback() -> None:
    """形近兜底:等长单字替换误读归位,其余形态维持 None 不猜。

    锁的设计约定(契约正文 = ``_similar_char_name`` docstring):
    - 「交光」(OCR 把「爻光」误读)等长差一字 → 归位规范名「爻光」;
    - 名字带里的非名字文本不误收:「开拓银轨」距「开拓者」相似分恰 0.5,
      等长过滤挡住(长度不等),阵营名/改写卡名维持 None;
    - 名单内并列歧义不猜:「白玉」距「白厄」「白露」同为单字之差,分并列 → None;
    - 精确命中与分隔号变体路径不变,不走兜底;单字截断(长度外)不归。
    """
    assert cw_obs_core.canonical_char_name('交光') == '爻光'
    assert cw_obs_core.canonical_char_name('开拓银轨') is None
    assert cw_obs_core.canonical_char_name('黄金大饭店') is None
    assert cw_obs_core.canonical_char_name('粉丝礼物') is None
    assert cw_obs_core.canonical_char_name('白玉') is None
    assert cw_obs_core.canonical_char_name('白露') == '白露'
    assert cw_obs_core.canonical_char_name('丹恒•饮月') == '丹恒·饮月'
    assert cw_obs_core.canonical_char_name('光') is None


# ===== 未知格:过门与人数证据 =====


#: (归档帧, 过门的结果)。浮层那一张两段式认出来的屏名是普通备战,结果只能来自浮层这一段。
_BLOCK_REASON_FRAMES: list[tuple[tuple[str, str], str | None]] = [
    (('货币战争-备战-角色详情', 'char_detail_equipped'), 'upper:货币战争-备战-角色详情'),
    (('货币战争-备战', 'rail_badge_absent_r2'), 'synthesis_overlay'),
    (('货币战争-备战', 'deployed_p1r9'), None),
]
_BLOCK_REASON_IDS: list[str] = ['上层画面在场', '合成确认浮层在场', '都不在']


@pytest.mark.parametrize(('frame', 'expected'), _BLOCK_REASON_FRAMES,
                         ids=_BLOCK_REASON_IDS)
def test_prep_frame_block_reason(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        frame: tuple[str, str], expected: str | None) -> None:
    """过门:有上层画面盖着 → 'upper:<画面名>';合成确认浮层在场 → 'synthesis_overlay';都不在 → None。

    期望表现:被挡的帧上备战席和上阵两排不判未知、不写观察,门要认得出这两种帧;
    干净的备战帧不挡。浮层识别按帧缓存,换成本用例自己的空缓存。"""
    if not test_context.has_screen(*frame):
        pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')
    image = test_context.load_screen(*frame)
    monkeypatch.setattr(cw_obs_core, '_SYNTHESIS_OVERLAY_CACHE', OrderedDict())

    assert prep_frame_block_reason(test_context, image) == expected


def test_prep_frame_block_reason_raises_on_recognition_error(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """识别异常向上抛:门自己不吞异常,调用方按「不挡」处理并留告警。

    期望表现:挡住写入会让备战席一直停在上一次的值上,比写错一帧更糟;所以门的
    异常不能悄悄变成「挡住」。"""

    def _recognition_error(*args: object, **kwargs: object) -> None:
        raise RuntimeError('识别异常')

    monkeypatch.setattr(screen_utils, 'get_match_screen_name', _recognition_error)

    with pytest.raises(RuntimeError, match='识别异常'):
        prep_frame_block_reason(test_context,
                                np.zeros((2, 2, 3), dtype=np.uint8))


@pytest.mark.parametrize(('overlay_state', 'expected'), [
    (overlay_mod.STATE_ABSENT, None),
    (overlay_mod.STATE_PRESENT, 'synthesis_overlay'),
    (overlay_mod.STATE_AMBIGUOUS, 'synthesis_overlay'),
], ids=['不在场', '在场', '有歧义'])
def test_prep_frame_block_reason_uses_overlay_state_from_caller(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        overlay_state: str, expected: str | None) -> None:
    """调用方已经读到浮层状态时,门直接拿它判,自己不再识别(同一帧识别两遍,主线程每帧多花约 100 毫秒)。
    不是「不在场」的状态都算浮层在场;没传状态才自己识别。

    期望表现:帧用浮层真在场的那一张,传「不在场」也照传的算 → None,识别函数一次都没被调。"""
    if not test_context.has_screen(*_OVERLAY_FRAME):
        pytest.skip(f'存档截图缺失:screens/{_OVERLAY_FRAME[0]}/{_OVERLAY_FRAME[1]}.webp')
    image = test_context.load_screen(*_OVERLAY_FRAME)
    reads: list[int] = []

    def _counting_read(ctx, screen):  # noqa: ANN001
        reads.append(1)
        return overlay_mod.read_synthesis_overlay_of(ctx, screen)

    monkeypatch.setattr(overlay_mod, 'read_synthesis_overlay_of', _counting_read)

    assert prep_frame_block_reason(test_context, image, overlay_state=overlay_state) == expected
    assert reads == [], f'调用方传了浮层状态,门不该自己识别,实际识别了 {len(reads)} 次'


@pytest.mark.parametrize(('recognized_size', 'candidate_count', 'paddle_x', 'expected'), [
    (6, 1, 6, True),        # 相等:场上没有留给未知的位置
    (5, 1, 6, False),       # 已认出规模小于画面数:分不清
    (5, 1, None, False),    # 画面数没读到
    (6, 0, 6, False),       # 没有候选格:没有可推翻的东西
], ids=['相等', '已认出规模小于画面数', '画面数没读到', '没有候选格'])
def test_false_candidates_by_count(
        recognized_size: int, candidate_count: int,
        paddle_x: int | None, expected: bool) -> None:
    """人数证据:画面上的上阵规模等于已认出角色的规模合计 → 候选格全是被占用判断骗的(真);
    已认出规模小于画面数(分不清,照写未知)或画面数没读到 → 假。"""
    assert false_candidates_by_count(recognized_size, candidate_count, paddle_x) is expected


@pytest.mark.parametrize(('recognized_size', 'candidate_count', 'paddle_x', 'expected'), [
    (7, 3, 8, True),        # 认出+候选超过画面上阵人数:候选比留给未知的位置多
    (5, 1, 6, False),       # 恰相等:上一问(候选全假)管辖,本问互斥让路
    (7, 3, None, False),    # 画面上阵人数没读到:这道证据不启用
    (6, 0, 6, False),       # 没有候选格:没有要拦的东西
], ids=['认出加候选超过画面人数', '恰相等由上一问管辖', '画面人数没读到', '没有候选格'])
def test_candidates_over_deploy_count(
        recognized_size: int, candidate_count: int,
        paddle_x: int | None, expected: bool) -> None:
    """人数超额:认出的加候选的人数超过画面上阵人数(候选比留给未知的位置多)→ 真,
    上阵两排本帧不采;恰相等(归严格相等那一问管)或画面人数没读到(这道证据不启用)→ 假。"""
    assert candidates_over_deploy_count(
        recognized_size, candidate_count, paddle_x) is expected


# ===== 画面档区域取矩形 =====

def test_area_rect_missing_screen_or_area_is_none(test_context: SrTestContext) -> None:
    """画面没建档、画面在但区域没建档:都返回 None(调用方按缺失显式处理),不抛异常。
    画面加载器对找不到的画面是直接抛异常的,取矩形的函数把它收成 None。"""
    assert cw_obs_core._area_rect(test_context, '按钮-出战', '货币战争-备战') is not None
    assert cw_obs_core._area_rect(test_context, '没有这个区域', '货币战争-备战') is None
    assert cw_obs_core._area_rect(test_context, '按钮-出战', '货币战争-没有这个画面') is None


# ===== 候选名单逐格归一的基础件 =====

def _resolve_exact(text: str) -> SlotResolve:
    """测试用的单条归一:恰好是名单名(a/b/c,或整条传来的「连击邀请」)算精确命中,其余一律认不出。"""
    if text in ('a', 'b', 'c', '连击邀请'):
        return SlotResolve(canon=text, tier=SLOT_EXACT, raw=text)
    return SlotResolve(canon=CANDIDATE_UNKNOWN, tier=SLOT_UNKNOWN, raw=text)


def test_resolve_slot_texts_takes_first_passing_then_joined() -> None:
    """一个卡位分到几条文字:逐条归一取第一条过得去的;都过不去而拼起来过得去才算拼名;
    仍不中认不出、原文留最靠上的一条;一条文字都没有 = 认不出、原文空串。"""
    r = resolve_slot_texts(['zzz', 'b'], _resolve_exact)
    assert (r.canon, r.tier, r.raw) == ('b', SLOT_EXACT, 'b')

    joined = resolve_slot_texts(['连击', '邀请'], _resolve_exact)
    assert (joined.canon, joined.tier, joined.raw) == ('连击邀请', SLOT_EXACT, '连击邀请')

    failed = resolve_slot_texts(['zzz', 'yyy'], _resolve_exact)
    assert (failed.canon, failed.tier, failed.raw) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN, 'zzz')

    empty = resolve_slot_texts([], _resolve_exact)
    assert (empty.canon, empty.tier, empty.raw) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN, '')


def test_place_by_area_assigns_each_text_to_nearest_slot() -> None:
    """按卡区对位:每条文字归中心 x 离它最近的卡位,同卡位保持读入顺序;没分到文字的卡位
    就是整格没读到字(空表);返回与卡区同长同序。"""
    placed = place_by_area([('b1', 955), ('a1', 430), ('b2', 970)],
                           [438, 960, 1480])
    assert placed == [[('a1', 430)], [('b1', 955), ('b2', 970)], []]


def test_demote_duplicate_slots_demotes_approx_first() -> None:
    """同名冲突:相似命中的格先降成认不出,精确命中的留一格(原文保留在降级的格上)。"""
    resolved = [SlotResolve(canon='a', tier=SLOT_EXACT, raw='a'),
                SlotResolve(canon='a', tier=SLOT_APPROX, raw='A')]
    out = demote_duplicate_slots(resolved)
    assert (out[0].canon, out[0].tier, out[0].raw) == ('a', SLOT_EXACT, 'a')
    assert (out[1].canon, out[1].tier, out[1].raw) == (CANDIDATE_UNKNOWN, SLOT_UNKNOWN, 'A')


def test_demote_duplicate_slots_demotes_all_exact_when_tied() -> None:
    """两格都精确命中同一个名字(分不出哪格读错):一起降成认不出。"""
    resolved = [SlotResolve(canon='a', tier=SLOT_EXACT, raw='a'),
                SlotResolve(canon='a', tier=SLOT_EXACT, raw='a')]
    out = demote_duplicate_slots(resolved)
    assert all(r.tier == SLOT_UNKNOWN and r.canon == CANDIDATE_UNKNOWN for r in out)


def test_demote_duplicate_slots_leaves_distinct_names_untouched() -> None:
    """不冲突(各归各的名字)、认不出的格:原样不动,输入输出同长同序。"""
    resolved = [SlotResolve(canon='a', tier=SLOT_EXACT, raw='a'),
                SlotResolve(canon=CANDIDATE_UNKNOWN, tier=SLOT_UNKNOWN, raw='zzz'),
                SlotResolve(canon='c', tier=SLOT_APPROX, raw='C')]
    assert demote_duplicate_slots(resolved) == resolved
