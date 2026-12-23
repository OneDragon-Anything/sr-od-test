"""EquipRelicEnhanceOp(遗器强化)构造守卫、MCP registry 注解与收尾核验流程测试。

锁的内容(出处 src/sr_od/application/cultivation/relic/operations/equip_relic_enhance.py):
- 构造守卫:auto_insert 非法值抛 ValueError 且列出全部合法值;target_level
  越界显式失败;
- MCP run_operation 路径:auto_insert 注解为 ``str``(非 Literal)→ registry
  判 JSON 可序列化、validate_args 接受 'plus3'/'off'/'max' 传值 —— Literal
  注解会被 operation_registry 判 false 导致该参数经 MCP 整体被拒(设计约定:
  合法值校验归 op 构造期,registry 只做类型形态校验);
- 收尾核验流程(实机 2026-12-09 缺陷锁:强化到满级成功后,满级分支直接
  返回带 until 的点击结果(WAIT),重入轮在背包帧上误落「不在强化页」
  判失败):到满级 → 关闭 → 回背包且选中件证据在 → 成功 MAX_LEVEL;
  收尾点击未生效 → 失败且文案带真因;强化后等级读不到/读数未达满级
  → 绝不报成功。

测试层级声明:桩识别层的单元式流程测试(理由同 test_upgrade_light_cone.py
模块 docstring——遗器强化面板态帧测试仓缺存档、识别类输入禁止合成),
monkeypatch 识别层构造 round 结果,驱动完整 ``execute()`` 节点图。
"""

from __future__ import annotations

import pytest
from test.conftest import SrTestContext
from test.harness.fixture_controller import (
    WatchdogOperationMixin,
    enter_running_state,
    fast_sleep,
    reset_running_state,
)

from sr_od.application.cultivation.relic.operations.equip_relic_enhance import (
    EquipRelicEnhanceOp,
)
from sr_od.backend.operation_registry import (
    _annotation_json_serializable,
    _resolve_annotations,
    validate_args,
)

_BAG: str = '背包-遗器'
_EH: str = '遗器强化'
_RS: str = '遗器强化结果'

# 分类与核验查询的画面锚(与 op 内 round_by_find_area 查询同键)
_BAG_TITLE = (_BAG, '二级标题-遗器')
_BAG_ENH_BTN = (_BAG, '按钮-强化')
_BAG_REROLL_BTN = (_BAG, '按钮-重掷')
_EH_TITLE = (_EH, '标题-遗器详情')
_EH_RULE = (_EH, '标识-规则说明')
_EH_MAX_HINT = (_EH, '读区-满级提示')
_EH_INSERT = (_EH, '按钮-自动置入')
_EH_EXEC = (_EH, '按钮-强化')
_EH_CLOSE = (_EH, '按钮-关闭')
_RS_BANNER = (_RS, '标题-等级提升')
_RS_CLOSE = (_RS, '按钮-点击空白处关闭')


class _Scene:
    """一轮画面的锚集合 + 点击推进表(该钮点中即切下一幕,模拟画面转移)。"""

    def __init__(self, anchors: set[tuple[str, str]],
                 advance_on: set[tuple[str, str]] | None = None) -> None:
        self.anchors: set[tuple[str, str]] = anchors
        self.advance_on: set[tuple[str, str]] = advance_on or set()


class _WatchedEquipRelicEnhance(WatchdogOperationMixin, EquipRelicEnhanceOp):
    """带看门狗的流程测试 op(剧本耗尽/死循环自动停)。"""

    watchdog_max_rounds: int = 60

    def __init__(self, ctx: SrTestContext,
                 target_level: int | None = None) -> None:
        EquipRelicEnhanceOp.__init__(self, ctx, target_level=target_level)
        self.need_check_game_win = False  # execute 期才读,实例属性即可关掉


def _install_script(
    monkeypatch: pytest.MonkeyPatch,
    ctx: SrTestContext,
    scenes: list[_Scene],
    levels: list[int | None],
) -> dict:
    """桩识别层并装记录器。

    scenes 逐幕推进(点击命中 advance_on 切下一幕);levels 为 _read_level
    逐次读数队列(耗尽后重复末值)。桩语义对齐真 helper:带 until 的点击在
    重入轮先验锚(全命中即 success、不再点击),未命中才真点(记录+推进+WAIT)。
    """
    state: dict = {'scene_idx': 0, 'level_reads': [], 'find_events': [],
                   'clicks': []}

    def _scene() -> _Scene:
        return scenes[min(state['scene_idx'], len(scenes) - 1)]

    def _fake_find_area(self, screen, s_name, a_name, *args, **kwargs):
        state['find_events'].append((s_name, a_name))
        if (s_name, a_name) in _scene().anchors:
            return self.round_success(status=a_name)
        return self.round_retry(status=f'未找到 {a_name}')

    def _fake_find_and_click(self, screen, s_name, a_name, *args,
                             until_find_all=None, **kwargs):
        if until_find_all is not None and self.node_clicked:
            if all(anchor in _scene().anchors for anchor in until_find_all):
                return self.round_success(status=a_name)
        state['clicks'].append((s_name, a_name))
        if (s_name, a_name) in _scene().advance_on:
            state['scene_idx'] += 1
        self.node_clicked = True
        return self.round_wait(status=a_name)

    def _fake_read_level(self) -> int | None:
        idx = len(state['level_reads'])
        state['level_reads'].append(1)
        if not levels:
            return None
        return levels[idx] if idx < len(levels) else levels[-1]

    monkeypatch.setattr(EquipRelicEnhanceOp, 'round_by_find_area', _fake_find_area)
    monkeypatch.setattr(EquipRelicEnhanceOp, 'round_by_find_and_click_area',
                        _fake_find_and_click)
    monkeypatch.setattr(EquipRelicEnhanceOp, '_read_level', _fake_read_level)
    monkeypatch.setattr(EquipRelicEnhanceOp, '_read_stat_lines',
                        lambda self: ['攻击力 6.9%'])
    return state


def _run_op(op: _WatchedEquipRelicEnhance) -> object:
    """运行态前置复位 + fast_sleep 跑完整 execute(跳过真机等待)。"""
    enter_running_state(op.ctx)
    try:
        with fast_sleep(op):
            return op.execute()
    finally:
        reset_running_state(op.ctx, op)


# 满 15 级全链剧本:入口 → 裸页(置入)→ 已置入(执行)→ 结果横幅 →
# 满级态 → 背包(件已 +15,重掷钮 = 选中证据)
_MAX_CHAIN_SCENES: list[_Scene] = [
    _Scene({_BAG_TITLE, _BAG_ENH_BTN}, {_BAG_ENH_BTN}),
    _Scene({_EH_TITLE, _EH_RULE}, {_EH_INSERT}),
    _Scene({_EH_TITLE, _EH_RULE, _EH_EXEC}, {_EH_EXEC}),
    _Scene({_RS_BANNER, _RS_CLOSE}, {_RS_CLOSE}),
    _Scene({_EH_TITLE, _EH_RULE, _EH_MAX_HINT}, {_EH_CLOSE}),
    _Scene({_BAG_TITLE, _BAG_REROLL_BTN}),
]


def test_construction_guard(test_context: SrTestContext) -> None:
    """非法 auto_insert 抛 ValueError 并列出合法值;target_level 越界显式失败。"""
    with pytest.raises(ValueError, match='off/plus3/max'):
        EquipRelicEnhanceOp(test_context, auto_insert='nope')
    with pytest.raises(ValueError, match='1-15'):
        EquipRelicEnhanceOp(test_context, target_level=16)


def test_registry_accepts_auto_insert_via_mcp_args() -> None:
    """MCP 路径:注解 str → JSON 可序列化;plus3/off/max 经 validate_args 放行
    (非法值归 op 构造期拦截,registry 只校验类型形态)。"""
    hints = _resolve_annotations(EquipRelicEnhanceOp)
    assert hints['auto_insert'] is str, \
        f'注解应保持 str(Literal 会被 registry 判不可序列化):{hints["auto_insert"]!r}'
    assert _annotation_json_serializable(hints['auto_insert']) is True
    for legal in ('off', 'plus3', 'max'):
        assert validate_args(EquipRelicEnhanceOp, {'auto_insert': legal}) is None, \
            f'合法档位 {legal} 应通过 registry 校验'


def test_max_level_full_chain_succeeds(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """到满级 → 收尾关闭 → 回背包且选中件证据在 → 成功 MAX_LEVEL。

    锁实机缺陷:满级分支不得直接返回点击结果(WAIT 重入会在背包帧误报
    「不在强化页且无满级提示」),成败必须由收尾核验统一给出;等级读数
    参与核验(强化前 +0 → 强化后 +15)。"""
    state = _install_script(monkeypatch, test_context, _MAX_CHAIN_SCENES, [0, 15])
    op = _WatchedEquipRelicEnhance(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_op(op)

    assert result.success and result.status == 'MAX_LEVEL', (
        f'满级全链应成功 MAX_LEVEL(实机缺陷形态=背包帧误报不在强化页),'
        f'status={result.status!r},scene={state["scene_idx"]},'
        f'clicks={state["clicks"]},level_reads={len(state["level_reads"])}'
    )
    assert op._enhanced_to == 15 and op._level_before == 0, (
        f'等级账应记录强化前 +0 → 强化后 +15:'
        f'before={op._level_before},after={op._enhanced_to}'
    )
    # 置入/执行/关横幅/关页各恰一次,绝不重入背包页再判一轮
    assert state['clicks'] == [
        (_BAG, '按钮-强化'), (_EH, '按钮-自动置入'),
        (_EH, '按钮-强化'), (_RS, '按钮-点击空白处关闭'),
        (_EH, '按钮-关闭'),
    ], f'点击序列漂移:{state["clicks"]}'


def test_close_click_ineffective_fails_with_cause(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """收尾点击未生效(画面停在强化页)→ 失败且文案带真因。

    剧本复用满级链,末幕「满级态」点击关闭不推进(点击被吞/画面不切);
    收尾核验逐轮重试等稳、重试预算耗尽后以真因失败,绝不报成功。"""
    scenes = list(_MAX_CHAIN_SCENES)
    scenes[4] = _Scene({_EH_TITLE, _EH_RULE, _EH_MAX_HINT})  # 关闭点击不推进画面
    state = _install_script(monkeypatch, test_context, scenes, [0, 15])
    op = _WatchedEquipRelicEnhance(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_op(op)

    assert not result.success, (
        f'收尾点击未生效不得报成功:status={result.status!r},'
        f'scene={state["scene_idx"]},clicks={state["clicks"]}'
    )
    assert '仍在强化页' in str(result.status), (
        f'失败文案应带真因(停在强化页):status={result.status!r}'
    )
    assert state['clicks'].count((_EH, '按钮-关闭')) == 1, (
        f'关闭点击恰一次(核验重试轮零点击),clicks={state["clicks"]}'
    )


def test_unreadable_or_under_level_never_succeeds(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """没到满级绝不报成功(等级闸门):强化后等级读不到 → 失败;读数
    可读但非满级(满级提示误判形态)→ 失败——即便已回背包且选中件
    证据在(三样缺一不可,等级样兜底防满级提示误判)。"""
    # 用例1:强化后等级读不到(结果动画期 OCR 读空连读 3 次仍空)
    state = _install_script(monkeypatch, test_context, _MAX_CHAIN_SCENES, [0, None])
    op = _WatchedEquipRelicEnhance(test_context)
    op._init_watchdog()  # type: ignore[attr-defined]
    result = _run_op(op)
    assert not result.success, (
        f'读不到强化后等级不得报成功:status={result.status!r},'
        f'level_reads={len(state["level_reads"])}'
    )
    assert '强化后等级' in str(result.status), (
        f'失败文案应带真因(等级读数缺失):status={result.status!r}'
    )
    assert op._enhanced_to is None
    # 读不到时等级连读兜底应跑满 3 次(基线 1 次 + 收尾连读 3 次 = 4)
    assert len(state['level_reads']) == 4, (
        f'等级连读应试 3 次,实际 {len(state["level_reads"])}'
    )

    # 用例2:等级读数 +7 非 +15(满级提示误判),画面三样齐也不得成功
    _install_script(monkeypatch, test_context, _MAX_CHAIN_SCENES, [0, 7])
    op2 = _WatchedEquipRelicEnhance(test_context)
    op2._init_watchdog()  # type: ignore[attr-defined]
    result2 = _run_op(op2)
    assert not result2.success, (
        f'等级读数未达满级不得报成功:status={result2.status!r}'
    )
    assert '+7' in str(result2.status) and '满级' in str(result2.status), (
        f'失败文案应带真因(读数与满级不符):status={result2.status!r}'
    )


def test_reached_target_stops_on_bag(
    test_context: SrTestContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """target 达标路径:读数 ≥ target 即收尾,回背包(强化钮 = 未满级选中
    证据)后核验达标账 → 成功 REACHED_TARGET。"""
    scenes = [
        _Scene({_BAG_TITLE, _BAG_ENH_BTN}, {_BAG_ENH_BTN}),
        _Scene({_EH_TITLE, _EH_RULE}, {_EH_INSERT}),
        _Scene({_EH_TITLE, _EH_RULE, _EH_EXEC}, {_EH_EXEC}),
        _Scene({_RS_BANNER, _RS_CLOSE}, {_RS_CLOSE}),
        # 横幅关后裸页(无满级提示),②b 读数 +3 达标收尾
        _Scene({_EH_TITLE, _EH_RULE}, {_EH_CLOSE}),
        _Scene({_BAG_TITLE, _BAG_ENH_BTN}),
    ]
    # 等级读数按消费时点排:入口轮②b(0)→ 基线(0)→ 置入后执行前②b(0,
    # 未执行不得提前收尾)→ 横幅关后②b(3,达标收尾)
    state = _install_script(monkeypatch, test_context, scenes, [0, 0, 0, 3])
    op = _WatchedEquipRelicEnhance(test_context, target_level=3)
    op._init_watchdog()  # type: ignore[attr-defined]

    result = _run_op(op)

    assert result.success and result.status == 'REACHED_TARGET', (
        f'达标收尾应成功 REACHED_TARGET:status={result.status!r},'
        f'scene={state["scene_idx"]},clicks={state["clicks"]}'
    )
    assert op._enhanced_to == 3 and op._level_before == 0, (
        f'等级账应为 +0 → +3:before={op._level_before},after={op._enhanced_to}'
    )
    assert state['clicks'][-1] == (_EH, '按钮-关闭'), (
        f'应以关闭强化页收尾,clicks={state["clicks"]}'
    )
