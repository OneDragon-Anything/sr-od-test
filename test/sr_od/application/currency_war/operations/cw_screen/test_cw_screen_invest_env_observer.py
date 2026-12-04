"""投资环境画面的观察函数与画面观察器测试(镜像 cw_screen_invest_env_observer.py)。

锁的设计约定:

- ``observe_invest_env_screen``:认一遍只做一次;写进状态容器的卡名(名单里的规范名)和刷新次数
  都取自这一次的读数;
- 读到了卡名、但对不上名单:状态一步不写,交回失败;
- 一张卡名都没读到:状态容器里这一屏会写的两样(卡名、刷新次数)都不写,交回空候选
  (画面 op 的决策节点据此显式失败);
- 观察器调它一次,给 agent 的结果取自同一份读数;没写状态的那一帧回执带原因,读数照样给;
- 没有对局上下文、传图片路径读的历史图:都不写,回执原因写明,读数照样有。

读法全部打桩(读法自己的用例在 ``obs/test_cw_invest_env_obs.py``),这里只锁编排和写入。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test.conftest import SrTestContext

from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
from sr_od.application.currency_war.kernel.cw_obs_core import area_center
from sr_od.application.currency_war.obs.cw_invest_env_obs import (
    INVEST_ENV_SCREEN,
    InvestEnvFrameReading,
)
from sr_od.application.currency_war.operations.cw_screen import (
    cw_screen_invest_env_observer as omod,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_env_observer import (
    ENV_NAMES_UNLISTED_REASON,
    ENV_NAMES_UNREAD_REASON,
    InvestEnvObserver,
    invest_env_extras_of,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_observer import (
    NO_MANUAL_MATCH_REASON,
    OFFLINE_FRAME_REASON,
)
from sr_od.context.frame_source import offline_frame

#: 三张卡(名单里的名字,按画面从左到右)。
_OPTIONS = [('小小巨人邀请', 438), ('二手市场', 960), ('过剩经费', 1480)]


def _reading(**overrides) -> InvestEnvFrameReading:
    """一份投资环境读数(三张卡都在名单里,刷新剩 1 次);``overrides`` 换掉其中几项。"""
    values = {'options': list(_OPTIONS), 'options_canonical': list(_OPTIONS),
              'refresh': (1, 769, 982)}
    values.update(overrides)
    return InvestEnvFrameReading(**values)


def _match(test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """上下文挂一个对局容器(会话是任意对象:状态容器按会话新建一支)。"""
    session = SimpleNamespace()
    match = SimpleNamespace(session=session, gs=game_state_of(session))
    monkeypatch.setattr(test_context, 'cw_match', match, raising=False)
    return match


def _state(gs) -> tuple:
    """状态容器里这一屏会写的两样。"""
    return gs.invest_env_opts.value, gs.env_refresh_left.value


def _points(test_context: SrTestContext) -> list[tuple[int, int]]:
    """三张卡的点击点:x 取读数里的卡名横坐标,y 取画面档「区域-卡牌描述行」中心。"""
    row = area_center(test_context, '区域-卡牌描述行', INVEST_ENV_SCREEN)
    assert row is not None
    return [(x, row.y) for _name, x in _OPTIONS]


def test_observe_reads_frame_once_and_reports(test_context: SrTestContext,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """有对局上下文:认一遍只做一次;状态容器里的卡名和刷新次数都是这一次读到的;每张卡的
    点击点随名单一并写进对局状态(动作 op 按槽位从这里取点),与名单同长同序。"""
    match = _match(test_context, monkeypatch)
    reads: list[object] = []
    monkeypatch.setattr(omod, 'read_invest_env_frame',
                        lambda ctx, screen: reads.append(screen) or _reading())

    obs = omod.observe_invest_env_screen(test_context, object(), session=match.session)

    assert len(reads) == 1
    assert obs.names_unlisted is False and obs.names_unread is False
    assert obs.invest_env.options == _OPTIONS
    assert _state(match.gs) == (['小小巨人邀请', '二手市场', '过剩经费'], 1)
    assert match.gs.invest_env_opts_xy.value == _points(test_context)


def test_unlisted_names_write_nothing(test_context: SrTestContext,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """读到了卡名、但对不上名单:状态容器里这一屏会写的两样都不动;观察器的回执「没写」并带原因,
    读到的卡名照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_env_frame',
                        lambda ctx, screen: _reading(options_canonical=None))
    before = _state(match.gs)

    obs = omod.observe_invest_env_screen(test_context, object(), session=match.session)
    receipt = InvestEnvObserver().observe(test_context, object(), None)

    assert obs.names_unlisted is True and obs.invest_env is None
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == ENV_NAMES_UNLISTED_REASON
    assert receipt['extras']['envs'] == [
        {'slot': 1, 'name': '小小巨人邀请'},
        {'slot': 2, 'name': '二手市场'},
        {'slot': 3, 'name': '过剩经费'},
    ]


def test_unread_names_write_nothing_and_hand_back_empty_options(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """一张卡名都没读到:状态容器里这一屏会写的两样都不动(没卡名时刷新次数也不写);
    交回空候选;观察器的回执带「没读到卡名」的原因,读到的刷新次数照样给。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_env_frame',
                        lambda ctx, screen: _reading(options=[], options_canonical=None))
    before = _state(match.gs)

    obs = omod.observe_invest_env_screen(test_context, object(), session=match.session)
    receipt = InvestEnvObserver().observe(test_context, object(), None)

    assert obs.invest_env.options == [] and obs.names_unread is True
    assert _state(match.gs) == before
    assert receipt['written'] is False and receipt['reason'] == ENV_NAMES_UNREAD_REASON
    assert receipt['extras'] == {'envs': [], 'refresh_left': 1}


def test_observer_on_historical_image_writes_nothing(test_context: SrTestContext,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """传图片路径读的历史图:挂着对局上下文也不写(一张旧图的读数不属于正在跑的那一局),
    回执原因写明,读数照样给 agent。"""
    match = _match(test_context, monkeypatch)
    monkeypatch.setattr(omod, 'read_invest_env_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_invest_env_obs',
                        lambda gs, obs: pytest.fail('历史图不该写状态'))
    before = _state(match.gs)

    with offline_frame():
        receipt = InvestEnvObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == OFFLINE_FRAME_REASON
    assert receipt['extras'] == invest_env_extras_of(_reading(), _points(test_context))
    assert _state(match.gs) == before


def test_observer_without_match_writes_nothing_and_gives_extras(
        test_context: SrTestContext, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有对局上下文(agent 还没建立对局):不写状态;回执原因写明;给 agent 的结果取自这一帧的读数,
    每张卡带点击坐标。"""
    monkeypatch.setattr(test_context, 'cw_match', None, raising=False)
    monkeypatch.setattr(omod, 'read_invest_env_frame', lambda ctx, screen: _reading())
    monkeypatch.setattr(omod, 'report_screen_invest_env_obs',
                        lambda gs, obs: pytest.fail('没有对局上下文不该写状态'))

    receipt = InvestEnvObserver().observe(test_context, object(), None)

    assert receipt['written'] is False and receipt['reason'] == NO_MANUAL_MATCH_REASON
    assert receipt['extras'] == invest_env_extras_of(_reading(), _points(test_context))
    assert set(receipt['extras']) == set(InvestEnvObserver.extras_doc)
