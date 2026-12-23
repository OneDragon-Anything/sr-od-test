"""货币战争 备战-专家邀请函弹窗画面的读法测试(文件镜像 src cw_expert_invite_obs.py)。

锁的设计约定:

- 四张卡各自的羁绊从落在卡区内的 OCR 文本解析(三级:命中羁绊注册表 → 含注册表键 → 角色名取首个羁绊);
  没依据 = None;
- 点击点 = 四卡区建档中心,现金点 = 「卡-现金为王」建档中心;任一卡区没建档 → card_points 整域 None
  (不半截收敛——部分列表会错位下标坐标系);
- 上阵羁绊计数(board)不是画面读数,本模块不读。

真帧上的文字识别只跑一次(模块级缓存)。
"""
from __future__ import annotations

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs.cw_expert_invite_obs import (
    EXPERT_INVITE_SCREEN,
    ExpertInviteFrameReading,
    read_expert_invite_frame,
    resolve_bond_from_texts,
)

_FRAME_READING: ExpertInviteFrameReading | None = None


def _require_reading(test_context: SrTestContext) -> ExpertInviteFrameReading:
    global _FRAME_READING
    if _FRAME_READING is not None:
        return _FRAME_READING
    if not test_context.has_screen(EXPERT_INVITE_SCREEN, '弹窗'):
        pytest.skip(f'存档截图缺失:screens/{EXPERT_INVITE_SCREEN}/弹窗.webp')
    _FRAME_READING = read_expert_invite_frame(
        test_context, test_context.load_screen(EXPERT_INVITE_SCREEN, '弹窗'))
    return _FRAME_READING


def test_archive_frame_reads_bonds_and_points(test_context: SrTestContext) -> None:
    """归档帧(刃/银狼/停云/现金为王):卡 2、3 解析出「星核猎手」,卡 4「能量」;卡 1 的
    「减益」「贝洛伯格」不在当季羁绊注册表 → None(没依据就是 None,不猜)。
    点击点 = 四卡区建档中心(同一行 y=272)+ 现金点。"""
    r = _require_reading(test_context)
    assert r.card_bonds == [None, '星核猎手', '星核猎手', '能量']
    assert r.card_points == [(492, 272), (761, 272), (1030, 272), (1299, 272)]
    assert r.cash_point == (1563, 272)
    assert r.areas_missing is False


def test_resolve_bond_three_levels() -> None:
    """三级解析:①文本命中羁绊注册表键原样返回;②文本含注册表键(OCR 噪声容错);
    ③文本是角色名 → 取其首个羁绊(阵营优先,如「刃」→「云上五骁」);全不中 = None。"""
    assert resolve_bond_from_texts(['能量', '别的']) == '能量'
    assert resolve_bond_from_texts(['能量X', '别的']) == '能量'
    assert resolve_bond_from_texts(['刃']) == '云上五骁'
    assert resolve_bond_from_texts(['完全不认识的字']) is None
    assert resolve_bond_from_texts([]) is None


def test_missing_card_area_blanks_whole_points_domain(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """任一卡区没建档:card_points 整域 None(不半截收敛)、该卡羁绊 None;areas_missing 为真。
    现金区没建档:cash_point None,同样 areas_missing。"""
    import sr_od.application.currency_war.obs.cw_expert_invite_obs as mod
    real = mod._area_rect
    monkeypatch.setattr(mod, '_area_rect',
                        lambda ctx, name, screen_name=None: None if name == '卡-3' else real(ctx, name, screen_name))
    r = mod.read_expert_invite_frame(test_context, test_context.load_screen(EXPERT_INVITE_SCREEN, '弹窗'))
    assert r.card_points is None and r.areas_missing is True
    assert r.card_bonds == [None, '星核猎手', None, '能量'], \
        '缺档只影响该卡(羁绊 None、坐标整域 None),其余卡的羁绊解析不被跳过'
    assert r.cash_point == (1563, 272)
