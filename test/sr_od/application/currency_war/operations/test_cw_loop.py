"""CwLoop 分发包装与外环 fail 防线测试(loop 镜像锚)。

锁设计约定(契约单一源 = ``cw_loop.py::CwLoop._dispatch_screen_op`` docstring
防线出口契约段 + skill ``references/flow/guards.md`` §1):

- ``op_fail_redispatch_tick`` 四态:推进型 ok 归零 / 清理型 ok 保窗 /
  同键累加 / 异键归一(防线计数根语义,链形归组修复依赖这四态);
- 清理型成功不清零计数窗(活锁根治):fail ↔ 清理型 ok 交替形态的计数
  能累到 ``OP_FAIL_REDISPATCH_LIMIT`` 响亮出口(实证活锁形态 = 备战环
  情报采集 fail 与位面详情关闭 ok 交替,旧「任一 ok 即归零」下永无出口);
- 推进型成功清零照旧(主路径不回归):真失败 → 重派 → 成功 → 继续的
  正向面原样;
- 链形分支(投资环境链)分岔按真实 op 契约判:画面 op 的 ``execute`` 回
  ``OperationResult``,分派包装把普通 fail 映射成 ``round_wait``,链首经
  ``on_result`` 捕获的 ok 分岔——环境 op 普通 fail 本帧不派链尾、交回
  下帧重派(guards.md §1);粘滞 fail(app 主路径默认)两 dispatch 同
  ``chain_key`` 归组,每直调烧 1 次 fail 事件(仅链首),第 5 直调链首
  达限 → 防线交接 ``round_success``(status 以 ``STATUS_HANDOFF_PREFIX``
  开头,后缀 = 计数键)经链首双条件透传为分支出口;
- 委托清理模式(``cleanup_delegate=True``,route⑤ 专用):耗尽维持
  ``round_fail`` 现状语义(exit 节点重试承接),链尾同样零派发;
- 链形分支 ok 归零:环境 op 成功 → 链尾(等待 1-1)照跑,链尾 ok(备战
  就绪)= 画面证实推进 → 整窗归零,粘滞不跨情节带病累加;
- 单发分支计数键 = journal 名(``chain_key`` 缺省 None 逐位不变),与
  链形键隔离。

演法(粘滞形态无法实机复现,按剧本演):粘滞用例走真实环境 op——投资
环境帧喂 OCR 假件「投资环境标题」,标题在入口门区内命中(过观察门)、
又在卡名过滤带外被剔除 → act 节点「空候选 OCR 读缺」fail,与现役申报
的 fail 点一致;链尾派发与否由链尾替身的构造记录观察,链尾自身行为
归各自用例(成功链用例用剧本替身驱动链首、真链尾跑备战帧)。
"""

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    FixtureController,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)
from test.harness.run_id_clock import advancing_run_clock

from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.operation.operation_round_result import (
    OperationRoundResult,
    OperationRoundResultEnum,
)
from sr_od.application.currency_war.currency_war_config import CurrencyWarConfig
from sr_od.application.currency_war.operations import cw_loop as cw_loop_module
from sr_od.application.currency_war.operations.cw_entry import cw_entry_exit
from sr_od.application.currency_war.operations.cw_entry.cw_entry_exit import (
    CwEntryExit,
)
from sr_od.application.currency_war.operations.cw_loop import (
    STATUS_HANDOFF_PREFIX,
    STATUS_LOBBY_DONE,
    CwLoop,
    op_fail_redispatch_tick,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_battle_wait import (
    SettlementState,
)

#: 投资环境归档帧(3 选 1 modal,认不出备战画面——链尾粘滞 fail 的物理前提)。
_INVEST_FRAME: tuple[str, str] = ('货币战争-投资环境', 'default')
#: 备战归档帧(框架认得出备战画面——链尾 ok 归零的物理前提)。
_PREP_FRAME: tuple[str, str] = ('货币战争-备战', 'deployed_2star')

#: 链形分支的链级计数键(与生产接线同值,单一源 = cw_loop.py 投资环境分支)。
_CHAIN_KEY = '投资环境链'


class _StubOp:
    """dispatch 包装直驱假件:``execute`` 返回带 success/status 的轻结果
    (非 OperationRoundResult 型 → ok 判定走 OperationResult.success 面,
    与生产画面 op 收敛形态同构)。"""

    def __init__(self, ok: bool, status: str = 'stub') -> None:
        self._ok = ok
        self._status = status

    def execute(self):
        return SimpleNamespace(success=self._ok, status=self._status)


def _make_dispatch_shell(test_context: SrTestContext,
                         monkeypatch: pytest.MonkeyPatch, tmp_path,
                         cleanup_delegate: bool = False) -> CwLoop:
    """防线直驱最小壳(先例 = ``_make_shell`` 的 ``__new__`` 形;假件 op
    不走识别链,免 OCR 桩):留证桩 + 项目根重定向零落盘,
    ``last_screenshot=None`` 使防线 ``op_fail_cap`` 截图走框架 None 早退。"""
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_loop.'
        'save_decision_frame', lambda *a, **k: None)
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.decision_frame_hooks.'
        'get_project_root', lambda: tmp_path)
    shell = CwLoop.__new__(CwLoop)
    shell.ctx = test_context
    shell.last_screenshot = None
    shell._cleanup_delegate = cleanup_delegate
    return shell


def _require_screens(test_context: SrTestContext) -> None:
    """存档缺失 skip(采到后自动恢复),不 error。"""
    for screen_name, state in (_INVEST_FRAME, _PREP_FRAME):
        if not test_context.has_screen(screen_name, state):
            pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')


def _area_center(test_context: SrTestContext,
                 screen_name: str, area_name: str) -> tuple[int, int]:
    """建档区域中心(假件文本锚定在识别区中心,天然落入 rect 过滤)。"""
    area = test_context.screen_loader.get_area(screen_name, area_name)
    assert area is not None, f'画面档区域缺失: {screen_name}.{area_name}'
    rect = area.pc_rect
    return (rect.x1 + rect.x2) // 2, (rect.y1 + rect.y2) // 2


def _overlap_in_zone(hit_rect, zone) -> float:
    """假件矩形落入识别区的面积占比(复刻生产 ``get_ocr_result_list`` 的
    rect 过滤口径:文本矩形 ≥70% 在识别区内才返回)。"""
    ix1, iy1 = max(hit_rect.x1, zone.x1), max(hit_rect.y1, zone.y1)
    ix2, iy2 = min(hit_rect.x2, zone.x2), min(hit_rect.y2, zone.y2)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    base = (hit_rect.x2 - hit_rect.x1) * (hit_rect.y2 - hit_rect.y1)
    return ((ix2 - ix1) * (iy2 - iy1)) / base


def _install_ocr_stub(monkeypatch: pytest.MonkeyPatch,
                      test_context: SrTestContext,
                      entries_by_frame: dict[int, list[
                          tuple[str, int, int] | tuple[str, int, int, int, int]]],
                      ) -> None:
    """按帧分流的 OCR 假件,挂 ``get_ocr_result_list`` 单点——入口门
    (``find_area``)与卡名读法(``read_invest_env_card_names``)/刷新计数的共同底层汇点,
    桩一处两个消费面同源;缺省帧回空(识别恒 miss,失败形态干净)。
    条目 ``(文字, cx, cy)`` 的识别框固定 120×30;识别区比它窄时用
    ``(文字, cx, cy, 宽, 高)`` 给小一号的框,否则过不了「七成在区内」的过滤。"""
    def _stub(image, color_range=None, rect=None, crop_first=False,
              threshold=0, merge_line_distance=-1):
        out = []
        for entry in entries_by_frame.get(id(image), []):
            text, cx, cy, *size = entry
            w, h = (size[0], size[1]) if size else (120, 30)
            hit = OcrMatchResult(c=1.0, x=cx - w // 2, y=cy - h // 2, w=w, h=h,
                                 data=text)
            if rect is None or _overlap_in_zone(hit.rect, rect) > 0.7:
                out.append(hit)
        return out

    monkeypatch.setattr(test_context.ocr_service, 'get_ocr_result_list', _stub)


def _make_shell(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
                tmp_path, cleanup_delegate: bool = False,
                ) -> tuple[FixtureController, CwLoop]:
    """最小壳 + 零落盘桩面组装(先例 = test_cw_start_battle_action 弹窗主
    路径):``CwLoop.__new__`` 直调分派层,``_op_fail_streak_*`` 靠 getattr
    缺省自起;``last_screenshot=None`` 使防线 ``op_fail_cap`` 截图走框架
    None 早退(零落盘)。``cleanup_delegate`` = 耗尽出口模式开关
    (__new__ 不走 ``__init__``,由本组装显式落位;缺省 False 与生产构造
    默认一致,True = route⑤ 委托清理模式用例)。"""
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    # 让 controller 帧缓存持有两帧并取回对象引用,供 OCR 假件按 id(image) 分流
    #(帧缓存按 (画面, 子态) 键控返回同一数组,识别链拿到的就是桩登记的那份)。
    ctrl.set_phases([{'frame': _INVEST_FRAME}])
    frame_invest = ctrl.current_frame
    ctrl.set_phases([{'frame': _PREP_FRAME}])
    frame_prep = ctrl.current_frame
    invest_cx, invest_cy = _area_center(
        test_context, '货币战争-投资环境', '标识-投资环境')
    battle_c = _area_center(test_context, '货币战争-备战', '按钮-出战')
    front_c = _area_center(test_context, '货币战争-备战', '标识-前台区域')
    back_c = _area_center(test_context, '货币战争-备战', '标识-后台区域')
    _install_ocr_stub(monkeypatch, test_context, {
        # 投资环境帧:标题文本——门区内命中(过观察门);标题不在「读区-环境名横带」里
        # → 卡名读法(``read_invest_env_card_names``)一张都没读到
        # → act「空候选 OCR 读缺」fail(fail 点与现役申报一致)。
        id(frame_invest): [('投资环境', invest_cx, invest_cy)],
        # 备战帧:备战的三个识别标志——链尾(等待 1-1)靠框架认出备战画面判就绪
        # → 链尾 ok(归零场景的通路)。「出战」钮区宽 66,识别框给 60×30。
        id(frame_prep): [
            ('出战', battle_c[0], battle_c[1], 60, 30),
            ('前台区域', front_c[0], front_c[1]),
            ('后台区域', back_c[0], back_c[1]),
        ],
    })
    # 决策帧留存证据桩 + 项目根重定向(分派包装留证面零落盘;先例同款)。
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_loop.'
        'save_decision_frame', lambda *a, **k: None)
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.decision_frame_hooks.'
        'get_project_root', lambda: tmp_path)
    shell = CwLoop.__new__(CwLoop)
    shell.ctx = test_context
    shell.last_screenshot = None
    shell._cleanup_delegate = cleanup_delegate
    return ctrl, shell


#: 投资环境链首的真实模块位置(链形分支内懒导入,替身要打在源模块属性上)。
_INVEST_ENV_CLS_QNAME = ('sr_od.application.currency_war.operations.cw_screen.'
                         'cw_screen_invest_env.CwScreenInvestEnv')


class _ScriptedEnvOp:
    """投资环境链首替身:按真实画面 op 的 ``Operation.execute`` 契约回
    ``OperationResult``(分派包装按 ``success`` 判定,普通 fail 被映射成
    ``round_wait``);``script`` 逐次弹出 True/False,弹完重复末项,缺省恒
    成功。用例入口重置剧本,防类属性跨测串染。"""

    script: list[bool] = []
    _last: bool = True

    def __init__(self, ctx) -> None:
        pass

    def execute(self):
        if type(self).script:
            type(self)._last = bool(type(self).script.pop(0))
        return OperationResult(success=type(self)._last, status='stub-env')


def _make_tail_probe(calls: list[str]) -> type:
    """链尾替身类工厂:记录每次构造(= 被派发一次),按真实画面 op 契约回
    成功 ``OperationResult``;链尾自身行为归各自的用例,这里只观察派发与否。"""

    class _TailProbe:
        def __init__(self, ctx) -> None:
            calls.append('CwScreenWaitOneOne')

        def execute(self):
            return OperationResult(success=True, status='stub-tail')

    return _TailProbe


def test_op_fail_redispatch_tick_four_states() -> None:
    """防线计数纯函数四态基线:推进型 ok 归零 / 清理型 ok 保窗 /
    同键 fail 累加 / 异键 fail 归一。"""
    # 推进型 ok(缺省 ok_clears=True)= 画面证实推进 → 整窗归零(键清 None)
    assert op_fail_redispatch_tick('任意键', 3, 'X', True) == (None, 0)
    # 清理型 ok(ok_clears=False)= 画面恢复不解除粘滞根因 → 窗口原样保留
    assert op_fail_redispatch_tick('X', 2, 'Y', True, ok_clears=False) == ('X', 2)
    # 同键 fail 累加
    assert op_fail_redispatch_tick('X', 2, 'X', False) == ('X', 3)
    # 异键 fail = 粘滞对象已换,新情节从 1 起算
    assert op_fail_redispatch_tick('X', 4, 'Y', False) == ('Y', 1)


def test_cleanup_ok_bounded_livelock(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """活锁根治(实证形态回放):fail(备战)↔ok(位面详情,清理型)交替,
    旧「任一 ok 即归零」下计数恒 ≤1 永不到限(同一阻断反复重派无出口);
    修后清理型 ok 保留窗口,计数跨交替累加,第 5 次 fail 达
    ``OP_FAIL_REDISPATCH_LIMIT`` 响亮出口(app 主路径 = 交接前缀 success,
    后缀 = 计数键),交替循环终止。"""
    shell = _make_dispatch_shell(test_context, monkeypatch, tmp_path)
    enter_running_state(test_context)
    streak_track: list[int] = []
    res_limit = None
    try:
        with fast_sleep(shell):
            for _round in range(CwLoop.OP_FAIL_REDISPATCH_LIMIT):
                res_fail = shell._dispatch_screen_op(
                    _StubOp(False, status='情报采集失败'),
                    journal_name='备战', frame_tag=None, wait=0)
                streak_track.append(shell._op_fail_streak_n)
                if res_fail.result != OperationRoundResultEnum.WAIT:
                    res_limit = res_fail
                    break   # 防线出口:交替循环终止(不再无限)
                # 清理型 ok(位面详情关闭):窗口应原样保留
                shell._dispatch_screen_op(
                    _StubOp(True, status='弹窗已关'),
                    journal_name='位面详情', frame_tag=None, wait=0)
                streak_track.append(shell._op_fail_streak_n)
    finally:
        reset_running_state(test_context, shell)

    assert streak_track == [1, 1, 2, 2, 3, 3, 4, 4, 5], (
        f'fail 后计数跨清理型 ok 单调累加(清理 ok 不清零),实际 {streak_track}')
    assert res_limit is not None, (
        '交替形态应在前 5 次 fail 内达限,不得无限继续')
    assert res_limit.result == OperationRoundResultEnum.SUCCESS, (
        f'app 主路径达限出口 = 交接 success,实际 {res_limit.result}')
    assert res_limit.status == f'{STATUS_HANDOFF_PREFIX}备战', (
        f'交接后缀 = 触发计数键(单发分支 = journal 名): {res_limit.status}')


def test_advancing_ok_resets_streak(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """主路径不回归:fail(备战)→ ok(战斗等待,推进型)→ 整窗归零照旧
    (真失败→重派→成功→继续的正向面);其后同键 fail 从 1 重数,新情节
    不带病累加。"""
    shell = _make_dispatch_shell(test_context, monkeypatch, tmp_path)
    enter_running_state(test_context)
    try:
        with fast_sleep(shell):
            shell._dispatch_screen_op(
                _StubOp(False, status='首轮失败'),
                journal_name='备战', frame_tag=None, wait=0)
            n_fail1, key_fail1 = (shell._op_fail_streak_n,
                                  shell._op_fail_streak_key)
            shell._dispatch_screen_op(
                _StubOp(True, status='重派成功'),
                journal_name='战斗等待', frame_tag=None, wait=0)
            n_ok, key_ok = (shell._op_fail_streak_n,
                            shell._op_fail_streak_key)
            shell._dispatch_screen_op(
                _StubOp(False, status='新情节失败'),
                journal_name='备战', frame_tag=None, wait=0)
            n_fail2, key_fail2 = (shell._op_fail_streak_n,
                                  shell._op_fail_streak_key)
    finally:
        reset_running_state(test_context, shell)

    assert (n_fail1, key_fail1) == (1, '备战'), \
        f'首轮 fail 计 1: {(n_fail1, key_fail1)}'
    assert (n_ok, key_ok) == (0, None), \
        f'推进型 ok 归零照旧: {(n_ok, key_ok)}'
    assert (n_fail2, key_fail2) == (1, '备战'), \
        f'归零后新情节从 1 重数(不带病累加): {(n_fail2, key_fail2)}'


def test_mixed_partial_advance_sequence(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """边界混合序列:①清理型自己 fail 也计数(异键归一照旧);
    ②清理 ok 后窗口键保持原粘滞对象(同键 fail 继续累加);
    ③推进型穿插(武装箱选择,选卡=资源变化)即真推进,清零生效,
    其后新情节从 1 重数。"""
    shell = _make_dispatch_shell(test_context, monkeypatch, tmp_path)
    enter_running_state(test_context)
    track: list[tuple[int, str | None]] = []
    try:
        with fast_sleep(shell):
            # ①清理型 fail:计数照常起窗
            shell._dispatch_screen_op(
                _StubOp(False), journal_name='位面详情',
                frame_tag=None, wait=0)
            track.append((shell._op_fail_streak_n,
                          shell._op_fail_streak_key))
            # 异键 fail 归一照旧:粘滞对象换为备战
            shell._dispatch_screen_op(
                _StubOp(False), journal_name='备战',
                frame_tag=None, wait=0)
            track.append((shell._op_fail_streak_n,
                          shell._op_fail_streak_key))
            # ②清理型 ok:窗口键/计数原样保留
            shell._dispatch_screen_op(
                _StubOp(True), journal_name='位面详情',
                frame_tag=None, wait=0)
            track.append((shell._op_fail_streak_n,
                          shell._op_fail_streak_key))
            # 同键 fail 在保留窗口上继续累加
            shell._dispatch_screen_op(
                _StubOp(False), journal_name='备战',
                frame_tag=None, wait=0)
            track.append((shell._op_fail_streak_n,
                          shell._op_fail_streak_key))
            # ③推进型穿插(选卡成功 = 资源变化)→ 清零生效
            shell._dispatch_screen_op(
                _StubOp(True), journal_name='武装箱选择',
                frame_tag=None, wait=0)
            track.append((shell._op_fail_streak_n,
                          shell._op_fail_streak_key))
            # 清零后新情节从 1 重数
            shell._dispatch_screen_op(
                _StubOp(False), journal_name='备战',
                frame_tag=None, wait=0)
            track.append((shell._op_fail_streak_n,
                          shell._op_fail_streak_key))
    finally:
        reset_running_state(test_context, shell)

    assert track == [
        (1, '位面详情'),   # 清理型 fail 起窗
        (1, '备战'),       # 异键 fail 归一
        (1, '备战'),       # 清理 ok 保窗(键/计数不动)
        (2, '备战'),       # 同键 fail 在保留窗口上累加
        (0, None),         # 推进型穿插清零
        (1, '备战'),       # 新情节重数
    ], f'混合序列各步窗口态: {track}'


def test_chain_sticky_fail_reaches_redispatch_limit(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """链形分支粘滞 fail 回归(app 主路径默认):普通 fail 链尾不派,同键
    每直调烧 1 次 fail 事件(仅链首),直调 1-4 出口 WAIT、直调 5 链首达限
    (n=5)防线交接 success 透传为分支出口(status = 前缀 + 计数键);
    全程链尾零派发(普通 fail 后继续等 1-1 超时无意义)。"""
    _require_screens(test_context)
    ctrl, shell = _make_shell(test_context, monkeypatch, tmp_path)
    tail_calls: list[str] = []
    monkeypatch.setattr(cw_loop_module, 'CwScreenWaitOneOne',
                        _make_tail_probe(tail_calls))
    ctrl.set_phases([{'frame': _INVEST_FRAME}])
    enter_running_state(test_context)
    results: list[OperationRoundResult] = []
    ns: list[int] = []
    try:
        with fast_sleep(shell):
            for _ in range(CwLoop.OP_FAIL_REDISPATCH_LIMIT):
                results.append(shell._dispatch_identity_screen(
                    '货币战争-投资环境', ctrl.current_frame))
                ns.append(shell._op_fail_streak_n)
    finally:
        reset_running_state(test_context, shell)

    assert [r.result for r in results[:-1]] == [
        OperationRoundResultEnum.WAIT] * (CwLoop.OP_FAIL_REDISPATCH_LIMIT - 1), (
        f'未达限直调应按普通 fail 映射交回主循环,实际 '
        f'{[r.result for r in results]}')
    assert results[-1].result == OperationRoundResultEnum.SUCCESS, (
        f'直调 {CwLoop.OP_FAIL_REDISPATCH_LIMIT} 链首达限,防线交接 success '
        f'应透传为分支出口,实际 {results[-1].result}')
    assert (results[-1].status or '').startswith(STATUS_HANDOFF_PREFIX), (
        f'交接出口 status 应带交接前缀(消费契约 = startswith): '
        f'{results[-1].status}')
    assert results[-1].status == f'{STATUS_HANDOFF_PREFIX}{_CHAIN_KEY}', (
        f'交接后缀 = 触发计数键(链形分支 = chain_key): {results[-1].status}')
    assert ns == list(range(1, CwLoop.OP_FAIL_REDISPATCH_LIMIT + 1)), (
        f'普通 fail 链尾不派,每直调烧 1 次 fail: {ns}')
    assert tail_calls == [], f'粘滞形态链尾零派发: {tail_calls}'
    assert ctrl.recorded_clicks == [], (
        f'粘滞形态零盲点,不应有对外点击: {ctrl.recorded_clicks}')


def test_chain_sticky_fail_delegate_mode_keeps_fail(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """委托清理模式(``cleanup_delegate=True``,route⑤ 专用)耗尽维持
    FAIL:委托实例失败计数从零重算,若出口也翻转成交接 success,exit
    会误判清理完成 → 残局遗留且账面成功(静默失败)。普通 fail 链尾不派,
    每直调烧 1 次 fail 事件(仅链首),直调 1-4 出口 WAIT、直调 5 链首达限
    → fail 出口;全程链尾零派发。"""
    _require_screens(test_context)
    ctrl, shell = _make_shell(test_context, monkeypatch, tmp_path,
                              cleanup_delegate=True)
    tail_calls: list[str] = []
    monkeypatch.setattr(cw_loop_module, 'CwScreenWaitOneOne',
                        _make_tail_probe(tail_calls))
    ctrl.set_phases([{'frame': _INVEST_FRAME}])
    enter_running_state(test_context)
    res_limit: OperationRoundResult | None = None
    try:
        with fast_sleep(shell):
            for _ in range(CwLoop.OP_FAIL_REDISPATCH_LIMIT):
                res = shell._dispatch_identity_screen(
                    '货币战争-投资环境', ctrl.current_frame)
                if res.result != OperationRoundResultEnum.WAIT:
                    res_limit = res
                    break   # 防线出口(达限,不再无限直调)
    finally:
        reset_running_state(test_context, shell)

    assert res_limit is not None, (
        f'粘滞形态应在 {CwLoop.OP_FAIL_REDISPATCH_LIMIT} 次直调内达限')
    assert res_limit.result == OperationRoundResultEnum.FAIL, (
        f'委托模式链首达限,出口应维持 FAIL,实际 {res_limit.result}')
    assert '连续 fail 超上限' in (res_limit.status or ''), (
        f'委托模式防线 status 应维持现状文案: {res_limit.status}')
    assert shell._op_fail_streak_n == CwLoop.OP_FAIL_REDISPATCH_LIMIT, (
        f'达限时计数 = 上限值: {shell._op_fail_streak_n}')
    assert tail_calls == [], f'委托模式链尾同样零派发: {tail_calls}'
    assert ctrl.recorded_clicks == [], (
        f'粘滞形态零盲点,不应有对外点击: {ctrl.recorded_clicks}')


def test_env_normal_fail_skips_tail(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """环境 op 普通失败(真契约 ``OperationResult`` 且不成功)→ 本帧不派
    链尾。期望表现(guards.md §1):分派包装把普通 fail 映射成 ``round_
    wait`` 交回主循环,分岔按 ``on_result`` 捕获的 ok 判;修前按返回值
    result 枚举判恒假,普通 fail 落到链尾(T-499 形态)。连续 fail 计数
    仍按链键累加,普通 fail 不是防线出口。"""
    _require_screens(test_context)
    ctrl, shell = _make_shell(test_context, monkeypatch, tmp_path)
    tail_calls: list[str] = []
    monkeypatch.setattr(cw_loop_module, 'CwScreenWaitOneOne',
                        _make_tail_probe(tail_calls))
    _ScriptedEnvOp.script = [False]
    _ScriptedEnvOp._last = False
    monkeypatch.setattr(_INVEST_ENV_CLS_QNAME, _ScriptedEnvOp)
    ctrl.set_phases([{'frame': _INVEST_FRAME}])
    enter_running_state(test_context)
    try:
        with fast_sleep(shell):
            res = shell._dispatch_identity_screen(
                '货币战争-投资环境', ctrl.current_frame)
            n = shell._op_fail_streak_n
            key = shell._op_fail_streak_key
    finally:
        reset_running_state(test_context, shell)

    assert res.result == OperationRoundResultEnum.WAIT, (
        f'普通 fail 由包装映射 round_wait 交回主循环,实际 {res.result}')
    assert tail_calls == [], (
        f'环境 op 普通 fail 本帧不派链尾(修前落到链尾): {tail_calls}')
    assert (n, key) == (1, _CHAIN_KEY), (
        f'普通 fail 仍按链键累加: {(n, key)}')
    assert not (res.status or '').startswith(STATUS_HANDOFF_PREFIX), (
        f'普通 fail 不是防线出口,实际 {res.status!r}')
    assert ctrl.recorded_clicks == [], (
        f'替身链零对外点击: {ctrl.recorded_clicks}')


def test_chain_ok_runs_tail_and_resets_streak(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """环境 op 成功 → 链尾(等待 1-1)照跑,链尾 ok(备战就绪)= 画面证实
    推进 → 整窗归零,粘滞不跨情节带病累加。演法:链首替身按真实 op 契约
    回 ``OperationResult``(剧本逐次弹出)——投资环境帧 fail(链键计 1,
    链尾不派,见上一用例)、切备战帧 ok;链尾真跑,靠框架认出备战画面归
    零;其后新情节从 1 重数,再粘滞 2 直调不达限。"""
    _require_screens(test_context)
    ctrl, shell = _make_shell(test_context, monkeypatch, tmp_path)
    tail_seen: list[int] = []
    real_tail_cls = cw_loop_module.CwScreenWaitOneOne

    class _TailProbe(real_tail_cls):
        """链尾构造探针:快照构造时点的防线计数,锁「链尾只在链首成功后
        派发」(链首 ok 先清窗,构造时点窗口已归零)。"""

        def __init__(self, ctx):
            super().__init__(ctx)
            tail_seen.append(int(getattr(shell, '_op_fail_streak_n', 0)))

    monkeypatch.setattr(cw_loop_module, 'CwScreenWaitOneOne', _TailProbe)
    _ScriptedEnvOp.script = [False, True, False, False]
    _ScriptedEnvOp._last = False
    monkeypatch.setattr(_INVEST_ENV_CLS_QNAME, _ScriptedEnvOp)
    ctrl.set_phases([{'frame': _INVEST_FRAME}])
    enter_running_state(test_context)
    try:
        with fast_sleep(shell):
            res1 = shell._dispatch_identity_screen(
                '货币战争-投资环境', ctrl.current_frame)   # 链首 fail → n=1
            n_sticky = shell._op_fail_streak_n
            # 切备战帧、链首成功:链尾照跑,真链尾认出备战画面 ok(归零)。
            ctrl.set_phases([{'frame': _PREP_FRAME}])
            res_ok = shell._dispatch_identity_screen(
                '货币战争-投资环境', ctrl.current_frame)
            n_after_reset = shell._op_fail_streak_n
            key_after_reset = shell._op_fail_streak_key
            # 再粘滞 2 直调(投资环境帧):新情节从 1 重数,不达限。
            ctrl.set_phases([{'frame': _INVEST_FRAME}])
            res_post1 = shell._dispatch_identity_screen(
                '货币战争-投资环境', ctrl.current_frame)
            res_post2 = shell._dispatch_identity_screen(
                '货币战争-投资环境', ctrl.current_frame)
            n_final = shell._op_fail_streak_n
    finally:
        reset_running_state(test_context, shell)

    assert res1.result == OperationRoundResultEnum.WAIT, (
        f'链首普通 fail 映射交回主循环,实际 {res1.result}')
    assert n_sticky == 1, f'粘滞直调计 1(链尾不派): {n_sticky}'
    assert res_ok.result == OperationRoundResultEnum.WAIT, (
        f'链首成功后链尾照跑,链尾默认映射交回,实际 {res_ok.result}')
    assert tail_seen == [0], (
        f'链尾只在链首成功的那帧派发一次,构造时点窗口已由链首 ok 归零: '
        f'{tail_seen}')
    assert n_after_reset == 0 and key_after_reset is None, (
        f'链尾 ok 后整窗归零: n={n_after_reset} key={key_after_reset}')
    assert res_post1.result == OperationRoundResultEnum.WAIT, (
        f'新情节直调 1 未达限,实际 {res_post1.result}')
    assert res_post2.result == OperationRoundResultEnum.WAIT, (
        f'新情节直调 2 未达限,实际 {res_post2.result}')
    assert n_final == 2, f'归零后新情节重数至 2(未达限): {n_final}'


def test_single_dispatch_streak_key_uses_journal_name(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path) -> None:
    """单发分支计数键回归:``chain_key`` 缺省 None → 计数键 = journal 名,
    与链形键隔离(33 处单发调用点零行为变化的键面锚)。"""
    _require_screens(test_context)
    ctrl, shell = _make_shell(test_context, monkeypatch, tmp_path)
    ctrl.set_phases([{'frame': _INVEST_FRAME}])
    enter_running_state(test_context)
    try:
        with fast_sleep(shell):
            res1 = shell._dispatch_identity_screen(
                '货币战争-商店刷新概率表', ctrl.current_frame)
            res2 = shell._dispatch_identity_screen(
                '货币战争-商店刷新概率表', ctrl.current_frame)
    finally:
        reset_running_state(test_context, shell)

    assert shell._op_fail_streak_key == '商店刷新概率表', (
        f'单发分支计数键应为该 op journal 名: {shell._op_fail_streak_key}')
    assert shell._op_fail_streak_key != _CHAIN_KEY, (
        '单发键与链形键必须隔离')
    assert shell._op_fail_streak_n == 2, (
        f'fail 2 轮同键累加: {shell._op_fail_streak_n}')
    assert res1.result == OperationRoundResultEnum.WAIT, (
        f'单发未达限走默认映射,实际 {res1.result}')
    assert res2.result == OperationRoundResultEnum.WAIT, (
        f'单发未达限走默认映射,实际 {res2.result}')
    assert ctrl.recorded_clicks == [], (
        f'入口门 miss 即失败,零对外点击: {ctrl.recorded_clicks}')


def test_delegate_loop_constructs_cleanup_delegate(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """route⑤ 委托构造冒烟:delegate_loop 构造 CwLoop 必带
    ``cleanup_delegate=True``(委托清理模式唯一传参点)。漏传 = 默认
    app 主路径,委托耗尽出口翻转成交接 success,exit 节点会误判清理
    完成(res.success → round_success 重入路由)。"""
    captured: dict[str, bool] = {}

    class _CapturingLoop:
        """CwLoop 构造参数捕获假件(不执行真实委托;execute 即返交还成功)。"""

        def __init__(self, ctx, max_rounds=None, stop_at_prep=False,
                     cleanup_delegate=False) -> None:
            captured['stop_at_prep'] = stop_at_prep
            captured['cleanup_delegate'] = cleanup_delegate

        def execute(self) -> OperationResult:
            return OperationResult(success=True, status='已到可交还备战态')

    monkeypatch.setattr(cw_entry_exit, 'CwLoop', _CapturingLoop)
    exit_op = CwEntryExit(test_context)
    enter_running_state(test_context)
    try:
        with fast_sleep(exit_op):
            res = exit_op.delegate_loop()
    finally:
        reset_running_state(test_context, exit_op)

    assert captured == {'stop_at_prep': True, 'cleanup_delegate': True}, (
        f'route⑤ 委托构造参数漂移: {captured}')
    assert res.result == OperationRoundResultEnum.SUCCESS, (
        f'委托交还 success 应走重入路由出口,实际 {res.result}')


@pytest.mark.parametrize('is_debug', [True, False],
                         ids=['debug_halt_prep', 'non_debug_handoff'])
def test_exit_status_texts_stable(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path, is_debug: bool) -> None:
    """交接判定载体出口文本稳定性锚(防漂移破坏 app 交接判定,与 cw_loop
    出口常量面联动):大厅出口常量字面锚(判定 = 全等匹配);max_rounds 无
    常量,停点分模式(is_debug 读取点 = loop 停点段)触发真实停点出口,
    断言两分支——True 出口含「停备战」锚且不带交接前缀(落 app「其余」
    分支留局采样,本锚防形态误漏进交接);False 出口带 ``STATUS_HANDOFF_
    PREFIX`` 前缀且标「停点重开」语义(落 app 异常交接分支,弃局回大厅)。
    两分支 is_debug 各自显式锁定(替换 env_config 为单字段桩,monkeypatch
    自动还原,零配置落盘)——禁依赖 conftest 缺省值。max_rounds 停点走
    真实 ``loop()`` 备战分支,识别面全桩(身份解析桩为未命中、备战认领桩
    为命中),零真实识别零落盘。"""
    monkeypatch.setattr(test_context, 'env_config',
                        SimpleNamespace(is_debug=is_debug))
    assert STATUS_LOBBY_DONE == '对局结束,回大厅', (
        f'大厅出口常量漂移(app 交接判定载体,两端同源): {STATUS_LOBBY_DONE}')

    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': _PREP_FRAME}])
    # 决策帧留存证据桩 + 项目根重定向(与 _make_shell 同面,零落盘)。
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_loop.'
        'save_decision_frame', lambda *a, **k: None)
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.decision_frame_hooks.'
        'get_project_root', lambda: tmp_path)
    # 阶段一身份解析桩为未命中:真实全扫描对本用例是纯识别成本,且
    # 备战帧本不在阶段一清单(清单不含备战家族,判定归属阶段二)。
    monkeypatch.setattr(CwLoop, '_resolve_frame_identity',
                        lambda self, screen: (None, []))
    # 备战认领判定桩为命中(本用例目标 = 停点出口文本,非认领判定本身;
    # 真实判定 = CwOperation.current_prep_screen,认领判定本身的用例另锁)。
    monkeypatch.setattr(CwLoop, 'current_prep_screen',
                        lambda self, screen, extra_screens=(): '货币战争-备战')
    shell = CwLoop.__new__(CwLoop)
    shell.ctx = test_context
    shell.last_screenshot = ctrl.current_frame
    shell._cleanup_delegate = False
    shell._iter = 2   # 跳过 iter1 预检与首读;非 10 倍数跳过焦点防线
    shell._stop_at_prep = False
    shell._max_rounds = 1
    shell._settle = SettlementState(rounds_done=1)
    enter_running_state(test_context)
    try:
        with fast_sleep(shell):
            res = shell.loop()
    finally:
        reset_running_state(test_context, shell)

    assert res.result == OperationRoundResultEnum.SUCCESS, (
        f'max_rounds 达标停点应 success,实际 {res.result}')
    if is_debug:
        assert '停备战' in (res.status or ''), (
            f'debug 停点出口文本应含「停备战」锚(app「其余」分支判定输入): {res.status}')
        assert not (res.status or '').startswith(STATUS_HANDOFF_PREFIX), (
            f'debug 停点不得落交接形态(留局采样语义): {res.status}')
    else:
        assert (res.status or '').startswith(STATUS_HANDOFF_PREFIX), (
            f'非 debug 停点出口应带交接前缀(app 异常交接形态判定输入): {res.status}')
        assert '停点重开' in (res.status or ''), (
            f'非 debug 停点出口应标停点重开语义: {res.status}')


@pytest.mark.parametrize(
    ('frame', 'hands_over'),
    [
        (_PREP_FRAME, True),
        (('货币战争-备战', 'rail_badge_absent_r2'), False),
    ],
    ids=['干净备战帧→交还', '合成确认浮层在场→不交还'],
)
def test_stop_at_prep_needs_overlay_absent(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        tmp_path, frame: tuple[str, str], hands_over: bool) -> None:
    """退出调度停机位在合成确认浮层帧上判否、交下方分发处置,处置完的下一帧才交还。

    浮层在场时备战画面的识别标志照样全中、屏名仍是 A 类,所以停机位不能只看屏名
    ——它与退局路由③同用 ``cw_screen_state.is_exit_safe_prep_frame``(多一条「浮层
    不在场」)。演法 = 停点出口测试同款壳直驱真实 ``loop()``:识别面全桩,停机位
    那一句判定走真识别。
    - 干净备战帧:停机位成立,立即以交还状态返回,不进分发段;
    - 浮层帧:停机位不成立,循环越过它往下走——这里用 max_rounds 停点截住,证明它
      越过了停机位。实际运行中由分发段派备战画面 op 处置浮层,下一帧回到干净备战
      再交还(退局路由与备战画面 op 两侧各有自己的用例)。"""
    monkeypatch.setattr(test_context, 'env_config',
                        SimpleNamespace(is_debug=True))
    ctrl = FixtureController(
        ctx=test_context,
        standard_width=test_context.project_config.screen_standard_width,
        standard_height=test_context.project_config.screen_standard_height,
    )
    monkeypatch.setattr(test_context, 'controller', ctrl)
    ctrl.set_phases([{'frame': frame}])
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.cw_loop.'
        'save_decision_frame', lambda *a, **k: None)
    monkeypatch.setattr(
        'sr_od.application.currency_war.operations.decision_frame_hooks.'
        'get_project_root', lambda: tmp_path)
    monkeypatch.setattr(CwLoop, '_resolve_frame_identity',
                        lambda self, screen: (None, []))
    monkeypatch.setattr(CwLoop, 'current_prep_screen',
                        lambda self, screen, extra_screens=(): '货币战争-备战')
    shell = CwLoop.__new__(CwLoop)
    shell.ctx = test_context
    shell.last_screenshot = ctrl.current_frame
    shell._cleanup_delegate = False
    shell._iter = 2   # 跳过 iter1 预检与首读;非 10 倍数跳过焦点防线
    shell._stop_at_prep = True
    shell._max_rounds = 1
    shell._settle = SettlementState(rounds_done=1)
    enter_running_state(test_context)
    try:
        with fast_sleep(shell):
            res = shell.loop()
    finally:
        reset_running_state(test_context, shell)

    assert res.result == OperationRoundResultEnum.SUCCESS, (
        f'两种帧都应以 success 返回,实际 {res.result} / {res.status}')
    if hands_over:
        assert '可交还退出调度' in (res.status or ''), (
            f'干净备战帧停机位应成立并交还,实际 status={res.status}')
    else:
        assert '可交还退出调度' not in (res.status or ''), (
            f'浮层帧停机位不应成立(交下方分发处置),实际 status={res.status}')
        assert '停备战' in (res.status or ''), (
            f'浮层帧应越过停机位走到 max_rounds 停点,实际 status={res.status}')


# ===== 每次运行重建判据 + 战斗帧恢复检测门(design §2.4/§2.6 迁移面)=====

def _establish_ctx_container(test_context: SrTestContext,
                             opened_via: str):
    """生产漏斗真跑:入口链/兜底同款 establish(断言走新建分支并返回容器)。"""
    from sr_od.application.currency_war.strategies.impl.cw_strategy_manager import (
        establish_new_match,
    )
    established = establish_new_match(
        test_context, CurrencyWarConfig(test_context.current_instance_idx),
        opened_via)
    assert established, 'ctx.cw_match=None 前提下 establish 应走新建分支'
    return test_context.cw_match


class TestHandleInitRebuild:
    """每次运行重建判据保留-重建矩阵(design §2.4 六场景;镜像锚 =
    cw_loop.py::CwLoop.handle_init,判据单一源 = 2026-11-19-resume-rebuild
    design §2.4)。演法 = 生产初始化序直驱:漏斗建容器(或裸构造)→ 真实
    ``CwLoop`` 构造(__init__ ensure 铸/认领 = handle_init 的「当前 run」
    基准)→ 直调 handle_init,断言容器保留/重建与 SettlementState 注入
    (is_new_match 值注入语义,等价映射 = 旧 True [兜底新建] ≙ takeover)。
    遥测 run 态簇 = 模块级单例,夹具前后 ``reset_run_state`` 复位。"""

    @staticmethod
    def _make_loop(test_context: SrTestContext,
                   monkeypatch: pytest.MonkeyPatch) -> CwLoop:
        """真实 CwLoop 构造(controller 桩供窗口就绪探针;零识别零落盘——
        构造后只直调 handle_init,不进 loop 节点)。"""
        ctrl = FixtureController(
            ctx=test_context,
            standard_width=test_context.project_config.screen_standard_width,
            standard_height=test_context.project_config.screen_standard_height,
        )
        monkeypatch.setattr(test_context, 'controller', ctrl)
        monkeypatch.setattr(
            'sr_od.application.currency_war.operations.cw_loop.'
            'save_decision_frame', lambda *a, **k: None)
        return CwLoop(test_context)

    @pytest.fixture
    def cw_run_env(self, test_context: SrTestContext,
                   monkeypatch: pytest.MonkeyPatch) -> SrTestContext:
        """遥测 run 态簇复位夹具(模块级单例跨测防串染)+ ctx 挂拆还原。"""
        from sr_od.application.currency_war.telemetry import state as cw_state
        cw_state.reset_run_state()
        monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
        monkeypatch.setattr(test_context, 'cw_selected_difficulty', None,
                            raising=False)
        yield test_context
        cw_state.reset_run_state()

    def test_fresh_entry_chain_container_kept(
            self, cw_run_env: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """场景 1 正常开局:入口链建(created_run_id == 当前 run)→ 保留
        同一容器;SettlementState 注入 False(new_game ≙ 旧 False)。"""
        from sr_od.application.currency_war.telemetry import state as cw_state
        container = _establish_ctx_container(cw_run_env, 'new_game')
        loop = self._make_loop(cw_run_env, monkeypatch)
        loop.handle_init()

        assert cw_run_env.cw_match is container, \
            '本 run 内建立的容器应保留(判据三连不成立:created_run_id==当前 run)'
        assert container.created_run_id == cw_state.current_run_id()
        assert loop._settle.is_new_match is False, \
            'new_game 容器的 SettlementState 注入应为 False'

    def test_fallback_builds_takeover_container(
            self, cw_run_env: SrTestContext,
            monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
        """场景 5 继续进度:容器缺席 → 兜底建 takeover;SettlementState
        注入 True(takeover ≙ 旧 True)。跨秒前提下容器全部行挂漏斗正铸
        的 run(= created_run_id),``__init__`` 预铸段恒空——接管路径
        的 run 归属不靠同秒碰撞(规范 = skill sr-od-dev-currency-war
        references/journal.md §10)。"""
        from sr_od.application.currency_war.kernel import cw_state_journal
        from sr_od.application.currency_war.telemetry import state as cw_state
        from sr_od.application.currency_war.telemetry.journal_query import (
            read_journal_stats,
        )
        advancing_run_clock(monkeypatch)
        loop = self._make_loop(cw_run_env, monkeypatch)
        loop.handle_init()

        container = cw_run_env.cw_match
        assert container is not None, '容器缺席应走兜底建'
        assert container.opened_via == 'takeover', \
            (f'兜底建(未经新局链专属画面)应写 takeover,'
             f'实际 {container.opened_via!r}')
        assert container.created_run_id == cw_state.current_run_id(), \
            '兜底建容器应经漏斗记 created_run_id(重建判据载体)'
        assert loop._settle.is_new_match is True, \
            'takeover 容器的 SettlementState 注入应为 True'
        cw_state_journal.flush_pending()
        rows, _stats = read_journal_stats(tmp_path)
        run_ids = {r.get('run_id') for r in rows}
        assert rows and run_ids == {container.created_run_id}, (
            f'接管容器的种子行应挂漏斗正铸的 run,实际 run 集'
            f' {sorted(map(str, run_ids))} vs created_run_id={container.created_run_id!r}')
        assert [r['v'] for r in rows] == list(range(1, len(rows) + 1)), \
            '同号内版本号应自 1 连续不重复'

    def test_stale_container_rebuilt_as_takeover(
            self, cw_run_env: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """场景 3/4 重跑直撞/停点重跑(同型):上 run 残留容器 → 弃旧重建
        takeover(discard 显式前置,establish 幂等直过不弃旧)。假钟前进
        = 模拟真实跨秒时序(run_id 秒级时间戳;生产里上一 run 收尾与下一
        run 铸造隔至少一次 app 运行、框架等待下限 >1s,必跨秒——测试
        压缩时序需显式造出跨秒前提,否则判据输入退化为同值字符串)。"""
        from sr_od.application.currency_war.telemetry import state as cw_state

        advancing_run_clock(monkeypatch)

        stale = _establish_ctx_container(cw_run_env, 'new_game')
        cw_state.close_run()   # 模拟上一运行收尾(_RUN_CLOSED 置位)
        # 容器残留(假局提前 return/入口链 fail 形态:收尾不清容器)
        assert cw_run_env.cw_match is stale

        loop = self._make_loop(cw_run_env, monkeypatch)   # __init__ ensure 铸新段
        loop.handle_init()

        container = cw_run_env.cw_match
        assert container is not stale, '跨 run 残留容器应弃旧重建'
        assert container.opened_via == 'takeover', \
            (f'重建容器应写 takeover(对局面无知,走接管面),'
             f'实际 {container.opened_via!r}')
        assert container.created_run_id == cw_state.current_run_id(), \
            '重建容器应记当前 run(下一次 handle_init 判保留的基准)'
        assert loop._settle.is_new_match is True, \
            '重建容器(takeover)的 SettlementState 注入应为 True'

    def test_manual_match_container_rebuilt_as_takeover(
            self, cw_run_env: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """手动局的容器(运行记录号与当前一致,只看运行记录号会沿用)→ 弃置重建
        takeover:新容器 manual 为假、记新的运行记录。沿用它,bot 会接着一份没记全
        的账打(手动局的账是 agent 经 MCP 逐步调 op 逐次攒下的)。运行记录号一致的
        bot 容器不重建,由上面的 test_fresh_entry_chain_container_kept 锁。"""
        from sr_od.application.currency_war.telemetry import state as cw_state

        advancing_run_clock(monkeypatch)
        manual = _establish_ctx_container(cw_run_env, 'takeover')
        manual.manual = True   # 开局原语建完容器的形态

        loop = self._make_loop(cw_run_env, monkeypatch)   # __init__ 的 ensure 认领当前段
        assert cw_state.current_run_id() == manual.created_run_id, (
            '前提:手动局容器的运行记录号就是当前运行记录号')

        loop.handle_init()

        container = cw_run_env.cw_match
        assert container is not manual, '手动局的容器应弃置重建,不沿用'
        assert container.manual is False
        assert container.opened_via == 'takeover'
        assert container.created_run_id == cw_state.current_run_id()
        assert container.created_run_id != manual.created_run_id, \
            'bot 这一局记新的运行记录,不沿用手动局那一段'

    def test_two_games_in_process_each_gets_new_run(
            self, cw_run_env: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """场景 2 同进程连续两局:局终清容器 → 入口链新建 → 新容器经漏斗
        记当前 run(close_run 后重铸,「新段」由 ensure token 比对承载,
        run_id 秒级时间戳同秒合法同值不锁字符串),handle_init 判保留。"""
        from sr_od.application.currency_war.telemetry import state as cw_state
        _establish_ctx_container(cw_run_env, 'new_game')
        cw_state.close_run()
        monkeypatch.setattr(cw_run_env, 'cw_match', None)   # 局终清(3c 大厅收尾)

        second = _establish_ctx_container(cw_run_env, 'new_game')
        assert second.created_run_id == cw_state.current_run_id()
        loop = self._make_loop(cw_run_env, monkeypatch)
        loop.handle_init()

        assert cw_run_env.cw_match is second, '本 run 新建容器应保留'

    def test_sim_direct_construct_container_kept(
            self, cw_run_env: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """场景 6 sim 直构:裸构造容器(created_run_id=None)→ None 短路
        保留,不得被重建判据误弃(design §2.7 sim 零改动契约)。"""
        from sr_od.application.currency_war.kernel.cw_strategy_session import (
            StrategySession,
        )
        from sr_od.application.currency_war.strategies.impl.cw_strategy import (
            CurrencyWarMatch,
        )
        bare = CurrencyWarMatch(object(), StrategySession(), None)
        monkeypatch.setattr(cw_run_env, 'cw_match', bare, raising=False)

        loop = self._make_loop(cw_run_env, monkeypatch)
        loop.handle_init()

        assert cw_run_env.cw_match is bare, \
            'created_run_id=None(外部装配)应短路保留,不得弃旧重建'
        assert loop._settle.is_new_match is False, \
            '裸构造容器(opened_via 缺省 new_game)的注入应为 False'


class TestBattleFrameRecoveryGate:
    """战斗帧恢复检测门迁移等价(design §2.6:旧 is_new_match=True ≙
    opened_via=='takeover',方向禁反)。演法 = ``CwLoop.__new__`` 壳直驱
    ``loop()`` 单轮(先例 = 停点出口测试):首读桩给 round>1(上局残局
    读数形态),断言接管容器触发失效写、new_game 容器门关零写。"""

    @staticmethod
    def _drive_one_iter(test_context: SrTestContext,
                        monkeypatch: pytest.MonkeyPatch,
                        opened_via: str) -> None:
        """壳直驱一轮:识别面全桩为未命中(身份解析桩 None + 备战认领桩 None
        ——本用例目标 = iter1 恢复检测门,非认领判定本体),首读桩
        给中局读数(round>1 = 上局残局读数形态)。"""
        from types import SimpleNamespace
        ctrl = FixtureController(
            ctx=test_context,
            standard_width=test_context.project_config.screen_standard_width,
            standard_height=test_context.project_config.screen_standard_height,
        )
        monkeypatch.setattr(test_context, 'controller', ctrl)
        ctrl.set_phases([{'frame': _PREP_FRAME}])
        match = SimpleNamespace(opened_via=opened_via, gs=None,
                                session=SimpleNamespace())
        monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
        monkeypatch.setattr(
            'sr_od.application.currency_war.operations.cw_loop.'
            'save_decision_frame', lambda *a, **k: None)
        monkeypatch.setattr(CwLoop, '_resolve_frame_identity',
                            lambda self, screen: (None, []))
        monkeypatch.setattr(cw_loop_module, 'read_game_state',
                            lambda *a, **k: SimpleNamespace(round_num=9,
                                                            plane=1))
        monkeypatch.setattr(CwLoop, 'current_prep_screen',
                            lambda self, screen, extra_screens=(): None)
        shell = CwLoop.__new__(CwLoop)
        shell.ctx = test_context
        shell.last_screenshot = ctrl.current_frame
        shell._iter = 0   # loop() 顶部 +1 → 本轮 iter=1(恢复检测门的时点)
        shell._stop_at_prep = False
        shell._battle_wait_active = False
        shell._cleanup_delegate = False
        enter_running_state(test_context)
        try:
            with fast_sleep(shell):
                shell.loop()
        finally:
            reset_running_state(test_context, shell)

    def test_takeover_container_gate_opens_invalidation_write(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """接管容器(iter1 ∧ takeover ∧ 中局读数)→ 门开:tracked 观察态
        失效写(logic / takeover_invalidation,写点 = CwLoop 战斗帧确认点)。"""
        from sr_od.application.currency_war.kernel.cw_game_state import (
            game_state_of,
        )
        self._drive_one_iter(test_context, monkeypatch, 'takeover')
        gs = game_state_of(test_context.cw_match.session)
        _tracked = gs.tracked_account_observed
        assert _tracked.value is False, \
            (f'接管容器门开应失效写 False,实际 {_tracked.value!r}')
        assert _tracked.source == 'logic', \
            f'失效写应走 logic 通道,实际 {_tracked.source!r}'
        assert _tracked.evidence == 'takeover_invalidation', \
            f'失效写 evidence 应为 takeover_invalidation,实际 {_tracked.evidence!r}'

    def test_new_game_container_gate_stays_closed(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """new_game 容器(iter1)→ 门关:零失效写(旧 is_new_match=False
        的等价形态;中局读数不触发——新局容器对「残局读数」的旧语义 =
        恒不进检测)。"""
        from sr_od.application.currency_war.kernel.cw_game_state import (
            game_state_of,
        )
        self._drive_one_iter(test_context, monkeypatch, 'new_game')
        gs = game_state_of(test_context.cw_match.session)
        assert gs.tracked_account_observed.value is None, \
            (f'new_game 容器门关零写,'
             f'实际 {gs.tracked_account_observed.value!r}')


# ===== 分发画面预检(_dispatch_anchor_precheck;防建档/merged 漂移)=====

class TestDispatchAnchorPrecheck:
    """iter1 分发画面预检测试(design 2026-11-20-cw-p0-chain tasks 2.1):
    清单内画面缺档/缺 id_mark → log.error 逐条点名(不中止运行);真档
    全量在册 → 零点名。两向各锁一条——真档用例红 = 新登记画面档缺失或
    丢了 id_mark(新增画面「三处缺一不可」的建档腿);点名用例红 = 预检
    失声(漂移发生时判读面拿不到信号)。"""

    def test_current_assets_zero_problems(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
        """真档全量在册:预检零 error 点名(含 cw-p0chain 五新画面)。"""
        import logging
        ctrl = FixtureController(
            ctx=test_context,
            standard_width=test_context.project_config.screen_standard_width,
            standard_height=test_context.project_config.screen_standard_height,
        )
        monkeypatch.setattr(test_context, 'controller', ctrl)
        monkeypatch.setattr(
            'sr_od.application.currency_war.operations.cw_loop.'
            'save_decision_frame', lambda *a, **k: None)
        loop = CwLoop(test_context)
        _one_dragon_logger = logging.getLogger('OneDragon')
        monkeypatch.setattr(_one_dragon_logger, 'propagate', True)
        with caplog.at_level(logging.ERROR, logger='OneDragon'):
            loop._dispatch_anchor_precheck()
        problems = [r for r in caplog.records
                    if r.levelno >= logging.ERROR
                    and '分发画面预检' in r.getMessage()]
        assert problems == [], \
            (f'分发清单画面应全部在册且有 id_mark,实际点名 '
             f'{[r.getMessage() for r in problems]}')

    def test_missing_id_mark_named_in_error(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
        """无 id_mark 形态:预检按画面名逐条点名(判读面信号 = 点名行)。

        注:画面档不存在形态的点名分支现役不可达(screen_loader.get_screen
        对缺档抛异常 → 被预检 except 吞成 debug,缺陷另行申报),本用例锁
        可达的 id_mark 半边。"""
        import logging
        ctrl = FixtureController(
            ctx=test_context,
            standard_width=test_context.project_config.screen_standard_width,
            standard_height=test_context.project_config.screen_standard_height,
        )
        monkeypatch.setattr(test_context, 'controller', ctrl)
        monkeypatch.setattr(
            'sr_od.application.currency_war.operations.cw_loop.'
            'save_decision_frame', lambda *a, **k: None)
        _no_mark_screen = SimpleNamespace(area_list=[
            SimpleNamespace(id_mark=False),
        ])
        monkeypatch.setattr(CwLoop, 'CW_DISPATCH_SCREENS',
                            ('货币战争-预检测试无识别标志',))
        monkeypatch.setattr(test_context.screen_loader, 'get_screen',
                            lambda name, copy=False: _no_mark_screen)
        loop = CwLoop(test_context)
        _one_dragon_logger = logging.getLogger('OneDragon')
        monkeypatch.setattr(_one_dragon_logger, 'propagate', True)
        with caplog.at_level(logging.ERROR, logger='OneDragon'):
            loop._dispatch_anchor_precheck()
        problem_lines = [r.getMessage() for r in caplog.records
                         if r.levelno >= logging.ERROR
                         and '分发画面预检' in r.getMessage()]
        assert any('货币战争-预检测试无识别标志: 无 id_mark 识别标志' in m
                   for m in problem_lines), \
            (f'无识别标志画面应被逐条点名,实际 {problem_lines}')


class TestDispatchNewScreens:
    """cw-p0chain 分发分支接线测试(tasks 3.5;design §2.3-A/§2.5):
    四新画面分支的 journal 名 / frame_tag / 派发 op 类三元组断言 +
    锁定族逐屏带参对断言(对照表逐行 + 分发清单登记;CwScreenPrepLockedReturn
    参数化接口)。

    演法:派发 op ``execute`` 打桩(记录实例类名与带参字段,直调
    ``_dispatch_identity_screen`` 断言接线对——op 内部链路归各 op 剧本
    测试,本类只锁「屏名 → 处理器 + journal + tag」的接线面);
    ``_log_cw_op``/``save_decision_frame`` 换记录型桩。"""

    #: 四新画面 → (journal 名, frame_tag, op 类名) 接线对(与生产分支
    #: 逐字同源,生产侧改接线本表同步改——失配即红)。
    _EXPECT: list[tuple[str, str, str, str]] = [
        ('货币战争-幕后茶歇', '幕后茶歇', 'flow_tea_break', 'CwScreenTeaBreak'),
        ('货币战争-茶歇奖励', '茶歇奖励', 'flow_tea_break_reward',
         'CwScreenTeaBreakReward'),
        ('货币战争-茶歇对话', '茶歇对话', 'flow_adventure_dialog',
         'CwScreenAdventureDialog'),
        ('货币战争-茶歇对话-选项', '茶歇对话', 'flow_adventure_dialog',
         'CwScreenAdventureDialog'),
        ('货币战争-主角光环选择', '主角光环', 'flow_aura_select',
         'CwScreenAuraSelect'),
        ('货币战争-主角光环选择-替换确认', '主角光环替换确认',
         'flow_aura_replace_confirm', 'CwScreenAuraReplaceConfirm'),
    ]

    #: 锁定族「屏名 → 返回按钮」接线对(与生产对照表 ``_LOCK_RETURN_AREAS`` 逐字同源,
    #: 生产侧改了本表同步改——失配即红)。独立写死、不拿生产对照表生成用例行:
    #: 对照表少一行或值写错时,从它自己生成的用例发现不了。
    _LOCK_PAIRS: dict[str, str] = {
        '货币战争-备战-策略锁定': '按钮-返回投资策略选择',
        '货币战争-备战-遭遇锁定': '按钮-返回遭遇选择',
        '货币战争-备战-主角锁定': '按钮-返回主角选择',
        '货币战争-备战-茶歇锁定': '按钮-返回幕后茶歇',
    }

    def _make(self, test_context: SrTestContext,
              monkeypatch: pytest.MonkeyPatch,
              dispatched: list, journals: list, tags: list):
        ctrl = FixtureController(
            ctx=test_context,
            standard_width=test_context.project_config.screen_standard_width,
            standard_height=test_context.project_config.screen_standard_height,
        )
        monkeypatch.setattr(test_context, 'controller', ctrl)
        ctrl.set_phases([{'frame': _PREP_FRAME}])

        def _rec_frame(loop, tag, shot) -> None:
            tags.append(tag)

        monkeypatch.setattr(
            'sr_od.application.currency_war.operations.cw_loop.'
            'save_decision_frame', _rec_frame)

        def _rec_log(op_name, pos, dur, outcome, reason='') -> None:
            journals.append((op_name, outcome))

        monkeypatch.setattr(cw_loop_module, '_log_cw_op', _rec_log)

        from sr_od.application.currency_war.operations.cw_screen.cw_screen_adventure_dialog import (
            CwScreenAdventureDialog,
        )
        from sr_od.application.currency_war.operations.cw_screen.cw_screen_aura_replace_confirm import (
            CwScreenAuraReplaceConfirm,
        )
        from sr_od.application.currency_war.operations.cw_screen.cw_screen_aura_select import (
            CwScreenAuraSelect,
        )
        from sr_od.application.currency_war.operations.cw_screen.cw_screen_prep_locked_return import (
            CwScreenPrepLockedReturn,
        )
        from sr_od.application.currency_war.operations.cw_screen.cw_screen_tea_break import (
            CwScreenTeaBreak,
        )
        from sr_od.application.currency_war.operations.cw_screen.cw_screen_tea_break_reward import (
            CwScreenTeaBreakReward,
        )

        for cls in (CwScreenTeaBreak, CwScreenTeaBreakReward,
                    CwScreenAdventureDialog, CwScreenAuraSelect,
                    CwScreenAuraReplaceConfirm,
                    CwScreenPrepLockedReturn):
            def _fake_exec(self_op, _cls=cls):
                dispatched.append((
                    type(self_op).__name__,
                    getattr(self_op, '_screen_name', None),
                    getattr(self_op, '_entry_area', None),
                    getattr(self_op, 'decision', None)))
                return SimpleNamespace(success=True, status='stub')

            monkeypatch.setattr(cls, 'execute', _fake_exec)

        shell = CwLoop.__new__(CwLoop)
        shell.ctx = test_context
        shell.last_screenshot = None
        return shell, ctrl

    def test_four_new_branches_dispatch_contract(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch) -> None:
        """四新画面分支接线对:屏名 → op 类 + journal 名 + frame_tag
        逐项与生产接线一致。"""
        dispatched: list = []
        journals: list = []
        tags: list = []
        shell, ctrl = self._make(test_context, monkeypatch,
                                 dispatched, journals, tags)
        for screen_name, _journal, _tag, _cls in self._EXPECT:
            with fast_sleep(shell):
                shell._dispatch_identity_screen(screen_name, ctrl.current_frame)

        assert [d[0] for d in dispatched] == [e[3] for e in self._EXPECT], \
            (f'派发 op 类应与接线对一致,实际 {dispatched!r}')
        assert [j[0] for j in journals] == [e[1] for e in self._EXPECT], \
            (f'journal 名应与接线对一致,实际 {journals!r}')
        assert all(j[1] == 'ok' for j in journals), \
            f'桩 execute 成功应映射 ok,实际 {journals!r}'
        assert tags == [e[2] for e in self._EXPECT], \
            (f'frame_tag 应与接线对一致,实际 {tags!r}')
        # 替换确认弹窗 bot 固定点「确认」(光环固定决策「左卡 + 前排 1」的延伸)
        replace_confirm = [d for d in dispatched if d[0] == 'CwScreenAuraReplaceConfirm']
        assert [d[3] for d in replace_confirm] == ['confirm'], (
            f'替换确认弹窗分支应固定以 decision=confirm 派发,实际 {replace_confirm!r}')

    @pytest.mark.parametrize(('screen_name', 'area_name'),
                             list(_LOCK_PAIRS.items()))
    def test_lock_family_dispatches_paired_op_and_is_listed(
            self, test_context: SrTestContext,
            monkeypatch: pytest.MonkeyPatch,
            screen_name: str, area_name: str) -> None:
        """锁定族逐屏:生产对照表与本类接线对逐行一致,屏名在分发清单里,派发
        CwScreenPrepLockedReturn 带参对 = (画面档, 该档的返回按钮),journal 名用现役
        共用名。

        锁的是三种「认得出、没人处理」:对照表少一行(清单里有屏名、没有处理器,
        对局循环每帧只告警等待、原地停住);清单里少一行(阶段一识别按清单过滤画面,
        处理器分支够不着,画面落到未知兜底);按钮名写错(派出去点不到返回钮)。"""
        assert cw_loop_module._LOCK_RETURN_AREAS == self._LOCK_PAIRS, (
            f'生产对照表与本类接线对不一致:生产 '
            f'{cw_loop_module._LOCK_RETURN_AREAS!r},期望 {self._LOCK_PAIRS!r}')
        dispatched: list = []
        journals: list = []
        tags: list = []
        shell, ctrl = self._make(test_context, monkeypatch,
                                 dispatched, journals, tags)
        with fast_sleep(shell):
            shell._dispatch_identity_screen(screen_name, ctrl.current_frame)

        assert screen_name in CwLoop.CW_DISPATCH_SCREENS, (
            f'{screen_name} 不在分发清单里,对局循环的阶段一识别认不出它;'
            f'实际清单 {CwLoop.CW_DISPATCH_SCREENS}')
        assert dispatched == [('CwScreenPrepLockedReturn',
                               screen_name, area_name, None)], \
            (f'{screen_name} 应派发带参对锁定 op,实际 {dispatched!r}')
        assert journals == [('备战暗色锁定', 'ok')], \
            (f'锁定分支 journal 名应维持现役共用名,实际 {journals!r}')
