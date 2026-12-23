"""read_event_page 读事件选项页的真图测试。"""

from __future__ import annotations

from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _load_sample_screen,
)

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    EXPLORE_SCREEN,
    OPTIONS_SCREEN,
    read_event_page,
)
from sr_od.application.div_uni.operations.run.div_uni_strategy import normalize_text


def test_read_event_page_on_real_frames(
    test_context: SrTestContext,
) -> None:
    """read_event_page 在真图上读一页(出处:`read_event_page` 的说明):
    「4个选项-首个不可选」读出 4 项,事件名与画面一致,首项灰色不可选、其余
    能选,标题行统一写法后与事件表按序一样,星标横坐标都固定;「1个选项」
    是选项最少的边界照样读出;不是选项页的图(探索页)一颗星标都没有,
    交回 None 不交回空列表。"""
    event = next(e for e in test_context.div_uni_service.events
                 if e['name'] == '幽默，崭新出厂')
    table_titles = [o['title'] for o in event['options']]
    page = read_event_page(
        test_context, _load_sample_screen(test_context, OPTIONS_SCREEN, '4个选项-首个不可选'))
    assert page is not None, '4 个选项的帧应读出一页'
    assert len(page.options) == 4, f'应读出 4 个选项:{page.options}'
    assert page.event_name == '幽默，崭新出厂', f'事件名应与画面一致:{page.event_name!r}'
    assert [o.selectable for o in page.options] == [False, True, True, True], (
        f'首个不可选:各选项能不能选应是 [False, True, True, True]:{page.options}')
    assert all(
        normalize_text(o.title or '') == normalize_text(t)
        for o, t in zip(page.options, table_titles, strict=True)), (
        f'标题行统一写法后应与事件表按序一样:{[o.title for o in page.options]} vs {table_titles}')
    assert all(o.star is not None and o.star.x == 1370 for o in page.options), (
        f'各星标横坐标应固定 1370:{[o.star for o in page.options]}')
    one = read_event_page(
        test_context, _load_sample_screen(test_context, OPTIONS_SCREEN, '1个选项'))
    assert one is not None and len(one.options) == 1, (
        f'选项最少的边界帧应读出 1 项:{one}')
    explore = _load_sample_screen(test_context, EXPLORE_SCREEN, '默认')
    assert read_event_page(test_context, explore) is None, (
        '探索页没有星标,应交回 None 不交回空列表')
