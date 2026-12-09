"""SelectBagRelicOp(背包遗器选件导航)流程与守卫测试。

锁的内容(出处 src/sr_od/operations/select_bag_relic.py):
- 构造守卫:部位越界 / 套装名不在遗器数据文件 / 套装无该部位件 / main_stat 未实现
  显式失败;
- 全链流程(fixture 剧本):部位筛选点击 → 漏斗开面板 → 套装选择开弹窗 →
  全部清除清残留 → 扫描滚动后 OCR 命中套装行点行文本中心 → 确认关弹窗 →
  筛选中角标实证 + 部位行复点 → 网格选卡件名核对成功(终点=背包-遗器选中件,
  不执行强化);
- 历史筛选防线:弹窗打开时目标行已勾选(背包筛选跨屏持久的历史态)必须先点
  「全部清除」再勾选——行已勾选时盲点即反选,不清则本次勾选把目标套装反选掉、
  确认后筛选静默丢失(2026-12-10 实机毛病根因,同组件替换侧
  filter_relic_replace.clear_and_pick_set 同款防线),断言清除点击先于勾选点击;
- 筛选实证门:确认筛选后「筛选中」角标状态不符实证口径(有套装意图=未出现)
  不得选卡——重走筛选链一次仍不符则显式失败(首卡恰同名会假 SELECTED,实机
  毛病不许复发);角标第二次出现时恢复选卡(重走链路可自愈);
- 无套装意图:部位筛选后角标离场(列表干净)直达选卡,经核对节点以底部
  强化/重掷按钮出现为选中证据收尾,不经筛选面板链;角标在场(历史筛选压列表,
  首件非部位全列表首件)时先走弹窗清除链把角标清掉再选卡。
- 点卡与读名核对分轮:点卡轮只点击(CLICKED 过渡),核对轮新截图读详情
  ——点后同轮零间隔读名会在详情滞后帧上误判不符、多点下一格,下一轮
  命中目标名时选中高亮已是后点的卡(错位静默选错件)。

fixture 出处:实机摸底帧(2026-11-11 背包-遗器筛选链,进展目录
recon/bag-relic-screen.md),归档 screens/遗器筛选弹窗/(背包侧-* 两帧;
弹窗与遗器替换侧同组件,已合并单档建档);弹窗滚动帧用
「背包侧-已勾选」帧承载扫描命中(静态帧语义:点击坐标与 OCR 行定位的真实性);
「筛选中」角标在场/离场分别用「套装筛选选中件」(角标在场,背包筛选链
实机形态)与「列表默认」(角标离场)承载。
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

from sr_od.application.cultivation.relic.operations.select_bag_relic import (
    SelectBagRelicOp,
)

_BAG_FRAME = ('背包-遗器', '列表默认')
_BAG_SELECTED_FRAME = ('背包-遗器', '套装筛选选中件')
_PANEL_FRAME = ('背包-遗器-筛选', '面板打开')
_RULE_LIST_FRAME = ('遗器筛选弹窗', '背包侧-隧洞列表')
_RULE_CHECKED_FRAME = ('遗器筛选弹窗', '背包侧-已勾选')

# 「已勾选」帧上「晨昏交界的翔鹰」行文本 OCR 中心 (628,480),外扩容错
_SET_ROW_RECT = [527, 455, 735, 505]


class _WatchedSelectBagRelic(WatchdogOperationMixin, SelectBagRelicOp):
    """带看门狗的流程测试 op(轮次超限自动停,防剧本错配死循环)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext, set_name: str | None = '晨昏交界的翔鹰') -> None:
        SelectBagRelicOp.__init__(self, ctx, pos=1, set_name=set_name)
        self.need_check_game_win = False  # execute 期才读,实例属性即可关掉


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


def _first_click_idx_in_rect(
    fixture_controller: FixtureController, rect: list[int],
) -> int | None:
    """第一条落在矩形内的点击的序号(无则 None),供「先清后勾」顺序断言。"""
    x1, y1, x2, y2 = rect
    for i, p in enumerate(fixture_controller.recorded_clicks):
        if x1 <= p.x <= x2 and y1 <= p.y <= y2:
            return i
    return None


def test_construction_guards(test_context: SrTestContext) -> None:
    """构造守卫:部位越界/套装表外/套装无该部位件/main_stat 未实现均显式失败;
    表内意图解析出单件名(set+pos 唯一确定)。"""
    with pytest.raises(ValueError, match='超出 1-6'):
        SelectBagRelicOp(test_context, pos=0)
    with pytest.raises(ValueError, match='不在遗器数据文件'):
        SelectBagRelicOp(test_context, pos=1, set_name='不存在的套装')
    with pytest.raises(ValueError, match='无部位'):
        SelectBagRelicOp(test_context, pos=5, set_name='晨昏交界的翔鹰')
    with pytest.raises(ValueError, match='main_stat'):
        SelectBagRelicOp(test_context, pos=1, main_stat='速度')
    op = SelectBagRelicOp(test_context, pos=1, set_name='晨昏交界的翔鹰')
    assert op._piece_name == '翔鹰的长喙头盔'


def test_full_chain_selects_filtered_piece(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """套装意图全链:部位筛选 → 漏斗开面板 → 套装选择开弹窗 → 全部清除清残留 →
    扫描(滚动一屏后)OCR 命中点行文本中心 → 确认关弹窗 → 角标实证 + 部位行
    复点 → 网格选卡件名核对成功。

    锁:筛选链逐节点点击缺一即落空(全部清除是历史筛选防线、角标实证 + 部位
    复点是选卡前置门,选卡件名核对是最终防线);弹窗滚动后只点行文本中心
    (实机坑:滚动后点击系统性偏移一行)。"""
    frames = [_BAG_FRAME, _PANEL_FRAME, _RULE_LIST_FRAME,
              _RULE_CHECKED_FRAME, _BAG_SELECTED_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '按钮-筛选漏斗')},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '背包-遗器-筛选', '按钮-套装选择')},
        # 弹窗打开先点全部清除清残留(点击落在清除钮即推进,弹窗保持打开)
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_click_in', '遗器筛选弹窗', '按钮-全部清除')},
        # 隧洞列表首屏无目标套装 → 扫描拖拽滚动,一次截图后推进到已勾选帧
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _RULE_CHECKED_FRAME, 'exit': ('on_click_in', _SET_ROW_RECT)},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-确认')},
        # 确认后角标在场 = 筛选生效实证,部位行复点推进到最终帧
        {'frame': _BAG_SELECTED_FRAME,
         'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_SELECTED_FRAME},
    ])
    op = _WatchedSelectBagRelic(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success, (
        f'选件全链未成功:status={result.status!r} message={result.message!r} '
        f'phase_idx={fixture_controller.phase_idx} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert result.status == 'SELECTED', f'应以选中件收尾:status={result.status!r}'
    assert fixture_controller.phase_idx == 8, (
        f'应推进到筛选后选中件帧:phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.click_hit_area('背包-遗器', '部位筛选-头部'), \
        '部位筛选点击缺失'
    assert fixture_controller.click_hit_area('背包-遗器', '按钮-筛选漏斗'), \
        '漏斗点击缺失(面板未打开)'
    assert fixture_controller.click_hit_area('背包-遗器-筛选', '按钮-套装选择'), \
        '套装选择点击缺失(弹窗未打开)'
    assert fixture_controller.click_hit_area('遗器筛选弹窗', '按钮-全部清除'), \
        '全部清除点击缺失(历史筛选未清,已勾选行盲点即反选)'
    row_clicked = any(
        _SET_ROW_RECT[0] <= p.x <= _SET_ROW_RECT[2]
        and _SET_ROW_RECT[1] <= p.y <= _SET_ROW_RECT[3]
        for p in fixture_controller.recorded_clicks)
    assert row_clicked, f'套装行文本中心点击缺失:{fixture_controller.recorded_clicks}'
    assert fixture_controller.click_hit_area('遗器筛选弹窗', '按钮-确认'), \
        '确认点击缺失(筛选未提交)'


def test_clear_precedes_set_pick(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """历史筛选防线:弹窗打开时目标行已勾选(历史筛选持久态)必须先点「全部
    清除」再勾选目标行——行已勾选时盲点即反选,不清则本次勾选把目标套装反选
    掉、确认后筛选静默丢失(2026-12-10 实机毛病根因:三次重跑才筛出来)。

    锁的故障形态:无清除节点的旧形态在本剧本收不到全部清除点击(顺序断言
    无从成立);先勾后清的错误顺序同理落红。剧本:弹窗直接开在「已勾选」帧
    (历史筛选在场),清除点击推进后扫描同帧命中勾选。"""
    frames = [_BAG_FRAME, _PANEL_FRAME, _RULE_CHECKED_FRAME, _BAG_SELECTED_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '按钮-筛选漏斗')},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '背包-遗器-筛选', '按钮-套装选择')},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-全部清除')},
        {'frame': _RULE_CHECKED_FRAME, 'exit': ('on_click_in', _SET_ROW_RECT)},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-确认')},
        {'frame': _BAG_SELECTED_FRAME,
         'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_SELECTED_FRAME},
    ])
    op = _WatchedSelectBagRelic(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == 'SELECTED', (
        f'历史筛选场景应清残留后选中收尾:status={result.status!r} '
        f'message={result.message!r} phase_idx={fixture_controller.phase_idx}')
    clear_area = test_context.screen_loader.get_area('遗器筛选弹窗', '按钮-全部清除')
    clear_rect = [clear_area.pc_rect.x1, clear_area.pc_rect.y1,
                  clear_area.pc_rect.x2, clear_area.pc_rect.y2]
    clear_idx = _first_click_idx_in_rect(fixture_controller, clear_rect)
    row_idx = _first_click_idx_in_rect(fixture_controller, _SET_ROW_RECT)
    assert clear_idx is not None, \
        f'全部清除点击缺失(已勾选行盲点即反选):{fixture_controller.recorded_clicks}'
    assert row_idx is not None, \
        f'套装行点击缺失:{fixture_controller.recorded_clicks}'
    assert clear_idx < row_idx, (
        f'必须先点全部清除再勾选套装行(顺序反了=把目标行反选掉):'
        f'clear_idx={clear_idx} row_idx={row_idx} '
        f'clicks={fixture_controller.recorded_clicks}')


def test_filter_unverified_never_selects(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """筛选实证门(核心锁):确认筛选后「筛选中」角标未出现 = 筛选未实证生效,
    不得选卡——重走筛选链一次仍不符则显式失败,一张卡都不许点。

    锁的故障形态:无实证门的旧形态在筛选丢失时照点首卡,首卡恰同名即假
    SELECTED(2026-12-10 实机毛病:选中的是别人穿的 +15 同名件)。剧本:两次
    筛选链确认后帧都停「列表默认」(角标离场)——第一次触发重走链,第二次
    耗尽预算诚实失败。断言全程零网格卡点击。"""
    frames = [_BAG_FRAME, _PANEL_FRAME, _RULE_LIST_FRAME,
              _RULE_CHECKED_FRAME, _BAG_SELECTED_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '按钮-筛选漏斗')},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '背包-遗器-筛选', '按钮-套装选择')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_click_in', '遗器筛选弹窗', '按钮-全部清除')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _RULE_CHECKED_FRAME, 'exit': ('on_click_in', _SET_ROW_RECT)},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-确认')},
        # 第一次确认后角标未出现(筛选丢失)→ 实证不符,重走筛选链
        {'frame': _BAG_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '按钮-筛选漏斗')},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '背包-遗器-筛选', '按钮-套装选择')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_click_in', '遗器筛选弹窗', '按钮-全部清除')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _RULE_CHECKED_FRAME, 'exit': ('on_click_in', _SET_ROW_RECT)},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-确认')},
        # 第二次确认后角标仍未出现 → 预算耗尽,诚实失败
        {'frame': _BAG_FRAME},
    ])
    op = _WatchedSelectBagRelic(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, (
        f'筛选未实证不得报成功:status={result.status!r} '
        f'phase_idx={fixture_controller.phase_idx}')
    assert '筛选中' in (result.status or ''), (
        f'失败信息应指明筛选实证不符:{result.status!r}')
    card_centers = [op._card_center(i) for i in range(16)]
    card_clicks = [p for p in fixture_controller.recorded_clicks
                   if any(p.x == int(c.x) and p.y == int(c.y) for c in card_centers)]
    assert card_clicks == [], (
        f'筛选未实证不得点任何卡(首卡恰同名会假 SELECTED):'
        f'card_clicks={card_clicks} clicks={fixture_controller.recorded_clicks}')


def test_filter_retry_recovers_when_badge_appears(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """筛选实证门自愈:第一次确认后角标未出现 → 重走筛选链(漏斗重开面板),
    第二次角标出现 → 恢复选卡并 SELECTED。

    锁的故障形态:重走边(FILTER_RETRY → 打开筛选面板)断线时链条走不到
    第二轮(看门狗停或假道选卡);预算语义(第一次不符重走、不许立即失败)
    在此锁定。"""
    frames = [_BAG_FRAME, _PANEL_FRAME, _RULE_LIST_FRAME,
              _RULE_CHECKED_FRAME, _BAG_SELECTED_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '按钮-筛选漏斗')},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '背包-遗器-筛选', '按钮-套装选择')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_click_in', '遗器筛选弹窗', '按钮-全部清除')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _RULE_CHECKED_FRAME, 'exit': ('on_click_in', _SET_ROW_RECT)},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-确认')},
        # 第一次确认后角标未出现 → 重走筛选链
        {'frame': _BAG_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '按钮-筛选漏斗')},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '背包-遗器-筛选', '按钮-套装选择')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_click_in', '遗器筛选弹窗', '按钮-全部清除')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _RULE_CHECKED_FRAME, 'exit': ('on_click_in', _SET_ROW_RECT)},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-确认')},
        # 第二次确认后角标出现 → 实证通过,部位行复点后选卡
        {'frame': _BAG_SELECTED_FRAME,
         'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_SELECTED_FRAME},
    ])
    op = _WatchedSelectBagRelic(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == 'SELECTED', (
        f'重走筛选链后应恢复选中收尾:status={result.status!r} '
        f'message={result.message!r} phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.phase_idx == 15, (
        f'应走到第二次筛选后的选中件帧:phase_idx={fixture_controller.phase_idx}')
    funnel_area = test_context.screen_loader.get_area('背包-遗器', '按钮-筛选漏斗')
    funnel_rect = [funnel_area.pc_rect.x1, funnel_area.pc_rect.y1,
                   funnel_area.pc_rect.x2, funnel_area.pc_rect.y2]
    funnel_click_count = sum(
        1 for p in fixture_controller.recorded_clicks
        if funnel_rect[0] <= p.x <= funnel_rect[2]
        and funnel_rect[1] <= p.y <= funnel_rect[3])
    assert funnel_click_count >= 2, (
        f'重走链应重开筛选面板(漏斗至少点两次):'
        f'funnel_click_count={funnel_click_count} '
        f'clicks={fixture_controller.recorded_clicks}')


def test_card_click_and_verify_split_rounds(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """点卡与读名核对分轮(详情滞后帧竞态锁):点卡后详情仍显示旧件名,
    再一帧才显示新选中件名 —— 点卡轮只点击(CLICKED 过渡),核对轮重新
    截图读到新帧目标件名,只点第 1 格卡即选中。

    锁的故障形态:点后同轮零间隔读名 → 滞后帧读到旧件名 → 误判不符多点
    下一格 → 下一轮命中目标名时选中高亮已是后点的卡(错位静默选错件,
    下游强化消耗真实材料)。断言网格卡点击恰 1 次且落在第 1 格:零间隔读
    的旧形态在本剧本会落 2 次(滞后帧误判多推进一格)。

    剧本:筛选链复用全链前置;确认筛选后先停「套装筛选选中件」帧过实证门
    (角标在场 + 部位行复点),再滞留「列表默认」帧(旧详情,轮询 2 次 =
    点卡轮轮前截图 1 次 + 核对轮轮前截图 1 次)后切「套装筛选选中件」帧
    (新详情)。"""
    frames = [_BAG_FRAME, _PANEL_FRAME, _RULE_LIST_FRAME,
              _RULE_CHECKED_FRAME, _BAG_SELECTED_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '按钮-筛选漏斗')},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '背包-遗器-筛选', '按钮-套装选择')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_click_in', '遗器筛选弹窗', '按钮-全部清除')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_polls', 1)},
        {'frame': _RULE_CHECKED_FRAME, 'exit': ('on_click_in', _SET_ROW_RECT)},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-确认')},
        {'frame': _BAG_SELECTED_FRAME,
         'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        # 点卡后详情滞后帧:仍显示点卡前的旧详情;滞留 2 次轮询(点卡轮轮前
        # 截图 1 次 + 核对轮轮前截图 1 次)后才切新详情帧 —— 核对轮的读名
        # 截图落在新帧上,分轮新形态读不到滞后帧
        {'frame': _BAG_FRAME, 'exit': ('on_polls', 2)},
        {'frame': _BAG_SELECTED_FRAME},
    ])
    op = _WatchedSelectBagRelic(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == 'SELECTED', (
        f'滞后帧场景应选中收尾:status={result.status!r} '
        f'message={result.message!r} phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.phase_idx == 9, (
        f'核对应读到滞后后的新详情帧:phase_idx={fixture_controller.phase_idx}')
    card_centers = [op._card_center(i) for i in range(2)]
    card_clicks = [p for p in fixture_controller.recorded_clicks
                   if any(p.x == int(c.x) and p.y == int(c.y) for c in card_centers)]
    assert len(card_clicks) == 1 and card_clicks[0].x == int(card_centers[0].x) \
        and card_clicks[0].y == int(card_centers[0].y), (
        f'应只点第 1 格卡(滞后帧误判会多点下一格):'
        f'card_clicks={card_clicks} clicks={fixture_controller.recorded_clicks}')


def test_no_set_path_skips_filter_chain(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """无套装意图:部位筛选后角标离场(列表干净)直达选卡,底部重掷按钮出现
    即选中证据(选中态帧),不开筛选面板、不开弹窗。"""
    _require_screens(test_context, [_BAG_FRAME])
    fixture_controller.set_phases([
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_FRAME},
    ])
    op = _WatchedSelectBagRelic(test_context, set_name=None)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == 'SELECTED', (
        f'无套装路径应选中收尾:status={result.status!r} '
        f'clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.click_hit_area('背包-遗器', '部位筛选-头部'), \
        '部位筛选点击缺失'
    assert fixture_controller.phase_idx == 1, (
        f'不应有帧推进(漏斗/面板链未走):phase_idx={fixture_controller.phase_idx}')
    assert not fixture_controller.click_hit_area('背包-遗器-筛选', '按钮-套装选择')
    assert not fixture_controller.click_hit_area('遗器筛选弹窗', '按钮-确认')


def test_no_set_stale_filter_cleared_before_select(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """无套装意图 + 历史筛选(「筛选中」角标在场):历史筛选压着列表时首件
    不是部位全列表首件,契约失真——必须先走弹窗清除链把角标清掉(确认后
    角标离场实证)再选首件卡。

    锁的故障形态:不分发历史态的旧形态直接选卡,选中的是历史筛选结果的首件
    (静默违背「该部位列表首件」契约)。剧本:起跑帧带角标(套装筛选选中件),
    清除链走完后停「列表默认」帧(角标离场 + 按钮证据可见)。"""
    _require_screens(test_context, [_BAG_FRAME, _BAG_SELECTED_FRAME])
    fixture_controller.set_phases([
        {'frame': _BAG_SELECTED_FRAME,
         'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_SELECTED_FRAME, 'exit': ('on_click_in', '背包-遗器', '按钮-筛选漏斗')},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '背包-遗器-筛选', '按钮-套装选择')},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-全部清除')},
        {'frame': _RULE_CHECKED_FRAME,
         'exit': ('on_click_in', '遗器筛选弹窗', '按钮-确认')},
        {'frame': _BAG_FRAME},
    ])
    op = _WatchedSelectBagRelic(test_context, set_name=None)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == 'SELECTED', (
        f'无套装意图历史筛选应清除后选中收尾:status={result.status!r} '
        f'message={result.message!r} phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.phase_idx == 5, (
        f'应走到清除后的干净列表帧:phase_idx={fixture_controller.phase_idx}')
    assert fixture_controller.click_hit_area('遗器筛选弹窗', '按钮-全部清除'), \
        '全部清除点击缺失(历史筛选未清,首件非部位全列表首件)'
    assert not any(
        _SET_ROW_RECT[0] <= p.x <= _SET_ROW_RECT[2]
        and _SET_ROW_RECT[1] <= p.y <= _SET_ROW_RECT[3]
        for p in fixture_controller.recorded_clicks), (
        '无套装意图不应勾选套装行(无扫描链)')
    card0 = op._card_center(0)
    first_card_clicks = [p for p in fixture_controller.recorded_clicks
                         if p.x == int(card0.x) and p.y == int(card0.y)]
    assert len(first_card_clicks) == 1, (
        f'清除后应点首件卡一次:first_card_clicks={first_card_clicks} '
        f'clicks={fixture_controller.recorded_clicks}')


def test_none_set_clicks_first_card(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """无套装意图主动选卡锁:None 分支必须点击首件卡,经 CLICKED 过渡由
    核对节点验按钮证据后选中收尾。

    锁的故障形态:None 分支只自增游标从不点击(与「选中该部位列表首件」
    契约不符)——零点击形态要么烧尽重试预算失败(无预选中件时),要么
    复用历史预选中件假成功(选中的未必是首件)。断言网格首件中心恰被
    点击 1 次:零点击旧形态在本剧本收不到任何卡点击。剧本:部位筛选后
    停「列表默认」帧(按钮证据可见,核对节点据此收尾)。"""
    _require_screens(test_context, [_BAG_FRAME])
    fixture_controller.set_phases([
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_FRAME},
    ])
    op = _WatchedSelectBagRelic(test_context, set_name=None)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert result.success and result.status == 'SELECTED', (
        f'None 分支应点首件后选中收尾:status={result.status!r} '
        f'message={result.message!r}')
    assert fixture_controller.phase_idx == 1, (
        f'不应有帧推进(筛选面板链未走):phase_idx={fixture_controller.phase_idx}')
    card0 = op._card_center(0)
    first_card_clicks = [p for p in fixture_controller.recorded_clicks
                         if p.x == int(card0.x) and p.y == int(card0.y)]
    assert len(first_card_clicks) == 1, (
        f'None 分支应主动点击首件卡(零点击自增的旧形态无卡点击):'
        f'first_card_clicks={first_card_clicks} clicks={fixture_controller.recorded_clicks}')
    assert fixture_controller.click_hit_area('背包-遗器', '部位筛选-头部'), \
        '部位筛选点击缺失'


def test_scroll_dead_fails_fast(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """滚动失效防线:弹窗列表画面静止(拖拽后行文本签名不变)时,连续两次
    空滚即显式失败「滚动失效」,不烧尽滚动预算静默空滚(T-20 实机缺陷锁:
    首版参数空滚 8 屏才失败)。

    剧本:筛选链推进到弹窗后画面恒定(终帧无 exit),扫描节点 OCR 恒读同
    一批行 → 拖拽两轮后签名仍不变 → fail。断言拖拽仅 2 次(预算 8 未烧尽)。"""
    frames = [_BAG_FRAME, _PANEL_FRAME, _RULE_LIST_FRAME]
    _require_screens(test_context, frames)
    fixture_controller.set_phases([
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '部位筛选-头部')},
        {'frame': _BAG_FRAME, 'exit': ('on_click_in', '背包-遗器', '按钮-筛选漏斗')},
        {'frame': _PANEL_FRAME, 'exit': ('on_click_in', '背包-遗器-筛选', '按钮-套装选择')},
        {'frame': _RULE_LIST_FRAME, 'exit': ('on_click_in', '遗器筛选弹窗', '按钮-全部清除')},
        {'frame': _RULE_LIST_FRAME},
    ])
    op = _WatchedSelectBagRelic(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, '滚动失效应显式失败'
    assert '滚动失效' in (result.status or ''), \
        f'失败信息应指明滚动失效:{result.status!r}'
    assert fixture_controller.phase_idx == 4, (
        f'应停在弹窗帧:phase_idx={fixture_controller.phase_idx}')
    # 前置链 4 次点击(部位/漏斗/套装选择/全部清除)+ 2 次空滚拖拽 = 6;
    # 旧无防线形态会烧满 8 屏拖拽(=12)
    assert len(fixture_controller.recorded_clicks) <= 8, (
        f'滚动失效应在烧尽预算前快速失败,实际动作数:'
        f'{len(fixture_controller.recorded_clicks)}')


def test_entry_screen_guard(
    test_context: SrTestContext,
    fixture_controller: FixtureController,
) -> None:
    """入口画面级判定:非背包-遗器起点显式失败,零点击(AGENTS §3)。"""
    _require_screens(test_context, [('遗器-替换', 'default')])
    fixture_controller.set_phases([{'frame': ('遗器-替换', 'default')}])
    op = _WatchedSelectBagRelic(test_context)
    op._init_watchdog()
    result = _run_execute(test_context, op)

    assert not result.success, '入口不符应显式失败'
    assert '不在背包-遗器' in (result.status or ''), \
        f'失败信息应指明前置:{result.status!r}'
    assert fixture_controller.recorded_clicks == [], \
        f'入口失败不应有任何点击:{fixture_controller.recorded_clicks}'
