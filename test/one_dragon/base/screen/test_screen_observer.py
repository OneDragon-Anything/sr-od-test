"""ScreenObserver / ScreenObserverRegistry 单元测试(纯逻辑,无游戏依赖)。"""
from one_dragon.base.screen.screen_observer import (
    ScreenObserver,
    ScreenObserverRegistry,
)


class _DummyObserver(ScreenObserver):
    """测试用具体 observer。"""

    screen_name: str = '测试画面'

    def observe(self, ctx, image, screen_info) -> dict | None:  # noqa: ANN001
        return {'written': True}


class _EmptyNameObserver(ScreenObserver):
    """screen_name 为空(违例)。"""

    screen_name: str = ''

    def observe(self, ctx, image, screen_info) -> dict | None:  # noqa: ANN001
        return None


# ---------- ScreenObserverRegistry ----------

def test_register_and_get() -> None:
    """register 成功 → get 能取到;未注册画面 → None。"""
    reg = ScreenObserverRegistry()
    assert reg.get('测试画面') is None
    assert reg.register(_DummyObserver()) is None          # 成功返 None
    assert isinstance(reg.get('测试画面'), _DummyObserver)
    assert reg.get('不存在') is None


def test_register_rejects_empty_screen_name() -> None:
    """screen_name 为空 → 返错误描述(不抛),不入表。"""
    reg = ScreenObserverRegistry()
    err = reg.register(_EmptyNameObserver())
    assert err is not None
    assert '为空' in err
    assert reg.get('') is None


def test_register_rejects_duplicate_screen_name_first_wins() -> None:
    """重复 screen_name → 返错误描述(含两个类名),先注册者胜。"""

    class _DupA(ScreenObserver):
        screen_name: str = '重复画面'

        def observe(self, ctx, image, screen_info) -> None:  # noqa: ANN001
            return None

    class _DupB(ScreenObserver):
        screen_name: str = '重复画面'

        def observe(self, ctx, image, screen_info) -> None:  # noqa: ANN001
            return None

    reg = ScreenObserverRegistry()
    assert reg.register(_DupA()) is None
    err = reg.register(_DupB())
    assert err is not None
    assert '重复' in err
    assert '_DupA' in err and '_DupB' in err
    # 先注册者(_DupA)胜
    assert isinstance(reg.get('重复画面'), _DupA)


# ---------- ScreenObserver 基类的缺省回答 ----------

def test_base_defaults_park_cursor_false_wants_state_true() -> None:
    """基类不设前提:park_cursor 不移鼠标、返回假;wants_state 恒真。

    期望表现来自画面观察器契约:停光标与「要不要写状态」的前提都由观察器自己回答,
    基类给的是「不停光标、恒要写状态」两个缺省回答,子类按需覆写。"""
    base = ScreenObserver()
    assert base.park_cursor(None) is False
    assert base.wants_state(None) is True
