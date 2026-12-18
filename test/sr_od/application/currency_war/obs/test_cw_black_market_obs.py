"""黑市商店面板读数层测试(纯函数解析 + 归档帧真读真值)。

锁的设计约定(obs/cw_black_market_obs.py,读法证据帧 =
sr-od-test/screens/货币战争-备战-黑市商店/一星翡翠_轮换好运令牌、一星翡翠_轮换量产型装甲):

- 纯函数:商品名归一(统一口精确段:两本表的名字 / 别名,忽略圆点空格写法差;多几个字的
  走装备名包含归一;对不上名单保留原文)、价格文本取数(没有数字 / 超过上限 → None);
- 真帧真值:两帧的金币余额、轮换 / 招牌各一张卡的名字和金币价。量产型装甲那帧的价格是白字,
  整帧识别漏读,靠「先裁剪再识别」读对(锁三级读的第二级);
- 什么都没读到的帧:各读数是 None 不伪造;商品位没建档时那一张卡不产、区域名记进 areas_missing,
  其他位照读。

真帧测试走 test_context 真实 OCR(conftest 磁盘 memo 温缓存);逐帧执行、断言共享(慢计算只算一次)。
"""

from __future__ import annotations

import numpy as np
import pytest
from test.conftest import SrTestContext

from one_dragon.utils import str_utils
from sr_od.application.currency_war.kernel.cw_obs_core import _area_rect
from sr_od.application.currency_war.obs import cw_black_market_obs as mod
from sr_od.application.currency_war.obs.cw_black_market_obs import (
    BLACK_MARKET_SCREEN_NAME,
    canonical_goods_name,
    read_black_market_frame,
)

_SCREEN: str = '货币战争-备战-黑市商店'

#: (存档帧, 金币余额, 轮换卡 (名字, 金币价), 招牌卡 (名字, 金币价))。真值 = 逐张看存档帧读出来的。
_FRAMES = [
    ('一星翡翠_轮换好运令牌', 3, ('好运令牌', 15), ('星徽秘典', 15)),
    # 这一帧轮换卡的价格是白字 6,整帧识别漏读
    ('一星翡翠_轮换量产型装甲', 10, ('量产型装甲', 6), ('星徽秘典', 15)),
]


def test_canonical_goods_name() -> None:
    """商品名归一:统一口精确段(两本表的名字/别名,忽略圆点空格写法差)→ 规范名;
    多几个字的走包含归一;对不上名单 = 原文。"""
    assert canonical_goods_name('好运令牌') == '好运令牌'
    assert canonical_goods_name('星徽秘典') == '星徽秘典'
    assert canonical_goods_name('千星·特权赋予卡') == '千星特权卡'
    assert canonical_goods_name('千星•特权赋予卡') == '千星特权卡'
    assert canonical_goods_name('量产型装甲') == '量产型装甲'
    assert canonical_goods_name(' 轮滑鞋 ') == '轮滑鞋'
    assert canonical_goods_name('画面上没见过的东西') == '画面上没见过的东西'
    assert canonical_goods_name('') == ''


def test_canonical_goods_name_unified_lookup_cases() -> None:
    """统一口精确段的三句锁:
    圆点写法不同的装备名归到对的那件(旧三段归一会把「武器大师•特权」的包含归一
    落到不带后缀的「武器大师」,归错件);多几个字的照旧靠包含归一;装备别名归到
    规范名(旧判据别名留原文)。"""
    assert canonical_goods_name('武器大师•特权') == '武器大师·特权'
    assert canonical_goods_name('武器大师·特权x1') == '武器大师·特权'
    assert canonical_goods_name('管理员手套') == '管理员手⬛？！'


def test_parse_cost() -> None:
    """价格文本取数:第一段数字;没有数字 / 超过上限 → None(不猜)。"""
    assert mod.parse_cost(['15']) == 15
    assert mod.parse_cost(['', 'x', '6']) == 6
    assert mod.parse_cost(['abc']) is None
    assert mod.parse_cost(['1234']) is None
    assert mod.parse_cost([]) is None


@pytest.mark.parametrize('state,gold,rotation,signature', _FRAMES)
def test_frame_truth(
        test_context: SrTestContext, state: str, gold: int,
        rotation: tuple[str, int], signature: tuple[str, int]) -> None:
    """存档帧真值:金币余额、轮换卡和招牌卡的名字与金币价;点击点落在建档的商品位 / 详情钮里。"""
    if not test_context.has_screen(_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{_SCREEN}/{state}.webp')
    screen = test_context.load_screen(_SCREEN, state)

    reading = read_black_market_frame(test_context, screen)

    assert reading.gold == gold
    assert reading.areas_missing == []
    assert len(reading.rotation) == 1 and len(reading.signature) == 1
    for card, (name, cost) in zip(reading.rotation + reading.signature,
                                  (rotation, signature), strict=True):
        assert str_utils.find_by_lcs(name, card.name or '', percent=0.8), (state, card)
        assert card.cost == cost, (state, card)
        assert card.slot == 1
        card_rect = _area_rect(test_context, '区域-黑市商品位-轮换1' if card.zone == 'rotation'
                               else '区域-黑市商品位-招牌1', _SCREEN)
        assert card_rect is not None and card_rect.x1 <= card.x <= card_rect.x2 \
            and card_rect.y1 <= card.y <= card_rect.y2
        assert card.detail_x is not None and card.detail_y is not None


def test_blank_frame_and_missing_slot(test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """什么都没读到的帧:金币、名字、价格都是 None,卡照样产出(点击点来自商品位);
    商品位没建档:那一张卡不产、区域名记进 areas_missing,其他位照读。"""
    screen = np.zeros((1080, 1920, 3), dtype=np.uint8)
    real_area_rect = mod._area_rect
    monkeypatch.setattr(mod, '_area_rect', lambda ctx, name, screen_name=BLACK_MARKET_SCREEN_NAME:
                        None if name == '区域-黑市商品位-轮换1'
                        else real_area_rect(ctx, name, screen_name))

    reading = read_black_market_frame(test_context, screen)

    assert reading.gold is None
    assert reading.areas_missing == ['区域-黑市商品位-轮换1']
    assert reading.rotation == []
    assert [(c.name, c.cost) for c in reading.signature] == [(None, None)]
