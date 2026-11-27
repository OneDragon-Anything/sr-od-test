"""``SrBackendContext.analyze`` 接入画面观察器(写对局状态)的单元测试。

锁的设计约定(契约正文 = ``backend_context.py::analyze`` docstring):

- 调观察器要五条同时成立(实时帧 / 画面精准命中且登记了观察器 / 没有运行中的任务 /
  观察器说要写 / 调用方没有声明只读);成立时先截一张认画面,问观察器要不要写,要写才
  停光标,鼠标动了才重截,返回与观察用的都是第二张;
- 缺任一条不停光标;回执按「①②⑤ → ③ → ④」的次序只出先不满足的那一条;
- ``analyze`` 自己不读对局容器(跟容器有关的前提由观察器回答);
- 散落文字、落盘、识别器、观察器拿到的都是最终那一张;
- 识别器段打只读识别标记:读数链上会写状态容器的写端在识别器段里不写,观察器那一路照常写;
- 观察器抛出的任何异常都包成 ``AnalyzeScreenError``,原异常挂在 ``__cause__`` 上;停光标后
  重新截图失败则整次报错,不沿用第一张;观察器交回的回执与 ``StateSync`` 的字段对不上,
  同样包成 ``AnalyzeScreenError``。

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
from one_dragon.base.screen.screen_observer import ScreenObserver
from sr_od.application.currency_war.operations.cw_screen.cw_screen_prep_observer import (
    NO_MANUAL_MATCH_REASON,
)
from sr_od.backend.backend_context import AnalyzeScreenError, SrBackendContext
from sr_od.backend.schemas import StateSync
from sr_od.context.frame_source import frame_is_live, frame_is_readonly

#: 登记了观察器的画面名(真实注册表登记的是备战家族四个画面名,由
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
            (手动局的容器),缺省没有。
        events: 按发生次序记下的动作名(shot 截图 / match 认画面 / wants 观察器回答
            要不要写 / park 停光标 / observe 观察),用来断言先后。
        seen: 各环节收到的图,键 = 环节名(第二张图与第一张是不同的对象,比身份即可)。
        first: 第一张截图。
        second: 停光标后重截的第二张。
        shots: 按截图次序交出的图,``shots[0]`` 就是 ``first``;用例可以把其中一张换成
            ``None``(截图失败);用尽后再截图抛 IndexError(多截一张就红)。
        second_screen: 第二张图认出来的画面名(缺省与第一张相同)。
        registered: 精准命中的画面有没有登记观察器。
        receipt: 观察器返回的回执(设成 None = 这一次不产生回执)。
        observer: 观察器桩。
        img_path: 传图(离线)分支用的图文件。
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path,
                 with_match: bool = False) -> None:
        self.events: list[str] = []
        self.seen: dict[str, object] = {}
        self.first = MagicMock(name='frame1')
        self.second = MagicMock(name='frame2')
        self.shots: list = [self.first, self.second]
        self.second_screen: str = OBSERVED_SCREEN
        self.registered: bool = True
        self.receipt: dict | None = {'written': True, 'reason': None, 'halt_reason': None}

        def get_screenshot(**_kwargs):
            self.events.append('shot')
            return self.shots.pop(0)

        def get_ocr_result_list(image, crop_first):
            self.seen['ocr'] = image
            return []

        controller = MagicMock()
        controller.is_game_window_ready = True
        controller.get_screenshot.side_effect = get_screenshot
        controller.fill_uid_black.side_effect = lambda img: img
        # 属性集是封闭的:analyze 自己不读对局容器,读到 cw_match 就抛 AttributeError。
        ctx_attrs = ['ready_for_application', 'controller', 'ocr_service', 'screen_loader']
        if with_match:
            ctx_attrs.append('cw_match')
        ctx = MagicMock(spec=ctx_attrs)
        ctx.ready_for_application = True
        ctx.controller = controller
        ctx.ocr_service.get_ocr_result_list.side_effect = get_ocr_result_list
        if with_match:
            ctx.cw_match = types.SimpleNamespace(session=object(), manual=True)
        self.backend = SrBackendContext(ctx)

        def find_matches(_ctx, screen, top_n=5):
            self.events.append('match')
            self.seen['match'] = screen
            name = OBSERVED_SCREEN if screen is self.first else self.second_screen
            return [ScreenMatch(screen_name=name, is_precise=True, areas=[])]

        monkeypatch.setattr(bc, 'find_screen_matches', find_matches)

        def observe(_ctx, image, _info):
            self.events.append('observe')
            self.seen['observe'] = image
            cw_back_layout._observe_back_layout_to_container(
                _ctx, WRITTEN_BY_OBSERVER, WRITTEN_BY_OBSERVER)
            return self.receipt

        self.observer = MagicMock(spec=ScreenObserver)
        self.observer.wants_state.side_effect = (
            lambda _ctx: self.events.append('wants') or True)
        self.observer.park_cursor.side_effect = (
            lambda _ctx: self.events.append('park') or True)
        self.observer.observe.side_effect = observe
        monkeypatch.setattr(
            bc, 'get_observer',
            lambda _ctx, name: self.observer
            if (self.registered and name == OBSERVED_SCREEN) else None)

        recognizer = MagicMock()

        def recognize(_ctx, image, _info):
            self.seen['recognize'] = image
            cw_back_layout._observe_back_layout_to_container(
                _ctx, WRITTEN_BY_RECOGNIZER, WRITTEN_BY_RECOGNIZER)
            return {'readonly': frame_is_readonly(), 'live': frame_is_live()}

        recognizer.recognize.side_effect = recognize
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


def test_all_conditions_hold_parks_then_recaptures(env: _AnalyzeEnv) -> None:
    """五条件齐:先截一张认画面 → 问观察器 → 停光标 → 再截一张重新认画面 → 观察。

    第二张截图排在停光标之后;返回的画面匹配、识别器、观察器拿到的都是第二张;
    观察器的回执转成 ``state_sync``。
    """
    result = env.backend.analyze()

    assert env.events[:6] == ['shot', 'match', 'wants', 'park', 'shot', 'match']
    assert result.screens[0].screen_name == OBSERVED_SCREEN
    assert env.seen['match'] is env.second
    assert env.seen['recognize'] is env.second
    assert env.seen['observe'] is env.second
    assert result.state_sync == StateSync(written=True)


def test_cursor_not_moved_keeps_first_frame(env: _AnalyzeEnv) -> None:
    """停光标返回假(鼠标没动)→ 不重截;识别与观察都用第一张,照样出回执。"""
    env.observer.park_cursor.side_effect = lambda _ctx: env.events.append('park') or False

    result = env.backend.analyze()

    assert env.events.count('shot') == 1
    assert env.seen['match'] is env.first
    assert env.seen['observe'] is env.first
    assert result.state_sync == StateSync(written=True)


def test_recapture_failure_aborts_instead_of_reusing_first_frame(env: _AnalyzeEnv) -> None:
    """停光标以后重新截图失败 → 整次调用报错,不沿用第一张:观察器没被调。

    为什么不沿用:鼠标已经移开,第一张是移开之前截的——鼠标可能正压着识别区,拿它
    写状态就是把带毒的读数写进状态容器。报的是截图失败那一条领域异常,原样抛出、
    不再套一层。"""
    env.shots[1] = None

    with pytest.raises(AnalyzeScreenError) as exc_info:
        env.backend.analyze()

    assert env.events[:4] == ['shot', 'match', 'wants', 'park'], '前提:走到了停光标之后'
    assert str(exc_info.value) == '截图失败'
    assert exc_info.value.__cause__ is None
    env.observer.observe.assert_not_called()


@pytest.mark.parametrize(
    ('missing', 'expect'),
    [
        ('offline', None),
        ('running', StateSync(written=False, reason='有运行中的任务')),
        ('not_wanted', StateSync(written=False, reason=NO_MANUAL_MATCH_REASON)),
        ('readonly', None),
        ('unregistered', None),
    ],
    ids=['离线帧', '有运行中的任务', '观察器不写', '声明只读', '画面没登记观察器'],
)
def test_missing_condition_never_parks(
        env: _AnalyzeEnv, monkeypatch: pytest.MonkeyPatch,
        missing: str, expect: StateSync | None) -> None:
    """缺任一条:不停光标、不调观察器;回执按缺失的那一条出。

    「有运行中的任务」「观察器不写」两条的期望值各取一处来源:前者的文案是回给调用方的
    封闭集取值(外部按它判断),写明文;后者必须与观察器模块的常量相等(同一个原因只有
    一份文案),所以从那个模块导入。
    """
    kwargs: dict = {}
    if missing == 'offline':
        kwargs['screenshot'] = str(env.img_path)
    elif missing == 'running':
        monkeypatch.setattr(env.backend.run_slot, 'is_running', lambda: True)
    elif missing == 'not_wanted':
        env.observer.wants_state.side_effect = lambda _ctx: False
    elif missing == 'readonly':
        kwargs['write_state'] = False
    else:
        env.registered = False

    result = env.backend.analyze(**kwargs)

    env.observer.park_cursor.assert_not_called()
    env.observer.observe.assert_not_called()
    assert result.state_sync == expect


def test_receipt_order_runs_before_observer_answer(
        env: _AnalyzeEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    """几条同时不满足时按「画面 → 运行中 → 观察器回答」的次序只出一条。

    有运行中的任务、观察器也不写:回执是「有运行中的任务」,观察器没被问过;这时命中的
    画面还没登记观察器(画面那一条先不满足):回执为空。
    """
    monkeypatch.setattr(env.backend.run_slot, 'is_running', lambda: True)
    env.observer.wants_state.side_effect = lambda _ctx: False

    assert env.backend.analyze().state_sync == StateSync(
        written=False, reason='有运行中的任务')
    env.observer.wants_state.assert_not_called()

    env.registered = False
    assert env.backend.analyze().state_sync is None
    env.observer.wants_state.assert_not_called()


def test_recaptured_frame_without_observer_is_not_observed(env: _AnalyzeEnv) -> None:
    """停光标后重截的那张不再命中登记了观察器的画面 → 不调观察器,回执为空;
    返回的是这张新图认出来的画面。"""
    env.second_screen = PLAIN_SCREEN

    result = env.backend.analyze()

    env.observer.observe.assert_not_called()
    assert result.state_sync is None
    assert result.screens[0].screen_name == PLAIN_SCREEN
    assert env.seen['match'] is env.second


def test_scattered_text_and_saved_image_use_final_frame(env: _AnalyzeEnv) -> None:
    """停过光标:散落文字与落盘排在定下最终那一张之后,拿到的都是第二张。"""
    result = env.backend.analyze(save_image=True, include_ocr=True)

    assert env.seen['ocr'] is env.second
    assert env.seen['save'] is env.second
    assert result.screenshot_path == '/tmp/fake.png'


class _StopSignal(BaseException):
    """不是 ``Exception`` 的异常,模拟框架的停机中断信号。"""


@pytest.mark.parametrize(
    'error', [RuntimeError('写坏了'), _StopSignal('停机')],
    ids=['Exception的子类', '不是Exception的BaseException子类'])
def test_observer_exception_wrapped(error: BaseException, env: _AnalyzeEnv) -> None:
    """观察器抛任何异常 → ``analyze`` 抛 ``AnalyzeScreenError``:文案写明这一帧的状态
    不能用、可以声明只读重调;原异常直接挂在 ``__cause__`` 上。"""
    env.observer.observe.side_effect = error

    with pytest.raises(AnalyzeScreenError) as exc_info:
        env.backend.analyze()

    message = str(exc_info.value)
    assert '这一帧的状态不可用' in message
    assert 'write_state=false' in message
    assert exc_info.value.__cause__ is error


@pytest.mark.parametrize('method', ['wants_state', 'park_cursor'],
                         ids=['观察器回答要不要写时抛异常', '观察器停光标时抛异常'])
def test_observer_pre_method_exception_goes_through_generic_wrap(
        env: _AnalyzeEnv, method: str) -> None:
    """观察器的 ``wants_state`` / ``park_cursor`` 抛异常 → 走 ``analyze`` 原有的通用报错:
    文案就是原异常,原异常挂在 ``__cause__`` 上;不是给 ``observe`` 规定的那句固定文案。

    为什么不套固定文案:这两个方法在写状态之前被调,它们抛异常时状态没有被写,
    「这一帧的状态不可用」不成立。抛了就不往下走:不重截,观察器没被调。"""
    error = RuntimeError(f'{method} 坏了')
    getattr(env.observer, method).side_effect = error

    with pytest.raises(AnalyzeScreenError) as exc_info:
        env.backend.analyze()

    assert exc_info.value.__cause__ is error
    assert str(exc_info.value) == str(error)
    assert env.events.count('shot') == 1
    env.observer.observe.assert_not_called()


def test_observer_returning_none_yields_no_receipt(env: _AnalyzeEnv) -> None:
    """观察器这一次不产生回执 → ``state_sync`` 为空。"""
    env.receipt = None

    assert env.backend.analyze().state_sync is None


def test_malformed_observer_receipt_wrapped(env: _AnalyzeEnv) -> None:
    """观察器交回的回执多了 ``StateSync`` 没有的键 → 抛 ``AnalyzeScreenError``,原异常
    (``TypeError``)挂在 ``__cause__`` 上,不裸抛。

    期望表现(读屏方法写对局状态的错误通道):走到这一步观察已经做完,调用方不知道状态
    写没写——报的是「写对局状态时出错」那一句固定文案,调用方照它停下,不照这一帧
    做动作。裸抛的类型错误不是这条通道上的错误,调用方没有对应的处置。"""
    env.receipt = {'written': True, 'reason': None, 'halt_reason': None, 'extra': 1}

    with pytest.raises(AnalyzeScreenError) as exc_info:
        env.backend.analyze()

    assert isinstance(exc_info.value.__cause__, TypeError)
    assert '这一帧的状态不可用' in str(exc_info.value)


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


@pytest.mark.parametrize('write_state', [True, False], ids=['要写状态', '声明只读'])
def test_recognizer_segment_is_readonly(
        monkeypatch: pytest.MonkeyPatch, tmp_path, layout_writes: list,
        write_state: bool) -> None:
    """识别器段打只读识别标记(容器在场、实时帧):

    - 识别器读到 ``frame_is_readonly()`` 为真、``frame_is_live()`` 仍为真——实时帧走识别器段
      不被当成非实时帧,读数函数里拿 ``frame_is_live()`` 当开关的地方不受影响;
    - 识别器链上的后排格数写端不写:声明要写、声明只读两次调用里都没有它写的那笔;
      观察器那一路照常写(要写的那一次里有它写的那笔);
    - 调用结束后两个信号都复原。
    """
    env = _AnalyzeEnv(monkeypatch, tmp_path, with_match=True)

    result = env.backend.analyze(write_state=write_state)

    assert result.extras == {'readonly': True, 'live': True}
    assert frame_is_readonly() is False
    assert frame_is_live() is True
    assert layout_writes == ([WRITTEN_BY_OBSERVER] if write_state else [])
