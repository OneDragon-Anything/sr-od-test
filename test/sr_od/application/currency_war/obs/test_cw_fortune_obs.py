"""货币战争 命运卜者强化画面的读法测试(文件镜像 src cw_fortune_obs.py)。

锁的设计约定:

- 三张卡的文字:只收卡上文字高度带里的字;按横向离哪张卡最近分卡,离最近卡太远的不收;同卡多行按读出顺序空格连接;
  一张卡上没读到字 = 空字符串(三张卡恒在,不缺项);
- 三张卡的点击点 = 画面档三个卡区域的中心;回落常量和建档中心是同一组数(画面档被误删时读数不变)。

这个画面没有存档截图:文字分卡用合成的文字识别结果测,点击点用真画面档测。
"""
from __future__ import annotations

from types import SimpleNamespace

from test.conftest import SrTestContext

from sr_od.application.currency_war.obs.cw_fortune_obs import (
    CARD_AREAS,
    CARD_XS,
    CARD_Y,
    fortune_card_points,
    read_fortune_cards,
)

_ITEMS = [
    ('战力提升', 515, 300), ('强化效果一', 505, 395),      # 左卡两行
    ('详情', 900, 445),                                    # 详情按钮:高度带外,不收
    ('奥迹', 905, 350),                                    # 中卡
    ('命运卜者', 1050, 70),                                # 标题:高度带外,不收
    ('终结技伤害提高', 1295, 330), ('额外效果', 1285, 400),  # 右卡两行
    ('离卡太远的字', 1750, 350),                            # 离最近卡(1290)460,不收
]


def _fake_ctx() -> SimpleNamespace:
    def _ocr(*, image, rect, color_range, crop_first):
        return {t: SimpleNamespace(max=SimpleNamespace(center=SimpleNamespace(x=x, y=y)))
                for t, x, y in _ITEMS}

    return SimpleNamespace(ocr_service=SimpleNamespace(get_ocr_result_map=_ocr))


def test_cards_bucket_text_by_nearest_card() -> None:
    """三张卡各自的文字:高度带外的(详情按钮、标题)和离卡太远的都不收;同卡两行按读出顺序空格连接。"""
    assert read_fortune_cards(_fake_ctx(), object()) == [
        '战力提升 强化效果一', '奥迹', '终结技伤害提高 额外效果']


def test_all_text_missing_keeps_three_empty_slots() -> None:
    """整帧一个字都没读到:仍是三项空字符串(三张卡恒在,消费方按 3 个槽处理)。"""
    ctx = SimpleNamespace(ocr_service=SimpleNamespace(get_ocr_result_map=lambda **kw: {}))

    assert read_fortune_cards(ctx, object()) == ['', '', '']


def test_card_points_are_archived_centers_and_fallback_matches_them(
    test_context: SrTestContext) -> None:
    """点击点 = 画面档「卡-强化1/2/3」的中心;三个区域都建档,中心和回落常量逐项相等。"""
    assert len(CARD_AREAS) == len(CARD_XS) == 3
    assert fortune_card_points(test_context) == [(x, CARD_Y) for x in CARD_XS]
