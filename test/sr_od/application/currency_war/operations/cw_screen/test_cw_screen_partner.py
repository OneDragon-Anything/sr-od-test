"""选择伙伴 op 全链路测试(CwScreenPartner)。

锁的设计约定:

- 观察 node 过门后调底层函数一次:候选写进状态容器,候选的原始坐标留在 op 上;
- 决策 node 用「候选标签中心 x + 卡区带中心 y」当点卡身的点,点完卡再点「确认选择」;
  下一轮看到浮层标识不在了 = 完成。

演法 = 夹具控制器喂归档帧(真画面档门 + 真文字识别,conftest 内容哈希 memo),策略器桩固定选第 0 张;
点中「确认选择」后画面切到一张别的画面(浮层已关)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.cw_fixture_controller import CwFixtureController
from test.harness.fixture_controller import (
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_vocab import (
    CwActionPickPartnerParam,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_partner import (
    CwScreenPartner,
)

_SCREEN: str = '货币战争-列车同行'
_FRAME: tuple[str, str] = (_SCREEN, '伙伴遮罩-备战透出')
#: 浮层关掉以后的画面(任意一张没有「选择伙伴」标识的存档帧)。
_AFTER: tuple[str, str] = ('货币战争-遭遇节点', 'default')


def test_full_chain_writes_candidates_clicks_card_then_confirm(
    test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """归档帧(一张候选「护盾」,未选中提示在场):状态容器写入候选和选定;
    第一次点击 = 卡身(标签中心 x、卡区带中心 y),之后点中「确认选择」;浮层标识消失 → success。"""
    for screen_name, state in (_FRAME, _AFTER):
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    session = SimpleNamespace()
    match = SimpleNamespace(
        session=session, gs=game_state_of(session),
        strategy=SimpleNamespace(decide_partner=lambda: CwActionPickPartnerParam(idx=0)))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([
        {'frame': _FRAME, 'exit': ('on_click_in', _SCREEN, '按钮-确认选择')},
        {'frame': _AFTER},
    ])
    op = CwScreenPartner(test_context)
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)

    assert result.success, f'全链路应 success,实际 {result.status!r}'
    assert [(o.idx, o.char_id) for o in match.gs.partner_opts.value] == [(0, '护盾')]
    assert match.gs.chosen_partner.value == '护盾'
    assert len(op._cands) == 1
    first = ctrl.recorded_clicks[0]
    assert (first.x, first.y) == (1008, 302), \
        f'第一次点击应落在卡身上(标签中心 x、卡区带中心 y),实际 ({first.x},{first.y})'
    assert ctrl.click_hit_area(_SCREEN, '按钮-确认选择'), f'应点确认选择,实际点击 {ctrl.recorded_clicks}'
