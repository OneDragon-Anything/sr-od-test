"""差分宇宙「事件选项 / 探索」新建档区域的真图识别测试。

fixture 是测试仓 screens/ 的归档截图,区域矩形、模板、阈值、颜色范围都从
画面档读(单一真相源);识别路径与运行时同构(模板 =
``TemplateMatcher.crop_and_match_template`` 的核心 ``cv2_utils.match_template``,
文字 = ``ocr_service.get_ocr_result_list`` + ``find_by_lcs``)。
样本取样见各测试 docstring。缺样本或画面档缺区域时 skip。
"""

from __future__ import annotations

import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext

from one_dragon.utils import str_utils
from sr_od.context.sr_context import SrContext

OPTIONS_SCREEN = '差分宇宙-事件选项'
EXPLORE_SCREEN = '差分宇宙-探索'
AREA_STAR = '标志-选项星标'
AREA_CONFIRM = '按钮-确定'
AREA_OPTION_COLUMN = '区域-选项列'
AREA_REMAINING = '文本-剩余时间'

# (样本 state, 实际选项个数)
OPTION_SAMPLES: list[tuple[str, int]] = [
    ('1个选项', 1),
    ('2个选项', 2),
    ('3个选项', 3),
    ('3个选项-已选第1个', 3),
    ('4个选项', 4),
    ('4个选项-首个不可选', 4),
]
CONFIRM_ABSENT_SAMPLES = ['1个选项', '2个选项', '3个选项', '4个选项', '4个选项-首个不可选']
REMAINING_ABSENT_SAMPLES = ['默认', '事件站', '战后', '门口F提示', '首领战后', '首领站出生点']

CLUSTER_GAP = 40  # 选项间距 ≥130px,同一星标滑动命中纵向散布 ≤30px,40px 分簇


def _get_area(ctx: SrContext, screen_name: str, area_name: str):
    area = ctx.screen_loader.get_area(screen_name, area_name)
    if area is None:
        pytest.skip(f'画面档缺少区域 ({screen_name}, {area_name})')
    return area


def _load_sample(ctx: SrTestContext, screen_name: str, state: str) -> MatLike:
    if not ctx.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    return ctx.load_screen(screen_name, state)


def _match_star_clusters(ctx: SrContext, screen: MatLike, area) -> list[float]:
    """在星标区域里多处匹配(与运行时 crop_and_match_template 同核),按命中
    中心 y 聚类,返回各簇最高分(从上往下)。"""
    strip = screen[area.rect.y1:area.rect.y2, area.rect.x1:area.rect.x2]
    mrl = ctx.tm.match_template(strip, area.template_sub_dir, area.template_id,
                                threshold=area.template_match_threshold, only_best=False)
    pts = sorted((m.y + m.h / 2, m.confidence) for m in mrl.arr)
    clusters: list[list[float]] = []
    last_y = None
    for cy, conf in pts:
        if last_y is not None and cy - last_y > CLUSTER_GAP:
            clusters.append([conf])
        elif clusters:
            clusters[-1][0] = max(clusters[-1][0], conf)
        else:
            clusters.append([conf])
        last_y = cy
    return [c[0] for c in clusters]


def test_star_count_matches_option_count(test_context: SrTestContext) -> None:
    """每个选项标题行前的星标现数选项个数:1/2/3/4 个选项的归档帧都数得对;
    「4个选项-首个不可选」第 1 个星标是暗色的,也要数出 4(漏认会选错行)。"""
    area = _get_area(test_context, OPTIONS_SCREEN, AREA_STAR)
    for state, expect in OPTION_SAMPLES:
        screen = _load_sample(test_context, OPTIONS_SCREEN, state)
        scores = _match_star_clusters(test_context, screen, area)
        assert len(scores) == expect, (
            f'{state} 应数出 {expect} 个选项,实际 {len(scores)}(分数 {scores})')
        for s in scores:
            assert s >= area.template_match_threshold, f'{state} 命中分应过阈值:{scores}'


def test_confirm_found_only_when_selected(test_context: SrTestContext) -> None:
    """「按钮-确定」:选中选项的帧认出且位置落在选项列范围内;
    没选的帧(含首个不可选那张)零命中。"""
    area = _get_area(test_context, OPTIONS_SCREEN, AREA_CONFIRM)
    column = _get_area(test_context, OPTIONS_SCREEN, AREA_OPTION_COLUMN)

    screen = _load_sample(test_context, OPTIONS_SCREEN, '3个选项-已选第1个')
    results = test_context.ocr_service.get_ocr_result_list(
        image=screen, rect=area.rect, color_range=area.color_range, crop_first=True)
    hits = [r for r in results if str_utils.find_by_lcs(area.text, r.data, percent=area.lcs_percent)]
    assert hits, f'选中帧应认出「{area.text}」:{[r.data for r in results]}'
    hit = hits[0]
    assert column.rect.x1 <= hit.x and hit.x + hit.w <= column.rect.x2, (
        f'命中位置应落在选项列横范围内:{hit}')
    assert column.rect.y1 <= hit.y and hit.y + hit.h <= column.rect.y2, (
        f'命中位置应落在选项列纵范围内:{hit}')

    for state in CONFIRM_ABSENT_SAMPLES:
        screen = _load_sample(test_context, OPTIONS_SCREEN, state)
        results = test_context.ocr_service.get_ocr_result_list(
            image=screen, rect=area.rect, color_range=area.color_range, crop_first=True)
        hits = [r for r in results if str_utils.find_by_lcs(area.text, r.data, percent=area.lcs_percent)]
        assert not hits, f'{state} 没选选项,不应认出「{area.text}」:{[(r.data, r.x, r.y) for r in hits]}'


def test_remaining_time_visible_only_during_challenge(test_context: SrTestContext) -> None:
    """「文本-剩余时间」:挑战进行中的帧认出;挑战开始前的探索帧零命中。"""
    area = _get_area(test_context, EXPLORE_SCREEN, AREA_REMAINING)

    screen = _load_sample(test_context, EXPLORE_SCREEN, '挑战倒计时')
    results = test_context.ocr_service.get_ocr_result_list(
        image=screen, rect=area.rect, crop_first=True)
    hits = [r for r in results if str_utils.find_by_lcs(area.text, r.data, percent=area.lcs_percent)]
    assert hits, f'挑战进行中帧应认出「{area.text}」:{[r.data for r in results]}'

    for state in REMAINING_ABSENT_SAMPLES:
        screen = _load_sample(test_context, EXPLORE_SCREEN, state)
        results = test_context.ocr_service.get_ocr_result_list(
            image=screen, rect=area.rect, crop_first=True)
        hits = [r for r in results if str_utils.find_by_lcs(area.text, r.data, percent=area.lcs_percent)]
        assert not hits, f'{state} 挑战未开始,不应认出「{area.text}」:{[r.data for r in hits]}'
