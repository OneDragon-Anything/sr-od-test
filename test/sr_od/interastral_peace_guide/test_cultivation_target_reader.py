"""培养目标页读取与选行规则测试。

识别用测试仓归档的代表帧(真实截图),输入图不合成;
选行规则是纯规则,用手造行 + 手造入口型 GuideMission。
锁的期望表现(出处:src/sr_od/interastral_peace_guide/cultivation_target_reader.py
的 docstring 与 CultivationTargetBand / GuideMission 入口字段语义):

- 四张真实帧:无目标 = NO_TARGET;有目标页读到材料行(缺口 128、单次开拓力 10)
  加两行隧洞遗器推荐(单次开拓力 40),段小标题按页面顺序;养满页没有材料行、
  只有隧洞遗器推荐一行;下滚到底页(传 band_above=隧洞遗器推荐)读到两行隧洞、
  两行位面饰品推荐。「进入」的落点按取证帧记录的位置框断言。
- 两张实机第一单的帧:藿藿页三图标(材料行缺口 127——第三个图标的「6」只有
  数字条单独识别读得出,单次开拓力 10);知更鸟页两行材料(缺口 65/29、单次开拓力
  30/10,第二行的「29」也只有数字条补读得到,「进入」纵坐标 461/595 各 ±5 内)。
- 两个按钮区域都不命中 = UNREADABLE(页面没读出来)。
- select_cultivation_target_row:只在条目要看的段里、找会进到本类型副本的行,
  从上往下选第一个刷得起的;材料行缺口读不出时这一项不刷(原因句);
  三条通则——unit_power 不等于本类型开拓力的行不选、after_y 和它上面的行不选、
  要看段之外的行不选。
"""

from __future__ import annotations

import pytest

from sr_od.interastral_peace_guide.cultivation_target_reader import (
    CultivationTargetPage,
    CultivationTargetRow,
    CultivationTargetRowsRead,
    CultivationTargetState,
    read_cultivation_target_page,
    read_cultivation_target_rows,
    select_cultivation_target_row,
)
from sr_od.interastral_peace_guide.guide_def import (
    CultivationTargetBand,
    GuideCategory,
    GuideMission,
    GuideTab,
)
from test.conftest import SrTestContext

SCREEN_NAME: str = '指南-生存索引'

# 取证帧记录的「进入」位置框(全屏坐标):材料行、隧洞推荐两行(有目标页),
# 隧洞推荐一行(养满页),位面推荐两行(下滚到底页)
EXPECTED_ENTER_RECTS = {
    'material': (1452, 438, 1635, 488),
    'cavern_1': (1452, 693, 1635, 743),
    'cavern_2': (1452, 828, 1635, 878),
    'cavern_full': (1455, 557, 1635, 610),
    'ornament_1': (1512, 658, 1635, 708),
    'ornament_2': (1512, 793, 1635, 843),
}


def _point_in_rect(point, rect: tuple[int, int, int, int]) -> bool:
    x1, y1, x2, y2 = rect
    return x1 <= point.x <= x2 and y1 <= point.y <= y2


@pytest.fixture(scope='module')
def page_no_target(test_context: SrTestContext) -> CultivationTargetPage:
    return read_cultivation_target_page(test_context, test_context.load_screen(SCREEN_NAME, '培养目标-无目标'))


@pytest.fixture(scope='module')
def page_with_target(test_context: SrTestContext) -> CultivationTargetPage:
    return read_cultivation_target_page(test_context, test_context.load_screen(SCREEN_NAME, '培养目标-有目标'))


@pytest.fixture(scope='module')
def rows_read_with_target(test_context: SrTestContext) -> CultivationTargetRowsRead:
    return read_cultivation_target_rows(test_context, test_context.load_screen(SCREEN_NAME, '培养目标-有目标'))


@pytest.fixture(scope='module')
def page_full_grown(test_context: SrTestContext) -> CultivationTargetPage:
    return read_cultivation_target_page(test_context, test_context.load_screen(SCREEN_NAME, '培养目标-养满'))


@pytest.fixture(scope='module')
def read_scrolled_bottom(test_context: SrTestContext) -> CultivationTargetRowsRead:
    return read_cultivation_target_rows(
        test_context, test_context.load_screen(SCREEN_NAME, '培养目标-下滚到底'),
        band_above=CultivationTargetBand.CAVERN)


@pytest.fixture(scope='module')
def rows_read_huohuo_three_icons(test_context: SrTestContext) -> CultivationTargetRowsRead:
    return read_cultivation_target_rows(test_context, test_context.load_screen(SCREEN_NAME, '培养目标-藿藿-三图标'))


@pytest.fixture(scope='module')
def rows_read_robin_two_material(test_context: SrTestContext) -> CultivationTargetRowsRead:
    return read_cultivation_target_rows(test_context, test_context.load_screen(SCREEN_NAME, '培养目标-知更鸟晴歌-两行材料'))


def test_no_target(page_no_target: CultivationTargetPage) -> None:
    """没设目标:状态 NO_TARGET,没有行。"""
    assert page_no_target.state == CultivationTargetState.NO_TARGET
    assert page_no_target.rows == []


def test_with_target_rows(page_with_target: CultivationTargetPage,
                          rows_read_with_target) -> None:
    """有目标页(取证 13):材料行一行(gap 128、10 点)加隧洞推荐两行(40 点),段与落点全对。"""
    page = page_with_target
    assert page.state == CultivationTargetState.HAS_TARGET
    assert len(page.rows) == 3

    material = page.rows[0]
    assert material.band == CultivationTargetBand.MATERIAL
    assert material.gap == 128
    assert material.unit_power == 10
    assert _point_in_rect(material.enter_point, EXPECTED_ENTER_RECTS['material'])

    cavern_rows = page.rows[1:]
    for row, rect_key in zip(cavern_rows, ('cavern_1', 'cavern_2'), strict=True):
        assert row.band == CultivationTargetBand.CAVERN
        assert row.gap is None
        assert row.unit_power == 40
        assert _point_in_rect(row.enter_point, EXPECTED_ENTER_RECTS[rect_key])

    assert page.bands_seen == [CultivationTargetBand.MATERIAL, CultivationTargetBand.CAVERN]
    assert page.band_at_bottom == CultivationTargetBand.CAVERN
    assert rows_read_with_target.band_ended(CultivationTargetBand.MATERIAL) is True
    assert rows_read_with_target.band_ended(CultivationTargetBand.CAVERN) is False


def test_full_grown_rows(page_full_grown: CultivationTargetPage) -> None:
    """养满页(取证 05):材料段没有行,隧洞推荐一行在取证记录的位置;段小标题里没有材料。"""
    page = page_full_grown
    assert page.state == CultivationTargetState.HAS_TARGET
    assert all(row.band != CultivationTargetBand.MATERIAL for row in page.rows)

    cavern_rows = [row for row in page.rows if row.band == CultivationTargetBand.CAVERN]
    assert len(cavern_rows) == 1
    assert _point_in_rect(cavern_rows[0].enter_point, EXPECTED_ENTER_RECTS['cavern_full'])

    assert CultivationTargetBand.MATERIAL not in page.bands_seen
    assert CultivationTargetBand.CAVERN in page.bands_seen


def test_scrolled_bottom_rows(read_scrolled_bottom) -> None:
    """下滚到底页(取证 10,band_above=隧洞遗器推荐):两行隧洞加两行位面,位面段已开始。"""
    read = read_scrolled_bottom
    assert len(read.rows) == 4
    assert [row.band for row in read.rows] == [
        CultivationTargetBand.CAVERN, CultivationTargetBand.CAVERN,
        CultivationTargetBand.ORNAMENT, CultivationTargetBand.ORNAMENT,
    ]

    ornament_rows = read.rows[2:]
    for row, rect_key in zip(ornament_rows, ('ornament_1', 'ornament_2'), strict=True):
        assert row.gap is None
        assert row.unit_power == 40
        assert _point_in_rect(row.enter_point, EXPECTED_ENTER_RECTS[rect_key])

    assert read.bands_seen == [CultivationTargetBand.ORNAMENT]
    assert read.band_at_bottom == CultivationTargetBand.ORNAMENT
    assert read.band_ended(CultivationTargetBand.CAVERN) is True


def test_huohuo_three_icons(rows_read_huohuo_three_icons) -> None:
    """藿藿页三图标(页面顶部):材料行缺口 127 是数字条补读后并集的最大值,单次开拓力 10。"""
    material_rows = [row for row in rows_read_huohuo_three_icons.rows
                     if row.band == CultivationTargetBand.MATERIAL]
    assert len(material_rows) == 1
    assert material_rows[0].gap == 127
    assert material_rows[0].unit_power == 10


def test_robin_two_material_rows(rows_read_robin_two_material) -> None:
    """知更鸟页两行材料(页面顶部):缺口 65/29、开拓力 30/10,「进入」纵坐标各在 ±5 内。"""
    material_rows = [row for row in rows_read_robin_two_material.rows
                     if row.band == CultivationTargetBand.MATERIAL]
    assert len(material_rows) == 2
    assert [row.gap for row in material_rows] == [65, 29]
    assert [row.unit_power for row in material_rows] == [30, 10]
    assert abs(material_rows[0].enter_point.y - 461) <= 5
    assert abs(material_rows[1].enter_point.y - 595) <= 5


def test_unreadable_when_buttons_missing(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """两个按钮区域都不命中(桩掉查找):状态 UNREADABLE,没有行。"""
    import sr_od.interastral_peace_guide.cultivation_target_reader as reader_module

    monkeypatch.setattr(reader_module, 'find_area_in_screen',
                        lambda *args, **kwargs: reader_module.FindAreaResultEnum.FALSE)
    page = read_cultivation_target_page(test_context, test_context.load_screen(SCREEN_NAME, '培养目标-有目标'))

    assert page.state == CultivationTargetState.UNREADABLE
    assert page.rows == []


# ----------------------------- select_cultivation_target_row -----------------------------

_TAB = GuideTab('生存索引')


def _make_mission(cate_name: str, bands: tuple[CultivationTargetBand, ...], power: int) -> GuideMission:
    cate = GuideCategory(_TAB, cate_name)
    return GuideMission(cate, '按养成目标', power,
                        target_page='培养目标', target_bands=bands, target_cate=cate_name)


def _make_row(band: CultivationTargetBand, y: int,
              gap: int | None, unit_power: int | None) -> CultivationTargetRow:
    from one_dragon.base.geometry.point import Point
    return CultivationTargetRow(enter_point=Point(1500, y), band=band, gap=gap, unit_power=unit_power)


# (条目分组, 手造行, 参数, 期望选中的行下标或 None, 期望原因句)
_SELECT_CASES: list[tuple[str, list[CultivationTargetRow], dict[str, int], int | None, str]] = [
    # 拟造花萼(赤):看材料段,本类型 10 点
    ('拟造花萼（赤）',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 128, 10),
      _make_row(CultivationTargetBand.CAVERN, 715, None, 40),
      _make_row(CultivationTargetBand.CAVERN, 850, None, 40)],
     {'max_power': 40}, 0, ''),
    ('拟造花萼（赤）',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 128, 10)],
     {'max_power': 5}, None, '培养目标页的材料行里进到本类型副本的行刷不起'),
    ('拟造花萼（赤）',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 12, 30),
      _make_row(CultivationTargetBand.MATERIAL, 600, 7, 10)],
     {'max_power': 20}, 1, ''),
    ('拟造花萼（赤）',
     [_make_row(CultivationTargetBand.MATERIAL, 460, None, 10),
      _make_row(CultivationTargetBand.MATERIAL, 600, 29, 10)],
     {'max_power': 40}, 1, ''),
    ('拟造花萼（赤）',
     [_make_row(CultivationTargetBand.MATERIAL, 460, None, 10),
      _make_row(CultivationTargetBand.MATERIAL, 600, 0, 10)],
     {'max_power': 240}, None, '材料行的缺口数字读不出'),
    ('拟造花萼（赤）',
     [_make_row(CultivationTargetBand.CAVERN, 560, None, 40)],
     {'max_power': 240}, None, '培养目标页的材料行里没有进到本类型副本的行'),
    # 拟造花萼(金):看材料段,本类型 10 点
    ('拟造花萼（金）',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 20, 10),
      _make_row(CultivationTargetBand.MATERIAL, 600, 50, 10)],
     {'max_power': 40}, 0, ''),
    ('拟造花萼（金）',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 20, 10),
      _make_row(CultivationTargetBand.MATERIAL, 600, 50, 10)],
     {'max_power': 40, 'after_y': 460}, 1, ''),
    ('拟造花萼（金）',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 20, 10),
      _make_row(CultivationTargetBand.MATERIAL, 600, 50, 10)],
     {'max_power': 5}, None, '培养目标页的材料行里进到本类型副本的行刷不起'),
    ('拟造花萼（金）',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 12, 30),
      _make_row(CultivationTargetBand.MATERIAL, 600, 7, 10)],
     {'max_power': 20}, 1, ''),
    # 凝滞虚影:看材料段,本类型 30 点
    ('凝滞虚影',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 12, 30),
      _make_row(CultivationTargetBand.MATERIAL, 600, 7, 10)],
     {'max_power': 240}, 0, ''),
    ('凝滞虚影',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 12, 30)],
     {'max_power': 20}, None, '培养目标页的材料行里进到本类型副本的行刷不起'),
    ('凝滞虚影',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 128, 10)],
     {'max_power': 240}, None, '培养目标页的材料行里没有进到本类型副本的行'),
    # 侵蚀隧洞:看隧洞遗器推荐段
    ('侵蚀隧洞',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 128, 10),
      _make_row(CultivationTargetBand.CAVERN, 715, None, 40),
      _make_row(CultivationTargetBand.CAVERN, 850, None, 40)],
     {'max_power': 40}, 1, ''),
    ('侵蚀隧洞',
     [_make_row(CultivationTargetBand.MATERIAL, 460, 128, 10),
      _make_row(CultivationTargetBand.CAVERN, 715, None, 40),
      _make_row(CultivationTargetBand.CAVERN, 850, None, 40)],
     {'max_power': 20}, None, '开拓力不够刷隧洞遗器推荐行的任何一行'),
    ('侵蚀隧洞',
     [_make_row(CultivationTargetBand.ORNAMENT, 700, None, 40)],
     {'max_power': 240}, None, '培养目标页没有隧洞遗器推荐行'),
    # 饰品提取:看位面饰品推荐段
    ('饰品提取',
     [_make_row(CultivationTargetBand.CAVERN, 300, None, 40),
      _make_row(CultivationTargetBand.CAVERN, 440, None, 40),
      _make_row(CultivationTargetBand.ORNAMENT, 680, None, 40),
      _make_row(CultivationTargetBand.ORNAMENT, 815, None, 40)],
     {'max_power': 0, 'ornament_qty': 0}, 2, ''),
    ('饰品提取',
     [_make_row(CultivationTargetBand.CAVERN, 300, None, 40),
      _make_row(CultivationTargetBand.ORNAMENT, 680, None, 40)],
     {'max_power': 20, 'ornament_qty': 2}, 1, ''),
    ('饰品提取',
     [_make_row(CultivationTargetBand.ORNAMENT, 680, None, 40)],
     {'max_power': 20, 'ornament_qty': 0}, None, '开拓力和沉浸器不够刷位面饰品推荐行'),
    ('饰品提取',
     [_make_row(CultivationTargetBand.ORNAMENT, 680, None, 40)],
     {'max_power': 20, 'ornament_qty': 0, 'deep_qty': 1}, 0, ''),
    ('饰品提取',
     [_make_row(CultivationTargetBand.ORNAMENT, 680, None, 40)],
     {'max_power': 20, 'ornament_qty': 0, 'deep_qty': 0}, None, '开拓力和沉浸器不够刷位面饰品推荐行'),
    ('饰品提取',
     [_make_row(CultivationTargetBand.CAVERN, 560, None, 40)],
     {'max_power': 240, 'ornament_qty': 2}, None, '培养目标页没有位面饰品推荐行'),
]


@pytest.mark.parametrize('cate_name,rows,kwargs,expect_idx,expect_reason', _SELECT_CASES)
def test_select_row_cases(cate_name: str, rows: list[CultivationTargetRow], kwargs: dict[str, int],
                          expect_idx: int | None, expect_reason: str) -> None:
    """§2.4.4 例子与 §2.4.5 原因句表:按条目分五组参数化。"""
    mission = _make_mission(cate_name,
                            (CultivationTargetBand.MATERIAL,) if cate_name.startswith('拟造花萼') or cate_name == '凝滞虚影'
                            else (CultivationTargetBand.CAVERN,) if cate_name == '侵蚀隧洞'
                            else (CultivationTargetBand.ORNAMENT,),
                            {'拟造花萼（金）': 10, '拟造花萼（赤）': 10, '凝滞虚影': 30,
                             '侵蚀隧洞': 40, '饰品提取': 40}[cate_name])

    row, reason = select_cultivation_target_row(rows, mission, **kwargs)

    if expect_idx is None:
        assert row is None
        assert reason == expect_reason
    else:
        assert row is rows[expect_idx]
        assert reason == ''


def test_select_row_skips_wrong_unit_power() -> None:
    """通则:unit_power 读得出且不等于本类型开拓力的行不被选中,后面的行照选。"""
    mission = _make_mission('拟造花萼（赤）', (CultivationTargetBand.MATERIAL,), 10)
    wrong = _make_row(CultivationTargetBand.MATERIAL, 460, 128, 30)
    right = _make_row(CultivationTargetBand.MATERIAL, 600, 7, 10)

    row, _ = select_cultivation_target_row([wrong, right], mission, max_power=240)

    assert row is right


def test_select_row_skips_after_y_and_above() -> None:
    """通则:after_y 和它上面的行不被选中。"""
    mission = _make_mission('侵蚀隧洞', (CultivationTargetBand.CAVERN,), 40)
    first = _make_row(CultivationTargetBand.CAVERN, 715, None, 40)
    second = _make_row(CultivationTargetBand.CAVERN, 850, None, 40)

    row, _ = select_cultivation_target_row([first, second], mission, max_power=240, after_y=715)

    assert row is second


def test_select_row_skips_other_bands() -> None:
    """通则:target_bands 之外的段不被选中。"""
    mission = _make_mission('侵蚀隧洞', (CultivationTargetBand.CAVERN,), 40)
    material = _make_row(CultivationTargetBand.MATERIAL, 460, 128, 10)
    cavern = _make_row(CultivationTargetBand.CAVERN, 715, None, 40)

    row, _ = select_cultivation_target_row([material, cavern], mission, max_power=240)

    assert row is cavern
