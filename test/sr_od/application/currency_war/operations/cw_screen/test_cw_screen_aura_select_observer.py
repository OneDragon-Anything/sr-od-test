"""主角光环选择画面的观察函数与画面观察器测试(镜像 cw_screen_aura_select_observer.py)。

锁的设计约定:

- ``observe_aura_select_screen``:认一遍只做一次;光环名单每帧整写(认不出的格写
  ``CANDIDATE_UNKNOWN`` 标记),选中卡位与中央主角槽角色跟着照常写(不再跟着卡名不写);
- 名单里有认不出的格(读到字过不了门,或整卡没读到字)= 名单照写、回执 written 为真,
  观察器的 ``unknown_slots.options`` 列出认不出的格号;上一帧已知的名字被盖掉时留一行证据,
  持续认不出只打普通日志;
- 光环卡或预览槽区域没建档(配置问题):状态容器一步不写,交回失败;
- 观察器调它一次,给 agent 的结果取自同一份读数(规范名,过不了门的槽给原样名,
  读不到的槽给空;槽位点排表同源);
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_aura_select_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import (
    CANDIDATE_UNKNOWN,
    game_state_of,
)
from sr_od.application.currency_war.kernel.cw_obs_core import (
    SLOT_EXACT,
    SLOT_UNKNOWN,
    SlotResolve,
)
from sr_od.application.currency_war.obs.cw_aura_select_obs import (
    AuraSelectFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_aura_select_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_aura_select_observer import (
    AURA_CENTERS_UNARCHIVED_REASON,
    AURA_SLOTS_UNARCHIVED_REASON,
    AuraSelectObserver,
    aura_select_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 归档帧的读数(两卡在名单里,读得一字不差;中心 = 档 area 中心;拖拽源点排表取头一个代表)。
_RAW = ('富翁的梦泡', '闪耀蓝星')
_CENTERS = [(420, 485), (1500, 492)]
_POINTS = {'front': [(810, 621)], 'back': [(715, 760)]}
_EXTRAS_POINTS = {
    'front': [{'slot': 1, 'cx': 810, 'cy': 621}],
    'back': [{'slot': 1, 'cx': 715, 'cy': 760}],
}


def _resolved(canon_tiers: list[tuple[str, str]],
              raws: list[str] | None = None) -> list[SlotResolve]:
    """逐格归一结果(恒两项;``canon_tiers`` = [(canon, tier)],``raws`` 缺省取 canon,
    认不出的格可给画面原文)。"""
    out: list[SlotResolve] = []
    for i, (canon, tier) in enumerate(canon_tiers):
        raw = raws[i] if raws else canon
        out.append(SlotResolve(
            canon=CANDIDATE_UNKNOWN if tier == SLOT_UNKNOWN else canon,
            tier=tier, raw='' if tier == SLOT_UNKNOWN and not raws else raw))
    return out


def _extras(**overrides) -> dict:
    """给 agent 的完整结果(默认 = 一份正常读数拼出来的,没有卡被选中);``overrides`` 换掉其中几项。"""
    base: dict = {'aura_left': '富翁的梦泡', 'aura_right': '闪耀蓝星',
                  'protagonist': '那刻夏', 'slot_points': _EXTRAS_POINTS,
                  'aura_selected_slot': None, 'aura_card_selected': None,
                  'gold': None}
    base.update(overrides)
    return base


def _reading(**overrides) -> AuraSelectFrameReading:
    """一份光环读数(两卡都在名单里;back_count_known 真 = 对局状态里记着后排格数的一帧);
    ``overrides`` 换掉其中几项。"""
    values = {'raw_left': _RAW[0], 'raw_right': _RAW[1],
              'resolved': _resolved([('富翁的梦泡', SLOT_EXACT),
                                     ('闪耀蓝星', SLOT_EXACT)]),
              'aura_centers': list(_CENTERS), 'preview_points': dict(_POINTS),
              'back_count_known': True,
              'center_occupied': True, 'center_char': '那刻夏'}
    values.update(overrides)
    return AuraSelectFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _state(gs) -> tuple:
    """状态容器里这一屏会写的两样(光环名 + 中央主角槽角色;坐标不上报,槽位是固定建档几何)。"""
    return (gs.aura_select_opts.value, gs.aura_protagonist.value)


def test_observe_reads_frame_once_and_reports(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;状态容器里的光环名(名单里的写法)、中央主角槽角色
    都是这一次读到的。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_aura_select_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())

    obs = omod.observe_aura_select_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.names_unread is False and obs.names_unlisted is False
    assert obs.centers_missing is False and obs.slots_missing is False
    assert obs.reported is True
    assert obs.aura_select is not None
    assert obs.aura_select.aura_left == '富翁的梦泡' and obs.aura_select.aura_right == '闪耀蓝星'
    assert _state(match.gs) == (['富翁的梦泡', '闪耀蓝星'], '那刻夏')
    assert match.gs.aura_selected_slot.value is None   # 这份读数没有卡被选中


def test_selected_slot_written_every_frame_and_mirrored_in_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """被选中的卡位每帧整写:选中的那一帧写 1,换掉以后的帧写回 None(不沿用旧值);
    给 agent 的 ``aura_selected_slot`` 与状态容器同值;``aura_card_selected``(横幅判定)
    只进给 agent 的结果,对局状态里没有它。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_aura_select_frame',
                        lambda ctx, screen: _reading(selected_slot=1, card_selected=False))

    receipt = AuraSelectObserver().observe(test_context, object(), None)

    assert match.gs.aura_selected_slot.value == 1
    assert receipt['extras']['aura_selected_slot'] == 1
    assert receipt['extras']['aura_card_selected'] is False

    monkeypatch.setattr(omod, 'read_aura_select_frame',
                        lambda ctx, screen: _reading(selected_slot=None, card_selected=True))
    receipt = AuraSelectObserver().observe(test_context, object(), None)

    assert match.gs.aura_selected_slot.value is None
    assert receipt['extras']['aura_selected_slot'] is None
    assert receipt['extras']['aura_card_selected'] is True


def test_empty_center_slot_clears_protagonist(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """中央槽空:``aura_protagonist`` 明确写 None(不沿用旧值——换下 / 清空后沿用旧值
    会报一个不在槽里的人);光环名照常写。槽没判(区域没建档)= 不写,旧值保留。"""
    match = _match(test_context, monkeypatch)
    # 先有一帧「槽里是那刻夏」
    monkeypatch.setattr(omod, 'read_aura_select_frame', lambda ctx, screen: _reading())
    omod.observe_aura_select_screen(test_context, object(), session=match.session)
    assert match.gs.aura_protagonist.value == '那刻夏'
    # 下一帧槽空
    monkeypatch.setattr(omod, 'read_aura_select_frame',
                        lambda ctx, screen: _reading(center_occupied=False, center_char=None))
    omod.observe_aura_select_screen(test_context, object(), session=match.session)
    assert match.gs.aura_protagonist.value is None
    assert list(match.gs.aura_select_opts.value) == ['富翁的梦泡', '闪耀蓝星']
    # 槽没判(区域没建档)→ 不写,值保持 None;有卡没认出 → 也不写
    monkeypatch.setattr(omod, 'read_aura_select_frame',
                        lambda ctx, screen: _reading(center_occupied=None, center_char=None))
    omod.observe_aura_select_screen(test_context, object(), session=match.session)
    assert match.gs.aura_protagonist.value is None


def test_unmatched_name_writes_marker_and_extras_gives_raw(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """读到了名字、但过不了归一门:该格写认不出标记(名单照写,回执 written 为真),
    连带的选中卡位、主角槽角色照常写;``unknown_slots.options`` 列出那一格;
    给 agent 的名字是画面上的原样名。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(
        omod, 'read_aura_select_frame',
        lambda ctx, screen: _reading(
            raw_right='稀有光环X',
            resolved=_resolved([('富翁的梦泡', SLOT_EXACT), (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)],
                               raws=['富翁的梦泡', '稀有光环X'])))

    obs = omod.observe_aura_select_screen(test_context, object(), session=match.session)
    receipt = AuraSelectObserver().observe(test_context, object(), None)

    assert obs.names_unread is False and obs.names_unlisted is True
    assert obs.reported is True
    assert list(match.gs.aura_select_opts.value) == ['富翁的梦泡', CANDIDATE_UNKNOWN]
    assert match.gs.aura_selected_slot.value is None
    assert match.gs.aura_protagonist.value == '那刻夏'
    assert receipt['written'] is True and receipt['reason'] is None
    assert receipt['unknown_slots'] == {'options': [2]}
    assert receipt['extras'] == _extras(aura_right='稀有光环X')


def test_unread_name_writes_marker_for_that_slot(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """任一卡的名字都没读到:那一格写认不出标记,名单照写(回执 written 为真);
    给 agent 的名字是空;``unknown_slots.options`` 列出那一格。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(
        omod, 'read_aura_select_frame',
        lambda ctx, screen: _reading(
            raw_left='', resolved=_resolved([(CANDIDATE_UNKNOWN, SLOT_UNKNOWN),
                                             ('闪耀蓝星', SLOT_EXACT)], raws=['', '闪耀蓝星'])))

    obs = omod.observe_aura_select_screen(test_context, object(), session=match.session)
    receipt = AuraSelectObserver().observe(test_context, object(), None)

    assert obs.names_unread is True and obs.names_unlisted is True
    assert obs.reported is True
    assert list(match.gs.aura_select_opts.value) == [CANDIDATE_UNKNOWN, '闪耀蓝星']
    assert receipt['written'] is True
    assert receipt['unknown_slots'] == {'options': [1]}
    assert receipt['extras'] == _extras(aura_left=None)


def test_unknown_overwrites_previous_known_and_notes_evidence(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """上一帧已知、这一帧认不出:当帧盖掉(不沿用旧名单),留证助手打一行告警并落一行证据;
    下一帧持续认不出(上一帧也是认不出)只打普通日志,不再告警、不再落证据。
    (框架 logger propagate=False,日志经模块 ``_log`` 的打桩记录;``obs_conflict`` 打桩记录调用。)"""
    match = _match(test_context, monkeypatch)
    readings = iter([
        _reading(),
        _reading(raw_right='稀有光环X',
                 resolved=_resolved([('富翁的梦泡', SLOT_EXACT), (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)],
                                    raws=['富翁的梦泡', '稀有光环X'])),
        _reading(raw_right='稀有光环X',
                 resolved=_resolved([('富翁的梦泡', SLOT_EXACT), (CANDIDATE_UNKNOWN, SLOT_UNKNOWN)],
                                    raws=['富翁的梦泡', '稀有光环X'])),
    ])
    monkeypatch.setattr(omod, 'read_aura_select_frame',
                        lambda ctx, screen: next(readings))

    class _LogSpy:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str]] = []

        def warning(self, fmt: str, *args) -> None:
            self.calls.append(('WARNING', fmt % args if args else fmt))

        def info(self, fmt: str, *args) -> None:
            self.calls.append(('INFO', fmt % args if args else fmt))

        def error(self, fmt: str, *args) -> None:
            self.calls.append(('ERROR', fmt % args if args else fmt))

    log_spy = _LogSpy()
    monkeypatch.setattr('sr_od.application.currency_war.kernel.cw_observe._log',
                        log_spy)
    conflicts: list[dict] = []

    def _spy_conflict(field, old, new, screen=None, **kw) -> None:
        conflicts.append({'field': field, 'old': old, 'new': new, **kw})

    monkeypatch.setattr('sr_od.application.currency_war.kernel.cw_observe.obs_conflict',
                        _spy_conflict)

    assert omod.observe_aura_select_screen(
        test_context, object(), session=match.session).reported is True
    assert _state(match.gs)[0] == ['富翁的梦泡', '闪耀蓝星']
    assert conflicts == [] and log_spy.calls == []

    obs2 = omod.observe_aura_select_screen(test_context, object(), session=match.session)
    assert _state(match.gs)[0] == ['富翁的梦泡', CANDIDATE_UNKNOWN]
    obs3 = omod.observe_aura_select_screen(test_context, object(), session=match.session)

    assert obs2.names_unlisted and obs3.names_unlisted
    warns = [c for c in log_spy.calls if c[0] == 'WARNING' and '候选认不出' in c[1]]
    assert len(warns) == 1, log_spy.calls
    assert '盖掉了上一帧已知的名字' in warns[0][1]
    infos = [c for c in log_spy.calls if c[0] == 'INFO' and '候选认不出' in c[1]]
    assert len(infos) == 1, log_spy.calls
    assert len(conflicts) == 1
    assert conflicts[0]['field'] == 'aura_select_opts'
    assert conflicts[0]['old'] == ['富翁的梦泡', '闪耀蓝星']
    assert conflicts[0]['source'] == 'candidate_unknown'


def test_missing_centers_writes_nothing(test_context: SrTestContext,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    """光环卡的区域没建档(中心取不出):名字照读、读数照样给 agent,但状态容器一步不动
    (配置问题,不是读不清;回执 ``unknown_slots`` 为 null)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_aura_select_frame',
                        lambda ctx, screen: _reading(aura_centers=None))
    before = _state(match.gs)

    obs = omod.observe_aura_select_screen(test_context, object(), session=match.session)
    receipt = AuraSelectObserver().observe(test_context, object(), None)

    assert obs.centers_missing is True and obs.aura_select is None
    assert obs.reported is False
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == AURA_CENTERS_UNARCHIVED_REASON
    assert receipt['unknown_slots'] is None
    assert receipt['extras'] == _extras()


def test_missing_slots_writes_nothing(test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """预览槽的区域没建档(拖拽源点产不出):名字照读、读数照样给 agent,但状态容器一步不动。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_aura_select_frame',
                        lambda ctx, screen: _reading(preview_points=None))
    before = _state(match.gs)

    obs = omod.observe_aura_select_screen(test_context, object(), session=match.session)
    receipt = AuraSelectObserver().observe(test_context, object(), None)

    assert obs.slots_missing is True and obs.aura_select is None
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == AURA_SLOTS_UNARCHIVED_REASON
    assert receipt['extras'] == _extras(slot_points=None)


def test_back_count_unknown_gives_agent_null_back_row() -> None:
    """对局状态里没有后排格数(back_count_known 假):给 agent 的后排那一排是 None,前排照给。"""
    assert aura_select_extras_of(_reading(back_count_known=False))['slot_points'] == \
        {'front': _EXTRAS_POINTS['front'], 'back': None}


def test_observer_on_historical_image_writes_nothing(test_context: SrTestContext,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent;回执的 ``unknown_slots`` 为 null(这一帧没写)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_aura_select_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_aura_select_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))
    before = _state(match.gs)

    with offline_frame():
        receipt = AuraSelectObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['unknown_slots'] is None
    assert receipt['extras'] == aura_select_extras_of(_reading())
    assert _state(match.gs) == before


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数,
    键集和字段说明一致。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_aura_select_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_aura_select_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    receipt = AuraSelectObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['unknown_slots'] is None
    assert receipt['extras'] == aura_select_extras_of(_reading())
    assert set(receipt['extras']) == set(AuraSelectObserver.extras_doc)
