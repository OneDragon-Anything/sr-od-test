"""CalibratePosInSimUni 原地量位置的行为约定。

期望表现:带着 2 秒内的战后交接登记时进放宽期,人站着量,第一轮没确认不成功,
第二轮相近确认时以确认的位置成功;没有登记或登记已超过 2 秒时,不量位置,第一轮
就以「无法识别坐标」失败;两种场合全程都不调用 move_towards(量到就算完成,不朝
任何方向走)。
出处:CalibratePosInSimUni.check_arrive 对 after_fight_confirmed_round 的契约
(量到才算,不拿旧位置冒充，做法见 skills/sr-od-dev-sim-universe/references/pathfinding.md §1.2)。
"""

import time
from unittest.mock import MagicMock, patch

import numpy as np

from one_dragon.base.geometry.point import Point
from one_dragon.base.matcher.match_result import MatchResult
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from sr_od.application.sim_universe.operations.move_v1.calibrate_pos_in_sim_uni import (
    CalibratePosInSimUni,
)
from sr_od.context.context_pos_info import ContextPosInfo
from sr_od.operations.move.move_directly import MoveDirectly

RUN_SPEED = 30  # 与生产控制器一致的跑速(格/秒) 距离类期望按它现算
LM_SHAPE = (2000, 2000)  # lm_info.gray.shape 的替身 覆盖样本坐标与最大查找半径
MM = np.zeros((192, 192, 3), dtype=np.uint8)  # 裁小地图的替身 只有 shape 参与换算
POS = Point(1014, 478)  # 巡逻前记下的人物位置 量的中心


def _make_op() -> CalibratePosInSimUni:
    """构造被测指令:真实 ContextPosInfo 管交接,mock 掉画面/检测/控制器,匹配由测试按剧本喂结果。"""
    ctx = MagicMock()
    ctx.pos_info = ContextPosInfo()
    ctx.controller.is_moving = False
    ctx.controller.screenshot.return_value = (1.0, MM)
    ctx.controller.cal_move_distance_by_time.side_effect = lambda seconds: RUN_SPEED * seconds
    ctx.world_patrol_fx_should_use_tech = False
    ctx.is_fx_world_patrol_tech = False
    ctx.record_coordinate = False
    ctx.env_config.is_debug = False
    ctx.yolo_detector.detect_should_attack_in_world_async.return_value = (True, MagicMock())
    ctx.yolo_detector.should_attack_in_world_last_result.return_value = False
    lm_info = MagicMock()
    lm_info.gray.shape = LM_SHAPE
    return CalibratePosInSimUni(ctx, lm_info, POS)


def _result_at(x: int, y: int) -> MatchResult:
    """造一个匹配结果 中心是 (x + w//2, y + h//2)。"""
    return MatchResult(0.9, x, y, 10, 10)


def _pt_eq(a: Point | None, b: Point | None) -> bool:
    return a is not None and b is not None and a.x == b.x and a.y == b.y


def _round(op: CalibratePosInSimUni, now_time: float) -> OperationRoundResult:
    """跑一轮大世界画面处理 返回轮结果。"""
    return op.handle_in_world(None, now_time)


def _mock_match(op: CalibratePosInSimUni, results: list[MatchResult | None]) -> None:
    """按轮次顺序喂匹配结果。"""
    op.do_cal_pos = MagicMock(side_effect=list(results))


def _patch_minimap():
    """裁图与分析只留 shape 参与换算。"""
    return patch('sr_od.sr_map.mini_map_utils.cut_mini_map', return_value=MM), \
        patch('sr_od.sr_map.mini_map_utils.analyse_mini_map', return_value=MagicMock())


def test_valid_handoff_confirms_and_succeeds_without_moving() -> None:
    """带着有效登记:走放宽期站着量,第一轮没确认不成功,第二轮确认时以确认的位置成功,全程没动。"""
    op = _make_op()
    op.ctx.pos_info.hand_over_after_fight(1.5)
    confirmed = _result_at(1020, 530)  # 中心 (1025, 535) 两轮算出一致的位置
    _mock_match(op, [confirmed, confirmed])
    t0 = time.time()

    op.handle_init()
    assert op.after_fight_anchor is not None  # 取到登记 进了放宽期

    patch_cut, patch_analyse = _patch_minimap()
    with patch_cut, patch_analyse:
        first = _round(op, t0)
        assert first.result.name == 'WAIT'  # 第一轮没确认 不成功
        assert op.ctx.controller.move_towards.call_count == 0  # 站着等 没动

        result = _round(op, t0 + 0.1)  # 第二轮与第一轮相近 确认

    assert result.is_success
    assert _pt_eq(result.data, confirmed.center)  # data 是确认的位置
    assert op.ctx.controller.move_towards.call_count == 0  # 量到就算完成 不往回走


def test_no_or_expired_handoff_fails_first_round_without_measuring() -> None:
    """没有登记或登记已超过 2 秒:不量位置,第一轮就以「无法识别坐标」失败,全程没动。"""
    patch_cut, patch_analyse = _patch_minimap()

    # 场景 1 手上没有登记
    op = _make_op()
    _mock_match(op, [])
    op.handle_init()
    assert op.after_fight_anchor is None
    with patch_cut, patch_analyse:
        result = _round(op, time.time())
    assert result.result.name == 'FAIL'
    assert result.status == MoveDirectly.STATUS_NO_POS
    assert op.do_cal_pos.call_count == 0  # 没有量位置
    assert op.ctx.controller.move_towards.call_count == 0

    # 场景 2 登记超过 2 秒已经作废
    op = _make_op()
    op.ctx.pos_info.hand_over_after_fight(1.5)
    op.ctx.pos_info.pos_after_fight_end_time = time.time() - 10  # 把登记时刻拨回 10 秒前
    _mock_match(op, [])
    op.handle_init()
    assert op.after_fight_anchor is None  # 登记作废 不进放宽期
    with patch_cut, patch_analyse:
        result = _round(op, time.time())
    assert result.result.name == 'FAIL'
    assert result.status == MoveDirectly.STATUS_NO_POS
    assert op.do_cal_pos.call_count == 0
    assert op.ctx.controller.move_towards.call_count == 0
