"""货币战争 选择伙伴画面的读法测试(文件镜像 src cw_partner_obs.py)。

锁的设计约定:

- 候选 = 整帧文字识别里落在标签高度带和横向带内、2 到 4 个字、不在排除表里的文字,按中心从左到右;
  左侧备战面板的流派标签和候选标签在同一行,靠横向带排除;同一个词出现多次时逐条判(面板里的流派名
  和候选标签同名、两张候选卡同名,都不丢候选);
- 各候选的角色名与候选同序等长,认不出来时就是标签文字;
- 点卡身的点 = (标签中心 x, 候选卡区建档带的中心 y);卡区没建档 = None。

真帧上的文字识别和特征匹配只跑一次(模块级缓存)。归档帧是上赛季画面,只当「别回退」的锚。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs.cw_partner_obs import (
    PARTNER_SCREEN,
    PartnerFrameReading,
    candidate_click_point,
    read_partner_candidates,
    read_partner_frame,
)

_FRAME: tuple[str, str] = (PARTNER_SCREEN, '伙伴遮罩-备战透出')
_READING: PartnerFrameReading | None = None


def _reading(test_context: SrTestContext) -> PartnerFrameReading:
    global _READING
    if _READING is None:
        if not test_context.has_screen(*_FRAME):
            pytest.skip(f'存档截图缺失:screens/{_FRAME[0]}/{_FRAME[1]}.webp')
        _READING = read_partner_frame(
            test_context, test_context.load_screen(*_FRAME))
    return _READING


def test_archive_frame_reads_one_candidate_and_click_point(
    test_context: SrTestContext) -> None:
    """归档帧(亲自看图核对:浮层里只有一张候选卡,卡上标签「护盾」,下方「请选择强化角色」提示):
    读出一张候选,标签「护盾」、位置落在标签行上;角色名没认出来回落标签;点卡身的点落在卡片里。"""
    r = _reading(test_context)
    assert len(r.candidates) == 1 and r.candidates[0][0] == '护盾'
    _name, cx, cy = r.candidates[0]
    assert 950 <= cx <= 1070 and 340 <= cy <= 400, f'标签中心应落在卡上标签行,实际 {(cx, cy)}'
    assert len(r.char_ids) == 1 and r.char_ids[0] == '护盾'
    pt = candidate_click_point(test_context, r.candidates[0])
    assert pt is not None and (pt.x, pt.y) == (cx, 302), \
        'x = 标签中心,y = 候选卡区带的中心'


def test_candidates_filter_band_and_exclude_words() -> None:
    """筛选规则:只收标签高度带 + 横向带里、2 到 4 个字的文字;面板上的流派标签(横向带外)和
    按钮/标题文字不收;结果按中心 x 从左到右。同一个词出现多次时逐条判:面板里的「护盾」不收,
    两张都叫「护盾」的候选卡都收。"""
    items = [
        ('列车同行', 106, 362),    # 左侧备战面板的流派标签:横向带外,不收
        ('确认选择', 1490, 376),   # 按钮文字:在带里,但在排除表里,不收
        ('详情', 1057, 458),       # 按钮文字:高度带外,不收
        ('O', 959, 375),           # 单个字符(卡面图标被读成一个字母):不到 2 个字,不收
        ('能量', 1300, 376),
        ('护盾', 1008, 376),
        ('护盾', 700, 376),        # 另一张候选卡,流派名和上一张相同:各收各的
        ('护盾', 130, 661),        # 左侧备战面板里的同名流派标签:横向带、高度带都在外,不收
        ('选择伙伴', 1055, 80),    # 标题:高度带外,不收
        ('太长了吧标签', 800, 370),  # 超过 4 个字,不收
    ]

    def _fake_ocr(*, image, rect, color_range, crop_first):
        return [SimpleNamespace(data=t, center=SimpleNamespace(x=x, y=y)) for t, x, y in items]

    ctx = SimpleNamespace(ocr_service=SimpleNamespace(get_ocr_result_list=_fake_ocr))

    assert read_partner_candidates(ctx, object()) == [
        ('护盾', 700, 376), ('护盾', 1008, 376), ('能量', 1300, 376)]


_FRAME_UNSELECTED: tuple[str, str] = (PARTNER_SCREEN, '伙伴遮罩-未选中')


def test_archive_frame_with_same_word_on_panel_reads_candidate(
        test_context: SrTestContext) -> None:
    """归档帧「伙伴遮罩-未选中」(亲自看图核对:浮层里一张候选卡,标签「护盾」;左侧备战面板里也有「护盾」):
    候选读出来是卡上那一条,不是面板那一条。"""
    if not test_context.has_screen(*_FRAME_UNSELECTED):
        pytest.skip(f'存档截图缺失:screens/{_FRAME_UNSELECTED[0]}/{_FRAME_UNSELECTED[1]}.webp')
    cands = read_partner_candidates(test_context, test_context.load_screen(*_FRAME_UNSELECTED))
    assert len(cands) == 1 and cands[0][0] == '护盾', cands
    assert 950 <= cands[0][1] <= 1070 and 340 <= cands[0][2] <= 400, cands[0]


def test_click_point_is_none_without_archived_strip(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """候选卡区没建档:点击点 None(调用方显式失败,不用写死的坐标兜底)。"""
    import sr_od.application.currency_war.obs.cw_partner_obs as mod

    monkeypatch.setattr(mod, '_area_rect', lambda *args, **kwargs: None)
    assert candidate_click_point(test_context, ('护盾', 1008, 376)) is None
