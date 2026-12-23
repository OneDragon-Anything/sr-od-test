"""结算画面的观察函数与画面观察器测试(镜像 cw_screen_settlement_observer.py)。

锁的设计约定:

- ``observe_settlement_screen``:认一遍只做一次、金币读一次;写进状态容器的生命值、连胜(带正负号)、
  胜负、进度、金币、等级、经验都取自这一次的读数;
- 生命值没读到(置信度不够)时不写生命值,别的照写;什么都没读到的那一帧不写;
- 三类结算画面(带「继续挑战」的那一页、败局页、团灭页)给 agent 的胜负三态和生命值是真帧上的真值;
- 画面档里「挑战成功」「挑战结束」两个标题区域互斥(「挑战结束」的帧不得命中「挑战成功」区域);
- 观察器调它一次,给 agent 的结果取自同一份读数;没有对局上下文、传图片路径读的历史图都不写,读数照样有;
- 演出页(``货币战争-结算-演出``)的观察器只给 ``progress_delta`` 一个键、恒不写状态,回执原因
  带画面自己的那一句;没有对局上下文是通用的那一句。

读法全部打桩(读法自己的用例在 ``obs/test_cw_settlement_obs.py`` 和
``obs/cw_settlement_obs/test_read_settle_anim_progress_delta.py``),三态、终局页与演出页用真帧。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.obs.cw_settlement_obs import (
    CHALLENGE_FAILED_SCREEN,
    SETTLEMENT_ANIM_SCREEN,
    SETTLEMENT_SCREEN,
    SettlementFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_settlement_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_settlement_observer import (
    ANIM_NOT_IN_STATE_REASON,
    NOTHING_READ_REASON,
    SettlementAnimObserver,
    SettlementFinalObserver,
    SettlementObservation,
    SettlementObserver,
    settlement_extras_of,
)
from sr_od.backend.screen_match import find_area_with_detail
from sr_od.context.frame_source import offline_frame


def _reading(**overrides) -> SettlementFrameReading:
    """一份「挑战结束」那一页的读数(生命值 75、连胜 2、等级 5);``overrides`` 换掉其中几项。"""
    values = {'hp_after': 75, 'hp_confidence': 1.0, 'verdict': 'ended', 'killed': None,
              'streak': 2, 'progress_delta': None, 'node_type': '普通战斗', 'plane_round': (1, 6),
              'assets': {'level': 5, 'xp_cur': 16, 'xp_next': 20}}
    values.update(overrides)
    return SettlementFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _install_readers(monkeypatch: pytest.MonkeyPatch, reading: SettlementFrameReading,
                     gold: int | None, ledger: list[str]) -> None:
    """读法和右上角金币换成桩:各记一笔,交回给定的读数。"""
    monkeypatch.setattr(omod, 'read_settlement_frame',
                        lambda ctx, screen, round_caps=None: ledger.append('读') or reading)
    monkeypatch.setattr(omod, 'read_settle_gold',
                        lambda ctx, screen: ledger.append('金币') or gold)


def _settlement_of(gs) -> tuple:
    """状态容器里最新一条结算记录的七样读数(生命值、连胜、胜负、进度、金币、等级、经验)。"""
    s = gs.settlement.value
    return (s.hp_after, s.streak_after, s.killed, s.progress_delta, s.gold, s.level, s.xp)


def test_observe_reads_once_and_reports(test_context: SrTestContext,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次、金币读一次;状态容器里的生命值、连胜、结算记录都是这一次读到的,
    连胜带着正负号原样写。"""
    match = _match(test_context, monkeypatch)
    ledger: list[str] = []
    _install_readers(monkeypatch, _reading(streak=-3), 8, ledger)

    obs = omod.observe_settlement_screen(test_context, object(), session=match.session)

    assert ledger == ['读', '金币']
    assert obs.nothing_read is False and obs.gold == 8
    assert match.gs.hp.value == 75 and match.gs.streak.value == -3
    assert _settlement_of(match.gs) == (75, -3, None, None, 8, 5, (16, 20))


def test_hp_without_confidence_is_not_written_but_rest_is(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """败局页:生命值没读到(置信度 0)就不写生命值(开局种下的值原样留着);进度 -22、没杀光照样写进结算记录。"""
    match = _match(test_context, monkeypatch)
    _install_readers(monkeypatch, _reading(hp_after=None, hp_confidence=0.0, verdict='ended',
                                           killed=False, progress_delta=-22, streak=None,
                                           assets={}), None, [])
    before = (match.gs.hp.value, match.gs.streak.value)

    omod.observe_settlement_screen(test_context, object(), session=match.session)

    assert (match.gs.hp.value, match.gs.streak.value) == before
    assert _settlement_of(match.gs) == (None, None, False, -22, None, None, None)


def test_nothing_read_writes_nothing(test_context: SrTestContext,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """什么都没读到(连标题都没有):状态容器一步不写;观察器的回执「没写」并带原因。
    只读到等级和经验也算没读到——这两样的样子在别的画面上也有,说明不了这是结算画面。"""
    match = _match(test_context, monkeypatch)
    _install_readers(monkeypatch, SettlementFrameReading(), None, [])
    monkeypatch.setattr(omod, 'report_settlement_frame',
                        lambda gs, reading, **kw: pytest.fail('什么都没读到不该写状态'))

    obs = omod.observe_settlement_screen(test_context, object(), session=match.session)
    receipt = SettlementObserver().observe(test_context, object(), None)
    _install_readers(monkeypatch, SettlementFrameReading(assets={'level': 5, 'xp_cur': 1, 'xp_next': 4}),
                     None, [])
    only_level = omod.observe_settlement_screen(test_context, object(), session=match.session)

    assert obs.nothing_read is True and only_level.nothing_read is True
    assert match.gs.settlement.value is None and match.gs.level.value != 5
    assert receipt['written'] is False and receipt['reason'] == NOTHING_READ_REASON
    assert receipt['extras']['is_failed'] is None, '标题没读到(verdict 是 null)时 is_failed 也是 null'


def test_observer_on_historical_image_writes_nothing(test_context: SrTestContext,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    _install_readers(monkeypatch, _reading(), 8, [])
    monkeypatch.setattr(omod, 'report_settlement_frame',
                        lambda gs, reading, **kw: pytest.fail('历史图不该写状态'))

    with offline_frame():
        receipt = SettlementObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == settlement_extras_of(
        SettlementObservation(reading=_reading(), gold=8))
    assert match.gs.settlement.value is None


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数,
    键集和字段说明一致。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    _install_readers(monkeypatch, _reading(), 8, [])
    monkeypatch.setattr(omod, 'report_settlement_frame',
                        lambda gs, reading, **kw: pytest.fail('没有对局上下文不该写状态'))

    receipt = SettlementObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['extras']['hp_after'] == 75 and receipt['extras']['verdict'] == 'ended'
    assert receipt['extras']['streak'] == 2 and receipt['extras']['gold'] == 8
    assert receipt['extras']['plane'] == 1 and receipt['extras']['round'] == 6
    assert receipt['extras']['xp'] == [16, 20]
    assert set(receipt['extras']) == set(SettlementObserver.extras_doc)


#: (帧所在画面, 帧态, 应命中的标题区域, 应命中的文字, 应不命中的标题区域, 胜负三态, 是不是团灭, 生命值)。
#: 「挑战结束」那一帧是修过的故障样本:两个标题共用两个字,曾把「挑战结束」的帧认成胜局。
_THREE_STATES: list[tuple[str, str, str, str, list[str], str, bool, int | None]] = [
    (SETTLEMENT_SCREEN, 'win', '标识-挑战成功', '挑战成功', ['标识-挑战结束'], 'win', False, 20),
    (SETTLEMENT_SCREEN, 'ended', '标识-挑战结束', '挑战结束', ['标识-挑战成功'], 'ended', False, 1),
    (CHALLENGE_FAILED_SCREEN, 'failed', '标识-挑战失败', '挑战失败',
     ['标识-挑战成功', '标识-挑战结束'], 'failed', True, 0),
]


@pytest.mark.parametrize(
    ('frame_screen', 'state', 'hit_area', 'hit_text', 'miss_areas', 'verdict', 'is_failed', 'hp_after'),
    _THREE_STATES,
)
def test_three_verdict_states_on_real_frames(
        test_context: SrTestContext, frame_screen: str, state: str, hit_area: str, hit_text: str,
        miss_areas: list[str], verdict: str, is_failed: bool, hp_after: int | None) -> None:
    """三态各一帧(真帧):标题区域该命中的命中、兄弟词的不互串;给 agent 的胜负、生命值是这一帧的真值。"""
    if not test_context.has_screen(frame_screen, state):
        pytest.skip(f'存档截图缺失:screens/{frame_screen}/{state}.webp')
    img = test_context.load_screen(frame_screen, state)

    detail = find_area_with_detail(
        test_context, img, test_context.screen_loader.get_area(frame_screen, hit_area))
    assert detail is not None and detail.matched_text == hit_text, f'{state}: 「{hit_area}」应命中'
    for miss in miss_areas:
        assert find_area_with_detail(
            test_context, img, test_context.screen_loader.get_area(SETTLEMENT_SCREEN, miss)) is None, \
            f'{state}: 「{miss}」不应命中(兄弟标题词互串)'

    receipt = SettlementObserver().observe(test_context, img.copy(), None)

    assert receipt['extras']['verdict'] == verdict
    assert receipt['extras']['is_failed'] == is_failed
    assert receipt['extras']['hp_after'] == hp_after


#: 局终页的六个键(终局画面的识别范围;读数不带输赢,也没有生命值/等级/经验)。
_FINAL_SIX_KEYS: set[str] = {'verdict', 'streak', 'progress_delta', 'plane', 'round', 'gold'}


@pytest.mark.parametrize(('frame_screen', 'state'), [
    ('货币战争-结算-终局', '轮败-前往结算按钮'),
    ('货币战争-结算-终局', '首领没杀光'),
], ids=['败局按钮帧', '首领没杀光通关首屏'])
def test_final_observer_six_keys_on_real_frames(
        test_context: SrTestContext, frame_screen: str, state: str) -> None:
    """终局页两帧(真帧):给 agent 的读数键集 = extras_doc 的键集,且恰好是本页的六个键;
    两帧标题都是「挑战结束」,verdict 都是 ended(它不说明这一局是通关还是战败);
    败局帧进度 -22,没杀光的通关首屏没有进度、节点行是 3-7。"""
    if not test_context.has_screen(frame_screen, state):
        pytest.skip(f'存档截图缺失:screens/{frame_screen}/{state}.webp')
    img = test_context.load_screen(frame_screen, state)

    receipt = SettlementFinalObserver().observe(test_context, img.copy(), None)

    assert set(receipt['extras']) == set(SettlementFinalObserver.extras_doc) == _FINAL_SIX_KEYS
    assert receipt['extras']['verdict'] == 'ended'
    if state == '轮败-前往结算按钮':
        assert receipt['extras']['progress_delta'] == -22
    else:
        assert receipt['extras']['progress_delta'] is None
        assert receipt['extras']['plane'] == 3 and receipt['extras']['round'] == 7


def test_anim_observer_on_real_frame_reads_one_key_and_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """演出页真帧(进度 +2):给 agent 的键集 = 字段说明的键集 = {progress_delta}、值是帧上真值;
    有对局上下文的实时帧也不写状态(最新一条结算记录、生命值、金币都不变),回执原因带画面自己的那一句。"""
    if not test_context.has_screen(SETTLEMENT_ANIM_SCREEN, '进度加2'):
        pytest.skip(f'存档截图缺失:screens/{SETTLEMENT_ANIM_SCREEN}/进度加2.webp')
    img = test_context.load_screen(SETTLEMENT_ANIM_SCREEN, '进度加2')
    match = _match(test_context, monkeypatch)
    before = (match.gs.hp.value, match.gs.gold.value)

    receipt = SettlementAnimObserver().observe(test_context, img.copy(), None)

    assert set(receipt['extras']) == set(SettlementAnimObserver.extras_doc) == {'progress_delta'}
    assert receipt['extras']['progress_delta'] == 2
    assert receipt['written'] is False
    assert receipt['reason'] == ANIM_NOT_IN_STATE_REASON
    assert match.gs.settlement.value is None, '演出页的读数不写进对局状态'
    assert (match.gs.hp.value, match.gs.gold.value) == before


def test_anim_observer_without_match_gives_generic_reason(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """演出页真帧、没有对局上下文:回执原因是通用的那一句(不是画面自己的),读数照样给。"""
    if not test_context.has_screen(SETTLEMENT_ANIM_SCREEN, '进度加2'):
        pytest.skip(f'存档截图缺失:screens/{SETTLEMENT_ANIM_SCREEN}/进度加2.webp')
    img = test_context.load_screen(SETTLEMENT_ANIM_SCREEN, '进度加2')
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)

    receipt = SettlementAnimObserver().observe(test_context, img.copy(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert 'progress_delta' in receipt['extras']
