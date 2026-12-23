"""screen_match(画面匹配的强化版)测试。"""
from unittest.mock import MagicMock

import numpy as np
import pytest
from test.conftest import SrTestContext

import sr_od.backend.screen_match as _sm
from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.screen.screen_area import ScreenArea
from one_dragon.base.screen.screen_info import ScreenInfo
from sr_od.backend.screen_match import (
    AreaMatchDetail,
    find_area_with_detail,
    find_screen_matches,
)

# (2026-09-03 攻击性排查:原 AreaMatchDetail/ScreenMatch 构造透传断言 ×3
#  删除——逐字段 assert 赋值 = dataclass 行为(纪律 18);字段契约由下方
#  find_area 行为测的断言面超集覆盖。)


def _frame() -> np.ndarray:
    """一张全黑的 1080p 截图。"""
    return np.zeros((1080, 1920, 3), dtype=np.uint8)


def _text_area(text: str = '战斗') -> ScreenArea:
    return ScreenArea(area_name=f'按钮-{text}', pc_rect=Rect(300, 800, 500, 880),
                      text=text, lcs_percent=0.5)


def _template_area() -> ScreenArea:
    return ScreenArea(area_name='邮箱图标', pc_rect=Rect(1700, 40, 1760, 100),
                      template_id='mail', template_sub_dir='menu',
                      template_match_threshold=0.7)


def _plain_area() -> ScreenArea:
    return ScreenArea(area_name='点击区', pc_rect=Rect(0, 0, 100, 100))


@pytest.mark.parametrize('ocr_text,expect', [
    ('战斗', {'rect': [300, 800, 500, 880], 'target': '战斗'}),   # OCR 文本命中区内(pc_rect=x1y1x2y2)
    ('设置', None),                                             # 文本不匹配 → 未命中
], ids=['text-hit', 'text-miss'])
def test_find_area_text_by_ocr_result(ocr_text: str, expect: dict | None) -> None:
    """文本区命中/未命中参数化:OCR 结果落在区内且文本匹配 → 命中详情透传;不匹配 → None。"""
    ctx = MagicMock()
    ocr = MagicMock(data=ocr_text, confidence=0.95, x=300, y=800, w=200, h=80)
    ctx.ocr_service.get_ocr_result_list.return_value = [ocr]
    d = find_area_with_detail(ctx, _frame(), _text_area())
    if expect is None:
        assert d is None
        return
    assert d.pc_rect == expect['rect']
    assert d.matched_text == ocr_text
    assert d.match_target == expect['target']


@pytest.mark.parametrize('area_kind,expect', [
    ('template_hit', {'rect': [1710, 60, 1760, 120], 'target': 'mail'}),   # 绝对实测框 = mrl.max + area.rect 偏移
    ('template_miss', None),                      # 模板未命中
    ('plain', None),                              # 纯定位区(无 text/template)不参与识别
], ids=['template-hit', 'template-miss', 'plain'])
def test_find_area_template_and_plain(area_kind: str, expect: dict | None) -> None:
    """模板区命中/未命中、纯定位区参数化:模板命中返实测框详情;未命中 / 纯定位返 None。"""
    ctx = MagicMock()
    if area_kind.startswith('template'):
        area = _template_area()
        mrl = MagicMock()
        mrl.max = (MagicMock(x=10, y=20, w=50, h=60, confidence=0.92)
                   if area_kind == 'template_hit' else None)
        ctx.tm.crop_and_match_template.return_value = mrl
    else:
        area = _plain_area()
    d = find_area_with_detail(ctx, _frame(), area)
    if expect is None:
        assert d is None
        return
    assert d.pc_rect == expect['rect']
    assert d.matched_text is None              # 模板命中无文本内容
    assert d.match_target == expect['target']


def test_find_area_default_crop_first_true() -> None:
    """默认 crop_first=True(先裁剪,与框架 find_* 系列默认一致)。"""
    ctx = MagicMock()
    ctx.ocr_service.get_ocr_result_list.return_value = []
    find_area_with_detail(ctx, _frame(), _text_area())
    _args, kwargs = ctx.ocr_service.get_ocr_result_list.call_args
    assert kwargs.get('crop_first') is True


def test_find_area_skips_area_fully_outside_frame() -> None:
    """框完全落在截图外 → 直接当不命中,不把空裁片送进识别(空图会让识别预处理报错)。

    离线分析传的不是 1080p 小图(如测试仓归档的 webp)会碰到;此防护曾被
    afd09f948 换识别服务文件时误删,这里锁回归。
    """
    ctx = MagicMock()
    small_frame = np.zeros((130, 1520, 3), dtype=np.uint8)   # 归档小条图
    below = ScreenArea(area_name='图下方框', pc_rect=Rect(570, 200, 950, 280),
                       text='战斗', lcs_percent=0.5)
    assert find_area_with_detail(ctx, small_frame, below) is None
    ctx.ocr_service.get_ocr_result_list.assert_not_called()   # 空裁片没进识别


def test_analyze_small_offline_frame_does_not_crash(test_context: SrTestContext) -> None:
    """存档里的小图（不是 1080p）走画面分析：不报错，也认不出画面。

    框落在图外时裁出来是空的。在空裁片上做颜色过滤会报错，整条链跟着中断。
    """
    screen, state = 'star_slots', '光环持有者1星-前排'
    if not test_context.has_screen(screen, state):
        pytest.skip(f'存档截图缺失:screens/{screen}/{state}.webp')
    result = find_screen_matches(test_context, test_context.load_screen(screen, state))
    assert all(not m.is_precise for m in result)


@pytest.mark.parametrize(('screen', 'state', 'expected'), [
    pytest.param('货币战争-结算-演出', '打赢后演出中', ['货币战争-结算-演出'],
                 id='普通结算演出中帧只认演出页'),
    pytest.param('货币战争-结算-演出', '轮败-点击空白加速', ['货币战争-结算-演出'],
                 id='败局演出中帧只认演出页'),
    pytest.param('货币战争-结算-终局', '首领没杀光', ['货币战争-结算-终局'],
                 id='首领没杀光通关首屏只认终局'),
    pytest.param('货币战争-结算-通关-战果', '首领没杀光-评价B', ['货币战争-结算-通关-战果'],
                 id='通关战果页只认自己'),
])
def test_settlement_frames_precise_match(
        test_context: SrTestContext, screen: str, state: str,
        expected: list[str]) -> None:
    """结算关键帧的精准命中:演出中帧(「前往结算」按钮没出来)只精准命中演出页;
    局终按钮帧与战果页各自只精准命中自己。不锁候选清单的排序。"""
    if not test_context.has_screen(screen, state):
        pytest.skip(f'存档截图缺失:screens/{screen}/{state}.webp')
    result = find_screen_matches(test_context, test_context.load_screen(screen, state))
    precise = [m.screen_name for m in result if m.is_precise]
    assert precise == expected


def test_find_screen_matches_full_ocr_except_color_areas(monkeypatch) -> None:
    """find_screen_matches 在同一张截图上查很多区域：不带颜色范围的都整张识别，复用一次全图 OCR；
    带颜色范围的先裁剪（整张识别时每种颜色范围都要把整张图重新识别一遍）。"""
    colour = ScreenArea(area_name='c_mark', pc_rect=Rect(0, 0, 100, 50), text='c', lcs_percent=0.5,
                        color_range=[[150, 150, 150], [255, 255, 255]])
    a = _screen_info('画面A', [_id_mark_text_area('a_mark', 'a')])
    b = _screen_info('画面B', [_id_mark_text_area('b_mark', 'b'), colour])
    ctx = MagicMock()
    ctx.screen_loader = _make_loader([a, b], current=None, last=None)
    seen: dict[str, bool | None] = {}

    def fake_find(ctx, screen, area, crop_first=None):
        seen[area.area_name] = crop_first
        if area.area_name == 'a_mark':
            return None   # 画面A 不精准命中，遍历才会走到画面B
        return AreaMatchDetail(area_name=area.area_name, pc_rect=[0, 0, 10, 10],
                               matched_text='', match_target='')

    monkeypatch.setattr(_sm, 'find_area_with_detail', fake_find)
    find_screen_matches(ctx, MagicMock())
    assert seen == {'a_mark': False, 'b_mark': False, 'c_mark': True}


# --- find_screen_matches 测试(find_screen_matches 一次遍历分级匹配)---


def _screen_info(name: str, areas: list[ScreenArea]) -> ScreenInfo:
    """用 ScreenInfo 构造一个画面(area_list 来自入参)。"""
    data = {'screen_id': name, 'screen_name': name, 'app_id': '',
            'area_list': [a.to_dict() for a in areas]}
    return ScreenInfo(data)


def _id_mark_text_area(name: str, text: str) -> ScreenArea:
    a = ScreenArea(area_name=name, pc_rect=Rect(0, 0, 100, 50), text=text, lcs_percent=0.5)
    a.id_mark = True
    return a


def _make_loader(screens: list[ScreenInfo], current: str | None = None,
                 last: str | None = None) -> MagicMock:
    """构造 mock screen_loader。"""
    loader = MagicMock()
    loader.screen_info_list = screens
    loader.active_screen_info_list = screens
    loader.screen_info_map = {s.screen_name: s for s in screens}
    loader.active_screen_names = None   # backend 语境 scope 不激活
    loader.current_screen_name = current
    loader.last_screen_name = last
    return loader


def _patch_find(monkeypatch, hit_map: dict) -> None:
    """patch 模块级 find_area_with_detail:按 area_name 决定命中(走 text 分支语义)。

    必须用 monkeypatch.setattr(_sm, ...)patch 模块属性 —— find_screen_matches 内部以
    模块级引用调用 find_area_with_detail(见实现注),patch 模块属性才生效。
    """
    def fake_find(ctx, screen, area, crop_first=False):
        if area.area_name in hit_map and hit_map[area.area_name]:
            return AreaMatchDetail(area_name=area.area_name, pc_rect=[0, 0, 10, 10],
                                   matched_text=area.text or '', match_target=area.text or '')
        return None
    monkeypatch.setattr(_sm, 'find_area_with_detail', fake_find)


def test_precise_early_stop_when_current_set(monkeypatch) -> None:
    """current 有值 + 该画面 id_mark 全中 → 精准早停返 1 个 is_precise=True。"""
    menu = _screen_info('菜单', [_id_mark_text_area('菜单标题', '菜单')])
    ctx = MagicMock()
    ctx.screen_loader = _make_loader([menu], current='菜单')
    _patch_find(monkeypatch, {'菜单标题': True})
    result = find_screen_matches(ctx, MagicMock())
    assert len(result) == 1
    assert result[0].screen_name == '菜单'
    assert result[0].is_precise is True


def test_no_precise_returns_topn_by_hit_count(monkeypatch) -> None:
    """无 id_mark 全中 → 按命中数 top_n(is_precise=False)。"""
    a = _screen_info('画面A', [ScreenArea(area_name='a1', pc_rect=Rect(0, 0, 10, 10), text='x'),
                               ScreenArea(area_name='a2', pc_rect=Rect(0, 0, 10, 10), text='y')])
    b = _screen_info('画面B', [ScreenArea(area_name='b1', pc_rect=Rect(0, 0, 10, 10), text='z')])
    ctx = MagicMock()
    ctx.screen_loader = _make_loader([a, b])
    _patch_find(monkeypatch, {'a1': True, 'a2': True, 'b1': True})
    result = find_screen_matches(ctx, MagicMock(), top_n=5)
    assert len(result) == 2
    assert result[0].screen_name == '画面A'   # 命中 2 个,排前
    assert result[0].is_precise is False
    assert result[1].screen_name == '画面B'


def test_current_last_none_full_traversal(monkeypatch) -> None:
    """current/last 均 None → 直接全量遍历(无 BFS)。"""
    menu = _screen_info('菜单', [_id_mark_text_area('标题', '菜单')])
    ctx = MagicMock()
    ctx.screen_loader = _make_loader([menu], current=None, last=None)
    _patch_find(monkeypatch, {'标题': True})
    result = find_screen_matches(ctx, MagicMock())
    assert len(result) == 1
    assert result[0].is_precise is True


def test_bfs_traverses_goto_neighbors(monkeypatch) -> None:
    """BFS 从 current 沿 goto_list 扩散到邻接画面(图不连通时兜底全量覆盖)。"""
    a = _screen_info('A', [_id_mark_text_area('a_mark', 'a')])
    a_area = ScreenArea(area_name='a_goto', pc_rect=Rect(0, 0, 10, 10), text='goto')
    a_area.goto_list = ['B']
    a.area_list.append(a_area)
    b = _screen_info('B', [_id_mark_text_area('b_mark', 'b')])
    ctx = MagicMock()
    ctx.screen_loader = _make_loader([a, b], current='A')
    _patch_find(monkeypatch, {'b_mark': True})   # A 的 a_mark 未中 → 沿 goto 到 B
    result = find_screen_matches(ctx, MagicMock())
    assert len(result) == 1
    assert result[0].screen_name == 'B'
    assert result[0].is_precise is True


def test_precise_early_stop_returns_first_processed(monkeypatch) -> None:
    """current 起的精准早停:两画面共享 id_mark 时,current 先处理即返(B 不会进 BFS)。

    (精准早停使「共享 id_mark tie-break」实际不可达 —— 首个精准即返,不存在多精准排序。)
    """
    a = _screen_info('A', [_id_mark_text_area('shared', 'x')])
    b = _screen_info('B', [_id_mark_text_area('shared', 'x')])
    ctx = MagicMock()
    ctx.screen_loader = _make_loader([a, b], current='A')
    _patch_find(monkeypatch, {'shared': True})
    result = find_screen_matches(ctx, MagicMock())
    assert len(result) == 1
    assert result[0].screen_name == 'A'   # current=A,BFS 从 A 起,A 首个精准即返


def test_scope_inactive_traverses_all_screens(monkeypatch) -> None:
    """scope 未激活(active_screen_names=None)→ 全量遍历所有画面,均进候选。

    spec ⑧:backend 语境 scope 恒不激活(loader.active_screen_names=None),
    find_screen_matches 应遍历 loader.active_screen_info_list 全部画面。设多画面、
    无 id_mark 命中(均进 top_n),断言全部进候选。
    """
    a = _screen_info('画面A', [ScreenArea(area_name='a1', pc_rect=Rect(0, 0, 10, 10), text='a')])
    b = _screen_info('画面B', [ScreenArea(area_name='b1', pc_rect=Rect(0, 0, 10, 10), text='b')])
    c = _screen_info('画面C', [ScreenArea(area_name='c1', pc_rect=Rect(0, 0, 10, 10), text='c')])
    ctx = MagicMock()
    ctx.screen_loader = _make_loader([a, b, c], current=None, last=None)
    assert ctx.screen_loader.active_screen_names is None   # scope 未激活
    _patch_find(monkeypatch, {'a1': True, 'b1': True, 'c1': True})

    result = find_screen_matches(ctx, MagicMock(), top_n=10)

    # 三画面均进候选(全量遍历,无 scope 过滤)
    names = {m.screen_name for m in result}
    assert names == {'画面A', '画面B', '画面C'}
