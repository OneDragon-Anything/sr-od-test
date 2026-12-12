"""MoveDirectly 的战后放宽期:读到战后交接就站住,以锚点为中心放大范围找位置,连续两轮相近才确认。

期望表现:巡逻后的有效交接让指令进放宽期,第一轮就算位置(不走「第一轮用起点」的捷径);没确认时
不转向、不前进,三轮的查找中心都是锚点,第三轮才确认并立即朝目标走;传给匹配的位置检查只查离锚点
距离、没有直线;满 5 秒没确认以「无法识别坐标」结束;放宽期每一轮都提交攻击检测,检测说被怪锁定
就进内部打斗;内部打斗打完进放宽期,已在放宽期里再打一场走路秒数相加,存着的结果作废、从头数两轮;
登记超过 2 秒作废,下一条移动不放宽;确认后直线检查的起点换成确认的位置。
出处:MoveDirectly.after_fight_handoff_valid_seconds / after_fight_extra_seconds /
after_fight_confirm_distance / after_fight_timeout_seconds 四个常量,
与 _enter_after_fight / _cal_pos_after_fight / _confirm_after_fight_pos 的契约(战后放宽详设)。
"""

import time
from unittest.mock import MagicMock, patch

import numpy as np

from one_dragon.base.geometry.point import Point
from one_dragon.base.matcher.match_result import MatchResult
from one_dragon.base.operation.operation_base import OperationResult
from sr_od.context.context_pos_info import ContextPosInfo
from sr_od.operations.move.move_directly import MoveDirectly
from sr_od.sr_map import large_map_utils

_MODULE = 'sr_od.operations.move.move_directly'

RUN_SPEED = 30  # 与生产控制器一致的跑速(格/秒) 距离类期望按它现算
LM_SHAPE = (2000, 2000)  # lm_info.gray.shape 的替身 覆盖样本坐标与最大查找半径
MM = np.zeros((192, 192, 3), dtype=np.uint8)  # 裁小地图的替身 只有 shape 参与 lm_rect 换算
START = Point(1014, 478)
TARGET = Point(2000, 2000)


def _make_op() -> MoveDirectly:
    """构造被测指令:真实 ContextPosInfo 管交接,mock 掉画面/检测/控制器,匹配由测试按剧本喂结果。"""
    ctx = MagicMock()
    ctx.pos_info = ContextPosInfo()
    ctx.controller.is_moving = False
    ctx.controller.cal_move_distance_by_time.side_effect = lambda seconds: RUN_SPEED * seconds
    ctx.world_patrol_fx_should_use_tech = False
    ctx.is_fx_world_patrol_tech = False
    ctx.record_coordinate = False
    ctx.env_config.is_debug = False
    ctx.yolo_detector.detect_should_attack_in_world_async.return_value = (True, MagicMock())
    ctx.yolo_detector.should_attack_in_world_last_result.return_value = False
    lm_info = MagicMock()
    lm_info.gray.shape = LM_SHAPE
    op = MoveDirectly(ctx, lm_info, START, TARGET, no_run=True)
    return op


def _result_at(x: int, y: int) -> MatchResult:
    """造一个匹配结果 中心是 (x + w//2, y + h//2)。"""
    return MatchResult(0.9, x, y, 10, 10)


def _pt_eq(a: Point | None, b: Point | None) -> bool:
    return a is not None and b is not None and a.x == b.x and a.y == b.y


def _round(op: MoveDirectly, now_time: float):
    """跑一轮大世界画面处理 返回轮结果。"""
    return op.handle_in_world(None, now_time)


def _anchor_rect(walk_seconds: float):
    """按放宽半径公式算出以锚点为中心的期望 lm_rect。"""
    distance = RUN_SPEED * (walk_seconds + MoveDirectly.after_fight_extra_seconds)
    return large_map_utils.get_large_map_rect_by_pos(LM_SHAPE, MM.shape[:2], (START.x, START.y, distance))


def _patch_minimap():
    """裁图与分析只留 shape 参与换算。"""
    return patch('sr_od.sr_map.mini_map_utils.cut_mini_map', return_value=MM), \
        patch('sr_od.sr_map.mini_map_utils.analyse_mini_map', return_value=MagicMock())


def _mock_match(op: MoveDirectly, results: list[MatchResult | None]) -> None:
    """按轮次顺序喂匹配结果。"""
    op.do_cal_pos = MagicMock(side_effect=list(results))


def test_patrol_handoff_enters_widen_and_calculates_from_first_round() -> None:
    """有效交接进放宽期,第一轮就真的算位置;检查只查离锚点距离、没有直线;没确认不转向。"""
    op = _make_op()
    op.ctx.pos_info.hand_over_after_fight(1.5)
    _mock_match(op, [_result_at(1000, 400)])
    t0 = time.time()

    op.handle_init()
    assert _pt_eq(op.after_fight_anchor, START)
    assert op.after_fight_walk_seconds == 1.5

    patch_cut, patch_analyse = _patch_minimap()
    with patch_cut, patch_analyse:
        result = _round(op, t0)

    assert result.result.name == 'WAIT'
    assert op.do_cal_pos.call_count == 1  # 第一轮就算位置 不再用起点顶
    call = op.do_cal_pos.call_args_list[0]
    assert call.args[1] == _anchor_rect(1.5)  # 查找中心是锚点
    verify = call.args[2]
    assert _pt_eq(verify.last_pos, START)
    assert verify.max_distance == RUN_SPEED * (1.5 + MoveDirectly.after_fight_extra_seconds)
    assert verify.line_p1 is None and verify.line_p2 is None  # 放宽期不查直线
    assert op.ctx.controller.move_towards.call_count == 0  # 没确认不转向不前进
    assert op.after_fight_anchor is not None


def test_three_rounds_center_on_anchor_and_confirm_moves_at_third() -> None:
    """第一次算错、后两次算对:三轮查找中心都是锚点,第三轮确认并立即走,直线起点换成确认位置。"""
    op = _make_op()
    op.ctx.pos_info.hand_over_after_fight(1.5)
    wrong = _result_at(1000, 400)  # 中心 (1005, 405) 错的
    right = _result_at(1020, 530)  # 中心 (1025, 535) 对的
    _mock_match(op, [wrong, right, right, right])
    t0 = time.time()

    op.handle_init()
    patch_cut, patch_analyse = _patch_minimap()
    with patch_cut, patch_analyse:
        _round(op, t0)  # 第 1 轮 错的结果 只存着
        assert op.ctx.controller.move_towards.call_count == 0
        _round(op, t0 + 0.1)  # 第 2 轮 对的结果 离存着的远 只替换
        assert op.after_fight_anchor is not None
        assert op.ctx.controller.move_towards.call_count == 0
        _round(op, t0 + 0.2)  # 第 3 轮 与存着的相近 确认

        assert op.after_fight_anchor is None
        assert _pt_eq(op.line_start, right.center)
        assert op.ctx.controller.move_towards.call_count == 1  # 确认那一轮才走 间隔不足 0.5 秒也走
        assert _pt_eq(op.ctx.controller.move_towards.call_args_list[0].args[0], right.center)
        assert _pt_eq(op.pos[-1], right.center)
        _round(op, t0 + 0.3)  # 第 4 轮 回到平时算法

    rects = [call.args[1] for call in op.do_cal_pos.call_args_list[:3]]
    assert rects == [_anchor_rect(1.5)] * 3  # 三轮中心都是锚点 不跟着算错的结果走
    verify = op.do_cal_pos.call_args_list[3].args[2]
    assert _pt_eq(verify.line_p1, right.center)  # 确认后直线检查起点是确认的位置
    assert _pt_eq(verify.line_p2, TARGET)


def test_widen_rounds_submit_detection_and_locked_triggers_fight_then_recount() -> None:
    """放宽期每轮都提交攻击检测;被怪锁定进内部打斗,秒数相加、存着的结果作废,打完不马上超时,重新连两轮才确认。"""
    op = _make_op()
    op.ctx.pos_info.hand_over_after_fight(1.0)
    first = _result_at(1000, 400)
    after_fight = _result_at(1020, 530)
    _mock_match(op, [first, _result_at(1100, 400), after_fight, after_fight])
    t0 = time.time()

    def fight_execute() -> OperationResult:
        op.ctx.pos_info.hand_over_after_fight(2.5)  # 打的这场指令收尾时登记了交接
        return OperationResult(success=True)

    op.handle_init()
    patch_cut, patch_analyse = _patch_minimap()
    with patch_cut, patch_analyse, \
            patch(f'{_MODULE}.WorldPatrolEnterFight') as fight_cls:
        fight_cls.return_value.execute.side_effect = fight_execute

        _round(op, t0)  # 第 1 轮 提交检测 没被锁定 存着第 1 个结果
        assert op.ctx.yolo_detector.detect_should_attack_in_world_async.call_count == 1
        assert fight_cls.return_value.execute.call_count == 0

        op.ctx.yolo_detector.should_attack_in_world_last_result.return_value = True
        _round(op, t0 + 0.2)  # 第 2 轮 检测说被怪锁定 进内部打斗
        assert op.ctx.yolo_detector.detect_should_attack_in_world_async.call_count == 2
        assert fight_cls.return_value.execute.call_count == 1
        assert op.after_fight_walk_seconds == 3.5  # 已在放宽期 秒数相加
        assert _pt_eq(op.after_fight_anchor, START)  # 锚点不变
        assert op.after_fight_pending is None  # 打以前存着的结果作废
        assert op.after_fight_first_cal_time == 0.0

        op.ctx.yolo_detector.should_attack_in_world_last_result.return_value = False
        result = _round(op, t0 + 20)  # 打完第一轮 距打以前的起点已过 20 秒 也不超时
        assert result.result.name == 'WAIT'
        assert op.after_fight_first_cal_time == t0 + 20  # 超时从打完重新起算
        assert _pt_eq(op.after_fight_pending, after_fight.center)  # 打完的第 1 个结果

        result = _round(op, t0 + 21)  # 打完第 2 轮 相近 确认
        assert op.after_fight_anchor is None
        assert _pt_eq(op.line_start, after_fight.center)
        assert result.result.name == 'WAIT'
        assert op.ctx.yolo_detector.detect_should_attack_in_world_async.call_count == 4  # 每一轮都提交了检测


def test_timeout_fails_with_no_pos_status() -> None:
    """满 5 秒没确认,以「无法识别坐标」结束。"""
    op = _make_op()
    op.ctx.pos_info.hand_over_after_fight(1.0)
    _mock_match(op, [_result_at(1000, 400), _result_at(1200, 400)])
    t0 = time.time()

    op.handle_init()
    patch_cut, patch_analyse = _patch_minimap()
    with patch_cut, patch_analyse:
        _round(op, t0)
        result = _round(op, t0 + 6)

    assert result.result.name == 'FAIL'
    assert result.status == MoveDirectly.STATUS_NO_POS


def test_expired_handoff_discarded_and_next_move_not_widen() -> None:
    """登记超过 2 秒作废,下一条移动不放宽,第一轮仍按平时的规矩用起点。"""
    op = _make_op()
    op.ctx.pos_info.hand_over_after_fight(1.5)
    op.ctx.pos_info.pos_after_fight_end_time = time.time() - 10  # 把登记时刻拨回 10 秒前
    _mock_match(op, [])

    op.handle_init()
    assert op.after_fight_anchor is None

    patch_cut, patch_analyse = _patch_minimap()
    with patch_cut, patch_analyse:
        result = _round(op, time.time())

    assert result.result.name == 'WAIT'
    assert op.do_cal_pos.call_count == 0  # 第一轮用起点 不计算
    assert op.after_fight_anchor is None
    assert _pt_eq(op.ctx.controller.move_towards.call_args_list[0].args[0], START)


def test_internal_fight_after_normal_walk_enters_widen_with_recorded_pos() -> None:
    """平时走路时打了一场内部打斗,打完进放宽期,锚点是最近记下的点,秒数取那一场登记的交接。"""
    op = _make_op()
    walked = _result_at(300, 400)  # 中心 (305, 405)
    _mock_match(op, [walked, _result_at(310, 410)])
    t0 = time.time()

    def fight_execute() -> OperationResult:
        op.ctx.pos_info.hand_over_after_fight(2.5)
        return OperationResult(success=True)

    op.handle_init()
    patch_cut, patch_analyse = _patch_minimap()
    with patch_cut, patch_analyse, \
            patch(f'{_MODULE}.WorldPatrolEnterFight') as fight_cls:
        fight_cls.return_value.execute.side_effect = fight_execute

        _round(op, t0)  # 平时第一轮 用起点直接走
        _round(op, t0 + 1)  # 平时走路 记下 walked

        op.ctx.yolo_detector.should_attack_in_world_last_result.return_value = True
        result = _round(op, t0 + 2)  # 被怪锁定 打了一场
        assert fight_cls.return_value.execute.call_count == 1

    assert result.result.name == 'WAIT'
    assert op.after_fight_anchor is not None
    assert _pt_eq(op.after_fight_anchor, op.pos[-1])
    assert _pt_eq(op.after_fight_anchor, walked.center)
    assert op.after_fight_walk_seconds == 2.5
