"""CwActionSynthesisConfirmOp 执行体测试(harness 剧本)。

锁的设计约定(出处 = 开发 skill flow/action-op.md §1「执行规范」+ 玩家 skill
screens/货币战争-备战.md「合成确认浮层」节):
- 机械执行:坐标守卫通过后,移到 ✓ 中心、点一次、光标留在按钮上等满收起等待、再
  把光标移到装备栏外(点完立刻挪走这次点击会被游戏吞掉,实机对照手动点击光标不动;
  移开仍必须在下一帧读屏前——✓ 中心对着装备栏右列下一行的格子,悬停会弹出框架
  接不住的装备详情浮窗);
- 零写:上报不改状态容器的浮层字段(「浮层已处理」由下一帧观察写成);round data 携
  「动作后仍在备战画面」的后果声明;
- 回执归属:无论经执行器分派还是直接调用,动作 op 都自己写恰一条回执
  (op = 参数类名, detail = round status, screen = 货币战争-备战);
- 坐标越界 = 构造 op 时抛 ValueError,零点击;没有对局上下文 = 入口失败零点击;终结动作;
  sim 装配下机械分支静默跳过、自上报与回执照写。
"""

from __future__ import annotations

import types

import pytest
from test.harness.fixture_controller import FixtureController, fast_sleep

from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionSynthesisConfirmParam,
)
from sr_od.application.currency_war.kernel.cw_world_decl import WorldDecl
from sr_od.application.currency_war.operations.cw_op import (
    cw_synthesis_confirm_action as mod,
)
from sr_od.application.currency_war.sim import cw_sim_ports
from sr_od.operations.sr_operation import SrOperation

_PREP_SCREEN = '货币战争-备战'
_OBS = ChannelSig(family='obs', actor='test')
#: 停光标点(框架操作基类的中立区,在装备栏外)。
_PARK_POINT = (SrOperation.PARK_POINT.x, SrOperation.PARK_POINT.y)
_POINT = (1821, 325)
_OVERLAY_READING = {
    'ok_xy': _POINT, 'cancel_xy': (1707, 325),
    'panel_rect': [1597, 222, 1872, 359],
    'inputs': [
        {'name': '轮滑鞋', 'conf': 0.914, 'cx': 1632, 'cy': 251},
        {'name': '光能电池', 'conf': 0.878, 'cx': 1731, 'cy': 251},
    ],
    'product': {'name': None, 'conf': 0.301, 'cx': 1838, 'cy': 248},
}


class _ClickParkController(FixtureController):
    """记录 op 触达面的顺序:移鼠标 / 点击 / 停光标(等待由 _run 一并记入)。"""

    def __init__(self, ctx) -> None:
        FixtureController.__init__(self, ctx)
        self.events: list[tuple[str, object]] = []

    def mouse_move(self, pos) -> None:
        self.events.append(('mouse_move', (int(pos.x), int(pos.y))))

    def click(self, pos=None, press_time: float = 0, pc_alt: bool = False,
              gamepad_key: str | None = None) -> bool:
        if pos is not None:
            self.events.append(('click', (int(pos.x), int(pos.y))))
        return FixtureController.click(self, pos, press_time=press_time,
                                       pc_alt=pc_alt, gamepad_key=gamepad_key)

    def park_cursor(self, game_pos, before_wait: float = 0.0,
                    after_wait: float = 0.2) -> None:
        self.events.append(('park', (int(game_pos.x), int(game_pos.y))))


@pytest.fixture
def confirm_ctx(test_context, monkeypatch):
    """共享 ctx 的夹具:controller 换装记录型 stub(monkeypatch 自动还原)。"""
    controller = _ClickParkController(test_context)
    monkeypatch.setattr(test_context, 'controller', controller)
    return test_context


def _attach_match(confirm_ctx, monkeypatch):
    """挂假局并种下浮层在场的读数(与观察链同写入口 gs.observe)。"""
    match = types.SimpleNamespace(session=types.SimpleNamespace())
    monkeypatch.setattr(confirm_ctx, 'cw_match', match)
    gs = game_state_of(match.session)
    gs.observe(gs.synthesis_overlay, _OVERLAY_READING, sig=_OBS)
    return gs


def _run(confirm_ctx, monkeypatch, env, point):
    """跑一次 op;返回 (结果, 被跳过的等待时长, 事件序列)。等待也记进事件序列,
    用来断言「光标移开」发生在「等收起」之后。"""
    op = mod.CwActionSynthesisConfirmOp(confirm_ctx,
                                        CwActionSynthesisConfirmParam(*point), env)
    controller = confirm_ctx.controller
    with fast_sleep(op) as skipped:
        real_sleep = mod.time.sleep

        def _sleep(seconds: float) -> None:
            controller.events.append(('sleep', seconds))
            real_sleep(seconds)

        monkeypatch.setattr(mod.time, 'sleep', _sleep)
        result = op.run()
    return result, skipped, controller.events


def test_clicks_once_waits_collapse_then_parks_cursor(confirm_ctx, monkeypatch) -> None:
    """直接调用、有对局上下文:点一次落在传入坐标,光标留在按钮上等满收起等待后才
    移到装备栏外(挪走先于等待 = 旧时序,点击被游戏吞掉,必红);上报不改浮层字段;
    后果声明 = 仍在备战画面;回执恰一条。"""
    gs = _attach_match(confirm_ctx, monkeypatch)
    result, skipped, events = _run(confirm_ctx, monkeypatch, None, _POINT)

    assert events == [('mouse_move', _POINT), ('click', _POINT),
                      ('sleep', mod.COLLAPSE_WAIT_S), ('park', _PARK_POINT)]
    assert skipped == [mod.COLLAPSE_WAIT_S]
    assert result.is_success
    assert mod.CwActionSynthesisConfirmOp.terminal is True
    assert isinstance(result.data, WorldDecl)
    assert result.data.next_screen == _PREP_SCREEN
    assert result.data.trigger == ''
    # 零写:浮层字段保持上一帧的读数(「浮层已处理」只由下一帧观察写)
    assert gs.synthesis_overlay.value == _OVERLAY_READING
    receipts = list(gs.receipts.value or [])
    assert [(r['op'], r['reason'], r['detail'], r['screen']) for r in receipts] == [
        ('CwActionSynthesisConfirmParam', '', result.status, _PREP_SCREEN)]


@pytest.mark.parametrize(
    'env',
    [
        types.SimpleNamespace(executor=object()),
        None,
    ],
    ids=['经执行器分派', '直接调用'],
)
def test_receipt_written_exactly_once_per_dispatch(confirm_ctx, monkeypatch, env) -> None:
    """回执归动作 op 自己写:无论 env 是否带执行器,op 都写恰一条回执(旧「经执行器
    分派跳过」分支已删,执行器不再代写)。"""
    gs = _attach_match(confirm_ctx, monkeypatch)
    result, _skipped, events = _run(confirm_ctx, monkeypatch, env, _POINT)

    assert events[:2] == [('mouse_move', _POINT), ('click', _POINT)]
    assert result.is_success
    assert isinstance(result.data, WorldDecl)
    receipts = list(gs.receipts.value or [])
    assert len(receipts) == 1
    assert receipts[0]['op'] == 'CwActionSynthesisConfirmParam'
    assert receipts[0]['detail'] == result.status


@pytest.mark.parametrize('point', [(-1, 325), (1821, -1), (1920, 325), (1821, 1080)])
def test_out_of_screen_point_rejects_before_clicking(confirm_ctx, monkeypatch, point) -> None:
    """坐标越界(负值或超出 1080p 画面)= 构造 op 时抛 ValueError,零点击。"""
    _attach_match(confirm_ctx, monkeypatch)
    with pytest.raises(ValueError, match='坐标越界'):
        mod.CwActionSynthesisConfirmOp(confirm_ctx,
                                       CwActionSynthesisConfirmParam(*point))
    assert confirm_ctx.controller.events == []


def test_sim_skips_mechanical(confirm_ctx, monkeypatch) -> None:
    """sim 装配下机械分支静默跳过(不移鼠标、不点击、不等),自上报与回执照走。"""
    monkeypatch.setattr(cw_sim_ports, 'mechanical_io_allowed', lambda: False)
    gs = _attach_match(confirm_ctx, monkeypatch)
    result, skipped, events = _run(confirm_ctx, monkeypatch, None, _POINT)

    assert events == []
    assert skipped == []
    assert result.is_success
    assert isinstance(result.data, WorldDecl)
    assert len(list(gs.receipts.value or [])) == 1
