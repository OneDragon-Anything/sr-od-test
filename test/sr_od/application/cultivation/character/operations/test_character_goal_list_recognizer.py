"""培养目标·角色列表浮层识别器测试(OCR 条带锚点定位 + 脸库头像匹配)。

测试层级声明:实机归档帧直测 recognizer(``recognize`` 只依赖 fixture 图 +
ctx 的真实 screen_loader / character_service / ocr_service;不连真游戏)。
锁的内容(出处
``src/sr_od/application/cultivation/character/operations/character_goal_list_recognizer.py``):

- **浮层开着认卡**:归档帧上 cards 条数与帧上可见卡数一致,藿藿那张认出
  「藿藿」且坐标 / owned / level 全对(实机盲测锁死的消费场景:按名字找卡);
- **浮层没开返回 None**:门卫区域「标题-角色列表浮层」不命中的归档帧不产出任何键;
- **认不出不瞎猜**:脸库没有的角色(「前瞻」角标新卡)name 为 null,坐标照给。

识别阈值标定出处见识别器类 docstring(真身置信 0.78-0.95、次高 <0.70)。
"""

from __future__ import annotations

from types import SimpleNamespace

from test.conftest import SrTestContext

from sr_od.application.cultivation.character.operations.character_goal_list_recognizer import (
    CharacterGoalListRecognizer,
)


def _recognize(test_context: SrTestContext, state: str) -> dict | None:
    img = test_context.load_screen('指南-生存索引', state)
    ctx = SimpleNamespace(
        screen_loader=test_context.screen_loader,
        character_service=test_context.character_service,
        ocr_service=test_context.ocr_service,
    )
    return CharacterGoalListRecognizer().recognize(ctx, img, None)


def test_overlay_cards_identified(test_context: SrTestContext) -> None:
    """浮层开着:卡数与帧上一致,藿藿那张名字、坐标、拥有态、等级全对。"""
    out = _recognize(test_context, '角色列表-我的角色段')
    assert out is not None
    cards = out['cards']
    assert len(cards) == 16, f'帧上 4 行 × 4 列共 16 张完整卡,实际 {len(cards)}'
    huohao = [c for c in cards if c['name'] == '藿藿']
    assert len(huohao) == 1, f'帧上恰有一张藿藿,实际 {huohao}'
    card = huohao[0]
    assert abs(card['cx'] - 330) <= 6
    assert abs(card['cy'] - 770) <= 6
    assert card['owned'] is True
    assert card['level'] == 80


def test_overlay_closed_returns_none(test_context: SrTestContext) -> None:
    """浮层没开(门卫区域不命中):不产出任何键。"""
    assert _recognize(test_context, '培养目标-无目标') is None


def test_unrecognized_card_keeps_coords(test_context: SrTestContext) -> None:
    """认不出的卡(脸库没有的「前瞻」角标新卡)name 为 null,坐标照给,不硬猜。"""
    out = _recognize(test_context, '角色列表浮层')
    assert out is not None
    cards = out['cards']
    assert len(cards) == 10
    named = [c for c in cards if c['name'] is not None]
    unnamed = [c for c in cards if c['name'] is None]
    assert len(named) == 8
    assert len(unnamed) == 2
    assert {c['cx'] for c in unnamed} == {330, 477}
    assert all(abs(c['cy'] - 532) <= 6 for c in unnamed)
    for c in unnamed:
        assert isinstance(c['cx'], int) and isinstance(c['cy'], int)
        assert c['owned'] is False and c['level'] is None
