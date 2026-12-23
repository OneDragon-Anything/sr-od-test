"""位面详情画面的底层函数与画面观察器测试(镜像 cw_screen_plane_detail_observer.py)。

锁的设计约定:
- 认一遍只做一次;给 agent 的结果五个键(节点条、正在看的位面、详情条类型名、首领名、词缀),
  键集和字段说明一致;
- 敌人词缀走原有的写门:对局状态里还没有词缀时写进去(纠名后的规范名);读到了词缀就登记词缀效果;
  这一帧一个词缀名都没读出来时不报(不拿空名单去抹掉随机猜出来的那份),读到了但有纠不回名单的
  也不报(半截名单会把猜出来的那份顶掉),首领名照常填;
- 首领名只填对局状态里空着的那一格,那格已经有名字就不动;「正在看第几个位面」要位面卡上的环和
  详情条节点编号两样读出同一个位面才填,只认出一样(或者两样对不上)就不填,回执说明原因;
- 这一帧没往对局状态里写进东西时,回执说「没写」并带这个画面的原因;
- 没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,读数照样给。

读法打桩(读法自己的真帧用例在 ``obs/test_cw_plane_detail_obs.py``),这里只锁编排、上报和拼结果。
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

import sr_od.application.currency_war.kernel.cw_affix_effects as affix_effects
import sr_od.application.currency_war.operations.cw_screen.cw_screen_plane_detail_observer as omod
from sr_od.application.currency_war.kernel.cw_game_state import (
    ChannelSig,
    game_state_of,
)
from sr_od.application.currency_war.obs.cw_plane_detail_obs import (
    PlaneDetailFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_plane_detail_observer import (
    AFFIX_NAME_UNLISTED_REASON,
    BOSS_SINGLE_EVIDENCE_REASON,
    NOTHING_NEW_REASON,
    PlaneDetailObserver,
)
from sr_od.context.frame_source import offline_frame

#: 位面 2 的节点条读数(七节点;首领在最后一格)。
_NODES_2 = [
    {'slot': 1, 'type': 'battle', 'cx': 443, 'cy': 585},
    {'slot': 2, 'type': 'diamond', 'cx': 624, 'cy': 585},
    {'slot': 3, 'type': 'supply', 'cx': 805, 'cy': 585},
    {'slot': 4, 'type': 'battle', 'cx': 986, 'cy': 585},
    {'slot': 5, 'type': 'encounter', 'cx': 1167, 'cy': 585},
    {'slot': 6, 'type': 'reward', 'cx': 1347, 'cy': 585},
    {'slot': 7, 'type': 'boss', 'cx': 1529, 'cy': 587},
]
#: 位面 2 上选中首领节点那一帧的读数(手造的读数形状;位面卡上的环和详情条节点编号都读出位面 2)。
_BOSS_FRAME_2 = PlaneDetailFrameReading(
    viewing_plane=2, detail_plane=2, nodes=_NODES_2, node_type_label='首领节点',
    boss_icon_name='不死者联盟', affixes=['侵蚀·随从强化', '供不应求'],
    affixes_canonical=['侵蚀·随从强化', '供不应求'], difficulty_ref=35)


def _install(monkeypatch: pytest.MonkeyPatch, test_context: SrTestContext,
             reading: PlaneDetailFrameReading) -> tuple[SimpleNamespace, list[str], list[tuple]]:
    """装对局上下文;认一遍换成记录桩;词缀效果登记换成记录桩。返回(对局上下文, 读的记录, 登记的记录)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    reads: list[str] = []
    monkeypatch.setattr(omod, 'read_plane_detail_frame',
                        lambda ctx, screen: reads.append('读') or reading)
    registered: list[tuple] = []
    monkeypatch.setattr(affix_effects, 'register_affixes_from_names',
                        lambda sess, names: registered.append((sess, list(names))) or [])
    return match, reads, registered


def test_observe_writes_affixes_fills_empty_boss_slot_and_registers_affixes(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;词缀写进对局状态,首领名填进位面 2 那一格(另外两格还空着);
    词缀效果登记了一次;回执说写了;给 agent 的结果五个键、能转 JSON、键集和字段说明一致。"""
    match, reads, registered = _install(monkeypatch, test_context, _BOSS_FRAME_2)

    receipt = PlaneDetailObserver().observe(test_context, object(), None)

    assert reads == ['读']
    assert receipt['written'] is True and receipt['reason'] is None
    assert match.gs.enemy_affixes.value == ['侵蚀·随从强化', '供不应求']
    assert match.gs.plane_bosses.value == [None, '不死者联盟', None]
    assert registered == [(match.session, ['侵蚀·随从强化', '供不应求'])]
    assert receipt['extras'] == {
        'node_types': _NODES_2, 'viewing_plane': 2, 'node_type_label': '首领节点',
        'boss_name': '不死者联盟', 'affixes': ['侵蚀·随从强化', '供不应求']}
    json.dumps(receipt['extras'])
    assert set(receipt['extras']) == set(PlaneDetailObserver.extras_doc)


def test_observe_does_not_overwrite_and_reports_nothing_new(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """同一帧读第二遍:词缀和首领名对局状态里都有了,一步不写,回执说「没写」并带这个画面的原因。"""
    match, _, _ = _install(monkeypatch, test_context, _BOSS_FRAME_2)
    PlaneDetailObserver().observe(test_context, object(), None)
    seq_after_first = match.gs.write_seq

    again = PlaneDetailObserver().observe(test_context, object(), None)

    assert again['written'] is False and again['reason'] == NOTHING_NEW_REASON
    assert match.gs.write_seq == seq_after_first
    assert match.gs.plane_bosses.value == [None, '不死者联盟', None]


@pytest.mark.parametrize(('viewing_plane', 'detail_plane'), [
    (None, 2),   # 位面卡上的环没认出来
    (2, None),   # 详情条节点编号没读出位面数字
    (2, 1),      # 两样读出的不是同一个位面
])
def test_boss_name_needs_two_agreeing_evidences(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch,
        viewing_plane: int | None, detail_plane: int | None) -> None:
    """「正在看第几个位面」没有两样证据一致时,首领名不知道该填哪一格,不填:首领名单一步不动,
    回执说「没写」并说明原因;首领名照样在给 agent 的结果里。"""
    match, _, _ = _install(monkeypatch, test_context, PlaneDetailFrameReading(
        viewing_plane=viewing_plane, detail_plane=detail_plane,
        node_type_label='首领节点', boss_icon_name='不死者联盟'))

    receipt = PlaneDetailObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == BOSS_SINGLE_EVIDENCE_REASON
    assert not match.gs.plane_bosses.value
    assert receipt['extras']['boss_name'] == '不死者联盟'


def test_empty_affix_reading_keeps_guessed_list(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """对局状态里的词缀是随机猜出来的时候:这一帧读到词缀名就换成读到的;一个名字都没读出来就不动
    猜出来的那份(空名单不是「亲眼看过了没有词缀」的证据)。"""
    match, _, _ = _install(monkeypatch, test_context, PlaneDetailFrameReading())
    gs = match.gs
    gs.write_logic_rand(gs.enemy_affixes, ['随机猜的词缀'], produced_by='test',
                        evidence='test_guess', sig=ChannelSig(family='logic_action', actor='test'))

    PlaneDetailObserver().observe(test_context, object(), None)

    assert gs.enemy_affixes.value == ['随机猜的词缀']
    monkeypatch.setattr(omod, 'read_plane_detail_frame',
                        lambda ctx, screen: PlaneDetailFrameReading(
                            affixes=['供不应求'], affixes_canonical=['供不应求']))
    PlaneDetailObserver().observe(test_context, object(), None)

    assert gs.enemy_affixes.value == ['供不应求']


def test_unlisted_affix_name_skips_affix_write_but_still_fills_boss(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """词缀读到了名字、但有纠不回名单的:词缀名单和效果账本都不动(半截名单会把猜出来的
    那份顶掉),首领名照常填;回执按写没写过东西定,给 agent 的词缀是原样名字;
    什么都没写成的那一帧回执说「没写」并带词缀的原因。"""
    reading = PlaneDetailFrameReading(
        viewing_plane=2, detail_plane=2, nodes=_NODES_2, node_type_label='首领节点',
        boss_icon_name='不死者联盟', affixes=['供不应求', '根本没这个词缀'],
        affixes_canonical=None, difficulty_ref=35)
    match, _, registered = _install(monkeypatch, test_context, reading)
    gs = match.gs
    gs.write_logic_rand(gs.enemy_affixes, ['随机猜的词缀'], produced_by='test',
                        evidence='test_guess', sig=ChannelSig(family='logic_action', actor='test'))

    receipt = PlaneDetailObserver().observe(test_context, object(), None)

    assert receipt['written'] is True and receipt['reason'] is None
    assert gs.enemy_affixes.value == ['随机猜的词缀']
    assert gs.plane_bosses.value == [None, '不死者联盟', None]
    assert registered == []
    assert receipt['extras']['affixes'] == ['供不应求', '根本没这个词缀']

    # 换成首领名也没得填的一帧:什么都没写,回执带词缀纠名失败的原因。
    monkeypatch.setattr(omod, 'read_plane_detail_frame',
                        lambda ctx, screen: PlaneDetailFrameReading(
                            affixes=['根本没这个词缀'], affixes_canonical=None))
    nothing = PlaneDetailObserver().observe(test_context, object(), None)

    assert nothing['written'] is False
    assert nothing['reason'] == AFFIX_NAME_UNLISTED_REASON


def test_observer_without_match_or_on_historical_image_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文、传图片路径读的历史图:回执原因是通用那两句,读数照样给,不碰对局状态。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_plane_detail_frame', lambda ctx, screen: _BOSS_FRAME_2)

    receipt = PlaneDetailObserver().observe(test_context, object(), None)
    with offline_frame():
        historical = PlaneDetailObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert historical['written'] is False and historical['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == historical['extras'] == {
        'node_types': _NODES_2, 'viewing_plane': 2, 'node_type_label': '首领节点',
        'boss_name': '不死者联盟', 'affixes': ['侵蚀·随从强化', '供不应求']}

def test_extras_affixes_empty_list_kept() -> None:
    """位面详情的 affixes 空列表照给:可能是这个位面没有词缀,或词缀名没读出来,分不开
    (本画面这一键值不动,只改字段说明)。"""
    data = omod.plane_detail_extras_of(omod.PlaneDetailObservation(
        reading=PlaneDetailFrameReading()))
    assert data['affixes'] == []
