"""备战血量读取 ``read_hp_opt`` 与纯数字解析 ``_parse_hp_int`` 测试。

锁的设计约定(契约正文 = ``cw_observation.read_hp_opt`` 与 ``_parse_hp_int`` docstring):
- 区域 ``文本-剩余血量`` 收紧至纯数字带,只接受整串 ASCII 纯数字且落在 ``HP_MIN..HP_MAX``
  的唯一候选;含杂字(如「6品3」「1广」)、多候选或越界均判无效(None);
- 原生全图与 3 倍放大双通道交叉验证:一致或仅单侧有效时采有效值;双侧均为合法纯数字
  但值不同时拒信返回 None 并记录 ``obs_conflict('hp', ..., source='hp_dual_pass')``,
  不偏信任一侧;
- 不调用 OTSU 自动二值化兜底(防遮挡/暗区边框被拉白造出假数字);
- 真帧回归覆盖 1/2/3 位数(含 63/77 曾合框故障帧、暗遮罩 100)及开商店遮挡负样本。
"""
from __future__ import annotations

import types

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.obs import cw_observation as mod
from sr_od.application.currency_war.obs.cw_observation import (
    _parse_hp_int,
    read_hp_opt,
)


@pytest.mark.parametrize(('texts', 'expected'), [
    (['63'], 63),
    (['0'], 0),
    (['200'], 200),
    ([' 77 '], 77),
    (['', '5'], 5),
    (['6品3'], None),      # 杂字混入截断防线
    (['1广'], None),       # 遮挡边框误读防线
    (['1厂'], None),
    (['●77'], None),
    (['7', '7'], None),    # 多候选拒判
    (['201'], None),       # 越界拒判
    (['-1'], None),
    ([], None),
    ([''], None),
])
def test_parse_hp_int_strict_digits_only(texts: list[str], expected: int | None) -> None:
    """只接受落在合法范围内的单一纯数字串,拒绝杂字/多候选/越界。"""
    assert _parse_hp_int(texts) == expected


@pytest.mark.parametrize(('native_texts', 'up_texts', 'expected', 'expect_conflict'), [
    (['63'], ['63'], 63, False),            # 双通道一致
    (['77'], [], 77, False),                # 仅原生有效
    ([], ['93'], 93, False),                # 仅放大有效
    (['63'], ['6品3'], 63, False),          # 放大侧含杂字被淘汰,采干净的原生侧
    (['77'], ['7'], None, True),            # 双侧合法纯数字冲突 → 拒信返回 None + 留证
    (['6'], ['63'], None, True),            # 反向冲突同样拒信,不偏信任一侧
    ([], [], None, False),                  # 双空 → None(不落 OTSU)
    (['1广'], ['1厂'], None, False),        # 双侧均含杂字 → None
])
def test_read_hp_opt_dual_channel_arbitration(
    monkeypatch: pytest.MonkeyPatch,
    native_texts: list[str],
    up_texts: list[str],
    expected: int | None,
    expect_conflict: bool,
) -> None:
    """双通道交叉验证:一致/单侧有效采信,双侧冲突拒信留证,且永不调用 OTSU 二值化。"""
    conflicts: list[tuple] = []

    def _fake_res(items: list[str]) -> list:
        return [types.SimpleNamespace(data=t) for t in items]

    def _forbid_binarized(*args, **kwargs):
        raise AssertionError('read_hp_opt 不应调用 OTSU 二值化兜底')

    monkeypatch.setattr(mod, '_area_rect', lambda ctx, name: object())
    monkeypatch.setattr(mod, '_ocr', lambda ctx, screen, rect: _fake_res(native_texts))
    monkeypatch.setattr(mod, '_ocr_upscaled', lambda ctx, screen, rect: _fake_res(up_texts))
    monkeypatch.setattr(mod, '_ocr_upscaled_binarized', _forbid_binarized)
    monkeypatch.setattr(mod, 'obs_conflict', lambda *a, **k: conflicts.append((a, k)))

    got = read_hp_opt(types.SimpleNamespace(), object())
    assert got == expected
    if expect_conflict:
        assert len(conflicts) == 1
        (field, old, new, _screen), kwargs = conflicts[0]
        assert field == 'hp' and (old, new) == (int(native_texts[0]), int(up_texts[0]))
        assert kwargs['source'] == 'hp_dual_pass'
    else:
        assert conflicts == []


@pytest.mark.parametrize(('screen_name', 'frame_name', 'expected'), [
    # 上赛季 1 位数低血(人工确认真值 5)
    ('货币战争-备战-免战', '跳过态', 5),
    # 本赛季 2 位数 63(旧大框 3x 曾合框读出「6品3」截成 6;人工确认真值 63)
    ('货币战争-备战', '奇兽花园横幅-2星2颗', 63),
    # 本赛季 2 位数 77(旧大框 3x 曾合框畸变成「7」;实机冲突帧无损归档,真值 77)
    ('货币战争-备战', '血量77-双通道回归', 77),
    # 本赛季 3 位数 100 且带半透明暗遮罩(覆盖最宽数字与暗背景无 OTSU;真值 100)
    ('货币战争-备战', 'bench_star_tome_slot6_selected', 100),
    # 本赛季开商店遮挡负样本(血量区被商店第 5 槽覆盖,旧框曾误报 1;真值不可见)
    ('货币战争-备战-开商店', '2-6入场首帧', None),
])
def test_read_hp_opt_real_frames(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
    screen_name: str,
    frame_name: str,
    expected: int | None,
) -> None:
    """真帧回归:覆盖 1/2/3 位数、63/77 历史故障帧、暗遮罩与开商店遮挡,均零冲突。"""
    if not test_context.has_screen(screen_name, frame_name):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{frame_name}.webp')
    frame = test_context.load_screen(screen_name, frame_name)
    conflicts: list[tuple] = []
    monkeypatch.setattr(mod, 'obs_conflict', lambda *a, **k: conflicts.append((a, k)))

    got = read_hp_opt(test_context, frame)
    assert got == expected, f'{screen_name}/{frame_name}: 期望 {expected}, 实际 {got}'
    assert conflicts == [], f'{screen_name}/{frame_name}: 不应触发双通道冲突: {conflicts}'
