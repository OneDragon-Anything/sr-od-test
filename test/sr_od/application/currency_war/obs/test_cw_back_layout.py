"""后排布局读链的写端跳过与离线帧早退测试(``_observe_back_layout_to_container`` /
``_cv_confirm_readings``)。

锁的设计约定(契约正文 = 两函数 docstring):

- ``_observe_back_layout_to_container``:离线帧(``frame_is_live()`` 为假,即
  ``SrBackendContext.analyze`` 读图路径传进来的历史图)+ 有 session → ``gs.observe``
  零调用(一张旧图的档位不属于正在跑的那一局);实时帧照常写;
- 同一写端:只读识别标记设着(``frame_is_readonly()`` 为真,即 ``analyze`` 的识别器段
  在处理这一帧)→ 零调用;出了标记(画面 op、画面观察器的观察链就是这样调的)照常写;
- ``_cv_confirm_readings``:离线帧零睡眠、返回 ``[首读, None, None]``(与「重读不可得」
  同形);实时帧照常隔 1s 重读两次;
- 「多一格」的画面信号(``cv_plus_one`` / ``_plus_one_centres``):四张真帧的判定、两端不一致
  时弃权、居中公式和画面档对得上;两个信号在 ``resolve_back_slots`` 里取或——角色信号为 0
  时靠画面信号加回一格、角色信号在画面信号不在时仍加 1 并留证、数字读不出时画面信号
  不生效。

零副作用约定:状态容器写经 ``game_state_of`` 打桩记录,不建真实 GameState。
"""
from __future__ import annotations

import types

import numpy as np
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


# ===== 「多一格」的加项(resolve_back_slots 的 extra_slots / front_summon_extra)=====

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


# ===== 「多一格」的画面信号(cv_plus_one / _plus_one_centres)与两个信号取或 =====

#: 真帧,都是这个版本的画面:(键, (画面目录, 帧))。依次 = 饮月腾荒(后排 8 格档,排尾是
#: 虚线空框)、7 格档、茶歇锁定(6 格档,排尾台座发蓝光)、普通 6 格档。
_PLUS_ONE_FRAMES: dict[str, tuple[str, str]] = {
    'tenghuang': ('货币战争-备战', '后排8槽-饮月腾荒'),
    'seven': ('货币战争-备战', '后排7槽-奇遇伙伴杨叔局'),
    'teabreak': ('货币战争-备战-茶歇锁定', '返回备战子态'),
    'plain': ('货币战争-备战', 'equipped_front_three'),
}


@pytest.fixture(scope='module')
def plus_one_frames() -> dict[str, object]:
    """四张真帧各读一次(慢加载),本节的用例共用。"""
    from one_dragon.utils import cv2_utils
    from one_dragon.utils.file_utils import get_project_root
    base = get_project_root() / 'sr-od-test' / 'screens'
    frames: dict[str, object] = {}
    for key, (folder, name) in _PLUS_ONE_FRAMES.items():
        f = base / folder / f'{name}.webp'
        if not f.is_file():
            pytest.skip(f'存档截图缺失:screens/{folder}/{name}.webp')
        frames[key] = cv2_utils.read_image(str(f))
    return frames


def _xs(ctx, n: int) -> tuple[int, int]:
    """第 n 格档两端的格心;拿不到就让用例失败。"""
    xs = mod._plus_one_centres(ctx, n)
    assert xs is not None, f'第 {n} 格档的格心没拿到'
    return xs


def test_cv_plus_one_reads_the_outer_slots_of_the_next_layout(test_context, plus_one_frames) -> None:
    """画面信号看「数字格数 + 1」那一档的最外侧两格:腾荒帧(上限 10、等级 9 → 数字 7 格,
    实际 8 格)判「在」;7 格档的帧看 8 格档两端、6 格档的帧看 7 格档两端,都判「不在」。
    茶歇锁定那张排尾的空台座发着蓝光,是「有格子」的一种,不碍判。"""
    f = plus_one_frames
    assert mod.cv_plus_one(f['tenghuang'], _xs(test_context, 8)) is True
    assert mod.cv_plus_one(f['seven'], _xs(test_context, 8)) is False
    assert mod.cv_plus_one(f['teabreak'], _xs(test_context, 7)) is False
    assert mod.cv_plus_one(f['plain'], _xs(test_context, 7)) is False


def test_cv_plus_one_abstains_when_ends_disagree() -> None:
    """两端判断不一致 → None(不猜):拖拽中的卡停在排尾外面一格时就是这个形态,当成「有」
    会多算一格。全暗的图两端都是「无格」→ False。画面不是图像 → None,不抛。"""
    xs = _xs(types.SimpleNamespace(), 7)
    dark = np.zeros((1080, 1920, 3), dtype=np.uint8)
    one_side = dark.copy()
    x = xs[0]
    one_side[mod._PLUS_ONE_Y1:mod._PLUS_ONE_Y2, x - 60:x + 60] = 200   # 左格位一块亮方框:两侧边线明显
    assert mod.cv_plus_one(one_side, xs) is None
    assert mod.cv_plus_one(dark, xs) is False
    assert mod.cv_plus_one(object(), xs) is None


def test_picture_signal_adds_the_slot_when_front_signal_is_zero(test_context, monkeypatch,
                                                                 plus_one_frames) -> None:
    """召唤者站后排、前排认不出(角色信号 0)时,靠画面信号把格数加回来:上限 10、等级 9 →
    数字 7 格,实际 8 格。像素探针不打桩——这张帧排尾是空框,它本来就给不出数。"""
    monkeypatch.setattr(mod, '_observe_back_layout_to_container', lambda *_a, **_k: None)
    r = mod.resolve_back_slots(test_context, plus_one_frames['tenghuang'], level=9, cap=10, extra_slots=0)
    assert (r['n'], r['prefix'], r['pic_extra']) == (8, '后排8槽', True)


def test_front_signal_wins_without_the_slot_and_leaves_evidence(test_context, monkeypatch,
                                                                 plus_one_frames) -> None:
    """角色信号在、画面信号不在 → 仍加 1,并留一条证据。6 格档的茶歇锁定帧(上限 5、
    等级 5),extra_slots=1 → 7 格。像素探针打桩成不可判:这条用例考两个信号,不考对账
    (不打桩的话探针读出 6、和公式的 7 不一致,会走进占用仲裁)。"""
    import sr_od.application.currency_war.kernel.cw_observe as cw_observe
    monkeypatch.setattr(mod, 'cv_back_slots', lambda scr: None)
    monkeypatch.setattr(mod, '_observe_back_layout_to_container', lambda *_a, **_k: None)
    notes: list = []
    monkeypatch.setattr(cw_observe, 'obs_conflict',
                        lambda field, old, new, screen=None, **kw: notes.append((field, old, new)))
    monkeypatch.setattr(mod, '_channel_conflict_ts', {})
    r = mod.resolve_back_slots(test_context, plus_one_frames['teabreak'], level=5, cap=5, extra_slots=1)
    assert (r['n'], r['pic_extra']) == (7, False)
    assert [n for n in notes if n[0] == 'back_layout_plus_one'] == [('back_layout_plus_one', 1, False)]


def test_static_centres_match_screen_info_within_a_pixel(test_context, plus_one_frames) -> None:
    """上下文没有画面档加载器时退居中公式:和画面档的格心相差不超过 1 像素(8 格档画面档是
    464 / 1458、公式是 463 / 1457),两组坐标喂进画面信号判定相同。没建档的档位拿不到格心。"""
    bare = types.SimpleNamespace()
    for n in (7, 8, 9):
        assert all(abs(a - b) <= 1 for a, b in zip(_xs(test_context, n), _xs(bare, n), strict=True)), n
    frame = plus_one_frames['tenghuang']
    assert (mod.cv_plus_one(frame, _xs(test_context, 8)), mod.cv_plus_one(frame, _xs(bare, 8))) == (True, True)
    assert mod._plus_one_centres(bare, 10) is None


def test_picture_signal_is_off_when_numbers_are_unreadable(monkeypatch, plus_one_frames) -> None:
    """上限读不出(差值按 0 兜底)时画面信号不生效:「数字读不出就默认 6 格」那条路径的行为
    不变。8 格的腾荒帧若让画面信号生效,会被抬到 7 格。"""
    ctx = _layout_env(monkeypatch, cap=None, level=9, cv_n=None)
    r = mod.resolve_back_slots(ctx, plus_one_frames['tenghuang'], level=9)
    assert (r['pic_extra'], r['formula_raw'], r['n']) == (None, 6, 6)
