"""备战识别器 ``read_prep_extras`` 的按键口径测试,和它的阶段读数(``_read_phase_round_pure``)测试。

左侧三块浮动面板(银轨商店横幅 / 幻月游戏面板 / 欢愉横幅)的识别测试住
``test_cw_left_panels_obs.py``;这里只在「按键口径」用例里把三个读法打桩。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

if TYPE_CHECKING:
    from test.conftest import SrTestContext


# ===== 阶段读数(工具面):与流程侧同口径,不做数字回退 =====

def _phase_env(monkeypatch: pytest.MonkeyPatch, tokens: list[tuple[str, int, int]]) -> None:
    """``_read_phase_round_pure`` 桩环境:识别器模块内的 ``_ocr`` / ``_area_rect`` 打桩,
    不跑识别。"""
    import types

    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr
    monkeypatch.setattr(bpr, '_ocr', lambda *_a, **_k: [
        types.SimpleNamespace(data=d, w=w, h=h) for d, w, h in tokens])
    monkeypatch.setattr(bpr, '_area_rect', lambda *_a, **_k: None)


@pytest.mark.parametrize(('tokens', 'expected'), [
    # 开商店态入场首帧:短横线漏检,两个数字记号——修前数字回退产出值域内假值 (2,2)
    ([('备战阶段', 81, 25), ('2', 17, 22), ('6', 17, 21)], None),
    ([('备战阶段', 81, 25), ('2-6', 53, 34)], (2, 6)),
    ([('备战阶段', 81, 25), ('1-3', 56, 34), ('0', 9, 6)], (1, 3)),
])
def test_read_phase_round_pure(monkeypatch: pytest.MonkeyPatch, tokens, expected) -> None:
    """``_read_phase_round_pure``:读数只认完整「X-Y」,杂散小记号不进拼接,读不到返 None
    (契约 = 该函数 docstring)。"""
    from sr_od.application.currency_war.obs.recognizers import battle_prep_recognizer as bpr
    _phase_env(monkeypatch, tokens)
    assert bpr._read_phase_round_pure(object(), None) == expected


@pytest.mark.parametrize(('screen', 'state', 'expected'), [
    ('货币战争-备战', '阶段杂散小记号-1-1', (1, 1)),          # 修前读成 1-10 → 值域外 → None
    ('货币战争-备战-开商店', '2-6入场首帧', None),            # 修前数字回退 → 假值 (2, 2)
])
def test_phase_sample_frames(test_context: SrTestContext, screen: str, state: str,
                             expected) -> None:
    """两张阶段样本帧整帧读数(契约 = ``_read_phase_round_pure`` docstring)。缺帧 skip。"""
    from sr_od.application.currency_war.obs.recognizers import battle_prep_recognizer as bpr
    if not test_context.has_screen(screen, state):
        pytest.skip(f'存档截图缺失:screens/{screen}/{state}.webp')
    assert bpr._read_phase_round_pure(test_context, test_context.load_screen(screen, state)) \
        == expected


# ===== ``read_prep_extras`` 的按键口径(识别链全打桩,只锁接线) =====

def _skeleton_env(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """``read_prep_extras`` 骨架环境:除合成确认浮层识别外,读数全部打桩成「读不到」,
    只留 ``read_equips_cached`` 为计数桩;返回它的调用记录(每次调用追加 1)。

    模板库桩成**已加载**(``ensure_equip_sift_templates`` 返回非 None),否则
    ``full_read=True`` 时也走不到 ``read_equips_cached``,「商店收起时照读」那半边测不到。
    合成确认浮层识别(``read_synthesis_overlay``,纯函数)留真:它只读帧与模板,
    画面档矩形经 ``_area_rect`` 真读,所以 ctx 要传真实的测试上下文。
    """
    import sr_od.application.currency_war.obs.cw_back_layout as back_layout
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    read_equips_calls: list[int] = []
    stubs: dict[str, object] = {
        '_ocr': lambda *_a, **_k: [],
        '_read_phase_round_pure': lambda *_a, **_k: None,
        'read_level': lambda *_a, **_k: 1,
        'read_gold': lambda *_a, **_k: 0,
        'read_streak': lambda *_a, **_k: None,
        'read_level_up_cost': lambda *_a, **_k: None,
        'read_hp_opt': lambda *_a, **_k: None,
        'read_deployed_count': lambda *_a, **_k: None,
        'read_deploy_cap': lambda *_a, **_k: None,
        'read_armory_boxes': lambda *_a, **_k: [],
        'read_front_aura_slot': lambda *_a, **_k: None,
        'read_ore_sights': lambda *_a, **_k: [],
        'read_bench_view': lambda *_a, **_k: None,
        'read_deployed_rows': lambda *_a, **_k: ([], []),
        'read_row_equipped': lambda *_a, **_k: {},
        '_read_rail_shop': lambda *_a, **_k: None,
        '_read_moon_game': lambda *_a, **_k: None,
        '_read_elation_banner': lambda *_a, **_k: None,
        'ensure_portrait_templates': lambda *_a, **_k: {},
        'ensure_equip_tm_templates': lambda *_a, **_k: {},
        'ensure_equip_sift_templates': lambda *_a, **_k: {},
        'read_equips_cached': lambda *_a, **_k: read_equips_calls.append(1) or [],
    }
    for name, stub in stubs.items():
        monkeypatch.setattr(bpr, name, stub)
    monkeypatch.setattr(back_layout, 'select_back_layout', lambda *_a, **_k: (None, ''))
    return read_equips_calls


#: 合成确认浮层读数的键集(与 game state ``synthesis_overlay`` 字段的结构一致)
_OVERLAY_KEYS: set[str] = {'ok_xy', 'cancel_xy', 'panel_rect', 'inputs', 'product'}


def test_shop_open_skips_reading_owned_equips(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """商店开着时不读右侧装备栏(用户裁定:商店开的画面不识别右侧装备)。

    同一张帧调两次 ``read_prep_extras``:``full_read=False``(开商店识别器传入)时
    ``read_equips_cached`` 未被调用、返回里没有 ``owned_equips`` 键;``full_read=True`` 时
    被调用、键在——后一半防止跳过的范围扩大到商店收起的时候。
    """
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    calls = _skeleton_env(monkeypatch)
    frame = test_context.load_screen('货币战争-备战', 'deployed_2star')

    shop_open = bpr.read_prep_extras(test_context, frame, full_read=False)
    assert calls == [] and 'owned_equips' not in shop_open

    shop_closed = bpr.read_prep_extras(test_context, frame, full_read=True)
    assert calls == [1] and 'owned_equips' in shop_closed


@pytest.mark.parametrize('full_read', [True, False], ids=['备战画面', '开商店画面'])
def test_extras_carry_moon_game_in_both_shop_states(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, full_read: bool) -> None:
    """备战读数带 ``moon_game`` 键,值原样来自幻月面板域读链;开商店画面(省略一批遮挡
    不可靠的键)也照常带这个键——口径同 ``rail_shop``:左侧面板域不进省略清单。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    reading = {'present': True, 'cx': 434, 'cy': 259, 'level': (10, 18)}
    monkeypatch.setattr(bpr, '_read_moon_game', lambda *_a, **_k: reading)

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'), full_read=full_read)
    assert data['moon_game'] == reading


@pytest.mark.parametrize('full_read', [True, False], ids=['备战画面', '开商店画面'])
def test_extras_carry_elation_banner_in_both_shop_states(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch, full_read: bool) -> None:
    """备战读数带 ``elation_banner`` 键,值原样来自欢愉横幅域读链;开商店画面也照常带
    这个键——口径同 ``rail_shop``:左侧面板域不进省略清单(三条横幅都在商店态可见的左栏)。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    reading = {'present': True, 'cx': 427, 'cy': 299}
    monkeypatch.setattr(bpr, '_read_elation_banner', lambda *_a, **_k: reading)

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'), full_read=full_read)
    assert data['elation_banner'] == reading


@pytest.mark.parametrize(('screen_dir', 'state', 'is_present'), [
    ('货币战争-备战-合成确认', '合成确认浮层', True),
    ('货币战争-备战', 'deployed_2star', False),
], ids=['浮层帧', '干净帧'])
def test_extras_synthesis_overlay_matches_frame(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        screen_dir: str, state: str, is_present: bool) -> None:
    """备战读数里的合成确认浮层键(识别留真):浮层帧 = 读数结构(两件原料 + 产物预览
    + 两个按钮的点击坐标),干净帧 = None(= 无浮层);字段说明里有这个键。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    data = bpr.read_prep_extras(
        test_context, test_context.load_screen(screen_dir, state), full_read=True)

    assert 'synthesis_overlay' in bpr.PREP_EXTRAS_DOC
    reading = data['synthesis_overlay']
    if not is_present:
        assert reading is None
        return
    assert set(reading) == _OVERLAY_KEYS
    assert len(reading['inputs']) == 2 and set(reading['product']) == {'name', 'conf', 'cx', 'cy'}


def test_shop_open_extras_omit_synthesis_overlay_without_reading(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """商店开着时不识别合成确认浮层:键整项省略(不是 null),识别函数未被调用。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    calls: list[int] = []
    monkeypatch.setattr(bpr, 'read_synthesis_overlay', lambda *_a, **_k: calls.append(1))

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战-合成确认', '合成确认浮层'),
        full_read=False)
    assert calls == [] and 'synthesis_overlay' not in data


@pytest.mark.parametrize('state', ['unpaired', 'ambiguous'], ids=['配不成对', '有歧义'])
def test_unreadable_overlay_omits_key_and_warns(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture, state: str) -> None:
    """按钮候选配不成对 / 有歧义:读不出可靠的浮层框,键省略(不给 null——那等于
    告诉调用方「无浮层」),并记一条带候选明细的警告。"""
    import logging

    import sr_od.application.currency_war.obs.cw_synthesis_overlay_obs as overlay_mod
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    monkeypatch.setattr(bpr, 'read_synthesis_overlay', lambda *_a, **_k: overlay_mod.SynthesisOverlayResult(
        state=state, reading=None, ok_candidates=(), cancel_candidates=(), pairs=()))

    with caplog.at_level(logging.WARNING, logger='OneDragon'):
        data = bpr.read_prep_extras(
            test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'), full_read=True)
    assert 'synthesis_overlay' not in data
    assert len([r for r in caplog.records
                if r.levelno >= logging.WARNING and '合成确认浮层读不准' in r.getMessage()]) == 1


@pytest.mark.parametrize(('front', 'back', 'expected'), [
    # 2 星的托帕&账账:计数不看星级,「千星商会」照计
    ([(1, '托帕&账账', 2), (2, '克拉拉', 3)], [],
     {'千星商会': 1, '追击': 1, '星间旅人': 1, '反击': 1, '机心巧匠': 1}),
    # 前排空、后排有人:front_line 是 None,board 照常算、含后排单位
    ([], [(1, '托帕&账账', 3)], {'千星商会': 1, '追击': 1}),
], ids=['前后排都有人', '前排空后排有人'])
def test_extras_board_computed_from_read_rows(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        front: list, back: list, expected: dict[str, int]) -> None:
    """备战读数的 ``board`` = 用本帧读出的上阵行(前排 + 后排)算出的羁绊计数。

    行读数全部打桩,只锁接线;算法口径由 ``test_cw_bond_equips`` 锁。
    后一个参数防「拿 front_line 是不是 None 判读没读」——那样会把前排空误判成没读。
    """
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr
    from sr_od.application.currency_war.kernel.cw_game_state import Unit

    def rows(spec: list) -> list:
        return [(slot, Unit(char_id, star=star)) for slot, char_id, star in spec]

    _skeleton_env(monkeypatch)
    monkeypatch.setattr(bpr, 'read_deployed_rows', lambda *_a, **_k: (rows(front), rows(back)))

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'))
    assert data['board'] == expected


@pytest.mark.parametrize('full_read', [True, False], ids=['头像模板没加载', '商店开着'])
def test_extras_board_follows_front_line_presence(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        full_read: bool) -> None:
    """``board`` 键跟 ``front_line`` 同进退:商店开着(不读上阵行)时整键省略;
    头像模板没加载时键在、值为 None。两种形态都与同一返回里 ``front_line`` 一致。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    _skeleton_env(monkeypatch)
    if full_read:
        monkeypatch.setattr(bpr, 'ensure_portrait_templates', lambda *_a, **_k: None)

    data = bpr.read_prep_extras(
        test_context, test_context.load_screen('货币战争-备战', 'deployed_2star'),
        full_read=full_read)

    if full_read:
        assert data['board'] is None and data['front_line'] is None
    else:
        assert 'board' not in data and 'front_line' not in data


# ===== 真帧端到端回归(extras 全槽显式数组形态 + 武装箱分型 extras) =====
# 读链全真(OCR/SIFT/布局选档/TM 都不打桩),只锁 rows/boxes 两域的读数形态;
# 期望值 = 离线实跑 + 人工核图双确认(2026-11-28 实机帧)。

_ARMORY_E2E_FRAME = 'bench_priv_box_slot8'
_PEPE_E2E_FRAME = '后排7槽-佩佩'


def _char_tpl_dir_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    base = get_project_root() / 'assets' / 'template' / 'cw_character_avatar'
    return not base.is_dir() or not any(base.glob('*/raw.png'))


_needs_char_tpl = pytest.mark.skipif(_char_tpl_dir_missing(),
                                     reason='角色立绘模板库未归档')


def _e2e_frame(test_context: SrTestContext, name: str) -> np.ndarray:
    if not test_context.has_screen('货币战争-备战', name):
        pytest.skip(f'存档截图缺失：screens/货币战争-备战/{name}.webp')
    return test_context.load_screen('货币战争-备战', name)


@_needs_char_tpl
def test_pepe_frame_extras_full_slot_rows(test_context: SrTestContext) -> None:
    """佩佩帧(2-2,cap 7)端到端:front_line/back_line = 全槽显式数组
    (用户裁定 2026-11-28 形态;同构先例 BenchSlot)。

    - front_line 恒 4 元素:槽 1-3 = 绯英/星期日/开拓者(unit dict 带
      char_id/star/equips/uid),槽 4 空槽显式(kind='empty', unit=null);
    - back_line 7 元素(= 布局档位数):槽 1-3 = 火花/真珠/瓦尔特,
      槽 4-6 空槽显式,槽 7 = 佩佩(召唤族恒占最右格)——空槽显式后
      「佩佩在槽 7」直接可读,不再有压缩列表「第 4 位」歧义;
    - 布局未知帧语义不在本条锁域(仍整键 None,由布局域测试覆盖)。
    """
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    data = bpr.read_prep_extras(test_context, _e2e_frame(test_context, _PEPE_E2E_FRAME),
                                full_read=True)
    fl = data['front_line']
    bl = data['back_line']
    assert [e['slot'] for e in fl] == [1, 2, 3, 4]
    assert [(e['kind'], e['unit']['char_id']) for e in fl[:3]] == [
        ('unit', '绯英'), ('unit', '星期日'), ('unit', '开拓者')]
    assert fl[3]['kind'] == 'empty' and fl[3]['unit'] is None
    assert [e['slot'] for e in bl] == [1, 2, 3, 4, 5, 6, 7]
    assert [(e['kind'], e['unit']['char_id']) for e in bl[:3]] == [
        ('unit', '火花'), ('unit', '真珠'), ('unit', '瓦尔特')]
    assert all(e['kind'] == 'empty' and e['unit'] is None for e in bl[3:6])
    assert bl[6]['kind'] == 'unit' and bl[6]['unit']['char_id'] == '佩佩'


def _box_tpl_file_missing() -> bool:
    from one_dragon.utils.file_utils import get_project_root
    base = get_project_root() / 'assets' / 'template' / 'cw_supply'
    return not ((base / '简易武装箱.png').is_file()
                and (base / '特权武装箱.png').is_file())


@pytest.mark.skipif(_box_tpl_file_missing(), reason='武装箱模板未归档')
def test_priv_frame_armory_boxes_extras_typed(test_context: SrTestContext) -> None:
    """特权箱帧端到端:extras.armory_boxes 元素带 name 分型字段
    ({slot,name,cx,cy}),箱帧读 [slot8 特权武装箱](修复前被银灰模板
    误钉名简易武装箱;cx/cy = 槽 rect 几何中心)。"""
    import sr_od.application.currency_war.obs.recognizers.battle_prep_recognizer as bpr

    data = bpr.read_prep_extras(test_context, _e2e_frame(test_context, _ARMORY_E2E_FRAME),
                                full_read=True)
    assert data['armory_boxes'] == [
        {'slot': 8, 'name': '特权武装箱', 'cx': 1312, 'cy': 912}]
