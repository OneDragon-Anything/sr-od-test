"""ContextPosInfo 的战后交接:登记一次只能取走一次,有没有登记只看结束时刻。

期望表现:hand_over_after_fight 登记后,take_after_fight_handoff 返回 (走路秒数, 结束时刻) 并清掉登记,
第二次取返回 None;没登记过时返回 None;登记 0 秒也算登记过,第一次取得到——所以判断有没有登记
只能看结束时刻,不能看秒数。
出处:ContextPosInfo.hand_over_after_fight / take_after_fight_handoff 的交接契约(「进入战斗」指令写、「移动」指令读,读走即清)。
"""

from sr_od.context.context_pos_info import ContextPosInfo


def test_take_without_hand_over_returns_none() -> None:
    """没登记过时取走返回 None。"""
    assert ContextPosInfo().take_after_fight_handoff() is None


def test_hand_over_zero_seconds_is_registered_and_taken_once() -> None:
    """登记 0 秒也算登记过:第一次取得到 (0.0, 结束时刻),第二次取是 None。"""
    pos_info = ContextPosInfo()
    pos_info.hand_over_after_fight(0)
    handoff = pos_info.take_after_fight_handoff()
    assert handoff is not None
    assert handoff[0] == 0
    assert handoff[1] > 0
    assert pos_info.take_after_fight_handoff() is None


def test_hand_over_seconds_and_end_time_are_handed_over() -> None:
    """登记的秒数和结束时刻原样交接,取走即清。"""
    pos_info = ContextPosInfo()
    pos_info.hand_over_after_fight(1.5)
    handoff = pos_info.take_after_fight_handoff()
    assert handoff is not None
    assert handoff[0] == 1.5
    assert handoff[1] > 0
    assert pos_info.pos_after_fight_end_time == 0
    assert pos_info.take_after_fight_handoff() is None
