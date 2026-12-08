"""ChallengeOrnamentExtraction.move_by_red 的调用约定(节点级 mock)。

出处:docs/develop/sr_od/application/trailblaze_power/missions/ornament_extraction.md
「节点链」——副本内敌人一定存在,走位必须声明 enemy_must_exist,否则起始小地图
无红点会被当成到达。
"""
from unittest.mock import MagicMock, patch

from sr_od.application.div_uni.operations.ornamenet_extraction import (
    ChallengeOrnamentExtraction,
)
from sr_od.interastral_peace_guide.guide_def import GuideMission


def _make_op() -> ChallengeOrnamentExtraction:
    mission = MagicMock(spec=GuideMission)
    return ChallengeOrnamentExtraction(MagicMock(), mission=mission, run_times=1, diff=0,
                                       file_num=0, team_name='', support_character='')


def test_move_by_red_declares_enemy_must_exist() -> None:
    """走位操作以「不攻击、到位即停、敌人一定存在」构造,并把它的结果透传给节点。"""
    op = _make_op()
    op_result = MagicMock(success=True)
    with patch('sr_od.application.div_uni.operations.ornamenet_extraction.SimUniMoveToEnemyByMiniMap') as move_cls, \
            patch.object(op, 'round_by_op_result', return_value=op_result) as round_by_op_result:
        move_cls.return_value.execute.return_value = op_result
        op.move_by_red()
    move_cls.assert_called_once_with(op.ctx, no_attack=True, stop_after_arrival=True,
                                     enemy_must_exist=True)
    round_by_op_result.assert_called_once_with(op_result)
