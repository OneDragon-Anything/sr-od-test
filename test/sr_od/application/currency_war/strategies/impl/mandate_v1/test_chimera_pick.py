"""奇兽花园招聘面板判据测试(文件镜像 src mandate_v1/chimera_pick.py)。

锁的设计约定(初版启发式):优先序 ① 专属未持有 > ② 专属已持有(含升星版卡)> ③ 其余非经济型
> ④ 经济型 > ⑤ 道具候选,同档槽位升序;已招名单只读横幅线 ``gs.chimera_garden.slots[*].name``,
读不到时按未持有并在 reason 披露;刷新建议 = 最佳落 ④/⑤ ∧ 剩余次数 > 0 ∧ 本节点未建议过(同节点至多一次)。
"""
from __future__ import annotations

from types import SimpleNamespace

from sr_od.application.currency_war.kernel.cw_events import ChimeraOption
from sr_od.application.currency_war.kernel.cw_game_state import (
    GAME_STATE_SCHEMA_VERSION,
    ChannelSig,
    GameState,
)
from sr_od.application.currency_war.strategies.impl.mandate_v1 import chimera_pick
from sr_od.application.currency_war.strategies.impl.mandate_v1.mandate_state import (
    StrategyState,
)

_SIG = ChannelSig(family='obs', actor='test', mode='read')
#: 横幅线字段 ``GameState.chimera_garden`` 是否已入主干(判一次;未入时用同形替身)。
_HAS_GARDEN_FIELD: bool = hasattr(GameState(schema_version=GAME_STATE_SCHEMA_VERSION), 'chimera_garden')


def _set_garden(gs: GameState, garden: dict | None) -> None:
    """写已招名单:横幅线字段 ``gs.chimera_garden`` 已入主干时走它的观察写口;否则用同形替身
    (判据只读 ``.value``,值形状 = 横幅线 design §2.3)。

    ``garden`` 为 None 表示「字段从未写过」(横幅线写端对 None 不写、保持未观察态),
    这里同样不调 observe——观察写口拒收 None。"""
    if _HAS_GARDEN_FIELD:
        if garden is not None:
            gs.observe(gs.chimera_garden, garden, sig=_SIG)
    else:
        gs.chimera_garden = SimpleNamespace(value=garden)  # type: ignore[attr-defined]


def _gs(owned: list[str] | None, refresh_left: int | None = None,
        node: tuple[int, int] = (1, 4)) -> GameState:
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    garden = None if owned is None else {
        'present': True,
        'slots': [{'slot': i + 1, 'occupied': i < len(owned), 'name': n}
                  for i, n in enumerate(owned + [None] * (4 - len(owned)))],
    }
    _set_garden(gs, garden)
    if refresh_left is not None:
        gs.observe(gs.chimera_refresh_left, refresh_left, sig=_SIG)
    gs.observe(gs.node_pos, node, sig=_SIG)
    return gs


def _opts(*names: str, effect: str = '') -> list[ChimeraOption]:
    return [ChimeraOption(slot=i, name=n, effect=effect, xy=(0, 0))
            for i, n in enumerate(names, 1)]


def _pick(out) -> ChimeraOption | None:
    assert isinstance(out, chimera_pick.ChimeraPickDecision), out
    return out


def test_tier_order_and_owned_from_garden() -> None:
    """六档各一例:专属未持有 > 专属已持有(升星)> 其余 > 经济型 > 道具(投影仪 > 零食);
    已招名单来自 ``gs.chimera_garden``。"""
    st = StrategyState()
    # ③ 其余(库里没有的名字)压过 ④ 经济型与 ⑤ 道具;道具内序 投影仪 > 零食。
    d = _pick(chimera_pick.decide(_opts('奇巧零食', '金币', '某未知奇美拉', '奇美拉投影仪'),
                                  _gs(owned=[]), st))
    assert d.slot == 3 and d.reason.startswith('chimera|pick:other'), d
    # ② 专属已持有(升星)压过 ③;已招名单读横幅线字段。
    d = _pick(chimera_pick.decide(_opts('某未知奇美拉', '努努斯'), _gs(owned=['努努斯']), st))
    assert d.slot == 2 and d.reason.startswith('chimera|pick:exclusive-owned'), d
    # ① 专属未持有压过 ②:两张专属,一张已持有一张没有 → 选没有的。
    d = _pick(chimera_pick.decide(_opts('努努斯', '蜜果羹'), _gs(owned=['努努斯']), st))
    assert d.slot == 2 and d.reason.startswith('chimera|pick:exclusive-new'), d
    # 没持有任何专属时两张专属都在 ① 档,按槽位升序。
    d = _pick(chimera_pick.decide(_opts('蜜果羹', '努努斯'), _gs(owned=[]), st))
    assert d.slot == 1 and d.reason.startswith('chimera|pick:exclusive-new'), d


def test_garden_unread_treated_as_unowned_and_disclosed() -> None:
    """已招名单读不到(横幅线字段 None / 横幅不在场)→ 按未持有(① 档),reason 披露。"""
    st = StrategyState()
    d = _pick(chimera_pick.decide(_opts('金币', '努努斯'), _gs(owned=None), st))
    assert d.slot == 2 and d.reason.startswith('chimera|pick:exclusive-new'), d
    assert d.reason.endswith('|garden-unread'), d
    # 横幅不在场(present=False)同判。
    gs = _gs(owned=['努努斯'])
    _set_garden(gs, {'present': False, 'slots': None})
    d = _pick(chimera_pick.decide(_opts('金币', '努努斯'), gs, st))
    assert d.slot == 2 and d.reason.endswith('|garden-unread'), d


def test_refresh_once_per_node_only_when_best_is_low_tier() -> None:
    """刷新建议:最佳落 ④/⑤ 档 ∧ 剩余 > 0 ∧ 本节点未建议过;同节点第二次不再建议(即使剩余仍 > 0);
    最佳在 ①-③ 档不建议刷新。"""
    st = StrategyState()
    low = _opts('金币', '工作狂')
    # 最佳在低档、可刷、本节点未建议过 → 建议刷新。
    gs = _gs(owned=[], refresh_left=1)
    out = chimera_pick.decide(low, gs, st)
    assert isinstance(out, chimera_pick.ChimeraRefreshSuggestion), out
    assert st.chimera_refreshed_nodes == {(1, 4)}
    # 同节点第二次:剩余仍 > 0 也不再建议。
    out2 = chimera_pick.decide(low, gs, st)
    assert isinstance(out2, chimera_pick.ChimeraPickDecision), out2
    # 换节点可以再建议一次。
    out3 = chimera_pick.decide(low, _gs(owned=[], refresh_left=1, node=(1, 5)), st)
    assert isinstance(out3, chimera_pick.ChimeraRefreshSuggestion), out3
    # 最佳在高档不建议刷新;剩余 0 / 无刷新区(None)也不建议。
    fresh = StrategyState()
    hi = _opts('金币', '努努斯')
    assert isinstance(chimera_pick.decide(hi, _gs(owned=[], refresh_left=1), fresh),
                      chimera_pick.ChimeraPickDecision)
    assert isinstance(chimera_pick.decide(low, _gs(owned=[], refresh_left=0), fresh),
                      chimera_pick.ChimeraPickDecision)
    assert isinstance(chimera_pick.decide(low, _gs(owned=[], refresh_left=None), fresh),
                      chimera_pick.ChimeraPickDecision)
