"""奇兽花园横幅读数的测试(``cw_chimera_banner_obs``:纯 CV 半、文字半、合成函数)。

锁的设计约定(契约正文 = src 模块 docstring 与各常量注释):

- **在场性合取**:板色 且(槽位证据≥3 或 N/M 读到)——星徽秘典浮层帧板色过线
  但槽位证据只有 2 格、N/M 读不到 → present=False(不在场帧族断言,防板色单路
  误判在场的真实故障形态);
- **逐格证据三路**:爪印高分 → 空位;头像库过线且分差足 → 已招带名字;圆内
  饱和度过线 → 已招无名(库外有色物种的兜底路);
- **星级 = 星带峰计数**:2 星连块靠 NMS 分峰(x 相距 11px 的两峰都保留);
  空位格干扰峰不出峰;
- **能量两源不仲裁**:N/M 失读帧 energy=None 但 bar 照报;
- **合成函数 = 唯一判定点**:cv None → None;present=False 时 slots/energy/bar/
  overflow 恒 None;store 开帧合成函数照常返回字典(键省略是调用路径的事,见
  ``_SHOP_OPEN_OMIT_KEYS`` 断言);
- **两排 8 格满羁绊形态**:capacity=8、slots 长 8、右缘溢出泡 overflow=True、
  星级走金色簇宽口径(帧 = 两排归档帧 2 张);单排 4 格形态回归红线 =
  在场 6 帧与不在场帧族全过;
- **端到端 = 归档帧整份字典**(阈值只在入仓帧上标,标定出处 = 各常量注释)。

真帧用例读链全真(模板匹配 / 文字识别都不打桩),按历史图跑(不睡、不截图、
不落留证图);OCR 有 conftest 磁盘缓存层,暖缓存下全部用例 <2s,未登记
slow_marks(slow_marks.txt 实况口径);冷启动首跑会多付 OCR 模型加载,
巡检如过 2s 线再回填登记。
"""
from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np
import pytest

from one_dragon.base.geometry.rectangle import Rect
from sr_od.application.currency_war.obs.cw_chimera_banner_obs import (
    _BAR_PROFILE_BOTTOM,
    _BAR_WINDOW_W,
    _count_bar_runs,
    merge_chimera_garden,
    parse_energy_texts,
    read_chimera_banner_cv,
    read_chimera_energy_text,
)
from sr_od.application.currency_war.obs.cw_observe_full import _SHOP_OPEN_OMIT_KEYS

if TYPE_CHECKING:
    from test.conftest import SrTestContext


def _screens_dir() -> Path:
    """向上定位中央归档库 ``screens/``(同 test_cw_left_panels_obs 手法)。"""
    p = Path(__file__)
    while p != p.parent:
        cand = p / 'screens'
        if cand.is_dir() and (any(cand.glob('*/*.webp')) or any(cand.glob('*/*.png'))):
            return cand
        p = p.parent
    raise RuntimeError('未找到 screens/ 归档库')


_FRAME_DIR = '货币战争-备战'
#: 商店开帧归档在开商店目录、4 只帧(选择主角形态的备战)在选择主角目录
#: (画面身份归档:id_mark 真阳性门要求帧落它自己的画面目录),按名字跨目录取。
_FRAME_DIRS_ALL: tuple[str, ...] = (_FRAME_DIR, '货币战争-备战-开商店', '货币战争-备战-选择主角')

#: 不在场帧族里要跳过的帧:横幅在场,只是没用「奇兽花园横幅-」前缀命名(按原时间戳存档的样本)。
_PRESENT_UNDER_OTHER_NAMES: frozenset[str] = frozenset({'screenshot_20261129_201334_560993'})

#: 端到端帧 = 归档帧族里横幅在场的 6 帧 + 商店开帧(整键省略断言用)。
PRESENT_FRAMES: dict[str, dict] = {
    # 帧名 -> 期望要点(整份字典的断言在 test_e2e_present_frames)
    '奇兽花园横幅-1只0of4': {
        'energy': {'n': 0, 'm': 4}, 'bar': {'segments': 4, 'lit': 0},
        'slots': [
            {'slot': 1, 'occupied': True, 'name': '努努斯', 'star': 1},
            {'slot': 2, 'occupied': False, 'name': None, 'star': None},
            {'slot': 3, 'occupied': False, 'name': None, 'star': None},
            {'slot': 4, 'occupied': False, 'name': None, 'star': None},
        ],
    },
    '奇兽花园横幅-1只3of4': {
        'energy': {'n': 3, 'm': 4}, 'bar': {'segments': 4, 'lit': 3},
    },
    '奇兽花园横幅-1只2of4斜杠失读': {
        'energy': None, 'bar': {'segments': 4, 'lit': 2},
    },
    '奇兽花园横幅-2星2颗': {
        'stars': {1: 2, 2: 1}, 'slot2': {'occupied': True, 'name': '咕噜鱼儿', 'star': 1},
    },
    '奇兽花园横幅-3只': {
        'names': ['努努斯', '咕噜鱼儿', '胶糖卷', None],
    },
    '奇兽花园横幅-4只0of3': {
        'energy': {'n': 0, 'm': 3}, 'bar': {'segments': 3, 'lit': 0},
        'names': ['努努斯', '咕噜鱼儿', '胶糖卷', '蜜果羹'],
        'stars': {1: 2, 2: 1, 3: 1, 4: 1},
    },
}

SHOP_FRAME = '奇兽花园横幅-商店开'


def _frame_path(name: str) -> Path:
    for d in _FRAME_DIRS_ALL:
        f = _screens_dir() / d / f'{name}.webp'
        if f.is_file():
            return f
    return _screens_dir() / _FRAME_DIR / f'{name}.webp'


@cache
def _load_frame(name: str) -> np.ndarray:
    """读 fixture 帧(RGB 口径,框架截图同口径);缺失 → pytest.skip。"""
    f = _frame_path(name)
    if not f.is_file():
        pytest.skip(f'存档截图缺失:screens/*/{name}.webp')
    img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert img is not None
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


#: 单帧只跑一次 CV 半,供该帧全部断言共用(贵加载只算一次)。
@cache
def _run_cv(ctx: SrTestContext, name: str) -> dict | None:
    return read_chimera_banner_cv(ctx, _load_frame(name))


#: 单帧只跑一次文字半。
@cache
def _run_text(ctx: SrTestContext, name: str, two_row: bool = False) -> dict | None:
    return read_chimera_energy_text(ctx, _load_frame(name), two_row=two_row)


# ===== 纯函数单测 =====


class TestMergeChimeraGarden:
    """合成函数三例(design §2.6 最低集)+ present=False 形状。"""

    def test_cv_none_returns_none(self) -> None:
        assert merge_chimera_garden(None, None) is None

    def test_no_evidence_no_text_is_absent(self) -> None:
        r = merge_chimera_garden(
            {'board_ok': True, 'slot_evidence_n': 0, 'slots': None, 'bar': None}, None)
        assert r == {'present': False, 'layout': 'known', 'capacity': 4,
                     'slots': None, 'energy': None, 'bar': None, 'overflow': None}

    def test_partial_evidence_with_text_is_present(self) -> None:
        cv = {'board_ok': True, 'slot_evidence_n': 2,
              'slots': [{'slot': 1, 'occupied': True}], 'bar': None}
        r = merge_chimera_garden(cv, {'n': 1, 'm': 3})
        assert r is not None and r['present'] is True
        assert r['energy'] == {'n': 1, 'm': 3}
        assert r['slots'] == cv['slots']   # 逐格 dict 原样(occupied=None 不回退整份)

    def test_board_down_is_absent_even_with_text(self) -> None:
        r = merge_chimera_garden(
            {'board_ok': False, 'slot_evidence_n': 4, 'slots': None, 'bar': None},
            {'n': 1, 'm': 3})
        assert r == {'present': False, 'layout': 'known', 'capacity': 4,
                     'slots': None, 'energy': None, 'bar': None, 'overflow': None}

    def test_two_row_capacity_and_overflow_come_from_cv(self) -> None:
        # 两排形态:capacity/overflow 如实透传 cv(合成函数唯一判定点)
        cv = {'board_ok': True, 'two_row': True, 'slot_evidence_n': 8,
              'slots': [{'slot': i, 'occupied': True} for i in range(1, 9)],
              'overflow': True, 'bar': {'segments': 1, 'lit': 0}}
        r = merge_chimera_garden(cv, {'n': 0, 'm': 1})
        assert r == {'present': True, 'layout': 'known', 'capacity': 8,
                     'slots': cv['slots'], 'energy': {'n': 0, 'm': 1},
                     'bar': {'segments': 1, 'lit': 0}, 'overflow': True}


class TestParseEnergyTexts:
    """N/M 解析:合法形态 + 斜杠失读不修复。"""

    def test_valid(self) -> None:
        assert parse_energy_texts(['0/4']) == {'n': 0, 'm': 4}
        assert parse_energy_texts(['3 / 4']) == {'n': 3, 'm': 4}

    def test_slash_misread_is_none(self) -> None:
        # 「2/4」被 OCR 读成「214」(归档帧实测形态):没有斜杠 → None,不拆位修复
        assert parse_energy_texts(['214']) is None
        assert parse_energy_texts([]) is None


class TestCountBarRuns:
    """能量条段数 = 列剖面段台地游程(合成剖面:4 段台地 + 缺口 + 右端字噪声)。"""

    @staticmethod
    def _make_screen(col_v: list[int]) -> np.ndarray:
        """造一张区域大小的 RGB 图,灰度列均值 = col_v(每列全行同值)。"""
        h = _BAR_PROFILE_BOTTOM + 4
        gray = np.tile(np.array(col_v, np.uint8), (h, 1))
        rgb = np.stack([gray] * 3, axis=-1)
        return rgb

    def _runs(self, col_v: list[int]) -> int:
        rect = Rect(0, 0, len(col_v), _BAR_PROFILE_BOTTOM + 4)
        return _count_bar_runs(self._make_screen(col_v), rect)

    def test_four_segments(self) -> None:
        col = ([30] * 30 + [5] * 4 + [30] * 30 + [5] * 4
               + [30] * 30 + [5] * 4 + [30] * 30)
        assert self._runs(col[:_BAR_WINDOW_W]) == 4

    def test_narrow_noise_not_a_segment(self) -> None:
        col = ([30] * 30 + [5] * 4 + [30] * 30 + [8] * 3 + [40] * 2 + [30] * 30)
        assert self._runs(col[:_BAR_WINDOW_W]) == 3   # 3px 噪声不拆段

    def test_empty_bar_is_zero(self) -> None:
        assert self._runs([5] * _BAR_WINDOW_W) == 0


# ===== 端到端(归档帧,真链)=====


class TestE2EOnArchivedFrames:
    """在场 6 帧 = present=True + 整份字典;商店开帧 = 合成照常返回、键省略靠调用路径。"""

    def test_e2e_present_frames(self, test_context: SrTestContext) -> None:
        for name, expect in PRESENT_FRAMES.items():
            cv = _run_cv(test_context, name)
            text = _run_text(test_context, name)
            assert cv is not None, name
            assert cv['board_ok'] is True, name
            garden = merge_chimera_garden(cv, text)
            assert garden is not None, name
            assert garden['present'] is True, name
            assert garden['layout'] == 'known' and garden['capacity'] == 4, name
            if 'energy' in expect:
                assert garden['energy'] == expect['energy'], name
            if 'bar' in expect:
                assert garden['bar'] == expect['bar'], name
            if 'slots' in expect:
                assert garden['slots'] == expect['slots'], name
            slots = garden['slots']
            assert slots is not None and len(slots) == 4, name
            if 'names' in expect:
                assert [s['name'] for s in slots] == expect['names'], name
            if 'slot2' in expect:
                assert slots[1] == {'slot': 2, **expect['slot2']}, name
            for idx, star in (expect.get('stars') or {}).items():
                assert slots[idx - 1]['star'] == star, (name, idx)
                assert slots[idx - 1]['occupied'] is True, (name, idx)

    def test_e2e_shop_frame_merge_still_returns(self, test_context: SrTestContext) -> None:
        # 商店开帧:合成函数本身照常返回字典;「键不出现」是 shop_open 调用路径
        # 的行为(两半都不读 + _SHOP_OPEN_OMIT_KEYS),不是合成函数的。
        cv = _run_cv(test_context, SHOP_FRAME)
        text = _run_text(test_context, SHOP_FRAME)
        garden = merge_chimera_garden(cv, text)
        assert garden is not None and 'present' in garden
        assert 'chimera_garden' in _SHOP_OPEN_OMIT_KEYS

    def test_absent_frame_family_all_false(self, test_context: SrTestContext) -> None:
        """不在场帧族(同目录全部非横幅帧,按 *.webp 取)全 present=False。"""
        d = _screens_dir() / _FRAME_DIR
        names = sorted(p.stem for p in d.glob('*.webp')
                       if not p.stem.startswith('奇兽花园横幅')
                       and p.stem not in _PRESENT_UNDER_OTHER_NAMES)
        assert len(names) >= 49, f'不在场对照帧数不足: {len(names)}'
        assert 'bench_star_tome_slot6_selected' in names   # 板色假阳性源必须在族内
        for name in names:
            frame = _load_frame(name)
            cv = read_chimera_banner_cv(test_context, frame)
            if cv is not None and cv['board_ok']:
                # 板色过线的帧才需要文字半补合取的第二路(其余帧零 OCR)
                text = read_chimera_energy_text(test_context, frame)
            else:
                text = None
            garden = merge_chimera_garden(cv, text)
            assert garden is not None, name
            assert garden['present'] is False, name
            assert garden['slots'] is None and garden['energy'] is None \
                and garden['bar'] is None, name


# ===== 端到端(两排 8 格满羁绊形态)=====

#: 两排形态归档帧:10 档满羁绊,横幅变高、2×4 两排 8 格全满。
#: 真值 = 8 只全 3 星,第 1 格(努努斯淡粉渲染变体)星不显示 → star=None;
#: 第 9+ 只溢出,右缘「⋯」泡在场 → overflow=True。
TWO_ROW_FRAMES: tuple[str, ...] = ('奇兽花园横幅-后台9格满编', '奇兽花园横幅-满羁绊两排8格')


class TestE2ETwoRowFrames:
    """满羁绊两排形态:capacity=8 + 8 槽全已招 + 溢出泡;能量条读新区域。"""

    def test_two_row_full_capacity(self, test_context: SrTestContext) -> None:
        for name in TWO_ROW_FRAMES:
            cv = _run_cv(test_context, name)
            assert cv is not None, name
            assert cv['board_ok'] is True and cv['two_row'] is True, name
            text = _run_text(test_context, name, two_row=True)
            garden = merge_chimera_garden(cv, text)
            assert garden is not None and garden['present'] is True, name
            assert garden['layout'] == 'known' and garden['capacity'] == 8, name
            assert garden['overflow'] is True, name
            slots = garden['slots']
            assert slots is not None and len(slots) == 8, name
            for i, s in enumerate(slots, start=1):
                assert s['slot'] == i and s['occupied'] is True, (name, i)
                assert s['name'] is None, (name, i)   # 两排渲染变体,名字路不生效
                assert (s['star'] is None if i == 1 else s['star'] == 3), (name, i)

    def test_two_row_energy_and_bar(self, test_context: SrTestContext) -> None:
        # 样本帧实况:10 档能量 0/1(条 1 段全暗);两排 N/M 带与条读两排区域
        cv = _run_cv(test_context, '奇兽花园横幅-满羁绊两排8格')
        text = _run_text(test_context, '奇兽花园横幅-满羁绊两排8格', two_row=True)
        garden = merge_chimera_garden(cv, text)
        assert garden is not None
        assert garden['energy'] == {'n': 0, 'm': 1}
        assert garden['bar'] == {'segments': 1, 'lit': 0}
