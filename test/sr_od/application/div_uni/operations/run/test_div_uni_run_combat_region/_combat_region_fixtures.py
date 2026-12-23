"""DivUniRunCombatRegion(差分宇宙清完一个战斗区域)流程测试。

fixture 剧本驱动 ``execute()``(假控制器 + 测试仓归档样本图),键帽模板与
交互对象文字走真实识别;识别模型(认攻击框统一走 find_attack_boxes)、
找门板/读门状态、对局探索判定、战斗子 op DivUniEnterFight、找入口子 op
DivUniApproachDoor 全部打桩(按剧本给框/给门/给状态)。

锁的设计约定(出处:被测 op 类 docstring 与层操作单元规范 G19/G20/G30/G32/G33/G36):
- 出生点站着连认 5 次攻击框(贴边半个准星不是每帧都给得出框,一次有框就打);
  打完后先读门,读出醒着直接交给找入口,不再瞎走;
- 往前走是按住前进键边走边认,每一轮认一次就交回框架:记录里「按住前进」
  在「松开前进」之前,认到框先松键、停稳后连认(CONFIRM_POLLS 次),连认
  没了先后退一小步(s)再认一次,退了还没有才接着走;
- 一轮耗时连续 3 轮超预算切小步子(记录里是 ('w', 0.2) 的步),小步子每步
  给按着前进键的时间加 SMALL_STEP_SECONDS,加满 MAX_WALK_SECONDS 才走满;
- 打完一场「往前走」的时间从头数(G20,战后处理清零);
- 门读出醒着或往前走到了门跟前(门板框宽 ≥ NEAR_DOOR_WIDTH_PX / 键帽出现)
  才交给找入口,门睡着接着往前走;找入口带检查回调(认攻击框),路上认到
  先打完再回来找门;
- 攻击框打空(战斗 op 交 STATUS_MISSED):按位置记、这一层里不再信
  (假的认框函数照生产的 ignore 口径过滤),累计 2 次失败;
- 停机、暂停、收尾都不留着前进键:认到框的同一轮记录里「松开前进」紧跟
  在「按住前进」后面,暂停与停机各松一次键,收场后 is_moving 为假;
- 战斗 op 交回以后画面不在对局探索(迟弹的祝福页):由画面识别接住交战斗
  op 再收,不把页面当对局探索继续走;
- 右下角出「随意门」交互提示:按交互键,按过键以后「楼层类型」消失以
  「已进入下一站」成功收场;还没按键时这一帧漏认不算到终点,照按键那一段
  按一次;门前提示是别的字不当失败,继续往前走;
- 走满时间上限直接失败(G32,不回出生点重试),失败文字按最后一次读门的
  结果分「没走到门跟前」与「没看到门板」两条;
- 找入口报「贴到门板上…不出提示」:本 op 读一次门,「门还睡着」与「站在
  门的背面」分开写(G30);
- 键帽在、提示文字连几轮读不出:自己数连看轮数,超过封顶统一失败收尾;
- 失败状态写三样(G33):后半句拼「;这一层做成了:…」或「;这一层还没做成
  别的事」,失败出口各存一张截图(测试仓把存图换成只回文件名的空实现);
- 成功和失败的运行结果 data 里都有三样(DivUniRegionResult);
- 进门按交互键最多 3 次,没反应有界失败。
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

import sr_od.application.div_uni.operations.run.div_uni_run_combat_region as region_mod
from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunContextStateEnum,
)
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.application.div_uni.operations.run.div_uni_approach_door import (
    DivUniApproachDoor,
)
from sr_od.application.div_uni.operations.run.div_uni_enter_fight import (
    DivUniEnterFight,
)
from sr_od.application.div_uni.operations.run.div_uni_run_combat_region import (
    DivUniRunCombatRegion,
)
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    MISSED_BOX_PX,
    AttackBox,
    DivUniRegionResult,
    DoorTarget,
)

_EXPLORE_SPAWN: tuple[str, str] = ('差分宇宙-探索', '首领站出生点')
_EXPLORE_SLEEP_DOOR: tuple[str, str] = ('差分宇宙-探索', '战斗站-出生点-门睡着')
_EXPLORE_AFTER_FIGHT: tuple[str, str] = ('差分宇宙-探索', '第二位面战斗站战后')
_EXPLORE_AWAKE_AFTER_FIGHT: tuple[str, str] = (
    '差分宇宙-探索', '战斗站-打完最后一只-门醒着-远处')
_EXPLORE_DOOR: tuple[str, str] = ('差分宇宙-探索', '战后')
_EXPLORE_DOOR_HINT: tuple[str, str] = ('差分宇宙-探索', '门口F提示')
_EXPLORE_NO_DOOR: tuple[str, str] = ('差分宇宙-探索', '事件站')
_NEXT_STATION: tuple[str, str] = ('差分宇宙-选择下一站', '未选')


def _load_label_overlap_frame():
    """读测试仓 fixtures/div_uni 下的「立体地名牌压住楼层文字」整帧。"""
    from pathlib import Path

    from one_dragon.utils import cv2_utils

    base = Path(__file__).resolve().parent
    for _ in range(8):
        cand = base / 'fixtures' / 'div_uni' / 'explore-label-overlap.webp'
        if cand.exists():
            return cv2_utils.read_image(str(cand))
        base = base.parent
    pytest.skip('fixture 缺失:fixtures/div_uni/explore-label-overlap.webp')


class _WatchedDivUniRunCombatRegion(WatchdogOperationMixin, DivUniRunCombatRegion):
    """带看门狗的被测 op(剧本错配时有界失败,防测试死循环)。"""

    watchdog_max_rounds: int = 200

    def __init__(self, ctx: SrTestContext, **kwargs) -> None:
        DivUniRunCombatRegion.__init__(self, ctx, **kwargs)
        self.need_check_game_win = False  # 测试无游戏窗口,execute 期才读


def _box(cx: int, cy: int) -> AttackBox:
    """构造中心在 (cx, cy) 的整框攻击框(假认框函数用,坐标都在画面内)。"""
    return AttackBox(x1=cx - 30, y1=cy - 30, x2=cx + 30, y2=cy + 30,
                     cx=cx, cy=cy, score=0.9,
                     category='界面提示可攻击', at_edge=False)


def _edge_box() -> AttackBox:
    """贴着画面左缘的半个准星(战后第二只的标记,得分低也要认)。"""
    return AttackBox(x1=0, y1=765, x2=29, y2=829, cx=14, cy=797, score=0.32,
                     category='界面提示可攻击', at_edge=True)


def _door(width: int) -> DoorTarget:
    """构造指定框宽的门板框(假找门板函数用;框高 300,不到贴门判据)。"""
    x1 = 960 - width // 2
    return DoorTarget(x1=x1, y1=200, x2=x1 + width, y2=500)


class _StubBoxFinder:
    """认框函数替身:按剧本逐次给框,条目用尽后重复最后一条;照生产函数的
    口径先按 ignore 过滤(打空过的位置不再信),并记录每次调用收到的框与
    ignore 供断言。on_call 在每次调用后收到调用序号(松键纪律那条用它发
    暂停/停机)。"""

    def __init__(self, script: list[list[AttackBox]],
                 on_call: Callable[[int], None] | None = None) -> None:
        self.script: list[list[AttackBox]] = script
        self.on_call: Callable[[int], None] | None = on_call
        self.calls: list[tuple[list[AttackBox], tuple[tuple[int, int], ...]]] = []

    def find_attack_boxes(self, ctx, screen, screenshot_time: float,
                          ignore: tuple[tuple[int, int], ...] = ()) -> list[AttackBox]:
        idx = min(len(self.calls), len(self.script) - 1)
        boxes = self.script[idx]
        self.calls.append((list(boxes), tuple(ignore)))
        if self.on_call is not None:
            self.on_call(len(self.calls) - 1)
        return [b for b in boxes
                if all((b.cx - px) ** 2 + (b.cy - py) ** 2 > MISSED_BOX_PX ** 2
                       for px, py in ignore)]


class _StubDoor:
    """找门板/读门状态替身:按帧给剧本(帧对象 id → 逐次条目,用尽后重复
    最后一条),find_pink_door 与 read_door_state 各自按调用顺序取自己那张;
    没登记的帧交 (None, None, '')。记录逐次结果供断言。"""

    def __init__(self, doors: dict[int, list[DoorTarget | None]],
                 states: dict[int, list[tuple[str | None, str]]]) -> None:
        self._doors: dict[int, list[DoorTarget | None]] = doors
        self._states: dict[int, list[tuple[str | None, str]]] = states
        self._door_cursor: dict[int, int] = {}
        self._state_cursor: dict[int, int] = {}
        self.find_calls: list[int] = []  # 每次 find 用的帧对象 id
        self.read_calls: list[tuple[int, str | None, str]] = []  # (帧 id, 状态, 依据)

    @staticmethod
    def _next(table: dict[int, list], cursors: dict[int, int],
              frame_id: int, default: object) -> object:
        entries = table.get(frame_id)
        if not entries:
            return default
        idx = cursors.get(frame_id, 0)
        if idx < len(entries) - 1:
            cursors[frame_id] = idx + 1
        return entries[idx]

    def find_pink_door(self, ctx, screen) -> DoorTarget | None:
        door = self._next(self._doors, self._door_cursor, id(screen), None)
        self.find_calls.append(id(screen))
        return door  # type: ignore[return-value]

    def read_door_state(self, screen, door: DoorTarget) -> tuple[str | None, str]:
        state, note = self._next(self._states, self._state_cursor,
                                 id(screen), (None, ''))
        self.read_calls.append((id(screen), state, note))
        return state, note  # type: ignore[return-value]


class _StubExplore:
    """对局探索判定替身:按帧给逐次结果(用尽后重复最后一条),没登记的帧
    按 false_ids 给(登记了的帧 False,如「选择下一站」),其余 True。
    记录逐次 (帧 id, 结果) 供断言。"""

    def __init__(self, scripts: dict[int, list[bool]],
                 false_ids: set[int]) -> None:
        self._scripts: dict[int, list[bool]] = scripts
        self._false_ids: set[int] = false_ids
        self._cursor: dict[int, int] = {}
        self.calls: list[tuple[int, bool]] = []

    def is_in_explore(self, ctx, screen) -> bool:
        frame_id = id(screen)
        entries = self._scripts.get(frame_id)
        if entries:
            idx = self._cursor.get(frame_id, 0)
            if idx < len(entries) - 1:
                self._cursor[frame_id] = idx + 1
            result = entries[idx]
        else:
            result = frame_id not in self._false_ids
        self.calls.append((frame_id, result))
        return result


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


def _require_screens(test_context: SrTestContext, frames: list[tuple[str, str]]) -> None:
    for frame in frames:
        if not test_context.has_screen(*frame):
            pytest.skip(f'存档截图缺失:screens/{frame[0]}/{frame[1]}.webp')


def _run_execute(test_context: SrTestContext, op) -> object:
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(test_context, op)


class _ResumeOnPauseSleep:
    """暂停空等的 sleep 替身:第一次 sleep 把运行态翻回 RUNNING(生产是
    人工恢复,测试等价翻回),其余属性透传给 fast_sleep 装上的替身。"""

    def __init__(self, inner: object, run_context: object) -> None:
        self._inner = inner
        self._rc = run_context
        self._resumed = False

    def sleep(self, seconds: float) -> None:
        if not self._resumed:
            self._resumed = True
            self._rc._run_state = ApplicationRunContextStateEnum.RUNNING  # noqa: SLF001
        self._inner.sleep(seconds)

    def __getattr__(self, name: str):
        return getattr(self._inner, name)


def _run_execute_with_pause_resume(test_context: SrTestContext, op) -> object:
    """跑 execute,暂停空等的第一次 sleep 把运行态翻回 RUNNING(配「按住
    走到一半发暂停 → 松键、恢复后接着走」那条用)。"""
    enter_running_state(test_context)
    try:
        with fast_sleep(op):
            import one_dragon.base.operation.operation as operation_module
            inner = operation_module.time
            operation_module.time = _ResumeOnPauseSleep(
                inner, test_context.run_context)  # type: ignore[assignment]
            try:
                return op.execute()
            finally:
                operation_module.time = inner  # type: ignore[assignment]
    finally:
        reset_running_state(test_context, op)


class _AdvancingTime:
    """测试时钟:从 0 起,每次 time() 前进一步。从 0 起是为了「走满时间」
    的累计精确可判(大数起点的浮点噪声会把「刚好走满」变成不确定)。"""

    def __init__(self, step_seconds: float) -> None:
        self._step: float = step_seconds
        self._now: float = 0.0

    def time(self) -> float:
        self._now += self._step
        return self._now


def _install_advancing_time(monkeypatch: pytest.MonkeyPatch,
                            step_seconds: float) -> _AdvancingTime:
    """把被测 op 的取时间换成假时钟(生产取框架的运行时长,不含暂停)。"""
    clock = _AdvancingTime(step_seconds)
    monkeypatch.setattr(DivUniRunCombatRegion, '_now', lambda self: clock.time())
    return clock


def _install_fakes(
    monkeypatch: pytest.MonkeyPatch,
    boxes: list[list[AttackBox]],
    doors: dict[int, list[DoorTarget | None]] | None = None,
    states: dict[int, list[tuple[str | None, str]]] | None = None,
    explore_scripts: dict[int, list[bool]] | None = None,
    explore_false: set[int] | None = None,
    on_call: Callable[[int], None] | None = None,
) -> tuple[_StubBoxFinder, _StubDoor, _StubExplore]:
    """把认框、找门板/读门状态、对局探索判定全部换成按剧本给数的假函数。"""
    finder = _StubBoxFinder(boxes, on_call)
    monkeypatch.setattr(region_mod, 'find_attack_boxes', finder.find_attack_boxes)
    door = _StubDoor(doors or {}, states or {})
    monkeypatch.setattr(region_mod, 'find_pink_door', door.find_pink_door)
    monkeypatch.setattr(region_mod, 'read_door_state', door.read_door_state)
    explore = _StubExplore(explore_scripts or {}, explore_false or set())
    monkeypatch.setattr(region_mod, 'is_in_explore', explore.is_in_explore)
    return finder, door, explore


def _stub_fight_op(monkeypatch: pytest.MonkeyPatch, record: list[dict],
                   ctrl: FixtureController,
                   results: list[tuple[bool, str, int, bool]] | None = None,
                   success: bool = True, fights_started: int = 1) -> None:
    """战斗子 op 打桩:记录构造参数。results 每项 = (成功, 状态, 场数,
    是否推进剧本画面),用尽后重复最后一条;不传时用旧默认:成功一次、交
    「附近没有敌人了」、记 fights_started 场、推进画面。"""

    class _StubFight:
        # 被测 op 在成功/失败分支读 DivUniEnterFight 的收场状态,桩带上同名常量
        STATUS_FINISHED: str = DivUniEnterFight.STATUS_FINISHED
        STATUS_MISSED: str = DivUniEnterFight.STATUS_MISSED

        def __init__(self, ctx, technique_first: bool = False,
                     equation_slot: int = 1) -> None:
            idx = min(len(record), len(results) - 1)  # type: ignore[arg-type]
            spec = results[idx]  # type: ignore[index]
            record.append({'technique_first': technique_first,
                           'equation_slot': equation_slot})
            self.fights_started: int = spec[2]
            self._spec: tuple[bool, str, int, bool] = spec

        def execute(self) -> OperationResult:
            ok, status, _fights, advance = self._spec
            if advance:
                ctrl._advance_phase()
            return OperationResult(success=ok, status=status)

    if results is None:
        results = [(success,
                    DivUniEnterFight.STATUS_NO_ENEMY if success else '战斗收尾失败',
                    fights_started, success)]
    monkeypatch.setattr(region_mod, 'DivUniEnterFight', _StubFight)


def _stub_approach_door(monkeypatch: pytest.MonkeyPatch, ctrl: FixtureController,
                        results: list[tuple[bool, str]],
                        advance: bool = True,
                        ) -> tuple[list[OperationResult], list[object]]:
    """找入口子 op 打桩:按 results 逐次返回(用尽后重复最后一条),成功且
    advance 时推进剧本画面。返回 (调用记录, 每次构造收到的 stop_check)。"""
    calls: list[OperationResult] = []
    stop_checks: list[object] = []

    class _StubApproach:
        # 被测 op 在失败分支读 DivUniApproachDoor.STATUS_AGAINST_NO_PROMPT
        STATUS_AGAINST_NO_PROMPT: str = DivUniApproachDoor.STATUS_AGAINST_NO_PROMPT

        def __init__(self, ctx, stop_check=None) -> None:
            stop_checks.append(stop_check)

        def execute(self) -> OperationResult:
            idx = min(len(calls), len(results) - 1)
            ok, status = results[idx]
            result = OperationResult(success=ok, status=status)
            calls.append(result)
            if ok and advance:
                ctrl._advance_phase()
            return result

    monkeypatch.setattr(region_mod, 'DivUniApproachDoor', _StubApproach)
    return calls, stop_checks


def _stub_approach_door_with_check(monkeypatch: pytest.MonkeyPatch,
                                   ctrl: FixtureController,
                                   max_steps: int) -> list[str | None]:
    """带检查回调的找入口子 op 打桩:execute 每步调一次 stop_check,返回
    非空即以该状态成功收场(原地停下,不推进画面);走满 max_steps 没被拦下
    视为走到门前(推进画面、返回到位)。返回 stop_check 的逐次返回值。"""
    check_results: list[str | None] = []

    class _StubApproachWithCheck:
        # 与 _StubApproach 同因:失败分支会读这个常量
        STATUS_AGAINST_NO_PROMPT: str = DivUniApproachDoor.STATUS_AGAINST_NO_PROMPT

        def __init__(self, ctx, stop_check=None) -> None:
            self.stop_check = stop_check

        def execute(self) -> OperationResult:
            for _ in range(max_steps):
                status = (self.stop_check(ctrl.current_frame)
                          if self.stop_check is not None else None)
                check_results.append(status)
                if status is not None:
                    return OperationResult(success=True, status=status)
            ctrl._advance_phase()
            return OperationResult(success=True, status='已站在随意门正前方')

    monkeypatch.setattr(region_mod, 'DivUniApproachDoor', _StubApproachWithCheck)
    return check_results


def _phase_frame(ctrl: FixtureController, idx: int):
    """取剧本第 idx 个 phase 的帧对象(harness 按帧缓存,与运行时
    last_screenshot 是同一对象,可用同一性比较)。"""
    old_idx = ctrl._phase_idx
    ctrl._phase_idx = idx
    try:
        return ctrl.current_frame
    finally:
        ctrl._phase_idx = old_idx


def _next_station_frame_id(ctrl: FixtureController) -> int:
    """「选择下一站」帧的 id(默认的非对局探索帧,替身判定要回 False)。"""
    for idx, phase in enumerate(ctrl._phases):
        if tuple(phase['frame']) == _NEXT_STATION:
            return id(_phase_frame(ctrl, idx))
    raise AssertionError('剧本里没有「选择下一站」帧')


def _assert_success_data(data: object, done: list[str]) -> None:
    """成功收场的三样:做成了哪些按传入断言,没做成的事为空。"""
    assert isinstance(data, DivUniRegionResult), f'成功应交三样结果:{data!r}'
    assert data.done == done, f'做成了哪些不符:{data.done!r}'
    assert data.failed == [], f'成功不应有没做成的事:{data.failed!r}'
    assert isinstance(data.level_type, str), f'层类型应为字符串:{data.level_type!r}'


def _assert_fail_data(data: object, done: list[str], failed: str) -> None:
    """失败收场的三样:做成了哪些、没做成的事(一条)按传入断言。"""
    assert isinstance(data, DivUniRegionResult), f'失败应交三样结果:{data!r}'
    assert data.done == done, f'做成了哪些不符:{data.done!r}'
    assert data.failed == [failed], f'没做成的事不符:{data.failed!r}'
    assert isinstance(data.level_type, str), f'层类型应为字符串:{data.level_type!r}'


def _hold_moves(ctrl: FixtureController) -> list[tuple]:
    """记录里的按住/松开前进键条目(走路步断言用)。"""
    return [m for m in ctrl.recorded_moves
            if m[0] in ('按住前进', '松开前进')]
