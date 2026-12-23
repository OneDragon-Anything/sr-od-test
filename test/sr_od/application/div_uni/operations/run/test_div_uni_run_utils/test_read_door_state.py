"""read_door_state 读门状态的真图测试。"""

from __future__ import annotations

from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _load_fixture,
    _load_sample_screen,
)

from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    EXPLORE_SCREEN,
    DoorTarget,
    find_pink_door,
    read_door_state,
)

# 战斗站新存档帧上 find_pink_door + read_door_state 的实测读数
# (帧名 → (门板框, 门状态, 依据);读数是颜色形状判据在归档帧上量出的):
_DOOR_STATE_FRAMES: list[tuple[str, tuple[int, int, int, int], str, str]] = [
    # 远处睡门(框宽 99):「Zz」是动画单帧靠不住,靠门板里的洋红睡眼读出
    ('战斗站-出生点-门睡着', (902, 235, 1001, 386), '睡着', '睡眼'),
    # 贴门的睡着帧:门板框占满搜索区高度
    ('战斗站-走到睡着的门前', (975, 115, 1535, 790), '睡着', '睡眼'),
    # 醒门,框宽 179:窗两侧竖带里的醒眼
    ('战斗站-打完最后一只-门醒着-远处', (1054, 115, 1233, 312), '醒着', '窗两侧的醒眼'),
    # 函数给的框里最窄的醒门(框宽 151):门顶淡蓝光带
    ('战斗站-第一场后-门醒着-最远', (909, 272, 1060, 531), '醒着', '门顶淡蓝光带'),
    # 门前醒着的门:门板里的醒眼(白圈黑眼珠)
    ('门口F提示', (705, 115, 1194, 790), '醒着', '门板里的醒眼'),
]


def test_read_door_state_on_battle_station_frames(
    test_context: SrTestContext,
) -> None:
    """门的状态读数在真图上(出处:`read_door_state` 的说明):睡门(远处
    框宽 99、贴门)读出睡着、依据睡眼;醒门三帧(远处、函数给的框里最窄
    的醒门 151 像素、门前)各自靠窗两侧醒眼、门顶淡蓝光带、门板里的醒眼
    读出醒着;首领把门板挡住的出生点帧找门板函数没有结果,无从读、不猜。"""
    for state_name, expected_box, expected_state, expected_evidence in _DOOR_STATE_FRAMES:
        frame = _load_sample_screen(test_context, EXPLORE_SCREEN, state_name)
        door = find_pink_door(test_context, frame)
        assert door is not None, f'{state_name} 应找到门板'
        assert (door.x1, door.y1, door.x2, door.y2) == expected_box, (
            f'{state_name} 门板框应与实测一致:{door}')
        got_state, got_evidence = read_door_state(frame, door)
        assert (got_state, got_evidence) == (expected_state, expected_evidence), (
            f'{state_name} 门状态读数应为 ({expected_state}, {expected_evidence}),'
            f'实际 ({got_state}, {got_evidence})')
    boss = find_pink_door(
        test_context, _load_sample_screen(test_context, EXPLORE_SCREEN, '首领站出生点'))
    assert boss is None, '首领挡住门板的出生点帧不应找到门板'


# 门状态两条规则的真帧读数(fixture 裁片或整帧,框为裁片坐标;帧名 → (框,
# 应读状态,依据);真值人工核对,读数是颜色形状判据在帧上量出的):
#   door-event-asleep-prompt:真睡门,睡眼左右两块,仍读睡着;
#   door-sleeping-near:门真值睡着,门板框只框住半扇门——真 Zz 在搜索范围
#     外够不到,右眼被睡眼宽度上限挡掉;原来把它读成睡着的黄块是门板上的
#     金色竖条窗框(包围盒宽比 0.404,过不了 0.35 的宽上限),读不到;
#   door-awake-slant-walk:醒门,假睡来源是门板粉面落进洋红范围的单块
#     (过门槛洋红块 1 个,两块门槛拦下);
#   door-awake-slant-left-edge:醒门,假睡来源是门板框里的金色窗框竖条被
#     当成 Zz(搜索范围不伸进门板框后,剩的残块过不了最小高门槛);
#   door-awake-street-sign:醒门,假睡来源是门左侧街景招牌的大块黄被当成
#     Zz(包围盒宽比 0.403,过不了 0.35 的宽上限);
#   door-awake-street-sign-runtime:醒门仍读成睡着(街景招牌当 Zz),颜色
#     判据的已知读反,等识别模型接手。
_DOOR_STATE_TIGHTENED_FRAMES: list[tuple[str, tuple[int, int, int, int], str | None, str]] = [
    ('door-event-asleep-prompt.webp', (914, 275, 1081, 534), '睡着', '睡眼'),
    ('door-sleeping-near.webp', (506, 115, 719, 675), None, '门板上的记号都没找到'),
    ('door-awake-slant-walk.webp', (82, 115, 245, 790), None, '门板上的记号都没找到'),
    ('door-awake-slant-left-edge.webp', (72, 129, 189, 601), None, '门板上的记号都没找到'),
    ('door-awake-street-sign.webp', (89, 128, 295, 592), None, '门板上的记号都没找到'),
    ('door-awake-street-sign-runtime.webp', (86, 73, 237, 283), '睡着', '门板上还有 Zz'),
]


def test_read_door_state_rules_on_real_frames() -> None:
    """门状态两条规则的真帧读数(出处:`read_door_state` 的说明):三张醒门
    不再被单块洋红、门内金窗框 Zz、门外街景招牌 Zz 读成睡着,读不到;真睡
    门睡眼两块仍读睡着;假 Zz 黄块过不了包围盒宽上限的门读不到;街景
    招牌加帧抖动的那张读反仍然存在,是已知缺口。"""
    for name, box, expected_state, expected_evidence in _DOOR_STATE_TIGHTENED_FRAMES:
        frame = _load_fixture(name)
        door = DoorTarget(x1=box[0], y1=box[1], x2=box[2], y2=box[3])
        got_state, got_evidence = read_door_state(frame, door)
        assert (got_state, got_evidence) == (expected_state, expected_evidence), (
            f'{name} 门状态读数应为 ({expected_state}, {expected_evidence}),'
            f'实际 ({got_state}, {got_evidence})')
