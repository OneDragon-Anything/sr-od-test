"""SimUniApp 模拟宇宙 guide 入口 + 旷宇纷争面板态测试(纯 guide_data + fixture,不跑游戏)。

覆盖:
- ``transport`` 节点依赖的 guide entry(旷宇纷争 / 差分宇宙 / 前往模拟宇宙)应能解析。
- 旷宇纷争入口 fixture → ``in_secondary_ui('旷宇纷争')`` 判定在旷宇纷争 tab。

不跑游戏 / 截图(模拟宇宙挑战消耗体力,核心流程不 mock)。
"""

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import sr_od.application.sim_universe.sim_uni_app as sim_uni_app_module
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.utils.i18_utils import gt
from sr_od.application.sim_universe.sim_uni_app import SimUniApp
from sr_od.application.sim_universe.sim_uni_run_record import SimUniRunRecord
from sr_od.screen_state import common_screen_state


class TestSimUniApp:
    """模拟宇宙:guide 入口解析契约 + 入口面板态。"""

    def test_guide_entry_resolves(self, test_context: SrTestContext) -> None:
        """transport 节点依赖的 guide entry(旷宇纷争 / 差分宇宙 / 前往模拟宇宙)应能解析。"""
        guide = test_context.guide_data

        tab = guide.best_match_tab_by_name(gt('旷宇纷争', 'game'))
        assert tab is not None, 'guide 无「旷宇纷争」tab(sim_universe transport 依赖)'

        category = guide.best_match_category_by_name(gt('差分宇宙', 'game'), tab)
        assert category is not None, 'guide「旷宇纷争」下无「差分宇宙」category'

        mission = guide.best_match_mission_by_name('前往模拟宇宙', category)
        assert mission is not None, 'guide「差分宇宙」下无「前往模拟宇宙」mission(transport 拿不到)'

    def test_kuangyu_entry_in_secondary_ui(self, test_context: SrTestContext) -> None:
        """旷宇纷争入口 fixture → in_secondary_ui('旷宇纷争') 判定在旷宇纷争 tab。"""
        if not test_context.has_screen('星际和平指南', '旷宇纷争'):
            pytest.skip('存档截图缺失:screens/星际和平指南/旷宇纷争.webp')
        screen = test_context.load_screen('星际和平指南', '旷宇纷争')
        assert common_screen_state.in_secondary_ui(test_context, screen, '旷宇纷争'), (
            '应判定在「旷宇纷争」tab'
        )


_WORLD_FRAME: tuple[str, str] = ('大世界-普通', '普通')
_SIM_UNI_FRAME: tuple[str, str] = ('模拟宇宙', '入口-选世界')


class _FakeSubOp:
    """子操作单元替身:记录构造,execute 恒成功。"""

    def __init__(self, ctx: object, *args: object, **kwargs: object) -> None:
        pass

    def execute(self) -> OperationResult:
        return OperationResult(success=True, status='完成')


def _patch_env(monkeypatch: pytest.MonkeyPatch, test_context: SrTestContext,
               frame: tuple[str, str]) -> dict[str, int]:
    """零副作用环境:识别模型不加载、运行记录不落盘、子操作单元全换替身。

    次数标记不写运行记录(读写 YAML 的属性):由测试在应用上直接置 all_finished。

    Returns:
        各子操作单元替身的构造计数(键=类名)。
    """
    monkeypatch.setattr(test_context, 'init_for_sim_uni', lambda: None)
    monkeypatch.setattr(SimUniRunRecord, 'check_and_update_status', lambda self: None)
    monkeypatch.setattr(SimUniRunRecord, 'update_status',
                        lambda self, new_status, only_status=False: None)

    ctrl = FixtureController(ctx=test_context)
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])

    constructed: dict[str, int] = {
        'GuideTransport': 0,
        'BackToNormalWorldPlus': 0,
        'SimUniClaimWeeklyReward': 0,
        'ChooseSimUniNum': 0,
        'ChooseSimUniDiff': 0,
        'SimUniStart': 0,
    }

    def _make_fake(name: str):
        class _CountedSubOp(_FakeSubOp):
            def __init__(self, ctx: object, *args: object, **kwargs: object) -> None:
                constructed[name] += 1

        return _CountedSubOp

    for name in constructed:
        monkeypatch.setattr(sim_uni_app_module, name, _make_fake(name))
    return constructed


def _run_finished_app(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                      frame: tuple[str, str]) -> tuple[OperationResult, dict[str, int]]:
    """构造次数已满的应用并跑到结束,返回 (运行结果, 子操作单元构造计数)。"""
    constructed = _patch_env(monkeypatch, test_context, frame)
    op = SimUniApp(test_context)
    op.need_check_game_win = False  # MockController 环境无真实游戏窗口
    op.all_finished = True  # 次数已满;_check_times 在次数没满时不碰这个标记
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            result = op.execute()
    finally:
        reset_running_state(test_context, op)
    return result, constructed


class TestSimUniAppAllFinished:
    """次数已满时的开局行为(整应用 execute;画面用存档帧,子操作单元替身)。"""

    def test_all_finished_in_world_ends_without_transport(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """启动时次数已满、人在大世界:不传送开局,直接回大世界收尾。"""
        if not test_context.has_screen(*_WORLD_FRAME):
            pytest.skip(f'存档截图缺失:screens/{_WORLD_FRAME[0]}/{_WORLD_FRAME[1]}.webp')

        result, constructed = _run_finished_app(test_context, monkeypatch, _WORLD_FRAME)

        assert result.success, f'应用应成功结束:status={result.status!r}'
        assert constructed['GuideTransport'] == 0, f'不应传送开局:{constructed}'
        assert constructed['BackToNormalWorldPlus'] == 1, f'应回大世界收尾:{constructed}'
        assert constructed['SimUniClaimWeeklyReward'] == 0, f'不在模拟宇宙页面不领奖励:{constructed}'
        assert constructed['ChooseSimUniNum'] == 0 and constructed['SimUniStart'] == 0, (
            f'不应开局:{constructed}'
        )

    def test_all_finished_in_sim_uni_claims_weekly_then_returns(
        self, test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """启动时次数已满、人在模拟宇宙页面:先领每周奖励,再回大世界收尾。"""
        if not test_context.has_screen(*_SIM_UNI_FRAME):
            pytest.skip(f'存档截图缺失:screens/{_SIM_UNI_FRAME[0]}/{_SIM_UNI_FRAME[1]}.webp')

        result, constructed = _run_finished_app(test_context, monkeypatch, _SIM_UNI_FRAME)

        assert result.success, f'应用应成功结束:status={result.status!r}'
        assert constructed['SimUniClaimWeeklyReward'] == 1, f'应先领每周奖励:{constructed}'
        assert constructed['GuideTransport'] == 0, f'不应传送开局:{constructed}'
        assert constructed['BackToNormalWorldPlus'] == 1, f'领完奖励应回大世界:{constructed}'
        assert constructed['ChooseSimUniNum'] == 0 and constructed['SimUniStart'] == 0, (
            f'不应开局:{constructed}'
        )
