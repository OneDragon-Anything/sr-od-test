"""CwClickScreenArea(通用机械操作:按画面档区域静态点中心)的契约测试。

锁的设计约定(出处 = 迭代 2026-12-07-cw-proceed-step-ops design.md §2.3):
- 点的是画面档区域的中心;锁光标画面自动带 ``pc_alt``;``press_time`` 原样传给控制器;
- 画面名、区域名、按住时长不对时构造就拒绝(抛 ``ValueError``),一次都不点;
- 节点零读屏(不截图、不找按钮);点完固定等 ``CLICK_SETTLE_WAIT_S`` 秒,不看效果;
- 玩家文档写明的每一对「画面名加区域名」在画面档里都存在(对不上实机就会点空)。

节点方法直接调(不经 ``execute()``):引擎每轮运行前自己截一张图,经 ``execute()`` 跑会
先撞上截图桩;那张图是引擎行为,不是 op 读屏。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import FixtureController

from sr_od.application.currency_war.operations.cw_operation_base import CwOperation
from sr_od.application.currency_war.operations.tools.cw_click_screen_area import (
    CwClickScreenArea,
)
from sr_od.operations.sr_operation import SrOperation

#: 记录点击的控制器收到的三元组:(画面坐标, 按住时长, 有没有带解锁光标)。
_Click = tuple[tuple[int, int], float, bool]


class _ClickRecorderController(FixtureController):
    """记录每一次点击的画面坐标、按住时长与 ``pc_alt``。"""

    def __init__(self, ctx: SrTestContext) -> None:
        FixtureController.__init__(self, ctx)
        self.clicks: list[_Click] = []

    def click(self, pos=None, press_time: float = 0, pc_alt: bool = False,
              gamepad_key: str | None = None) -> bool:
        if pos is not None:
            self.clicks.append(((int(pos.x), int(pos.y)), press_time, pc_alt))
        return True


def _no_screen(*args, **kwargs):
    raise AssertionError('本 op 不读屏')


@pytest.fixture
def env(test_context: SrTestContext,
        monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """记录型控制器 + 读屏全家打成抛异常桩;轮间等待换记录桩(不真实睡眠)。"""
    controller = _ClickRecorderController(test_context)
    monkeypatch.setattr(test_context, 'controller', controller)
    monkeypatch.setattr(SrOperation, 'screenshot', _no_screen)
    monkeypatch.setattr(CwOperation, 'round_by_find_area', _no_screen)
    monkeypatch.setattr(CwOperation, 'round_by_find_and_click_area', _no_screen)
    monkeypatch.setattr(CwOperation, 'round_by_ocr', _no_screen)
    return SimpleNamespace(ctx=test_context, controller=controller)


@pytest.fixture(autouse=True)
def _slept_waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """框架轮间等待(切片睡眠)换成记录桩:节点直调也会走固定等待,不能真睡。"""
    slept: list[float] = []
    monkeypatch.setattr(SrOperation, '_interruptible_sleep',
                        lambda self, seconds: slept.append(seconds))
    return slept


@pytest.mark.parametrize(
    ('screen_name', 'area_name', 'x', 'y', 'pc_alt'),
    [('货币战争-结算-战报', '按钮-返回货币战争', 960, 900, True),
     ('货币战争-简报', '按钮-下一步', 1387, 982, False)],
    ids=['锁光标画面战报页', '普通画面简报页'])
def test_clicks_archive_center_with_lock_flag(
        env: SimpleNamespace, screen_name: str, area_name: str,
        x: int, y: int, pc_alt: bool) -> None:
    """点在画面档区域中心;锁光标画面带 ``pc_alt``;不传 ``press_time`` 等于缺省,
    传 0.5 控制器收到的就是 0.5;运行结果 data 带这次点击的三项。"""
    result = CwClickScreenArea(env.ctx, screen_name, area_name).click()

    assert result.is_success
    assert env.controller.clicks == [
        ((x, y), CwClickScreenArea.DEFAULT_PRESS_TIME_S, pc_alt)]
    assert result.data == {'x': x, 'y': y, 'pc_alt': pc_alt}

    CwClickScreenArea(env.ctx, screen_name, area_name, press_time=0.5).click()

    assert env.controller.clicks[-1] == ((x, y), 0.5, pc_alt)


@pytest.mark.parametrize(
    ('screen_name', 'area_name', 'press_time', 'expected'),
    [('不存在-画面', '按钮-下一步', CwClickScreenArea.DEFAULT_PRESS_TIME_S,
      "画面名不对: '不存在-画面'"),
     ('货币战争-简报', '按钮-不存在', CwClickScreenArea.DEFAULT_PRESS_TIME_S,
      "区域名不对: '按钮-不存在'"),
     ('', '按钮-下一步', CwClickScreenArea.DEFAULT_PRESS_TIME_S,
      "画面名不对: ''"),
     ('货币战争-简报', '', CwClickScreenArea.DEFAULT_PRESS_TIME_S,
      "区域名不对: ''"),
     ('货币战争-简报', '按钮-下一步', 0, 'press_time 越界: 0'),
     ('货币战争-简报', '按钮-下一步', -1.5, 'press_time 越界: -1.5'),
     ('货币战争-简报', '按钮-下一步', 2.5, 'press_time 越界: 2.5')],
    ids=['画面名不存在', '区域名不存在', '空画面名', '空区域名',
         '按住时长零', '按住时长负数', '按住时长超上限'])
def test_rejects_bad_arguments_before_click(
        env: SimpleNamespace, screen_name: str, area_name: str,
        press_time: float, expected: str) -> None:
    """三类参数不对都在构造时拒绝:抛 ``ValueError``、文案带传进去的值,零点击。"""
    with pytest.raises(ValueError) as exc_info:
        CwClickScreenArea(env.ctx, screen_name, area_name, press_time=press_time)

    assert expected in str(exc_info.value)
    assert env.controller.clicks == []


def test_node_never_reads_screen_and_waits_fixed_time(
        env: SimpleNamespace, _slept_waits: list[float]) -> None:
    """读屏桩一调用就抛,调节点方法不抛 = 节点零读屏;点完固定等 ``CLICK_SETTLE_WAIT_S``。"""
    result = CwClickScreenArea(env.ctx, '货币战争-简报', '按钮-下一步').click()

    assert result.is_success
    assert _slept_waits == [CwClickScreenArea.CLICK_SETTLE_WAIT_S]


#: 玩家文档写明的「画面名加区域名」全集(design.md §2.10 落位总表 + lines.md §2 各卡格)。
_DOCUMENTED_PAIRS: list[tuple[str, str]] = [
    ('货币战争-模式选择', '按钮-进入标准博弈'),
    ('货币战争-难度确认', '按钮-开始对局'),
    ('货币战争-难度确认', '按钮-返回最高职级'),
    ('货币战争-简报', '按钮-下一步'),
    ('货币战争-位面过渡', '区域-空白点击'),
    ('货币战争-投资环境', '按钮-整组刷新'),
    ('货币战争-未达上限警告', '按钮-确认'),
    ('货币战争-未达上限警告', '区域-勾选框'),
    ('货币战争-未达上限警告', '按钮-取消'),
    ('货币战争-结算-终局', '按钮-前往结算'),
    ('货币战争-挑战失败', '按钮-下一步'),
    ('货币战争-结算-对局详情', '按钮-下一页'),
    ('货币战争-结算-战报', '按钮-返回货币战争'),
]


@pytest.mark.parametrize(('screen_name', 'area_name'), _DOCUMENTED_PAIRS,
                         ids=['开新局', '确认难度并开局', '跳回最高已解锁档',
                              '简报翻页', '进入本位面', '整组刷新',
                              '未达上限确认出战', '勾选本局不再提示',
                              '取消回备战补人', '前往下一结算页',
                              '挑战失败下一步', '对局详情下一页', '战报返回大厅'])
def test_documented_pairs_exist_in_archive(
        test_context: SrTestContext, screen_name: str, area_name: str) -> None:
    """文档写明的每一对「画面名加区域名」都能构造成功(画面档里存在)。"""
    op = CwClickScreenArea(test_context, screen_name, area_name)

    assert (op.screen_name, op.area_name) == (screen_name, area_name)
