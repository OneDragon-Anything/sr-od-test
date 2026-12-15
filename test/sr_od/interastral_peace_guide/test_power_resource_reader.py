"""power_resource_reader 顶栏解析测试。

锁的约定见 src/sr_od/interastral_peace_guide/power_resource_reader.py 的模块与函数说明：

- 宽的模式（指南、副本面板等）：第一个带斜杠的数是开拓力，左边紧挨的纯数字是后备
  （没有按 0），右边紧挨的带斜杠的数是沉浸器（没有是 None）；「规则说明」这类非数字、
  「+」「十」尾巴都清洗掉。
- 严的模式（快速刷取弹窗）：从右往左数——开拓力、券；两者之间的纯数字是后备，没有按 0；
  带斜杠的数不到两个时整条不采信。
- 「斜杠被认成 1」：231300 修成 23/300、50911000 修成 509/1000；修不回去的
  5 位以上纯数字整个丢掉。
- 端到端：三张真实顶栏裁图（screens/顶栏-资源条/）走真实识别 + 解析。
"""


from one_dragon.base.geometry.point import Point
from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from sr_od.interastral_peace_guide.power_resource_reader import (
    parse_resource_bar,
    read_resource_bar,
)
from test.conftest import SrTestContext


def _items(entries: list[tuple[int, str]]) -> list[OcrMatchResult]:
    """按 (全图 x, 文字) 造一串识别结果（y、宽高不影响解析，只按 x 排序）。"""
    return [OcrMatchResult(1.0, x, 52, 90, 24, data=text) for x, text in entries]


class TestParseWide:
    """宽的模式（指南顶栏、副本面板顶栏）。"""

    def test_three_capsules_power_then_immersifier(self) -> None:
        """三个胶囊：后备 · 开拓力+ · 沉浸器+。"""
        r = parse_resource_bar(_items([(1270, '47'), (1483, '23/300 +'),
                                       (1650, '0/12'), (1760, '+')]))
        assert (r.power, r.reserve, r.immersifier, r.ticket) == (23, 47, 0, None)
        assert r.power_x == 1483

    def test_two_capsules(self) -> None:
        """两个胶囊：后备 · 开拓力+，没有沉浸器。"""
        r = parse_resource_bar(_items([(1437, '47'), (1651, '24/300'), (1770, '+')]))
        assert (r.power, r.reserve, r.immersifier, r.ticket) == (24, 47, None, None)

    def test_reserve_zero_plain_digit(self) -> None:
        """后备是 0（左边是纯数字 0）时后备读 0。"""
        r = parse_resource_bar(_items([(1450, '0'), (1651, '24/300')]))
        assert (r.power, r.reserve) == (24, 0)

    def test_reserve_zero_no_left_number(self) -> None:
        """开拓力左边没有纯数字时后备当 0。"""
        r = parse_resource_bar(_items([(1651, '24/300')]))
        assert (r.power, r.reserve, r.power_x) == (24, 0, 1651)

    def test_rule_button_text_ignored(self) -> None:
        """「规则说明」这类按钮文字混在里面不影响读数。"""
        r = parse_resource_bar(_items([(1260, '规则说明'), (1437, '47'),
                                       (1651, '24/300'), (1770, '+')]))
        assert (r.power, r.reserve) == (24, 47)

    def test_plus_and_ten_tails(self) -> None:
        """「+」「十」尾巴清洗掉（含「数字 + 加号」连读成一段的形态）。"""
        r = parse_resource_bar(_items([(1437, '47十'), (1651, '24/300十')]))
        assert (r.power, r.reserve) == (24, 47)
        r = parse_resource_bar(_items([(1437, '47 +'), (1651, '24/300 +')]))
        assert (r.power, r.reserve) == (24, 47)

    def test_no_slashed_number(self) -> None:
        """一个带斜杠的数都没有时整条不采信。"""
        r = parse_resource_bar(_items([(1437, '47')]))
        assert r.power is None and r.reserve is None
        assert r.immersifier is None and r.power_x is None


class TestParseStrict:
    """严的模式（快速刷取弹窗，从右往左数）。"""

    def test_ticket_dialog(self) -> None:
        """券 · 后备 · 开拓力的排布。"""
        r = parse_resource_bar(_items([(1290, '509/1000'), (1450, '47'),
                                       (1651, '24/300'), (1770, '+')]), ticket_leading=True)
        assert (r.power, r.reserve, r.ticket, r.immersifier) == (24, 47, 509, None)
        assert r.power_x == 1651

    def test_reserve_zero_plain_digit(self) -> None:
        """后备 0、胶囊还在（券和开拓力之间夹着纯数字 0）。"""
        r = parse_resource_bar(_items([(1290, '509/1000'), (1450, '0'),
                                       (1651, '24/300')]), ticket_leading=True)
        assert (r.power, r.reserve, r.ticket) == (24, 0, 509)

    def test_reserve_zero_capsule_gone(self) -> None:
        """后备 0、胶囊消失（券后面直接是开拓力）。"""
        r = parse_resource_bar(_items([(1290, '509/1000'), (1651, '24/300')]),
                               ticket_leading=True)
        assert (r.power, r.reserve, r.ticket) == (24, 0, 509)

    def test_fewer_than_two_slashed_all_none(self) -> None:
        """带斜杠的数不到两个：开拓力、后备、券都读不到。"""
        r = parse_resource_bar(_items([(1437, '47'), (1651, '24/300')]), ticket_leading=True)
        assert r.power is None and r.reserve is None and r.ticket is None
        assert r.power_x is None

    def test_slash_read_as_one_fixed(self) -> None:
        """斜杠被认成 1：50911000 -> 509/1000、231300 -> 23/300，修回去。"""
        r = parse_resource_bar(_items([(1290, '50911000'), (1450, '47'),
                                       (1651, '231300')]), ticket_leading=True)
        assert (r.power, r.reserve, r.ticket) == (23, 47, 509)

    def test_unfixable_long_number_dropped(self) -> None:
        """修不回去的 5 位以上纯数字整个丢掉：严的模式整条不采信，宽的不受影响。"""
        r = parse_resource_bar(_items([(1290, '123456'), (1450, '47'),
                                       (1651, '24/300')]), ticket_leading=True)
        assert (r.power, r.reserve, r.ticket) == (None, None, None)
        wide = parse_resource_bar(_items([(1290, '123456'), (1450, '47'), (1651, '24/300')]))
        assert (wide.power, wide.reserve) == (24, 47)


class TestParseRealCrops:
    """端到端：真实裁图（screens/顶栏-资源条/）走裁剪坐标还原、识别、解析。

    裁图是全图 [1250,40,1800,92] 的最小区域，识别结果先按裁剪原点还原成全图坐标再解析
    （生产路径 rect + crop_first 识别时框架内部做同一件事）。
    """

    def _parse_crop(self, test_context: SrTestContext, state: str,
                    ticket_leading: bool):
        img = test_context.load_screen('顶栏-资源条', state)
        items = test_context.ocr_service.get_ocr_result_list(img)
        for item in items:
            item.add_offset(Point(1250, 40))
        return parse_resource_bar(items, ticket_leading=ticket_leading)

    def test_three_capsules(self, test_context: SrTestContext) -> None:
        """指南默认视图：后备 47、开拓力 23/300、沉浸器 0/12；加号选三胶囊那个。"""
        r = self._parse_crop(test_context, '三个胶囊', False)
        assert (r.power, r.reserve, r.immersifier) == (23, 47, 0)
        assert r.power_x is not None and 1400 < r.power_x < 1600

    def test_two_capsules(self, test_context: SrTestContext) -> None:
        """副本面板（花萼金）：后备 47、开拓力 24/300、没有沉浸器；加号选两胶囊那个。"""
        r = self._parse_crop(test_context, '两个胶囊', False)
        assert (r.power, r.reserve, r.immersifier) == (24, 47, None)
        assert r.power_x is not None and r.power_x >= 1600

    def test_ticket_dialog_strict(self, test_context: SrTestContext) -> None:
        """快速刷取弹窗：严的模式读出开拓力 24、后备 47、券 509。"""
        r = self._parse_crop(test_context, '快速刷取弹窗', True)
        assert (r.power, r.reserve, r.ticket) == (24, 47, 509)


class TestReadResourceBar:
    """read_resource_bar 胶水：真实建档区查找 + 裁剪 + 识别 + 解析（存档帧为旧版本界面，
    读数只断言读出了数，不锁具体值）。"""

    def test_reads_survival_index_frame(self, test_context: SrTestContext) -> None:
        """指南-生存索引的存档帧经「顶栏-资源条」读出开拓力、后备。"""
        screen = test_context.load_screen('指南-生存索引', '默认')
        r = read_resource_bar(test_context, screen, '指南-生存索引')
        assert r is not None
        assert isinstance(r.power, int) and r.power > 0
        assert isinstance(r.reserve, int) and r.reserve > 0
        assert r.ticket is None

    def test_screen_without_area_returns_none(self, test_context: SrTestContext) -> None:
        """画面没建「顶栏-资源条」时返回 None（区别于读出全 None）。"""
        screen = test_context.load_screen('指南-生存索引', '默认')
        assert read_resource_bar(test_context, screen, '大世界') is None
