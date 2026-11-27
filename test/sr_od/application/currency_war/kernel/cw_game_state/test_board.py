"""上阵羁绊计数(board)读时现算测试。

锁的设计约定(契约正文 = ``cw_game_state.GameState.board`` docstring 与
``full_state_snapshot`` docstring):

- board 不落字段:每次读都用当时的上阵行(前排单位 + 后排单位的全子表)现算,
  开局种子、逻辑写、逻辑随机写、观察写四条写入通道之后都跟着上阵行走;
- 没有写者:各写入口对它一律写不进去,直接赋值也写不进去;
- 状态流水的快照 ``values['board']`` 是用同一份快照里的上阵行算出来的值,
  ``prov`` 里没有 board(它没有来源标记,来源看 ``deployed``);
- 后排第 7–9 格的单位计入(输入不许被截成 6 格)。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from sr_od.application.currency_war.kernel.cw_bond_equips import (
    _recount_board,
    unit_bond_tags,
)
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    DeployedView,
    GameState,
    Unit,
    deployed_rows_of_view,
    seed_opening_state,
    set_run_id_provider,
    set_state_journal_sink,
)

_OBS_SIG = ChannelSig(family='obs', actor='test', mode='read')
_LOGIC_SIG = ChannelSig(family='logic_action', actor='test')

#: 三步上阵行(逐格累加):逻辑写 → 逻辑随机写 → 观察写。最后一步放一个三星的
#: 千星商会成员,让「只数三星」的羁绊在夹具里有值。
_V_LOGIC = DeployedView(
    front_slots=[Unit(char_id='云璃', star=1), Unit(char_id='三月七', star=1),
                 None, None])
_V_RAND = DeployedView(
    front_slots=_V_LOGIC.front_slots,
    back_slots=[Unit(char_id='长夜月', star=2), Unit(char_id='灵砂', star=1)])
_V_OBS = DeployedView(
    front_slots=_V_LOGIC.front_slots,
    back_slots=[*_V_RAND.back_slots,
                Unit(char_id='知更鸟·晴歌', star=3)])


def _expected(view: DeployedView) -> dict[str, int]:
    """用上阵行算期望值(前排单位 + 后排单位的不截断平铺)。"""
    front, back = deployed_rows_of_view(view)
    return _recount_board([*front, *back])


def test_board_follows_deployed_through_every_write_channel() -> None:
    """开局种子、逻辑写、逻辑随机写、观察写之后,board 都等于用当时上阵行算出的值。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    assert gs.board.value == {}, '上阵字段没写过时返回空表'
    seed_opening_state(gs)
    assert gs.board.value == _expected(gs.deployed.value)

    gs.write_logic(gs.deployed, _V_LOGIC, produced_by='test', sig=_LOGIC_SIG)
    assert gs.board.value == _expected(_V_LOGIC)
    gs.write_logic_rand(gs.deployed, _V_RAND, produced_by='test', sig=_LOGIC_SIG)
    assert gs.board.value == _expected(_V_RAND)
    gs.observe(gs.deployed, _V_OBS, sig=_OBS_SIG)
    assert gs.board.value == _expected(_V_OBS)
    assert gs.board.value['仙舟舰队'] == 2 and gs.board.value['千星商会'] == 1, \
        '期望值本身应当非空且含三星成员的只数三星羁绊(防等式两边同时算空)'


#: 六个写入口的调用方式。board 不是字段,这些入口对它一律抛错、写不进去。
#: ``write_logic`` 目前抛的是 AttributeError 而不是 KeyError:它先读目标的来源属性
#: (随机态继承判定),再找字段名;读口载体不带来源属性。两种错都算写不进去,
#: 所以它两种都接受——锁的是「写不进去」,不是错的种类。
_ENTRY_CALLS: dict[str, tuple] = {
    'observe': (lambda gs: gs.observe(gs.board, {'仙舟舰队': 9}, sig=_OBS_SIG),
                KeyError),
    'write_logic': (lambda gs: gs.write_logic(
        gs.board, {'仙舟舰队': 9}, produced_by='test', sig=_LOGIC_SIG),
        (KeyError, AttributeError)),
    'write_logic_rand': (lambda gs: gs.write_logic_rand(
        gs.board, {'仙舟舰队': 9}, produced_by='test', sig=_LOGIC_SIG),
        KeyError),
    'write_prior': (lambda gs: gs.write_prior(
        gs.board, {'仙舟舰队': 9}, evidence='prior:test', sig=_OBS_SIG),
        KeyError),
    'settle_truth': (lambda gs: gs.settle_truth(
        gs.board, {'仙舟舰队': 9}, _OBS_SIG), KeyError),
    'leave_screen': (lambda gs: gs.leave_screen(gs.board, _OBS_SIG), KeyError),
}


@pytest.mark.parametrize('entry', sorted(_ENTRY_CALLS))
def test_board_cannot_be_written(entry: str) -> None:
    """六个写入口对 board 一律抛错,board 的值不变。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.deployed, _V_OBS, sig=_OBS_SIG)
    before = dict(gs.board.value)
    call, raises = _ENTRY_CALLS[entry]
    with pytest.raises(raises):
        call(gs)
    assert gs.board.value == before


def test_board_relay_skipped_and_direct_assignment_rejected() -> None:
    """relay 对 board 直接跳过(返回 False,不写不抛);直接赋值抛 AttributeError。"""
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.deployed, _V_OBS, sig=_OBS_SIG)
    before = dict(gs.board.value)
    assert gs.relay(gs.board, {'仙舟舰队': 9},
                    sig=ChannelSig(family='logic_hook', actor='test')) is False
    assert gs.board.value == before
    with pytest.raises(AttributeError):
        gs.board = {'仙舟舰队': 9}   # type: ignore[misc]
    assert gs.board.value == before


def test_snapshot_board_computed_from_same_snapshot_rows() -> None:
    """流水快照的 ``values['board']`` = 用同一份快照里的上阵行算出的值;
    ``prov`` 里没有 board;上阵字段没值时快照不带这个键。"""
    empty_snap = GameState(
        schema_version=GAME_STATE_SCHEMA_VERSION).full_state_snapshot()
    assert 'board' not in empty_snap['values'] and 'board' not in empty_snap['prov']

    rows: list[dict] = []
    set_state_journal_sink(rows.append)
    set_run_id_provider(lambda: 'run_test_board')
    try:
        gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
        gs.observe(gs.deployed, _V_OBS, sig=_OBS_SIG)
    finally:
        set_run_id_provider(None)
        set_state_journal_sink(None)
    assert len(rows) == 1
    snap = rows[0]['state']
    deployed = snap['values']['deployed']
    # 快照里的单位是普通字典;还原成带属性的对象再算,星级才参与「只数三星」判定
    units = [SimpleNamespace(**u)
             for u in [*deployed['front_slots'], *deployed['back_slots']]
             if u is not None]
    assert snap['values']['board'] == _recount_board(units)
    assert snap['values']['board']['千星商会'] == 1
    assert 'board' not in snap['prov']


def test_board_counts_full_back_row_of_nine() -> None:
    """后排 9 格占满 → 计数含全部后排单位(第 7–9 格不被截掉)。"""
    back = [Unit(char_id=c, star=1) for c in (
        '云璃', '三月七', '长夜月', '花火', '灵砂', '桂乃芬',
        '瓦尔特', '忘归人', '那刻夏')]
    view = DeployedView(front_slots=[None] * 4, back_slots=back)
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    gs.observe(gs.deployed, view, sig=_OBS_SIG)
    assert gs.board.value == _expected(view)
    # 夹具全员一星、无「只数三星」的羁绊:逐个单位的标签数之和 = 计数总和。
    # 少算任何一格(截到 6 格会少三格)总和都会变小
    assert sum(gs.board.value.values()) == sum(
        len(unit_bond_tags(u)) for u in back)
