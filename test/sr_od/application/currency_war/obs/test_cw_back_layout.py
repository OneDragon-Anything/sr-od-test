"""后排布局读链的写端跳过与离线帧早退测试(``_observe_back_layout_to_container`` /
``_cv_confirm_readings``)。

锁的设计约定(契约正文 = 两函数 docstring):

- ``_observe_back_layout_to_container``:离线帧(``frame_is_live()`` 为假,即
  ``SrBackendContext.analyze`` 读图路径传进来的历史图)+ 有 session → ``gs.observe``
  零调用(一张旧图的档位不属于正在跑的那一局);实时帧照常写;
- 同一写端:只读识别标记设着(``frame_is_readonly()`` 为真,即 ``analyze`` 的识别器段
  在处理这一帧)→ 零调用;出了标记(画面 op、画面观察器的观察链就是这样调的)照常写;
- ``_cv_confirm_readings``:离线帧零睡眠、返回 ``[首读, None, None]``(与「重读不可得」
  同形);实时帧照常隔 1s 重读两次。

零副作用约定:状态容器写经 ``game_state_of`` 打桩记录,不建真实 GameState。
"""
from __future__ import annotations

import types

import pytest

import sr_od.application.currency_war.obs.cw_back_layout as mod
from sr_od.context.frame_source import offline_frame, readonly_frame


@pytest.fixture
def container_env(monkeypatch: pytest.MonkeyPatch) -> tuple:
    """状态容器夹具:``game_state_of`` 打桩返回记录型 gs;返回 (ctx, observe 调用列表)。"""
    import sr_od.application.currency_war.kernel.cw_game_state as gs_mod

    observes: list = []
    gs = types.SimpleNamespace(
        back_layout=object(),
        observe=lambda *a, **kw: observes.append((a, kw)),
    )
    monkeypatch.setattr(gs_mod, 'game_state_of', lambda session: gs)
    ctx = types.SimpleNamespace(cw_match=types.SimpleNamespace(session=object()))
    return ctx, observes


def test_observe_back_layout_offline_skips_container_write(container_env) -> None:
    """离线帧 + 有 session:gs.observe 零调用;实时帧照常写。"""
    ctx, observes = container_env
    with offline_frame():
        mod._observe_back_layout_to_container(ctx, 7, 7)
    assert observes == []
    mod._observe_back_layout_to_container(ctx, 7, 7)
    assert len(observes) == 1
    args, kwargs = observes[0]
    assert args[1] == 7 and kwargs['sig'].actor == 'cw_back_layout'


def test_observe_back_layout_readonly_recognition_skips_write(container_env) -> None:
    """只读识别标记设着 + 有 session(手动局有容器以后,实时帧经 analyze 的识别器段
    走到这里):gs.observe 零调用;出了标记照常写。

    不设标记直接调就是画面 op、画面观察器的观察链的调法——它们照旧写(回归)。
    """
    ctx, observes = container_env
    with readonly_frame():
        assert mod.frame_is_live() is True   # 实时帧走识别器段仍是实时帧,挡住写的不是帧来源
        mod._observe_back_layout_to_container(ctx, 7, 7)
    assert observes == []
    mod._observe_back_layout_to_container(ctx, 7, 7)
    assert len(observes) == 1 and observes[0][0][1] == 7


def test_cv_confirm_readings_offline_no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    """离线帧:零睡眠,返回 [首读, None, None];实时帧照常隔 1s 重读两次。"""
    import time as time_mod

    sleeps: list = []
    monkeypatch.setattr(time_mod, 'sleep', lambda s: sleeps.append(s))
    monkeypatch.setattr(mod, 'cv_back_slots', lambda scr: 7)
    ctx = types.SimpleNamespace(screenshot=lambda: object())

    with offline_frame():
        assert mod._cv_confirm_readings(ctx, object(), 7, 6) == [7, None, None]
    assert sleeps == []

    assert mod._cv_confirm_readings(ctx, object(), 7, 6) == [7, 7, 7]
    assert sleeps == [1.0, 1.0]


# ===== 公式的「前排召唤物占格」加项(resolve_back_slots 的 extra_slots / front_summon_extra)=====

def _layout_env(monkeypatch: pytest.MonkeyPatch, *, cap: int, level: int, cv_n) -> types.SimpleNamespace:
    """公式通道的夹具:上限、等级、像素实测读数全部打桩成定值,只留公式和对账在跑。

    ``ctx`` 上挂一个空会话(等级取状态里的那条路不走,直接把等级传给函数);像素实测读数
    固定为 ``cv_n``——给 ``None`` = 实测不可判,公式值直接生效。
    """
    from sr_od.application.currency_war.obs import cw_observation as obs_mod

    monkeypatch.setattr(obs_mod, 'read_deploy_cap_debounced', lambda *_a, **_k: cap)
    monkeypatch.setattr(mod, 'cv_back_slots', lambda scr: cv_n)
    monkeypatch.setattr(mod, '_observe_back_layout_to_container', lambda *_a, **_k: None)
    return types.SimpleNamespace(cw_match=None)


def test_extra_slots_adds_to_formula_and_reports_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    """前排有饮月(``extra_slots=1``)→ 公式格数 +1、选中的档跟着变;新键 ``extra_slots`` 写传入值;
    ``diff`` 还是「上限 − 等级」不带它;像素实测不可判的帧公式值直接生效。

    证据帧的数:位面 3-6、等级 9、团队规模 10/10,后排实际 8 格(饮月召唤的腾荒占一格、
    不进团队规模数字)——不传加项算 7 格,7 格档坐标每格偏半张卡,帕姆王被读成杨叔。
    """
    ctx = _layout_env(monkeypatch, cap=10, level=9, cv_n=None)

    base = mod.resolve_back_slots(ctx, object(), level=9)
    assert (base['formula_raw'], base['formula_n'], base['n'], base['prefix']) == (7, 7, 7, '后排7槽')
    assert base['diff'] == 1 and base['extra_slots'] == 0

    extra = mod.resolve_back_slots(ctx, object(), level=9, extra_slots=1)
    assert (extra['formula_raw'], extra['formula_n'], extra['n'], extra['prefix']) == (8, 8, 8, '后排8槽')
    assert extra['diff'] == 1, 'diff 快照是上限比等级多几,不带召唤物占格'
    assert extra['extra_slots'] == 1


def test_extra_slots_capped_and_ignored_when_formula_abstains(monkeypatch: pytest.MonkeyPatch) -> None:
    """加项加上去以后仍封顶 9;公式整条弃权(等级不可信)时加项不改变结果。"""
    ctx = _layout_env(monkeypatch, cap=13, level=8, cv_n=None)
    r = mod.resolve_back_slots(ctx, object(), level=8, extra_slots=1)
    assert (r['formula_raw'], r['n'], r['prefix']) == (9, 9, '后排9槽')
    assert r['extra_slots'] == 1

    monkeypatch.setattr(mod, 'cv_back_slots', lambda scr: None)
    r = mod.resolve_back_slots(ctx, object(), level=8, level_trusted=False, extra_slots=1)
    assert r['formula_raw'] is None and r['formula_n'] is None
    assert r['unknown'] is True, '公式弃权 + 实测不可判 = 布局未知态'
    assert r['extra_slots'] == 1, '未知态那次也把传入值记下,留证判读用'


def test_front_summon_extra_counts_only_listed_front_units() -> None:
    """「前排有没有饮月」:命中对里有丹恒·饮月才加,每份各加 1;空列表、别的角色都是 0。"""
    from sr_od.application.currency_war.kernel.cw_game_state import Unit

    def hit(slot: int, char_id: str) -> tuple:
        return (slot, Unit(char_id=char_id, star=1))

    assert mod.front_summon_extra([]) == 0
    assert mod.front_summon_extra(None) == 0
    assert mod.front_summon_extra([hit(1, '花火'), hit(3, '丹恒·腾荒')]) == 0, '腾荒本人和别的角色不加'
    assert mod.front_summon_extra([hit(1, '姬子·启行'), hit(3, '丹恒·饮月'), hit(4, '瓦尔特')]) == 1
    assert mod.front_summon_extra([hit(2, '丹恒·饮月'), hit(3, '丹恒·饮月')]) == 2, '两份饮月各召一只'


def test_back_slots_from_cap_diff_is_the_plain_formula() -> None:
    """纯公式函数不带加项、封顶 9:加项加在调用它的地方,不并进「上限 − 等级」里。"""
    assert [mod.back_slots_from_cap_diff(d) for d in (0, 1, 2, 3, 5)] == [6, 7, 8, 9, 9]
    assert mod.back_slots_from_cap_diff(-1) == 6, '上限比等级小按读错处理,退基线'
