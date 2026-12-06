"""``SrBackendContext.analyze`` 接入画面观察器(写对局状态)的单元测试。

锁的设计约定(契约正文 = ``backend_context.py::analyze`` docstring):

- 实时帧缺省先挪鼠标(停到停放点)、再截图,全程只截一张;``move_mouse=False`` 不挪;历史图
  (传图片路径)不挪、不截;
- 画面精准命中且登记了画面观察器:调观察器 1 次,不跑识别器;给调用方的读数(``extras`` /
  ``extras_doc``)和回执(``state_sync``)都取观察器交回的;历史图照样调观察器;
- 没登记观察器的画面照旧走识别器,识别器段打只读识别标记:读数链上会写状态容器的写端在
  识别器段里不写,观察器那一路不在标记里;
- ``analyze`` 自己不读对局容器、不查运行槽(该不该写由观察器判);
- 落盘、散落文字、认画面、观察器拿到的都是同一张;
- 观察器抛出的任何异常都包成 ``AnalyzeScreenError``,原异常挂在 ``__cause__`` 上;观察器交回
  的回执与 ``StateSync`` 的字段对不上,同样包成 ``AnalyzeScreenError``。

缺省夹具的 ctx 限定属性集、没有 ``cw_match``:哪一步伸手去读容器,这条用例就红。
只有验「识别器只读」的用例给 ctx 挂上对局容器。
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

import sr_od.application.currency_war.obs.cw_back_layout as cw_back_layout
import sr_od.backend.backend_context as bc
from one_dragon.base.screen.screen_match import ScreenMatch
from sr_od.backend.backend_context import AnalyzeScreenError, SrBackendContext
from sr_od.backend.schemas import StateSync
from sr_od.context.frame_source import frame_is_live, frame_is_readonly

#: 登记了观察器的画面名(真实注册表登记的是备战家族的几个画面名,由
#: ``test_screen_observer_scan.py`` 锁;这里把查表打桩,只认这一个名字)。
OBSERVED_SCREEN = '货币战争-备战'
#: 没登记观察器的画面名。
PLAIN_SCREEN = '邮件'
#: 识别器桩、观察器桩各触一次后排格数写端时写的格数:两个值不同,记录里就分得出是谁写的。
WRITTEN_BY_RECOGNIZER = 7
WRITTEN_BY_OBSERVER = 8


class _AnalyzeEnv:
    """一次 ``analyze`` 的全部桩与调用记录。

    识别器桩与观察器桩都会触一次读数链上的后排格数写端
    (``cw_back_layout._observe_back_layout_to_container``):真实识别器经 ``resolve_back_slots``
    会走到它,它看到只读识别标记就跳过。

    Attributes:
        backend: 被测对象。它的 ctx 限定属性集;``with_match`` 为真时多一个 ``cw_match``
            (对局容器),缺省没有。
        events: 按发生次序记下的动作名(park 停光标 / shot 截图 / match 认画面 / observe 观察),
            用来断言先后。
        seen: 各环节收到的图,键 = 环节名。
        flags: 观察器、识别器被调时看到的两个帧标记,键 = 环节名,值 = ``(是不是实时帧, 是不是只读)``。
        frame: 截图口交出的那一张(历史图分支另读文件,不经过它)。
        screen: 认画面认出来的画面名。
        registered: 精准命中的画面有没有登记观察器。
        receipt: 观察器返回的回执(设成 None = 这一次不产生回执)。
        extras_doc: 观察器声明的字段说明。
        observer: 观察器桩。
        recognizer: 识别器桩。
        img_path: 传图(历史图)分支用的图文件。
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path,
                 with_match: bool = False) -> None:
        self.events: list[str] = []
        self.seen: dict[str, object] = {}
        self.flags: dict[str, tuple[bool, bool]] = {}
        self.frame = MagicMock(name='frame')
        self.screen: str = OBSERVED_SCREEN
        self.registered: bool = True
        self.receipt: dict | None = {'written': True, 'reason': None, 'unknown_slots': None,
                                     'extras': {'gold': 73}}
        self.extras_doc: dict[str, str] = {'gold': '当前金币'}

        def get_screenshot(**_kwargs):
            self.events.append('shot')
            return self.frame

        def get_ocr_result_list(image, crop_first):
            self.seen['ocr'] = image
            return []

        self.controller = MagicMock()
        self.controller.is_game_window_ready = True
        self.controller.get_screenshot.side_effect = get_screenshot
        self.controller.fill_uid_black.side_effect = lambda img: img
        self.controller.park_cursor.side_effect = (
            lambda pos, **_kwargs: self.events.append('park'))
        # 属性集是封闭的:analyze 自己不读对局容器,读到 cw_match 就抛 AttributeError。
        ctx_attrs = ['ready_for_application', 'controller', 'ocr_service', 'screen_loader']
        if with_match:
            ctx_attrs.append('cw_match')
        self.ctx = ctx = MagicMock(spec=ctx_attrs)
        ctx.ready_for_application = True
        ctx.controller = self.controller
        ctx.ocr_service.get_ocr_result_list.side_effect = get_ocr_result_list
        if with_match:
            ctx.cw_match = types.SimpleNamespace(session=object())
        self.backend = SrBackendContext(ctx)

        def find_matches(_ctx, screen, top_n=5):
            self.events.append('match')
            self.seen['match'] = screen
            return [ScreenMatch(screen_name=self.screen, is_precise=True, areas=[])]

        monkeypatch.setattr(bc, 'find_screen_matches', find_matches)

        def observe(_ctx, image, _info):
            self.events.append('observe')
            self.seen['observe'] = image
            self.flags['observe'] = (frame_is_live(), frame_is_readonly())
            cw_back_layout._observe_back_layout_to_container(
                _ctx, WRITTEN_BY_OBSERVER, WRITTEN_BY_OBSERVER)
            return None if self.receipt is None else dict(self.receipt)

        self.observer = MagicMock(spec=['observe', 'extras_doc'])
        self.observer.extras_doc = self.extras_doc
        self.observer.observe.side_effect = observe
        monkeypatch.setattr(
            bc, 'get_observer',
            lambda _ctx, name: self.observer
            if (self.registered and name == OBSERVED_SCREEN) else None)

        self.recognizer = recognizer = MagicMock()

        def recognize(_ctx, image, _info):
            self.seen['recognize'] = image
            self.flags['recognize'] = (frame_is_live(), frame_is_readonly())
            cw_back_layout._observe_back_layout_to_container(
                _ctx, WRITTEN_BY_RECOGNIZER, WRITTEN_BY_RECOGNIZER)
            return {'readonly': frame_is_readonly(), 'live': frame_is_live()}

        recognizer.recognize.side_effect = recognize
        recognizer.extras_doc = {'readonly': '是不是只读识别段', 'live': '是不是实时帧'}
        monkeypatch.setattr(bc, 'get_recognizer', lambda _ctx, _name: recognizer)

        def save_screenshot(image):
            self.seen['save'] = image
            return '/tmp/fake.png'

        monkeypatch.setattr(bc, '_save_screenshot', save_screenshot)

        self.img_path = tmp_path / 'shot.png'
        cv2.imwrite(str(self.img_path), np.zeros((4, 4, 3), dtype=np.uint8))


@pytest.fixture
def env(monkeypatch, tmp_path) -> _AnalyzeEnv:
    return _AnalyzeEnv(monkeypatch, tmp_path)


# ===== 挪鼠标参数:缺省先挪后截,只截一张 =====

def test_default_parks_cursor_then_takes_one_screenshot(env: _AnalyzeEnv) -> None:
    """缺省:先把光标停到停放点,再截图;全程只截这一张——认画面、观察器、落盘、散落文字
    拿到的都是它。"""
    result = env.backend.analyze(save_image=True, include_ocr=True)

    assert env.events == ['park', 'shot', 'match', 'observe']
    env.controller.park_cursor.assert_called_once()
    env.controller.get_screenshot.assert_called_once()
    assert env.seen['match'] is env.frame and env.seen['observe'] is env.frame
    assert env.seen['save'] is env.frame and env.seen['ocr'] is env.frame
    assert result.screenshot_path == '/tmp/fake.png'
    assert result.screens[0].screen_name == OBSERVED_SCREEN


def test_move_mouse_false_leaves_cursor_alone(env: _AnalyzeEnv) -> None:
    """传 ``move_mouse=False``:不碰鼠标光标,就地截一张;其余照常(照样调观察器、照样写状态)。"""
    result = env.backend.analyze(move_mouse=False)

    assert env.events == ['shot', 'match', 'observe']
    env.controller.park_cursor.assert_not_called()
    env.controller.get_screenshot.assert_called_once()
    assert result.state_sync == StateSync(written=True)


def test_screenshot_failure_aborts_before_observer(env: _AnalyzeEnv) -> None:
    """截图失败 → 整次调用报「截图失败」,认画面和观察器都没走到。"""
    env.controller.get_screenshot.side_effect = None
    env.controller.get_screenshot.return_value = None

    with pytest.raises(AnalyzeScreenError) as exc_info:
        env.backend.analyze()

    assert str(exc_info.value) == '截图失败'
    env.observer.observe.assert_not_called()


# ===== 有观察器的画面:调观察器一次,不跑识别器 =====

def test_observed_screen_gives_observer_extras_and_receipt(env: _AnalyzeEnv) -> None:
    """登记了观察器的画面:观察器调 1 次、识别器没被调;给调用方的读数、字段说明和回执都是
    观察器交回的(回执里的 ``extras`` 取出来放进 ``extras``,不留在回执里)。观察器不在
    只读识别标记里,收到的图就是截的那张。"""
    result = env.backend.analyze()

    env.observer.observe.assert_called_once()
    env.recognizer.recognize.assert_not_called()
    assert result.extras == {'gold': 73}
    assert result.extras_doc == {'gold': '当前金币'}
    assert result.state_sync == StateSync(written=True)
    assert env.flags['observe'] == (True, False)
    env.ctx.screen_loader.update_current_screen_name.assert_called_once_with(OBSERVED_SCREEN)


def test_historical_image_is_observed_without_writing_state(env: _AnalyzeEnv) -> None:
    """传图片路径(历史图):不挪鼠标、不截图;照样调观察器一次,回执和读数照常给;观察器
    看到的是「不是实时帧」,写不写状态由它自己判;不回写「当前画面名」。"""
    env.receipt = {'written': False, 'reason': '传的是历史图', 'unknown_slots': None,
                   'extras': {'gold': 1}}

    result = env.backend.analyze(screenshot=str(env.img_path))

    assert env.events == ['match', 'observe']
    env.controller.park_cursor.assert_not_called()
    env.controller.get_screenshot.assert_not_called()
    assert env.flags['observe'] == (False, False)
    assert result.state_sync == StateSync(written=False, reason='传的是历史图')
    assert result.extras == {'gold': 1} and result.extras_doc == {'gold': '当前金币'}
    env.ctx.screen_loader.update_current_screen_name.assert_not_called()


def test_observer_extras_that_are_not_json_are_dropped(env: _AnalyzeEnv) -> None:
    """观察器交回的读数转不成 JSON:只丢这一份读数,回执照常给(状态已经写了,调用方要知道)。"""
    env.receipt = {'written': True, 'reason': None, 'unknown_slots': None, 'extras': {'bad': object()}}

    result = env.backend.analyze()

    assert result.extras is None and result.extras_doc == {'gold': '当前金币'}
    assert result.state_sync == StateSync(written=True)


def test_unregistered_screen_still_runs_recognizer(env: _AnalyzeEnv) -> None:
    """没登记观察器的画面:不调观察器、没有回执;读数和字段说明取识别器的。"""
    env.screen = PLAIN_SCREEN

    result = env.backend.analyze()

    env.observer.observe.assert_not_called()
    assert result.state_sync is None
    assert result.extras == {'readonly': True, 'live': True}
    assert result.extras_doc == {'readonly': '是不是只读识别段', 'live': '是不是实时帧'}


# ===== 观察器的错误通道 =====

class _StopSignal(BaseException):
    """不是 ``Exception`` 的异常,模拟框架的停机中断信号。"""


@pytest.mark.parametrize(
    'error', [RuntimeError('写坏了'), _StopSignal('停机')],
    ids=['Exception的子类', '不是Exception的BaseException子类'])
def test_observer_exception_wrapped(error: BaseException, env: _AnalyzeEnv) -> None:
    """观察器抛任何异常 → ``analyze`` 抛 ``AnalyzeScreenError``:文案写明这一帧的状态不能用、
    不要照它做动作;原异常直接挂在 ``__cause__`` 上。"""
    env.observer.observe.side_effect = error

    with pytest.raises(AnalyzeScreenError) as exc_info:
        env.backend.analyze()

    message = str(exc_info.value)
    assert '这一帧的状态不可用' in message and '不要照它做动作' in message
    assert exc_info.value.__cause__ is error


def test_observer_returning_none_yields_no_receipt(env: _AnalyzeEnv) -> None:
    """观察器这一次不产生回执 → ``state_sync`` 为空,读数也没有。"""
    env.receipt = None

    result = env.backend.analyze()

    assert result.state_sync is None and result.extras is None


def test_malformed_observer_receipt_wrapped(env: _AnalyzeEnv) -> None:
    """观察器交回的回执多了 ``StateSync`` 没有的键 → 抛 ``AnalyzeScreenError``,原异常
    (``TypeError``)挂在 ``__cause__`` 上,不裸抛。

    期望表现(读屏方法写对局状态的错误通道):走到这步观察已经做完,调用方不知道状态
    写没写——报的是「写对局状态时出错」那一句固定文案,调用方照它停下,不照这一帧
    做动作。裸抛的类型错误不是这条通道上的错误,调用方没有对应的处置。"""
    env.receipt = {'written': True, 'reason': None, 'unknown_slots': None, 'extras': {}, 'extra': 1}

    with pytest.raises(AnalyzeScreenError) as exc_info:
        env.backend.analyze()

    assert isinstance(exc_info.value.__cause__, TypeError)
    assert '这一帧的状态不可用' in str(exc_info.value)


# ===== 识别器段只读 =====

@pytest.fixture
def layout_writes(monkeypatch: pytest.MonkeyPatch) -> list:
    """把状态容器的写入口换成记录桩,返回「写进容器的格数」列表(按写入次序)。"""
    import sr_od.application.currency_war.kernel.cw_game_state as game_state_module

    writes: list = []
    container = types.SimpleNamespace(
        back_layout=object(),
        observe=lambda field, value, **_kwargs: writes.append(value))
    monkeypatch.setattr(game_state_module, 'game_state_of', lambda session: container)
    return writes


def test_recognizer_segment_is_readonly(
        monkeypatch: pytest.MonkeyPatch, tmp_path, layout_writes: list) -> None:
    """识别器段打只读识别标记(容器在场、实时帧),观察器那一路不在标记里:

    - 识别器读到 ``frame_is_readonly()`` 为真、``frame_is_live()`` 仍为真——实时帧走识别器段
      不被当成非实时帧,读数函数里拿 ``frame_is_live()`` 当开关的地方不受影响;
    - 识别器链上的后排格数写端不写(记录里没有它写的那笔);观察器那一路照常写;
    - 调用结束后两个信号都复原。
    """
    env = _AnalyzeEnv(monkeypatch, tmp_path, with_match=True)

    assert env.backend.analyze().state_sync == StateSync(written=True)
    env.screen = PLAIN_SCREEN
    result = env.backend.analyze()

    assert result.extras == {'readonly': True, 'live': True}
    assert frame_is_readonly() is False
    assert frame_is_live() is True
    assert layout_writes == [WRITTEN_BY_OBSERVER]


# ===== 真实观察器端到端:开拓商店 =====

#: 手造的开拓商店面板读数(读法打桩用;不是真帧读数)。
_TRAIN_SHOP_PANEL = {
    'mode': 'slots',
    'shop_cards': [
        {'kind': 'refresh', 'card': None},
        {'kind': 'content', 'card': {'slot': 2, 'x': 800, 'name': '三月七', 'faction': '?',
                                     'cost': 15, 'star': None, 'trial': False, 'item_type': 'char'}},
        {'kind': 'unknown', 'card': None},
        {'kind': 'unknown', 'card': None},
    ],
    'refresh_slot': 1,
    'showcase_card': None,
}


def test_train_shop_screen_writes_state_through_real_observer(
        monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """开拓商店画面经 ``analyze`` 走真实的画面观察器(登记表真扫;只有认画面和读法打桩):
    回执说写了,开拓力余额、商品池、累计消费进度进了对局状态,给 agent 的商品池与写进状态的是同一份。"""
    import sr_od.backend.screen_observer_scan as scan
    from sr_od.application.currency_war.kernel.cw_game_state import game_state_of
    from sr_od.application.currency_war.kernel.cw_obs_core import (
        PIONEER_SHOP_SCREEN_NAME,
    )
    from sr_od.application.currency_war.obs.cw_trainshop_obs import (
        TrainShopFrameReading,
    )
    from sr_od.application.currency_war.operations.cw_screen import (
        cw_screen_train_shop_observer as train_shop_observer,
    )

    env = _AnalyzeEnv(monkeypatch, tmp_path, with_match=True)
    session = types.SimpleNamespace()
    gs = game_state_of(session)
    env.ctx.cw_match = types.SimpleNamespace(session=session)
    env.screen = PIONEER_SHOP_SCREEN_NAME
    # 画面档对象带上画面名(真实画面档都有):观察器写完读数以后按它清别的画面的旧名单,
    # 名字对不上会把刚写的商品池当成别的画面留下的清掉。
    env.ctx.screen_loader.get_screen.return_value.name = PIONEER_SHOP_SCREEN_NAME
    monkeypatch.setattr(scan, '_CACHE', None)
    monkeypatch.setattr(bc, 'get_observer', scan.get_observer)
    monkeypatch.setattr(
        train_shop_observer, 'read_trainshop_frame',
        lambda _ctx, _screen: TrainShopFrameReading(
            panel=_TRAIN_SHOP_PANEL, balance=20, pam_progress=(15, 500)))

    result = env.backend.analyze()

    assert result.state_sync == StateSync(written=True)
    assert gs.train_shop_balance.value == 20 and gs.train_shop_spent.value == 15
    assert [(c['slot'], c['kind']) for c in gs.train_shop_cards.value] == [
        (1, 'refresh'), (2, 'content'), (3, 'unknown'), (4, 'unknown')]
    assert result.extras['shop_cards'] == gs.train_shop_cards.value
    assert result.extras['balance'] == 20
