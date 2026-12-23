"""read_shop_cards 试用形态分流测试(灰带闭环 + 正常亮度试用形态)。

锁的设计约定(试用形态识别批,证据 fixture 见 sr-od-test/screens/
货币战争-备战-开商店/ 目录):
- 「试用」标签检查对内容亮度域(≥50)无条件执行——同一试用形态有灰暗化
  (亮度落 50-60 灰带)与正常亮度(≥60)两种渲染;灰带放行依据 = 「试用」
  标签或名字条白字(买不起的牌卡面压暗,名字条白字还在),两样占一样:
  灰带 + 标签命中 → trial=True 放行既有 SIFT 链(试用景元灰带帧);
  正常亮度 + 标签命中 → trial=True(正常亮度试用四连帧,四卡同帧);
  灰带无标签且名字条无白字 → 维持 unknown 不猜(防线不放松,两样
  都没有不放行);
- TM 阈值下界样本:preview_star 帧槽5 标签 TM=0.750(跨卡渲染方差最低
  实测点,阈值 0.68 上方)仍须命中——标签底为半透明,透出卡面背景致
  底色随卡浮动,阈值依据见 cw_observation 形态裁决注释;
- extras 序列化(_shop_slots_to_json)透传 trial 键(MCP agent 消费面)。

fixture = 同目录「试用景元灰带帧.webp」(第六跑停机现场:槽5 试用景元,
亮度 52.4)+「标签抹除合成」帧(标签区替换为其自身均值色平面:全槽亮度
不变保持灰带、标签 TM 确定 miss、SIFT 本可识别——构造「灰带无标签」
目标形态)+「正常亮度试用四连帧.webp」(槽1 正卡飞霄 + 槽2-5 试用乱破/
托帕&账账/赛飞儿/忘归人,亮度 87-112)。

识别层依赖经 monkeypatch 打桩(area rect 查表 / 模板真加载;缺陷台账
落账面已随缺陷台账废弃拆除,读链零遥测依赖);收起识别标志门经假全帧
OCR token 直过(同源判定路径,二值化重判分支不触发)。
"""

import types

import cv2
import numpy as np
import pytest

from sr_od.application.currency_war.obs import cw_observation as obs
from sr_od.application.currency_war.obs.cw_observe_full import (
    _shop_slots_to_json,
)
from sr_od.context.frame_source import offline_frame
from sr_od.services.currency_war.currency_war_service import CurrencyWarService

_SVC = CurrencyWarService()

#: screen_info「货币战争-备战-开商店」商店牌区 rect(建档坐标,fixture 全帧同坐标系)
_RECTS = {
    '商店牌-1': (377, 70, 605, 260), '商店牌-2': (646, 70, 874, 260),
    '商店牌-3': (914, 70, 1142, 260), '商店牌-4': (1183, 70, 1411, 260),
    '商店牌-5': (1452, 70, 1680, 260),
    '商店牌-1-费用': (536, 284, 605, 322), '商店牌-2-费用': (805, 284, 873, 322),
    '商店牌-3-费用': (1074, 284, 1142, 322), '商店牌-4-费用': (1343, 284, 1411, 322),
    '商店牌-5-费用': (1611, 284, 1680, 322),
}

#: 收起识别标志假全帧 OCR token(bbox 中心落在「按钮-收起」rect 内)
_FAKE_FULL_OCR = [types.SimpleNamespace(
    data='收起', x=1598, y=967, w=47, h=27)]

_FIXTURE_DIR = ('screens', '货币战争-备战-开商店')


@pytest.fixture(scope='module')
def trial_frame(request) -> np.ndarray:
    """存证帧全帧(RGB;读盘一次供本模块共用)。"""
    from one_dragon.utils.file_utils import get_project_root
    p = get_project_root() / 'sr-od-test' / _FIXTURE_DIR[0] / _FIXTURE_DIR[1] \
        / '试用景元灰带帧.webp'
    img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
    assert img is not None, f'fixture 缺失: {p}'
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


@pytest.fixture(scope='module')
def synth_no_badge_frame(request) -> np.ndarray:
    """标签抹除合成帧全帧(RGB;读盘一次供本模块共用)。"""
    from one_dragon.utils.file_utils import get_project_root
    p = get_project_root() / 'sr-od-test' / _FIXTURE_DIR[0] / _FIXTURE_DIR[1] \
        / '试用景元灰带帧-标签抹除合成.webp'
    img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
    assert img is not None, f'fixture 缺失: {p}'
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


@pytest.fixture(scope='module')
def bright_trial_frame(request) -> np.ndarray:
    """正常亮度试用四连帧全帧(RGB;读盘一次供本模块共用)。"""
    from one_dragon.utils.file_utils import get_project_root
    p = get_project_root() / 'sr-od-test' / _FIXTURE_DIR[0] / _FIXTURE_DIR[1] \
        / '正常亮度试用四连帧.webp'
    img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
    assert img is not None, f'fixture 缺失: {p}'
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


@pytest.fixture(scope='module')
def portrait_templates(request) -> dict:
    """角色立绘模板(贵加载,本模块只算一次)。"""
    from one_dragon.utils.file_utils import get_project_root
    from sr_od.application.currency_war.obs.currency_war_char_id import (
        load_avatar_templates,
    )
    return load_avatar_templates(
        get_project_root() / 'assets' / 'template' / 'cw_character_avatar')


def _stub_read_chain(monkeypatch, templates: dict) -> None:
    """读链依赖打桩:area rect 查表 / 模板注入 / 局外 game state None。"""
    monkeypatch.setattr(obs, '_area_rect',
                        lambda ctx, name, screen=None: types.SimpleNamespace(
                            x1=_RECTS[name][0], y1=_RECTS[name][1],
                            x2=_RECTS[name][2], y2=_RECTS[name][3])
                        if name in _RECTS else None)
    monkeypatch.setattr(obs, 'ensure_portrait_templates',
                        lambda ctx: templates)
    monkeypatch.setattr(obs, 'game_state_from_ctx', lambda ctx: None)


def _fake_ctx(frame: np.ndarray) -> types.SimpleNamespace:
    """最小 ctx:收起识别标志画面档 + 截屏恒返当前帧(稳定门重读同帧)。"""
    collapse = types.SimpleNamespace(
        area_name='按钮-收起', text='收起',
        rect=types.SimpleNamespace(x1=1599, y1=967, x2=1646, y2=994))
    si = types.SimpleNamespace(area_list=[collapse])
    return types.SimpleNamespace(
        currency_war_service=_SVC,
        screen_loader=types.SimpleNamespace(get_screen=lambda name: si),
        controller=types.SimpleNamespace(
            screenshot=lambda: (0.0, frame)))


def test_trial_card_grayband_recognized_with_badge(
        monkeypatch, trial_frame, portrait_templates, test_context) -> None:
    """灰带放行两依据各锁一槽:槽2 压暗桂乃芬(无标签)凭名字条白字放行读出,
    槽5 试用景元凭标签放行读出;空槽维持 empty。
    桩并进名字条坐标表(写法照 test_aha_equip_card_recognized);ctx 带真文字
    识别引擎:槽2 粉红「1」第一级没过线走第二级。"""
    _stub_read_chain(monkeypatch, portrait_templates)
    rects = {**_RECTS, **{f'商店牌-{i}-名字': r for i, r in _NAME_RECTS.items()}}
    monkeypatch.setattr(obs, '_area_rect',
                        lambda ctx, name, screen=None: types.SimpleNamespace(
                            x1=rects[name][0], y1=rects[name][1],
                            x2=rects[name][2], y2=rects[name][3])
                        if name in rects else None)
    ctx = types.SimpleNamespace(
        currency_war_service=_SVC,
        screen_loader=types.SimpleNamespace(get_screen=lambda name: si_none()),
        ocr_service=test_context.ocr_service)
    slots = obs.read_shop_cards(ctx, trial_frame, full_ocr=_FAKE_FULL_OCR)
    assert slots is not None
    kinds = [s.kind for s in slots]
    assert kinds == ['empty', 'content', 'empty', 'empty', 'content']
    card2 = slots[1].card
    assert card2 is not None
    assert (card2.name, card2.trial) == ('桂乃芬', False)
    card = slots[4].card
    assert card is not None
    assert card.name == '景元'
    assert card.trial is True
    assert card.slot == 5


def test_grayband_without_badge_or_name_text_stays_unknown(
        monkeypatch, synth_no_badge_frame, portrait_templates) -> None:
    """灰带无标签、名字条也读不到白字 → unknown(防线不放松;放行依据 =
    「试用」标签或名字条白字,两样占一样,两样都没有不猜)。"""
    _stub_read_chain(monkeypatch, portrait_templates)
    slots = obs.read_shop_cards(_fake_ctx(synth_no_badge_frame),
                                synth_no_badge_frame,
                                full_ocr=_FAKE_FULL_OCR)
    assert slots is not None
    assert slots[4].kind == 'unknown'
    assert slots[4].card is None


def test_grayband_card_without_name_text_stays_unknown(
        test_context, synth_no_badge_frame, monkeypatch) -> None:
    """名字条没有白字就不放行(修后也不许变):标签抹除合成帧再把槽 5 的名字条
    涂黑 → 灰带无标签也无白字,槽 5 维持 unknown、不猜。"""
    from one_dragon.base.screen import screen_utils
    monkeypatch.setattr(screen_utils, 'find_area_in_screen',
                        lambda *a, **k: types.SimpleNamespace(value=1))
    dark = synth_no_badge_frame.copy()
    x1, y1, x2, y2 = _NAME_RECTS[5]
    dark[y1:y2, x1:x2] = 0
    from sr_od.context.frame_source import offline_frame
    with offline_frame():
        slots = obs.read_shop_cards(test_context, dark)
    assert slots is not None
    assert slots[4].kind == 'unknown' and slots[4].card is None


def test_brightness_trial_cards_flagged_by_badge(
        monkeypatch, bright_trial_frame, portrait_templates) -> None:
    """正常亮度(≥60)试用形态 ×4 → trial=True,正卡 trial=False。

    锁「标签检查对内容亮度域无条件执行」:四张试用卡亮度 87-112 不落
    灰带,标签命中必须照标 trial(旧逻辑亮度门把标签检查锁在灰带分支内,
    正常亮度试用卡恒 trial=false——缺陷现场回归)。
    费用徽章读取打桩(本帧槽4 字形模板分类不出,慢路 OCR 需真引擎;
    费用链非本测试锁点,真值由真帧探查与 analyze 端到端辖)。"""
    _stub_read_chain(monkeypatch, portrait_templates)
    monkeypatch.setattr(obs, 'read_shop_card_cost_form',
                        lambda ctx, screen, slot: (None, ''))
    slots = obs.read_shop_cards(_fake_ctx(bright_trial_frame),
                                bright_trial_frame,
                                full_ocr=_FAKE_FULL_OCR)
    assert slots is not None
    kinds = [s.kind for s in slots]
    assert kinds == ['content'] * 5
    trials = [s.card.trial for s in slots]
    assert trials == [False, True, True, True, True]
    names = [s.card.name for s in slots]
    assert names == ['飞霄', '乱破', '托帕&账账', '赛飞儿', '忘归人']


def test_trial_badge_lowest_variance_sample_still_hits(
        bright_trial_frame) -> None:
    """TM 阈值下界样本(preview_star 帧槽5 标签 TM≈0.750)仍命中。

    纯 CV 快路径,不跑 SIFT:跨卡标签渲染方差最低实测点在阈值 0.68
    上方,防未来阈值回调把边界样本切掉(阈值依据 =
    cw_observation 形态裁决注释)。"""
    from one_dragon.utils.file_utils import get_project_root
    p = get_project_root() / 'sr-od-test' / _FIXTURE_DIR[0] / _FIXTURE_DIR[1] \
        / 'shop_open_preview_star.webp'
    img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
    assert img is not None, f'fixture 缺失: {p}'
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    x1, y1, x2, y2 = _RECTS['商店牌-5']
    assert obs._trial_badge_hit_in_crop(rgb[y1:y2, x1:x2]) is True


def test_shop_slots_to_json_carries_trial(monkeypatch) -> None:
    """extras 序列化透传 trial 键(MCP agent 消费面)。"""
    card = obs.ShopCard(x=1566, slot=5, faction='云上五骁', name='景元',
                        cost=1, star=1, cost_source='roster_fallback',
                        trial=True)
    out = _shop_slots_to_json([types.SimpleNamespace(
        kind='content', card=card)], None)
    assert out[0]['card']['trial'] is True
    no_trial = _shop_slots_to_json([types.SimpleNamespace(
        kind='content',
        card=obs.ShopCard(x=100, slot=1, faction='仙舟舰队', name='桂乃芬'))], None)
    assert no_trial[0]['card']['trial'] is False


# ===== 离线帧:两处补采不回抓实时窗口(契约 = read_shop_cards docstring「离线口径」段)=====

def _spy_ctx(frame: np.ndarray, shots: list, screenshot=None) -> types.SimpleNamespace:
    """``_fake_ctx`` 的截图口计数版:每次调截图口记一笔(screenshot 可换成抛异常)。"""
    ctx = _fake_ctx(frame)
    if screenshot is not None:
        ctx.controller.screenshot = screenshot
    else:
        ctx.controller.screenshot = lambda: shots.append(1) or (0.0, frame)
    return ctx


def test_shop_cards_offline_collapse_miss_no_reread(
        monkeypatch, trial_frame, portrait_templates) -> None:
    """离线帧 + 收起标志首判不中(走二值化裁剪门,无全帧 OCR)→ 截图口零调用、
    不睡,返回 None(无法重判,与截屏失败同形)。"""
    from one_dragon.base.screen import screen_utils
    from sr_od.context.frame_source import offline_frame

    _stub_read_chain(monkeypatch, portrait_templates)
    monkeypatch.setattr(screen_utils, 'find_area_in_screen',
                        lambda ctx, screen, area: types.SimpleNamespace(value=0))
    sleeps: list = []
    monkeypatch.setattr(obs.time, 'sleep', lambda s: sleeps.append(s))
    shots: list = []
    with offline_frame():
        slots = obs.read_shop_cards(_spy_ctx(trial_frame, shots), trial_frame)
    assert slots is None
    assert shots == [] and sleeps == []


def test_shop_cards_offline_unknown_keeps_first_read(
        monkeypatch, synth_no_badge_frame, portrait_templates) -> None:
    """离线帧 + 牌面含 unknown(终判稳定门触发)→ 截图口零调用、不睡,返回首读牌面。"""
    from sr_od.context.frame_source import offline_frame

    _stub_read_chain(monkeypatch, portrait_templates)
    sleeps: list = []
    monkeypatch.setattr(obs.time, 'sleep', lambda s: sleeps.append(s))
    shots: list = []
    with offline_frame():
        slots = obs.read_shop_cards(_spy_ctx(synth_no_badge_frame, shots),
                                    synth_no_badge_frame, full_ocr=_FAKE_FULL_OCR)
    assert slots is not None and slots[4].kind == 'unknown'
    assert shots == [] and sleeps == []


def test_shop_cards_live_screenshot_raises_keeps_first_read(
        monkeypatch, synth_no_badge_frame, portrait_templates) -> None:
    """实时帧 + 终判稳定门截图口抛异常 → 不上抛,走「第二帧不可得」保首读。"""
    def boom():
        raise RuntimeError('截图链异常')

    _stub_read_chain(monkeypatch, portrait_templates)
    monkeypatch.setattr(obs.time, 'sleep', lambda s: None)
    slots = obs.read_shop_cards(_spy_ctx(synth_no_badge_frame, [], screenshot=boom),
                                synth_no_badge_frame, full_ocr=_FAKE_FULL_OCR)
    assert slots is not None and slots[4].kind == 'unknown'


# ===== 阶段读数:记号进拼接前剔小记号;读不到不伪造 =====

def _tok(data: str, w: int, h: int) -> types.SimpleNamespace:
    """带 ``data/w/h`` 的 OCR 记号桩(``phase_blob_from_tokens`` 只读这三项)。"""
    return types.SimpleNamespace(data=data, w=w, h=h)


@pytest.mark.parametrize(('tokens', 'expected'), [
    # 杂散小记号 9×6 读成「0」,不过滤会拼出值域外假值「1-10」
    ([('备战阶段', 81, 25), ('1-1', 56, 34), ('0', 9, 6)], '备战阶段1-1'),
    ([('备战阶段', 81, 25), ('√', 11, 10), ('2-6', 53, 34)], '备战阶段2-6'),
    ([('2', 17, 22), ('6', 17, 21)], '26'),
    ([('1-', 12, 6), ('1', 56, 34)], '1'),
])
def test_phase_blob_from_tokens(tokens, expected: str) -> None:
    """宽或高小于阈值的记号不进拼接,其余按原顺序保留(契约 = ``phase_blob_from_tokens``
    docstring;阈值的实测依据见 ``_PHASE_TOKEN_MIN_SIDE`` 注释)。"""
    assert obs.phase_blob_from_tokens([_tok(*t) for t in tokens]) == expected


def test_read_phase_round_drops_stray_small_token(monkeypatch) -> None:
    """流程侧读数:读区混入杂散小记号(「备战阶段」「1-1」「0」)→ (1, 1),不发值域外拒信。
    不过滤时拼成「备战阶段1-10」→ 值域外 → 拒信 + 退回 (1,1) 兜底,返回值相同但留下
    拒信并丢掉一次真读数。"""
    obs.reset_phase_round_cache()
    monkeypatch.setattr(obs, '_ocr', lambda *_a, **_k: [
        _tok('备战阶段', 81, 25), _tok('1-1', 56, 34), _tok('0', 9, 6)])
    monkeypatch.setattr(obs, '_area_rect', lambda *_a, **_k: None)
    calls: list[tuple] = []
    monkeypatch.setattr(obs, 'obs_conflict', lambda *a, **k: calls.append((a, k)))
    try:
        assert obs.read_phase_round(object(), None) == (1, 1)
        assert calls == []
    finally:
        obs.reset_phase_round_cache()


def test_read_phase_round_keeps_memory_on_historical_image(monkeypatch) -> None:
    """历史图(调用方传图片路径读的图)只读:给图上自己的值,读几遍都不改「上一次读到的值」;
    同一张图当实时帧连读两遍,才按回退确认通道把值改过去(对照)。"""
    obs.reset_phase_round_cache()
    monkeypatch.setattr(obs, '_ocr', lambda *_a, **_k: [_tok('1-2', 56, 34)])
    monkeypatch.setattr(obs, '_area_rect', lambda *_a, **_k: None)
    monkeypatch.setattr(obs, 'obs_conflict', lambda *a, **k: None)
    monkeypatch.setattr(obs, '_last_phase_round', (2, 3))
    try:
        with offline_frame():
            assert [obs.read_phase_round(object(), None) for _ in range(3)] == [(1, 2)] * 3
            assert obs._last_phase_round == (2, 3)
        assert obs.read_phase_round(object(), None) == (2, 3), '实时帧单次倒退:保旧'
        assert obs.read_phase_round(object(), None) == (1, 2), '连续两次同一个倒退值:采新'
    finally:
        obs.reset_phase_round_cache()


def test_read_phase_round_detailed_reports_readability(monkeypatch) -> None:
    """detailed 版第二项 = 值是不是这一帧读到并采信(契约 = read_phase_round_detailed docstring):
    历史图读到(真)/没读到(假,给上一次的值)、实时帧读到(真)、倒退被拦(假)、
    连续两帧同倒退采新(真)、实时帧没读出(假:有记忆给记忆,清记忆给 (1,1));包装 = 它的第一项。"""
    monkeypatch.setattr(obs, '_area_rect', lambda *_a, **_k: None)
    monkeypatch.setattr(obs, 'obs_conflict', lambda *a, **k: None)
    obs.reset_phase_round_cache()
    monkeypatch.setattr(obs, '_last_phase_round', (2, 3))
    try:
        monkeypatch.setattr(obs, '_ocr', lambda *_a, **_k: [_tok('1-2', 56, 34)])
        with offline_frame():
            assert obs.read_phase_round_detailed(object(), None) == ((1, 2), True), '历史图读到:真'
            monkeypatch.setattr(obs, '_ocr', lambda *_a, **_k: [_tok('备战阶段', 81, 25)])
            assert obs.read_phase_round_detailed(object(), None) == ((2, 3), False), \
                '历史图没读到:假,给上一次读到的值'
            assert obs._last_phase_round == (2, 3), '历史图不改模块记忆'

        monkeypatch.setattr(obs, '_ocr', lambda *_a, **_k: [_tok('2-4', 56, 34)])
        assert obs.read_phase_round_detailed(object(), None) == ((2, 4), True), '实时帧读到:真'
        monkeypatch.setattr(obs, '_ocr', lambda *_a, **_k: [_tok('2-1', 56, 34)])
        assert obs.read_phase_round_detailed(object(), None) == ((2, 4), False), \
            '实时帧倒退被拦:假,保旧'
        assert obs.read_phase_round_detailed(object(), None) == ((2, 1), True), \
            '连续两次同一个倒退值:采新,真'
        monkeypatch.setattr(obs, '_ocr', lambda *_a, **_k: [_tok('备战阶段', 81, 25)])
        assert obs.read_phase_round_detailed(object(), None) == ((2, 1), False), \
            '实时帧没读出数:假,给上一次读到的值'
    finally:
        obs.reset_phase_round_cache()
    assert obs.read_phase_round_detailed(object(), None) == ((1, 1), False), \
        '清空记忆后没读出数:假,给 (1, 1)'
    monkeypatch.setattr(obs, '_ocr', lambda *_a, **_k: [_tok('3-2', 56, 34)])
    assert obs.read_phase_round(object(), None) \
        == obs.read_phase_round_detailed(object(), None)[0] == (3, 2), '包装 = detailed 的第一项'


# ===== 阿哈装备卡分流(卡框纹样 TM 判卡类 + 名字带 OCR 判条目)=====

#: 阿哈装备卡帧各槽真值(人工核图 + 改造前后双跑对照;槽1 名字栏显示玩家
#: 昵称「Momojile」,身份走 SIFT 立绘 → 规范名「开拓者」——现状锁,商店角色
#: 卡不靠名字识别的既有行为)
_AHA_FRAME_TRUTH = {
    1: ('content', '开拓者', '开拓银轨', 3, 'character'),
    2: ('content', '刃', '云上五骁', 4, 'character'),
    3: ('empty', None, None, None, None),
    4: ('content', '砂金', '星间旅人', 4, 'character'),
    5: ('content', '折叠小刀', '', 4, 'aha_equip'),
}

#: 名字带 rect(与建档「商店牌-N-名字」一致;费用徽章左侧同 y 带)
_NAME_RECTS = {
    1: (377, 284, 536, 322), 2: (646, 284, 805, 322), 3: (914, 284, 1074, 322),
    4: (1183, 284, 1343, 322), 5: (1452, 284, 1611, 322),
}


@pytest.fixture(scope='module')
def aha_frame(request) -> np.ndarray:
    """阿哈装备卡帧全帧(RGB;读盘一次供本模块共用;首见实拍帧 2026-11-28)。"""
    from one_dragon.utils.file_utils import get_project_root
    p = get_project_root() / 'sr-od-test' / _FIXTURE_DIR[0] / _FIXTURE_DIR[1] \
        / '阿哈装备折叠小刀帧.png'
    img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
    assert img is not None, f'fixture 缺失: {p}'
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def _assert_truth(slots) -> None:
    """五槽读数对照 ``_AHA_FRAME_TRUTH`` 逐位断言(既有槽零回归的锁面)。"""
    for i, (kind, name, faction, cost, card_type) in _AHA_FRAME_TRUTH.items():
        s = slots[i - 1]
        assert s.kind == kind, f'槽{i} kind={s.kind} != {kind}'
        if kind == 'empty':
            assert s.card is None
            continue
        assert s.card is not None
        assert s.card.name == name, f'槽{i} name={s.card.name} != {name}'
        assert s.card.faction == faction, f'槽{i} faction={s.card.faction}'
        assert s.card.cost == cost, f'槽{i} cost={s.card.cost}'
        assert s.card.card_type == card_type, f'槽{i} card_type={s.card.card_type}'


def test_aha_equip_card_recognized(
        monkeypatch, aha_frame, portrait_templates, test_context) -> None:
    """阿哈装备卡帧端到端:槽5 unknown → content(aha_equip),槽1-4 逐位不变。

    全真实链:立绘模板真加载、费用徽章真两级管线、名字带 OCR 走
    ``test_context`` 真引擎(conftest 内容哈希 memo,重复跑零 OCR 成本)。
    锁:分流只在 SIFT-miss 侧(角色卡识别零回归)+ 卡类 TM + 条目 OCR
    (注册表规范名「折叠小刀」)+ 费用徽章直读。
    """
    _stub_read_chain(monkeypatch, portrait_templates)
    rects = {**_RECTS, **{f'商店牌-{i}-名字': r for i, r in _NAME_RECTS.items()}}
    monkeypatch.setattr(obs, '_area_rect',
                        lambda ctx, name, screen=None: types.SimpleNamespace(
                            x1=rects[name][0], y1=rects[name][1],
                            x2=rects[name][2], y2=rects[name][3])
                        if name in rects else None)
    ctx = types.SimpleNamespace(
        currency_war_service=_SVC,
        screen_loader=types.SimpleNamespace(get_screen=lambda name: si_none()),
        ocr_service=test_context.ocr_service)
    slots = obs.read_shop_cards(ctx, aha_frame, full_ocr=_FAKE_FULL_OCR)
    assert slots is not None
    _assert_truth(slots)
    # 槽5 信源细节:费用徽章直读、非试用形态
    card = slots[4].card
    assert card.cost_source == 'badge'
    assert card.trial is False
    assert card.slot == 5


def si_none():
    """收起识别标志画面档桩(「按钮-收起」area 供全帧 OCR 位匹配判定)。"""
    return types.SimpleNamespace(area_list=[types.SimpleNamespace(
        area_name='按钮-收起', text='收起',
        rect=types.SimpleNamespace(x1=1599, y1=967, x2=1646, y2=994))])


def test_aha_mask_tm_separation(aha_frame) -> None:
    """纹样 TM 分离度锁:正样本(槽5)命中,负样本最高帧(shop_open 槽3
    0.353,13 存档帧 65 槽标定)不命中——阈值 0.6 两侧余量 ≥0.25 的回归面。"""
    from one_dragon.utils.file_utils import get_project_root
    x1, y1, x2, y2 = _RECTS['商店牌-5']
    assert obs._aha_mask_hit_in_crop(aha_frame[y1:y2, x1:x2]) is True
    p = get_project_root() / 'sr-od-test' / _FIXTURE_DIR[0] / _FIXTURE_DIR[1] \
        / 'shop_open.webp'
    neg = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
    neg = cv2.cvtColor(neg, cv2.COLOR_BGR2RGB)
    nx1, ny1, nx2, ny2 = _RECTS['商店牌-3']
    assert obs._aha_mask_hit_in_crop(neg[ny1:ny2, nx1:nx2]) is False


def test_shop_slots_to_json_carries_card_type(monkeypatch) -> None:
    """extras 序列化透传 card_type 键(MCP agent 消费面);缺省构造 = character
    (历史 sim/replay 构造路径零行为差)。"""
    card = obs.ShopCard(x=1566, slot=5, faction='', name='折叠小刀',
                        cost=4, star=1, cost_source='badge',
                        card_type='aha_equip')
    out = _shop_slots_to_json([types.SimpleNamespace(
        kind='content', card=card)], None)
    assert out[0]['card']['card_type'] == 'aha_equip'
    assert obs.ShopCard(x=100).card_type == 'character'


def test_aha_card_excluded_from_strategy_buy() -> None:
    """决策防线锁:阿哈装备卡不进策略消费面也不进 EV 买候选。

    识别读数照常进 MCP extras;但策略域按角色建模,装备买法未建模——
    漏斗 ``shop_payload_content_cards`` 过滤非角色卡、``ev_buy_candidates``
    跳过非角色卡(同一防线两处),防被当角色卡误买;角色卡照常入列/产候选
    = 过滤以 card_type 为唯一判据的回归面。
    """
    from sr_od.application.currency_war.kernel.cw_game_state import (
        ShopPayload,
        shop_payload_content_cards,
    )
    from sr_od.application.currency_war.strategies.impl.mandate_v1.audit import (
        provisional,
    )
    from sr_od.application.currency_war.strategies.impl.mandate_v1.criteria import (
        buy as crit_buy,
    )

    aha = obs.ShopCard(x=100, slot=1, faction='', name='折叠小刀', cost=4,
                       cost_source='badge', card_type='aha_equip')
    ch = obs.ShopCard(x=200, slot=2, faction='云上五骁', name='刃', cost=4,
                      cost_source='badge')
    slots = [obs.ShopSlot(kind='content', card=aha),
             obs.ShopSlot(kind='content', card=ch)]
    payload = ShopPayload(cards=list(slots))
    assert [c.name for c in shop_payload_content_cards(payload)] == ['刃']
    # EV 候选:U_X 注入开闸(测试纪律:注入后 reset 复原全局)。候选名来源
    # = card.char_id(生产域字段,ShopCard 无此属性时照旧空串——与本防线无关),
    # 断言锚 = 只有角色卡槽产候选、阿哈槽零候选(slot_idx = 物理槽-1)。
    provisional.inject('U_X', provisional.CalibValue(value=0.5))
    try:
        cands, _ = crit_buy.ev_buy_candidates(
            100, 0, list(slots), (), level=3, window=frozenset({1, 2, 3, 4}))
    finally:
        provisional.reset()
    assert [c.slot_idx for c in cands] == [1]


# ===== 特殊效果卡分流(星神★阿哈角色商店神迹,与阿哈装备卡分属两族)=====

#: 特殊效果卡帧各槽真值(人工核图:槽1 开拓者[名字栏显示玩家昵称]/3、
#: 槽2 忘归人[试用]/1、槽3 那刻夏[试用]/1、槽4 椒丘/3、槽5 特殊效果卡
#: 「商店镀金！」/3;faction = 注册表 factions[0],与卡面阵营标签一致)
_SPECIAL_FRAME_TRUTH = {
    1: ('content', '开拓者', '开拓银轨', 3, 'character'),
    2: ('content', '忘归人', '星间旅人', 1, 'character'),
    3: ('content', '那刻夏', '奇兽花园', 1, 'character'),
    4: ('content', '椒丘', '仙舟舰队', 3, 'character'),
    5: ('content', '商店镀金！', '', 3, 'aha_special'),
}


@pytest.fixture(scope='module')
def special_frame(request) -> np.ndarray:
    """特殊效果卡帧全帧(RGB;读盘一次供本模块共用;首见实拍帧 2026-11-28)。"""
    from one_dragon.utils.file_utils import get_project_root
    p = get_project_root() / 'sr-od-test' / _FIXTURE_DIR[0] / _FIXTURE_DIR[1] \
        / '商店特殊效果卡商店镀金帧.png'
    img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
    assert img is not None, f'fixture 缺失: {p}'
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def _assert_special_truth(slots) -> None:
    """五槽读数对照 ``_SPECIAL_FRAME_TRUTH`` 逐位断言(既有槽零回归的锁面)。"""
    for i, (kind, name, faction, cost, card_type) in _SPECIAL_FRAME_TRUTH.items():
        s = slots[i - 1]
        assert s.kind == kind, f'槽{i} kind={s.kind} != {kind}'
        assert s.card is not None
        assert s.card.name == name, f'槽{i} name={s.card.name} != {name}'
        assert s.card.faction == faction, f'槽{i} faction={s.card.faction}'
        assert s.card.cost == cost, f'槽{i} cost={s.card.cost}'
        assert s.card.card_type == card_type, f'槽{i} card_type={s.card.card_type}'


def test_special_effect_card_recognized(
        monkeypatch, special_frame, portrait_templates, test_context) -> None:
    """特殊效果卡帧端到端:槽5 读为 content(aha_special),槽1-4 角色卡逐位不变。

    全真实链(与阿哈装备卡测试同构):立绘模板真加载、费用徽章真两级
    管线、名字带 OCR 走 ``test_context`` 真引擎(conftest 内容哈希 memo)。
    锁:SIFT-miss 侧两族纹章 TM 分流无歧义(特殊卡不落装备分支)+ 条目
    OCR 原文(无注册表)+ 费用徽章直读。
    """
    _stub_read_chain(monkeypatch, portrait_templates)
    rects = {**_RECTS, **{f'商店牌-{i}-名字': r for i, r in _NAME_RECTS.items()}}
    monkeypatch.setattr(obs, '_area_rect',
                        lambda ctx, name, screen=None: types.SimpleNamespace(
                            x1=rects[name][0], y1=rects[name][1],
                            x2=rects[name][2], y2=rects[name][3])
                        if name in rects else None)
    ctx = types.SimpleNamespace(
        currency_war_service=_SVC,
        screen_loader=types.SimpleNamespace(get_screen=lambda name: si_none()),
        ocr_service=test_context.ocr_service)
    slots = obs.read_shop_cards(ctx, special_frame, full_ocr=_FAKE_FULL_OCR)
    assert slots is not None
    _assert_special_truth(slots)
    # 槽5 信源细节:费用徽章直读、非试用形态、无阵营
    card = slots[4].card
    assert card.cost_source == 'badge'
    assert card.trial is False
    assert card.slot == 5
    assert card.faction == ''
    # 试用形态锁:槽2/槽3 红「试用」标签 → trial=True(现状锁)
    assert [slots[i].card.trial for i in (1, 2)] == [True, True]


def test_special_crest_tm_separation(special_frame, aha_frame) -> None:
    """纹章 TM 分离度锁:正样本(槽5)命中;跨族负样本(装备卡帧槽5)与
    存档帧最高负样本(shop_open 槽3,标定 0.453)均不命中——阈值 0.6
    两侧余量 ≥0.147 的回归面。"""
    from one_dragon.utils.file_utils import get_project_root
    x1, y1, x2, y2 = _RECTS['商店牌-5']
    assert obs._special_crest_hit_in_crop(
        special_frame[y1:y2, x1:x2]) is True
    # 跨族负样本:阿哈装备卡(新月+面具纹样)不得命中特殊纹章(两族分流互斥)
    assert obs._special_crest_hit_in_crop(
        aha_frame[y1:y2, x1:x2]) is False
    p = get_project_root() / 'sr-od-test' / _FIXTURE_DIR[0] / _FIXTURE_DIR[1] \
        / 'shop_open.webp'
    neg = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
    neg = cv2.cvtColor(neg, cv2.COLOR_BGR2RGB)
    nx1, ny1, nx2, ny2 = _RECTS['商店牌-3']
    assert obs._special_crest_hit_in_crop(neg[ny1:ny2, nx1:nx2]) is False


def test_shop_card_type_survives_kernel_edges() -> None:
    """卡类字段过 kernel 两映射边与快照恢复边不丢(漏斗防线的前提)。

    kernel ``ShopCard.card_type`` 缺字段时快照恢复路径直接 TypeError、
    转换边丢字段后漏斗把非角色卡当角色卡放行——本锁三边同测:帧版→
    状态容器(shop_card_to_container)、状态容器→旧版(shop_cards_to_legacy)、
    快照 dict→状态容器(restore_state_snapshot 的 shop 域)。
    """
    from sr_od.application.currency_war.kernel.cw_game_state import (
        GAME_STATE_SCHEMA_VERSION,
        GameState,
        restore_state_snapshot,
        shop_card_to_container,
        shop_cards_to_legacy,
    )
    frame_card = obs.ShopCard(x=100, slot=1, faction='', name='商店镀金！',
                              cost=3, cost_source='badge',
                              card_type='aha_special')
    container = shop_card_to_container(frame_card)
    assert container.card_type == 'aha_special'
    assert shop_cards_to_legacy([container])[0].card_type == 'aha_special'
    # 快照恢复:snap.values.shop 携 card dict(card_type 在列)→ 还原保字段
    snap = {'values': {'shop': {'cards': [{'kind': 'content', 'card': {
        'name': '商店镀金！', 'faction': '', 'cost': 3, 'star': 1,
        'cost_source': 'badge', 'slot': 5, 'card_type': 'aha_special'}}],
        'refresh_probs': {}}},
        'prov': {}}
    gs = GameState(schema_version=GAME_STATE_SCHEMA_VERSION)
    restore_state_snapshot(gs, snap)
    restored = gs.shop.value.cards[0].card
    assert restored is not None and restored.card_type == 'aha_special'


def test_special_card_excluded_from_strategy_buy() -> None:
    """决策防线锁:特殊效果卡同阿哈装备卡,不进策略消费面也不进 EV 买候选。

    漏斗 ``shop_payload_content_cards`` 与 ``ev_buy_candidates`` 均按
    ``card_type != 'character'`` 排除式过滤,新卡型天然覆盖——本锁以
    aha_special 实例钉住该语义(排除式改枚举式即红)。
    """
    from sr_od.application.currency_war.kernel.cw_game_state import (
        ShopPayload,
        shop_payload_content_cards,
    )
    from sr_od.application.currency_war.strategies.impl.mandate_v1.audit import (
        provisional,
    )
    from sr_od.application.currency_war.strategies.impl.mandate_v1.criteria import (
        buy as crit_buy,
    )

    special = obs.ShopCard(x=100, slot=1, faction='', name='商店镀金！', cost=3,
                           cost_source='badge', card_type='aha_special')
    ch = obs.ShopCard(x=200, slot=2, faction='云上五骁', name='刃', cost=4,
                      cost_source='badge')
    slots = [obs.ShopSlot(kind='content', card=special),
             obs.ShopSlot(kind='content', card=ch)]
    payload = ShopPayload(cards=list(slots))
    assert [c.name for c in shop_payload_content_cards(payload)] == ['刃']
    provisional.inject('U_X', provisional.CalibValue(value=0.5))
    try:
        cands, _ = crit_buy.ev_buy_candidates(
            100, 0, list(slots), (), level=3, window=frozenset({1, 2, 3, 4}))
    finally:
        provisional.reset()
    assert [c.slot_idx for c in cands] == [1]


# ===== badge_costs 出参:徽章读数另记一份给 agent 拼读数(bot 用的牌不变)=====

def test_shop_badge_costs_out_param(monkeypatch, portrait_templates) -> None:
    """给了 ``badge_costs`` 字典:每张内容牌的徽章读数另记进去(读到 = 数,没读到 = None),
    交给 bot 的牌照旧(费用来源该徽章徽章、该兜底兜底);不给字典时不记,读牌结果和以前一样
    (契约 = ``read_shop_cards`` docstring 的 ``badge_costs`` 句)。"""
    _stub_read_chain(monkeypatch, portrait_templates)
    monkeypatch.setattr(obs, 'identify_character', lambda *a, **k: ('jingliu', 99))
    monkeypatch.setattr(obs, 'resolve_char_name', lambda _aid: '景元')
    monkeypatch.setattr(_SVC, 'get_char',
                        lambda _name: types.SimpleNamespace(cost=3, factions=['云上五骁']))
    monkeypatch.setattr(obs, 'read_shop_card_cost_form',
                        lambda ctx, scr, i: ((3, 'white') if i == 1 else (None, '')))
    screen = np.full((1080, 1920, 3), 100, dtype=np.uint8)
    ctx = _fake_ctx(screen)

    badges: dict[int, int | None] = {}
    slots = obs.read_shop_cards(ctx, screen, full_ocr=_FAKE_FULL_OCR, badge_costs=badges)
    assert badges == {1: 3, 2: None, 3: None, 4: None, 5: None}, \
        '徽章读到的槽记数,没读到的记 None'
    assert slots is not None
    assert slots[0].card.cost == 3 and slots[0].card.cost_source == 'badge'
    assert slots[1].card.cost == 3 \
        and slots[1].card.cost_source == obs.COST_SOURCE_ROSTER_FALLBACK, \
        'bot 用的牌不受出参影响(没读到照旧兜底)'

    slots2 = obs.read_shop_cards(ctx, screen, full_ocr=_FAKE_FULL_OCR)
    assert slots2 is not None
    assert [(s.kind, s.card.cost if s.card else None) for s in slots2] \
        == [(s.kind, s.card.cost if s.card else None) for s in slots], \
        '不给字典时读牌的结果和以前一样'


# ===== gate_node_type 语义门(boss 轮次门 × 标签位置门分工,纯函数)=====

def test_gate_node_type_round_gate_skipped_without_round_num() -> None:
    """round_num=None(无轮次锚,read_node_sequence 路径)只走标签位置门:
    x 对齐的「首领」标签放行——x 对齐即当轮标签;boss 前夕 x 不对齐仍拒。
    带轮次的路径(read_game_state)boss 轮次门不变:round < 9 拒、round ≥ 9 放行。

    回归背景:boss 轮次门把 None 当 round 0 恒拒,「首领」标签 x 逐像素对齐
    当前槽也进不了概要行,概要行污染成 ``current:None[boss=…]``(第 9 局
    1-9 备战 20 帧)。两道门分工:门①(boss 轮次门)只该在带轮次锚的
    read_game_state 生效;门②(标签位置门)给带位置锚的 read_node_sequence。
    """
    from sr_od.application.currency_war.obs.cw_observation import gate_node_type
    assert gate_node_type('boss', None, label_x=1355, current_cx=1355) == 'boss', \
        '无轮次锚 + x 对齐:首领标签应放行(位置门是唯一门)'
    assert gate_node_type('boss', None, label_x=1355, current_cx=900) is None, \
        '无轮次锚 + x 不对齐:位置门仍应拒(boss 前夕形态不劫持)'
    assert gate_node_type('boss', 1, label_x=1355, current_cx=1355) is None, \
        '带轮次 round < 9:boss 轮次门应拒(read_game_state 路径不变)'
    assert gate_node_type('boss', 9, label_x=1355, current_cx=1355) == 'boss', \
        '带轮次到 boss 轮 + x 对齐:应放行'
    assert gate_node_type('reward', None, label_x=588, current_cx=588) == 'reward', \
        '非 boss 类型不受轮次门影响'
