"""投资策略画面的观察函数与画面观察器测试(镜像 cw_screen_invest_strategy_observer.py)。

锁的设计约定:

- ``observe_invest_strategy_screen``:认一遍只做一次;写进状态容器的卡名(名单里的规范名)和逐卡刷新次数
  都取自这一次的读数;
- 读到了卡名、但对不上名单:状态容器一步不写,交回失败;
- 一张卡名都没读到:状态容器里这一屏会写的两样都不写,交回空候选(画面 op 的决策节点据此显式失败);
- 分组形态:分组随名单同一次写进状态容器;点击点的纵坐标用分组形态的卡名带;有组里的卡没读全 = 状态容器不写,交回失败;
- 观察器调它一次,给 agent 的结果取自同一份读数(卡名是画面上的写法);没写状态的那一帧回执带原因,
  读数照样给;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_invest_strategy_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.obs.cw_invest_strategy_obs import (
    INVEST_STRATEGY_SCREEN,
    InvestStrategyFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_strategy_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_strategy_observer import (
    STRATEGY_GROUPS_INCOMPLETE_REASON,
    STRATEGY_NAMES_UNLISTED_REASON,
    STRATEGY_NAMES_UNREAD_REASON,
    InvestStrategyObserver,
    invest_strategy_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 三张卡(画面从左到右,画面上的写法)和各自的刷新次数(次数, 文字中心 x, 文字中心 y)。
_OPTIONS = [('固定理财', 460, 489), ('退化', 960, 489), ('爆晶矿•金', 1459, 489)]
#: 同三张卡归一成名单里的写法(「•」归成「·」)。
_CANONICAL = [('固定理财', 460, 489), ('退化', 960, 489), ('爆晶矿·金', 1459, 489)]
_SLOTS = [(1, 477, 855), (1, 976, 855), (0, 1474, 855)]
#: 状态容器里刷新次数的键是名字归一以后的写法。
_LEFT_MAP = {'固定理财': 1, '退化': 1, '爆晶矿·金': 0}
#: 分组形态的一帧(存档帧 take_two 的读数):三张卡、两个组;刷新次数一条对应一个组,右组两张卡是同一条。
_GROUPED_OPTIONS = [('远见', 511, 569), ('伙伴总动员', 1004, 569), ('和平手枪祝福', 1407, 569)]
_GROUPED_GROUPS = (('选择一个', (1,)), ('两个都带走', (2, 3)))
_GROUPED_SLOTS = [(1, 525, 840), (1, 1217, 840), (1, 1217, 840)]


def _reading(**overrides) -> InvestStrategyFrameReading:
    """一份投资策略读数(三张卡都在名单里,第三张刷新用完);``overrides`` 换掉其中几项。"""
    values = {'options': list(_OPTIONS), 'options_canonical': list(_CANONICAL),
              'refresh_counts': list(_SLOTS), 'refresh_slots': list(_SLOTS)}
    values.update(overrides)
    return InvestStrategyFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _state(gs) -> tuple:
    """状态容器里这一屏会写的两样。"""
    return gs.invest_strategy_opts.value, gs.strategy_refresh_left.value


def _points(test_context: SrTestContext) -> list[tuple[int, int]]:
    """三张卡的点击点:x 取读数里的卡名横坐标,y 取画面档「区域-卡名行」中心。"""
    row = area_center(test_context, '区域-卡名行', INVEST_STRATEGY_SCREEN)
    assert row is not None
    return [(x, row.y) for _name, x, _y in _CANONICAL]


def test_observe_reads_frame_once_and_reports(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;状态容器里的卡名(名单里的写法)和逐卡刷新次数都是这一次读到的,
    刷新用完的那张写 0;每张卡的点击点随名单一并写进对局状态(动作 op 按槽位从这里取点)。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.names_unread is False and obs.names_unlisted is False
    assert obs.invest_strategy.options == _CANONICAL
    assert _state(match.gs) == (['固定理财', '退化', '爆晶矿·金'], _LEFT_MAP)
    assert match.gs.invest_strategy_opts_xy.value == _points(test_context)
    assert match.gs.invest_strategy_groups.value == (), '常规形态:观察到了、不分组'


def test_unlisted_names_write_nothing(test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """读到了卡名、但对不上名单:状态容器里这一屏会写的两样都不动,交回的载荷是空;
    观察器的回执「没写」并带原因,读到的卡名(画面上的写法)照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: _reading(options_canonical=None))
    before = _state(match.gs)

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)
    receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert obs.names_unlisted is True and obs.invest_strategy is None
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == STRATEGY_NAMES_UNLISTED_REASON
    assert receipt['extras']['strategies'] == [
        {'slot': 1, 'name': '固定理财', 'refresh_count': 1},
        {'slot': 2, 'name': '退化', 'refresh_count': 1},
        {'slot': 3, 'name': '爆晶矿•金', 'refresh_count': 0},
    ]


def test_unread_names_write_nothing_and_hand_back_empty_options(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡名都没读到:状态容器里这一屏会写的两样都不动;交回空候选;观察器的回执带「没读到卡名」的原因,
    读到的结果照样给。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: _reading(options=[], options_canonical=[],
                                                     refresh_counts=[], refresh_slots=[]))
    before = _state(match.gs)

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)
    receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert obs.invest_strategy.options == [] and obs.names_unread is True
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == STRATEGY_NAMES_UNREAD_REASON
    assert receipt['extras'] == {'strategies': [], 'strategy_groups': []}


def test_grouped_form_writes_groups_and_clicks_on_grouped_name_row(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """分组形态:分组随名单同一次写进状态容器;右组两张卡的刷新次数是组的那一条;点击点的横坐标照卡名,
    纵坐标用分组形态的卡名带(卡名比常规形态靠下约 80 像素)。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: _reading(options=list(_GROUPED_OPTIONS),
                                                     options_canonical=list(_GROUPED_OPTIONS),
                                                     refresh_slots=list(_GROUPED_SLOTS),
                                                     groups=list(_GROUPED_GROUPS)))

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)

    assert obs.invest_strategy is not None and obs.invest_strategy.groups == _GROUPED_GROUPS
    assert match.gs.invest_strategy_opts.value == ['远见', '伙伴总动员', '和平手枪祝福']
    assert match.gs.invest_strategy_groups.value == _GROUPED_GROUPS
    assert match.gs.strategy_refresh_left.value == {'远见': 1, '伙伴总动员': 1, '和平手枪祝福': 1}
    row = area_center(test_context, '区域-卡名行-带走形态', INVEST_STRATEGY_SCREEN)
    assert row is not None
    assert match.gs.invest_strategy_opts_xy.value == [(x, row.y) for _n, x, _y in _GROUPED_OPTIONS]


def test_grouped_form_with_a_group_not_fully_read_writes_nothing(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """分组形态,但右组只读到一张卡:状态容器里这一屏会写的都不动,交回的载荷是空;回执带原因,
    读到的两张卡照样给 agent。少一张卡还写的话,选了这组以后对局状态会少一张卡的效果。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame',
                        lambda ctx, screen: _reading(
                            options=_GROUPED_OPTIONS[:2], options_canonical=_GROUPED_OPTIONS[:2],
                            refresh_slots=_GROUPED_SLOTS[:2],
                            groups=[('选择一个', (1,)), ('两个都带走', (2,))]))
    before = _state(match.gs)

    obs = omod.observe_invest_strategy_screen(test_context, object(), session=match.session)
    receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert obs.groups_incomplete is True and obs.invest_strategy is None
    assert _state(match.gs) == before
    assert match.gs.invest_strategy_groups.value is None
    assert receipt['written'] is False and receipt['reason'] == STRATEGY_GROUPS_INCOMPLETE_REASON
    assert [s['name'] for s in receipt['extras']['strategies']] == ['远见', '伙伴总动员']


def test_observer_on_historical_image_writes_nothing(test_context: SrTestContext,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_invest_strategy_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))
    before = _state(match.gs)

    with offline_frame():
        receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == invest_strategy_extras_of(_reading(), _points(test_context))
    assert _state(match.gs) == before


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数,
    每张卡带点击坐标,键集和字段说明一致。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_invest_strategy_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_invest_strategy_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    receipt = InvestStrategyObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['extras'] == invest_strategy_extras_of(_reading(), _points(test_context))
    assert set(receipt['extras']) == set(InvestStrategyObserver.extras_doc)
