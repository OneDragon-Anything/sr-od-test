"""主角光环选择 op 剧本集(CwScreenAuraSelect;迭代 2026-11-20-cw-p0-chain
tasks 3.4,design §2.3 op4):

- 剧本 1 = 三步链成功:观察走底层函数(report 落 aura_select_opts 标准名)→
  按前后台下标寻址拖拽源(首发前排槽 1,坐标由 CwSelectProtagonist 从画面档
  槽位 area 现读)→ CwSelectProtagonist 三步链(点卡/拖拽/微距确认)→ 判效
  双锚过(回备战)→ success;拖拽源坐标断言;
- 剧本 2 = 判效 miss 不重试:三步链只发一次(源恒前排槽 1),miss 即 fail;
- 剧本 3 = 目标角色带光环:确认后弹替换确认弹窗,底层 op 第四步固定位置普通点击
  点掉(不识别——弹窗没出来时该位置是备战角色卡,普通点击无害)→ 回备战判效过。
  标准化门纯函数的用例在 obs/test_cw_aura_select_obs.py。

帧资产 = 光环屏归档帧(205441:富翁的梦泡/闪耀蓝星双卡);备战帧 =
现役存档。CwSelectProtagonist 原样消费(点卡点击推进帧序列,拖拽/
微距走 mock 记录)。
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

from sr_od.application.currency_war.kernel.cw_game_state import (
    game_state_of,
)
from sr_od.application.currency_war.obs.cw_aura_select_obs import (
    read_preview_slot_points,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_aura_select import (
    CwScreenAuraSelect,
)

_AURA: str = '货币战争-主角光环选择'
#: 光环屏归档帧(左=富翁的梦泡,右=闪耀蓝星;预览卡前排 4 后排 6)。
_F_AURA: tuple[str, str] = (_AURA, 'default')
#: 备战帧(判效的落点:普通 / 满级——等级满 10 级,左下显示「满级」)。
_F_PREP: tuple[str, str] = ('货币战争-备战', 'deployed_2star')
_F_PREP_MAX_LEVEL: tuple[str, str] = ('货币战争-备战', '奇兽花园横幅-后台9格满编')


def _require_frames(test_context: SrTestContext, *frames: tuple[str, str]) -> None:
    for screen_name, state in (frames or (_F_AURA, _F_PREP)):
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _attach_gs(test_context: SrTestContext,
               monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    match = SimpleNamespace(session=SimpleNamespace(), gs=None)
    monkeypatch.setattr(test_context, 'cw_match', match)
    return match


def _run_op(test_context: SrTestContext, op: CwScreenAuraSelect):
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


@pytest.mark.parametrize('prep_frame', [_F_PREP, _F_PREP_MAX_LEVEL],
                         ids=['普通备战帧', '满级备战帧'])
def test_three_step_chain_reports_then_grabs_idx0_and_verifies(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        prep_frame: tuple[str, str]) -> None:
    """剧本 1 三步链成功:标准化 report → idx 0 拖拽源 → 三步链 →
    判效过(落点是备战画面,框架画面判定)交回。"""
    _require_frames(test_context, _F_AURA, prep_frame)
    _attach_gs(test_context, monkeypatch)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([
        # 光环屏帧:CwSelectProtagonist 点卡(卡-左光环 area 内)推进到备战帧
        {'frame': _F_AURA,
         'exit': ('on_click_in', _AURA, '卡-左光环')},
        {'frame': prep_frame},
    ])
    op = CwScreenAuraSelect(test_context)
    result = _run_op(test_context, op)

    assert result.success, f'三步链成功应 success,实际 {result.status!r}'
    # —— report:标准化标准名 + 中心/拖拽源伴随域
    gs = game_state_of(test_context.cw_match.session)
    assert list(gs.aura_select_opts.value or []) == ['富翁的梦泡', '闪耀蓝星'], \
        (f'光环名应标准化后写入,实际 '
         f'{gs.aura_select_opts.value!r}')
    preview = read_preview_slot_points(test_context, 6)
    assert preview is not None \
        and len(preview['front']) == 4 and len(preview['back']) == 6, \
        f'预览产点应前排 4 + 后排 6 排表(建档直读),实际 {preview!r}'
    # —— 选择落地记账:判效双锚过后按末次抓点槽写 aura_slot(首发
    #    idx 0 = 前排槽 1;与备战帧光标观察同字段同语义)
    assert gs.aura_slot.value == 1, \
        f'判效过后 aura_slot 应按首发抓点落前排槽 1,实际 {gs.aura_slot.value!r}'
    assert gs.aura_slot.source == 'logic', \
        f'选择记账应为逻辑态,实际 {gs.aura_slot.source!r}'
    # —— 选中光环名同拍记账(chosen_aura):名字按序号取自 aura_select_opts
    #    单一源(v1 固定 left = idx 0);消费点 = 上阵规模占用派生
    assert gs.chosen_aura.value == '富翁的梦泡', \
        f'选中光环应记左卡标准名,实际 {gs.chosen_aura.value!r}'
    assert gs.chosen_aura.source == 'logic'
    # —— 拖拽源 = 画面档前排槽 1 产点(前后台下标寻址,v1 固定前排第一)
    assert len(ctrl.recorded_drags) >= 1, \
        f'三步链应含拖拽,实际 {ctrl.recorded_drags}'
    grab = ctrl.recorded_drags[0][0]
    assert grab == (preview['front'][0][0], preview['front'][0][1]), \
        (f'拖拽源应 = 画面档前排槽 1 产点({preview["front"][0]}),'
         f'实际 {grab}')
    # 微距确认拖拽存在(胶囊按钮,静态点击免疫)
    assert len(ctrl.recorded_drags) >= 2, \
        f'三步链应含微距确认拖拽,实际 {ctrl.recorded_drags}'


def _char_drags(ctrl: CwFixtureController) -> list[tuple[int, int] | None]:
    """只取「拖角色入槽」的拖拽起点(预览区 y<900);确认钮的微距拖拽起点在 y≈955,排除。"""
    return [d[0] for d in ctrl.recorded_drags if d[0] is not None and d[0][1] < 900]


def test_verify_miss_fails_without_retry(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """剧本 2 判效 miss 不重试:三步链只发一次(拖拽源恒前排槽 1,不换抓点、
    不换角色),miss 即 fail 交外环;选择记账零写。换抓点重试是给拖拽缺陷打的
    补丁,缺陷在底层 op 修(拖拽时序按货币战争拖拽统一口径)。"""
    _require_frames(test_context)
    _attach_gs(test_context, monkeypatch)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _F_AURA}])   # 无 exit:判效恒 miss
    op = CwScreenAuraSelect(test_context)
    result = _run_op(test_context, op)

    assert not result.success, \
        f'判效 miss 应 fail 交外环,实际 {result.status!r}'
    gs = game_state_of(test_context.cw_match.session)
    assert gs.aura_slot.value is None and gs.chosen_aura.value is None, \
        '判效未过不应写选择记账'
    grabs = _char_drags(ctrl)
    front = read_preview_slot_points(test_context, 6)['front']
    assert grabs == [front[0]], \
        f'应只拖一次且源 = 前排槽 1,实际 {grabs!r}'


def test_replace_popup_is_clicked_away_then_back_to_prep(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """剧本 3 目标角色带光环:确认后弹替换确认弹窗,底层 op 第四步固定位置点掉它
    (不识别弹窗在不在——弹窗没出来时该位置是备战角色卡,普通点击无害),回备战
    判效双锚过 → success。全程只拖一次,弹窗确认位被普通点击一次。"""
    f_popup = ('货币战争-主角光环选择-替换确认', 'nakexia_aura_keep')
    _require_frames(test_context)
    if not test_context.has_screen(*f_popup):
        pytest.skip(f'存档截图缺失:screens/{f_popup[0]}/{f_popup[1]}.webp')
    _attach_gs(test_context, monkeypatch)
    ctrl = CwFixtureController(test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    # 光环帧(观察 / 点卡 / 拖角色 / 确认)→ 弹窗帧(第四步截图)→ 点弹窗确认位后切备战帧(判效)
    ctrl.set_phases([
        {'frame': _F_AURA, 'exit': ('on_polls', 5)},
        {'frame': f_popup, 'exit': ('on_action',)},
        {'frame': _F_PREP},
    ])
    op = CwScreenAuraSelect(test_context)
    result = _run_op(test_context, op)

    assert result.success, f'弹窗被点掉后应回备战成功,实际 {result.status!r}'
    grabs = _char_drags(ctrl)
    assert len(grabs) == 1, f'应只拖一次角色,实际 {grabs!r}'
    popup_confirm = test_context.screen_loader.get_area(
        '货币战争-主角光环选择-替换确认', '按钮-确认').pc_rect.center
    clicks = [c for c in ctrl.recorded_clicks
              if abs(c.x - popup_confirm.x) <= 1 and abs(c.y - popup_confirm.y) <= 1]
    assert len(clicks) == 1, \
        f'应点一次弹窗确认位 {popup_confirm},实际 {ctrl.recorded_clicks!r}'
    # 弹窗确认位是普通点击,不是拖拽(harness 把拖拽终点也记进 clicks,靠 drags 排除)
    assert not [d for d in ctrl.recorded_drags
                if d[1][1] <= popup_confirm.y + 1 and d[1][1] >= popup_confirm.y - 1
                and abs(d[1][0] - popup_confirm.x) <= 6], \
        '弹窗确认位不该用拖拽(备战态下会拖到角色卡)'

