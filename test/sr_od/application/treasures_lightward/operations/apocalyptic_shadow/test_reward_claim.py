"""TlRewardClaimOp 奖励领取流程测试(fixture 剧本,不连真游戏)。

锁设计约定(见 src/sr_od/application/treasures_lightward/operations/apocalyptic_shadow/reward_claim.py 模块 docstring 与
docs/game/screens/末日幻影-祭礼奖励.md 建档):
- 末日幻影全链:选关屏点礼物盒入口 → 永劫祭礼点「领取」→ 获得物品覆盖页点空白关闭
  → 永劫无可领 → 切终局祭礼(列表「难度」行锚验证)→ 终局无可领 → 关闭X 回选关;
- 一键全领语义:每个 tab 全程只点一次「领取」,领取后经覆盖页复查无可领即收口;
- 已领完态(无可领)直接推进不误点;
- 不在选关屏/弹窗 → 显式失败,不盲点;
- 忘却之庭全链(mode='forgotten_hall'):选关屏点星芒礼包 → 印记馈赠点「领取」→ 获得物品页点空白
  → 印记馈赠无可领 → 切回忆馈赠(右页签选中态验证)→ 回忆馈赠无可领 → 关闭X 回选关;
- 异相仲裁全链(mode='anomaly_arbitration'):选关屏点天秤馈赠入口 → 天秤馈赠无可领(零领取点击)
  → 切衡镜馈赠(右页签选中态验证)→ 衡镜馈赠无可领 → 关闭X 回选关。

异相仲裁两个页签的存档帧都是无可领态(各档位「进行中」),领取与获得物品页关闭的
6 次连点上限由共享的 _claim_round 逻辑保证,可领路径由上面两条全链的可领段覆盖,
不重复造帧。

终局 tab 可领态未归档(当前账号终局无可领):终局领取与永劫领取共用
_claim_round 逻辑,由全链用例的永劫可领段覆盖,不重复造帧。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.treasures_lightward.operations.apocalyptic_shadow.reward_claim import (
    _WAIT_CLICK_LIMIT,
    TlRewardClaimOp,
)

_SELECT_FRAME = ('末日幻影-选关', '默认')
_CLAIMABLE_FRAME = ('末日幻影-祭礼奖励', '永劫祭礼-可领')
_OBTAINED_FRAME = ('获得物品', '祭礼领取后')
_CLAIMED_FRAME = ('末日幻影-祭礼奖励', '永劫祭礼-已领取')
_FINAL_FRAME = ('末日幻影-祭礼奖励', '终局祭礼')
_GIFT_SCREEN = '末日幻影-祭礼奖励'

_FH_SELECT_FRAME = ('逐光捡金', '选关屏-物竞天择-其十3星-30星')
_FH_CLAIMABLE_FRAME = ('忘却之庭-星芒礼包', '印记馈赠-可领')
_FH_CLAIMED_FRAME = ('忘却之庭-星芒礼包', '印记馈赠')
_FH_RECALL_FRAME = ('忘却之庭-星芒礼包', '回忆馈赠')
_FH_GIFT_SCREEN = '忘却之庭-星芒礼包'

_AA_SELECT_FRAME = ('异相仲裁-选关', '默认')
_AA_TAB1_FRAME = ('异相仲裁-天秤馈赠', '天秤馈赠')
_AA_TAB2_FRAME = ('异相仲裁-天秤馈赠', '衡镜馈赠')
_AA_GIFT_SCREEN = '异相仲裁-天秤馈赠'


class _WatchedClaim(WatchdogOperationMixin, TlRewardClaimOp):
    """带看门狗 + 跳过游戏窗口前置节点(MockController 无 game_win)。

    走真实构造函数(字段不与它漂移),构造后关掉「检测游戏窗口」前置链。"""

    watchdog_max_rounds: int = 80

    def __init__(self, ctx, mode: str = 'apocalyptic_shadow') -> None:
        TlRewardClaimOp.__init__(self, ctx, mode)
        self.need_check_game_win = False


@pytest.fixture()
def fixture_controller(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> FixtureController:
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    monkeypatch.setattr(ctrl, 'mouse_move', lambda pos: None, raising=False)
    return ctrl


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def test_full_claim_chain(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """全链:选关→礼物盒→永劫领取→获得物品关闭→切终局→关闭X回选关。"""
    frames = [_SELECT_FRAME, _CLAIMABLE_FRAME, _OBTAINED_FRAME,
              _CLAIMED_FRAME, _FINAL_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 选关屏:点礼物盒入口 → 弹窗可领帧
        {'frame': _SELECT_FRAME,
         'exit': ('on_click_in', '末日幻影-选关', '入口-祭礼奖励')},
        # 永劫可领:点「领取」(按钮列 rect 内) → 获得物品页
        {'frame': _CLAIMABLE_FRAME,
         'exit': ('on_click_in', _GIFT_SCREEN, '按钮-领取')},
        # 获得物品覆盖页:点空白处关闭 → 回弹窗已领取态
        {'frame': _OBTAINED_FRAME,
         'exit': ('on_click_in', _GIFT_SCREEN, '按钮-点击空白处关闭')},
        # 永劫已领取(无可领):点终局 tab → 终局帧
        {'frame': _CLAIMED_FRAME,
         'exit': ('on_click_in', _GIFT_SCREEN, 'tab-终局祭礼')},
        # 终局(无可领):点关闭X → 选关屏
        {'frame': _FINAL_FRAME,
         'exit': ('on_click_in', _GIFT_SCREEN, '按钮-关闭X')},
        {'frame': _SELECT_FRAME},
    ])
    op = _WatchedClaim(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'全链未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 5, (
        f'应推进到选关帧:phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.click_hit_area(_SELECT_FRAME[0], '入口-祭礼奖励'), \
        f'礼物盒入口点击缺失:{fixture_controller.recorded_clicks}'
    assert fixture_controller.click_hit_area(_GIFT_SCREEN, '按钮-领取'), \
        '永劫「领取」点击缺失'
    assert fixture_controller.click_hit_area(_GIFT_SCREEN, '按钮-点击空白处关闭'), \
        '获得物品页空白关闭点击缺失'
    assert fixture_controller.click_hit_area(_GIFT_SCREEN, 'tab-终局祭礼'), \
        '终局 tab 切换点击缺失'
    assert fixture_controller.click_hit_area(_GIFT_SCREEN, '按钮-关闭X'), \
        '关闭X 点击缺失'


def test_already_claimed_passes_through(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """已在弹窗且无可领:零领取点击,切终局确认后关闭返回。"""
    frames = [_CLAIMED_FRAME, _FINAL_FRAME, _SELECT_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 永劫已领取(无可领):点终局 tab
        {'frame': _CLAIMED_FRAME,
         'exit': ('on_click_in', _GIFT_SCREEN, 'tab-终局祭礼')},
        # 终局(无可领):点关闭X
        {'frame': _FINAL_FRAME,
         'exit': ('on_click_in', _GIFT_SCREEN, '按钮-关闭X')},
        {'frame': _SELECT_FRAME},
    ])
    op = _WatchedClaim(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'无可领态应直接收口成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 2, (
        f'应推进到选关帧:phase_idx={fixture_controller.phase_idx}')
    assert not fixture_controller.click_hit_area(_GIFT_SCREEN, '按钮-领取'), (
        f'无可领态不应点「领取」:{fixture_controller.recorded_clicks}')
    assert fixture_controller.click_hit_area(_GIFT_SCREEN, 'tab-终局祭礼'), \
        '终局 tab 仍应切换确认(两 tab 分别核对)'
    assert fixture_controller.click_hit_area(_GIFT_SCREEN, '按钮-关闭X'), \
        '关闭X 点击缺失'


def test_wrong_screen_fails(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """不在选关屏/弹窗:显式失败,零点击(不盲点、不自行导航)。"""
    _require_screens(test_context, [('大世界', '普通')])
    fixture_controller.set_phases([{'frame': ('大世界', '普通')}])
    op = _WatchedClaim(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, '错屏应显式失败而非假装成功'
    assert not fixture_controller.recorded_clicks, (
        f'错屏不应有任何点击:{fixture_controller.recorded_clicks}')


def test_fh_full_claim_chain(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """忘却之庭全链(mode='forgotten_hall'):选关点星芒礼包 → 印记馈赠点领取 → 获得物品点空白
    → 印记馈赠无可领 → 切回忆馈赠(右页签选中态验证)→ 回忆馈赠无可领 → 关闭X 回选关。

    走和末日幻影同一套节点,画面名和区域名全从 mode 的配置取:右页签的到达证据是
    页签选中态(只认近白色像素),不依赖列表里有什么字。"""
    frames = [_FH_SELECT_FRAME, _FH_CLAIMABLE_FRAME, _OBTAINED_FRAME,
              _FH_CLAIMED_FRAME, _FH_RECALL_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 选关屏:点星芒礼包 → 弹窗可领帧
        {'frame': _FH_SELECT_FRAME,
         'exit': ('on_click_in', '逐光捡金', '按钮-星芒礼包')},
        # 印记馈赠可领:点「领取」(按钮列 rect 内) → 获得物品页
        {'frame': _FH_CLAIMABLE_FRAME,
         'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-领取')},
        # 获得物品覆盖页:点空白处关闭 → 回弹窗已领取态
        {'frame': _OBTAINED_FRAME,
         'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-点击空白处关闭')},
        # 印记馈赠已领取(无可领):点回忆馈赠页签 → 回忆馈赠帧
        {'frame': _FH_CLAIMED_FRAME,
         'exit': ('on_click_in', _FH_GIFT_SCREEN, 'tab-回忆馈赠')},
        # 回忆馈赠(无可领):点关闭X → 选关屏
        {'frame': _FH_RECALL_FRAME,
         'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-关闭X')},
        {'frame': _FH_SELECT_FRAME},
    ])
    op = _WatchedClaim(test_context, mode='forgotten_hall')
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'忘却之庭全链未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 5, (
        f'应推进到选关帧:phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.click_hit_area('逐光捡金', '按钮-星芒礼包'), \
        f'星芒礼包入口点击缺失:{fixture_controller.recorded_clicks}'
    assert fixture_controller.click_hit_area(_FH_GIFT_SCREEN, '按钮-领取'), \
        '印记馈赠「领取」点击缺失'
    assert fixture_controller.click_hit_area(_FH_GIFT_SCREEN, '按钮-点击空白处关闭'), \
        '获得物品页空白关闭点击缺失'
    assert fixture_controller.click_hit_area(_FH_GIFT_SCREEN, 'tab-回忆馈赠'), \
        '回忆馈赠页签切换点击缺失'
    assert fixture_controller.click_hit_area(_FH_GIFT_SCREEN, '按钮-关闭X'), \
        '关闭X 点击缺失'


def test_aa_full_claim_chain(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """异相仲裁全链(mode='anomaly_arbitration'):选关点天秤馈赠入口 → 天秤馈赠无可领
    → 切衡镜馈赠(右页签选中态验证)→ 衡镜馈赠无可领 → 关闭X 回选关。

    两页签存档帧都是无可领态:领取循环应以「无可领项」收口,全程零「领取」点击、
    零获得物品页关闭点击;切页签的到达证据是画面档的「tab-衡镜馈赠-选中」,
    证据不命中时流程会点满 6 次转失败,全链成功即证明证据在帧上真实命中。"""
    frames = [_AA_SELECT_FRAME, _AA_TAB1_FRAME, _AA_TAB2_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        # 选关屏:点天秤馈赠入口 → 左页签帧
        {'frame': _AA_SELECT_FRAME,
         'exit': ('on_click_in', '异相仲裁-选关', '入口-天秤馈赠')},
        # 天秤馈赠(无可领):点衡镜馈赠页签 → 右页签帧
        {'frame': _AA_TAB1_FRAME,
         'exit': ('on_click_in', _AA_GIFT_SCREEN, 'tab-衡镜馈赠')},
        # 衡镜馈赠(无可领):点关闭X → 选关屏
        {'frame': _AA_TAB2_FRAME,
         'exit': ('on_click_in', _AA_GIFT_SCREEN, '按钮-关闭X')},
        {'frame': _AA_SELECT_FRAME},
    ])
    op = _WatchedClaim(test_context, mode='anomaly_arbitration')
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'异相仲裁全链未成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.phase_idx == 3, (
        f'应推进到选关帧:phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.click_hit_area('异相仲裁-选关', '入口-天秤馈赠'), \
        f'天秤馈赠入口点击缺失:{fixture_controller.recorded_clicks}'
    assert fixture_controller.click_hit_area(_AA_GIFT_SCREEN, 'tab-衡镜馈赠'), \
        '衡镜馈赠页签切换点击缺失'
    assert fixture_controller.click_hit_area(_AA_GIFT_SCREEN, '按钮-关闭X'), \
        '关闭X 点击缺失'
    assert not fixture_controller.click_hit_area(_AA_GIFT_SCREEN, '按钮-领取'), (
        f'两页签无可领态不应点「领取」:{fixture_controller.recorded_clicks}')
    assert not fixture_controller.click_hit_area(_AA_GIFT_SCREEN, '按钮-点击空白处关闭'), (
        f'无可领态不应出现获得物品页关闭点击:{fixture_controller.recorded_clicks}')


def _count_clicks_in_area(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    screen_name: str,
    area_name: str,
) -> int:
    area = test_context.screen_loader.get_area(screen_name, area_name)
    rect = area.rect
    return sum(
        1 for pt in fixture_controller.recorded_clicks
        if rect.x1 <= pt.x <= rect.x2 and rect.y1 <= pt.y <= rect.y2
    )


@pytest.mark.parametrize(
    ('case_id', 'fail_phases', 'sixth_ok_phases', 'target_screen', 'target_area'),
    [
        (
            'entry',
            [{'frame': _FH_SELECT_FRAME}],
            [
                {'frame': _FH_SELECT_FRAME,
                 'exit': ('on_click_in', '逐光捡金', '按钮-星芒礼包')},
            ] * _WAIT_CLICK_LIMIT + [
                {'frame': _FH_CLAIMED_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, 'tab-回忆馈赠')},
                {'frame': _FH_RECALL_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-关闭X')},
                {'frame': _FH_SELECT_FRAME},
            ],
            '逐光捡金',
            '按钮-星芒礼包',
        ),
        (
            'tab2',
            [{'frame': _FH_CLAIMED_FRAME}],
            [
                {'frame': _FH_CLAIMED_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, 'tab-回忆馈赠')},
            ] * _WAIT_CLICK_LIMIT + [
                {'frame': _FH_RECALL_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-关闭X')},
                {'frame': _FH_SELECT_FRAME},
            ],
            _FH_GIFT_SCREEN,
            'tab-回忆馈赠',
        ),
        (
            'close_obtained',
            [
                {'frame': _FH_CLAIMABLE_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-领取')},
                {'frame': _OBTAINED_FRAME},
            ],
            [
                {'frame': _FH_CLAIMABLE_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-领取')},
            ] + [
                {'frame': _OBTAINED_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-点击空白处关闭')},
            ] * _WAIT_CLICK_LIMIT + [
                {'frame': _FH_CLAIMED_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, 'tab-回忆馈赠')},
                {'frame': _FH_RECALL_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-关闭X')},
                {'frame': _FH_SELECT_FRAME},
            ],
            _FH_GIFT_SCREEN,
            '按钮-点击空白处关闭',
        ),
        (
            'exit',
            [{'frame': _FH_RECALL_FRAME}],
            [
                {'frame': _FH_RECALL_FRAME,
                 'exit': ('on_click_in', _FH_GIFT_SCREEN, '按钮-关闭X')},
            ] * _WAIT_CLICK_LIMIT + [
                {'frame': _FH_SELECT_FRAME},
            ],
            _FH_GIFT_SCREEN,
            '按钮-关闭X',
        ),
    ],
    ids=['entry', 'tab2', 'close_obtained', 'exit'],
)
def test_wait_click_limit_and_sixth_attempt(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
    case_id: str,
    fail_phases: list[dict],
    sixth_ok_phases: list[dict],
    target_screen: str,
    target_area: str,
) -> None:
    """锁 TlRewardClaimOp 四处带到达验证点击的 6 次连点上限(防 round_wait 清零节点重试计数导致死循环):
    1) 到达证据一直不出现时,点满 6 次转失败、不再点第 7 次;
    2) 第 6 次点完到达证据出现时,下一轮先验通过、不再点第 7 次。"""
    needed = {p['frame'] for p in fail_phases} | {p['frame'] for p in sixth_ok_phases}
    _require_screens(test_context, list(needed))

    # 1) 到达证据始终不出现 → 点满上限转失败,不再点第 7 次
    fixture_controller.set_phases(fail_phases)
    op_fail = _WatchedClaim(test_context, mode='forgotten_hall')
    op_fail._init_watchdog()
    res_fail = _run_execute(test_context, op_fail)
    fail_clicks = _count_clicks_in_area(
        test_context, fixture_controller, target_screen, target_area)
    assert not res_fail.success, (
        f'{case_id}: 到达证据不出现应转失败,实际 success=True')
    assert fail_clicks == _WAIT_CLICK_LIMIT, (
        f'{case_id}: 应点满 {_WAIT_CLICK_LIMIT} 次即停,实际={fail_clicks}')

    # 2) 第 6 次点完到达证据出现 → 验得到并成功,不再点第 7 次
    fixture_controller.recorded_clicks.clear()
    fixture_controller.set_phases(sixth_ok_phases)
    op_ok = _WatchedClaim(test_context, mode='forgotten_hall')
    op_ok._init_watchdog()
    res_ok = _run_execute(test_context, op_ok)
    ok_clicks = _count_clicks_in_area(
        test_context, fixture_controller, target_screen, target_area)
    assert res_ok.success, (
        f'{case_id}: 第 {_WAIT_CLICK_LIMIT} 次点完切帧应成功,实际 status={res_ok.status!r}')
    assert ok_clicks == _WAIT_CLICK_LIMIT, (
        f'{case_id}: 第 {_WAIT_CLICK_LIMIT} 次点完后不应再点第 7 次,实际={ok_clicks}')

