"""聘用书选择弹窗读数层测试(纯函数解析 + 归档帧真读真值)。

锁的设计约定(obs/cw_hire_letter_obs.py,读法证据帧 =
sr-od-test/screens/货币战争-备战/bench_hire_letter_slot7_dialog):

- 纯函数:羁绊名归一(精确 / 名单名是识别文字的一部分 / 对不上保留原文)、标题费用档解析;
- 真帧真值:标题「5费聘用书」→ 费用档 5;四张候选卡从左到右的名字(「丹恒•饮月」的圆点归一成名单里的
  间隔号)、卡上的羁绊名、第二张带「试用」标;点击点落在建档的候选卡里;
- 什么都没读到的帧:费用档 None、四张卡名字 None / 羁绊空 / 非试用,卡照样产出;
  候选卡区域没建档:那一张卡不产、序号记进 areas_missing。

真帧测试走 test_context 真实 OCR(conftest 磁盘 memo 温缓存);慢计算只算一次。
"""

from __future__ import annotations

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.utils import str_utils
from sr_od.application.currency_war.kernel.cw_obs_core import _area_rect
from sr_od.application.currency_war.obs import cw_hire_letter_obs as mod
from sr_od.application.currency_war.obs.cw_hire_letter_obs import (
    HIRE_LETTER_SCREEN,
    canonical_trait_name,
    parse_cost_tier,
    read_hire_letter_frame,
)

_FRAME: tuple[str, str] = ('货币战争-备战', 'bench_hire_letter_slot7_dialog')

#: 四张卡从左到右的真值 (名字, 羁绊名从上到下, 是不是试用)。真值 = 逐张看存档帧读出来的。
_CARDS: list[tuple[str, list[str], bool]] = [
    ('卡芙卡', ['持续伤害', '星核猎手'], False),
    ('白厄', ['盗火行者', '黄金大饭店'], True),
    ('丹恒·饮月', ['双龙吟', '云上五骁', '开拓银轨'], False),
    ('帕姆王', ['开拓银轨'], False),
]


def test_canonical_trait_name() -> None:
    """羁绊名归一:精确命中 / 识别文字里带着名单名 → 规范名;对不上名单 = 原文。"""
    assert canonical_trait_name('星核猎手') == '星核猎手'
    assert canonical_trait_name(' 云上五骁 ') == '云上五骁'
    assert canonical_trait_name('开拓银轨:') == '开拓银轨'
    assert canonical_trait_name('画面上没见过的羁绊') == '画面上没见过的羁绊'
    assert canonical_trait_name('') == ''


def test_parse_cost_tier() -> None:
    """标题费用档:「<数字>费」→ 数字;形态不符 → None(不猜)。"""
    assert parse_cost_tier(['5费聘用书']) == 5
    assert parse_cost_tier(['1费聘用书']) == 1
    assert parse_cost_tier(['请选择1个']) is None
    assert parse_cost_tier([]) is None


def test_frame_truth(test_context: SrTestContext) -> None:
    """存档帧真值:费用档、四张卡的名字 / 羁绊 / 试用标;点击点落在建档的候选卡里。"""
    screen_name, state = _FRAME
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    screen = test_context.load_screen(screen_name, state)

    reading = read_hire_letter_frame(test_context, screen)

    assert reading.cost_tier == 5
    assert reading.areas_missing == []
    assert len(reading.cards) == len(_CARDS)
    for card, (name, traits, trial) in zip(reading.cards, _CARDS, strict=True):
        assert str_utils.find_by_lcs(name, card.name or '', percent=0.8), card
        assert card.traits == traits, card
        assert card.trial is trial, card
        card_rect = _area_rect(test_context, f'候选卡-{card.idx}', HIRE_LETTER_SCREEN)
        assert card_rect is not None and card_rect.x1 <= card.x <= card_rect.x2 \
            and card_rect.y1 <= card.y <= card_rect.y2


def test_blank_frame_and_missing_card(test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """什么都没读到的帧:费用档 None、卡名字 None / 羁绊空 / 非试用,卡照样产出;
    候选卡区域没建档:那一张卡不产、序号记进 areas_missing。"""
    screen = np.zeros((1080, 1920, 3), dtype=np.uint8)
    real_area_rect = mod._area_rect
    monkeypatch.setattr(mod, '_area_rect', lambda ctx, name, screen_name='货币战争-备战':
                        None if name == '候选卡-2'
                        else real_area_rect(ctx, name, screen_name))

    reading = read_hire_letter_frame(test_context, screen)

    assert reading.cost_tier is None
    assert reading.areas_missing == [2]
    assert [c.idx for c in reading.cards] == [1, 3, 4]
    assert all(c.name is None and c.traits == [] and c.trial is False for c in reading.cards)
