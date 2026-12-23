"""read_embed_options / which_event_page 对话选项页与事件页分型的真图测试。"""

from __future__ import annotations

from cv2.typing import MatLike
from test.conftest import SrTestContext
from test.sr_od.application.div_uni.operations.run.test_div_uni_run_utils._run_utils_fixtures import (
    _load_sample_screen,
)

from one_dragon.base.screen.screen_utils import is_target_screen
from one_dragon.utils.str_utils import find_by_lcs
from sr_od.application.div_uni.operations.run.div_uni_run_utils import (
    DIALOG_SCREEN,
    EMBED_OPTIONS_SCREEN,
    OPTIONS_SCREEN,
    read_embed_options,
    which_event_page,
)
from sr_od.application.div_uni.operations.run.div_uni_strategy import normalize_text

#: 三种事件页的分页样本:帧 → which_event_page 应交回的画面名
_EVENT_PAGE_SAMPLES: list[tuple[tuple[str, str], str]] = [
    ((EMBED_OPTIONS_SCREEN, '像素世界-2个选项'), EMBED_OPTIONS_SCREEN),
    ((EMBED_OPTIONS_SCREEN, '多数派报告-选择'), EMBED_OPTIONS_SCREEN),
    ((DIALOG_SCREEN, '对话中'), DIALOG_SCREEN),
    ((OPTIONS_SCREEN, '3个选项'), OPTIONS_SCREEN),
]

#: 模拟宇宙的三帧(模拟宇宙的事件对话页也有那个白色右箭头):两幅差分
#: 宇宙事件画面的识别标志都不该在它们上面命中
_SIM_UNI_FRAMES: list[tuple[str, str]] = [
    ('模拟宇宙', '交易-商店对话'),
    ('模拟宇宙', '事件'),
    ('模拟宇宙', '事件-超验之镜'),
]


def test_embed_options_page_readings(test_context: SrTestContext) -> None:
    """三种事件页分得开,对话选项页读得出几行与标题行、判不出能不能选;
    两幅事件画面的识别标志和模拟宇宙分得开(出处:`which_event_page`、
    `read_embed_options` 的说明):对话选项页两帧交回对话选项页,「像素世界-
    2个选项」读出 2 行、标题与「什么是吉巴欧萝卜先生？」「我是萝卜？」对得
    上、selectable 恒 None、事件名是「像素世界」,「多数派报告-选择」读出
    1 行、标题对得上「选择」;「对话中」交回对话页、「3个选项」交回选项页,
    这两帧读不出选项行;识别标志(先裁剪再识别的默认口径)在对话选项页
    两帧上认出自己、「对话中」上认出对话页、模拟宇宙三帧上两幅画面都是
    假——锁两幅画面各带「标题-差分宇宙」文字标志,单靠图标会把模拟宇宙
    的帧认错。"""
    frames: dict[tuple[str, str], MatLike] = {}
    for screen_name, state in ([frame for frame, _ in _EVENT_PAGE_SAMPLES]
                               + _SIM_UNI_FRAMES):
        frames[(screen_name, state)] = _load_sample_screen(
            test_context, screen_name, state)

    for (screen_name, state), expected in _EVENT_PAGE_SAMPLES:
        assert which_event_page(
            test_context, frames[(screen_name, state)]) == expected, (
            f'{screen_name}/{state} 应认成「{expected}」')

    world = read_embed_options(
        test_context, frames[(EMBED_OPTIONS_SCREEN, '像素世界-2个选项')])
    assert world is not None and len(world.options) == 2, (
        f'应读出 2 行选项:{world}')
    for option, title in zip(world.options,
                             ('什么是吉巴欧萝卜先生？', '我是萝卜？'), strict=True):
        assert option.selectable is None, (
            f'对话选项行判不出能不能选,应为 None:{option}')
        assert find_by_lcs(title, option.title or '', percent=0.8), (
            f'标题行应与「{title}」对得上:{option.title!r}')
    assert normalize_text(world.event_name or '') == '像素世界', (
        f'事件名应与「像素世界」对得上:{world.event_name!r}')

    choice = read_embed_options(
        test_context, frames[(EMBED_OPTIONS_SCREEN, '多数派报告-选择')])
    assert choice is not None and len(choice.options) == 1, (
        f'应读出 1 行选项:{choice}')
    assert find_by_lcs('选择', choice.options[0].title or '', percent=0.8), (
        f'标题行应与「选择」对得上:{choice.options[0].title!r}')

    for key in ((DIALOG_SCREEN, '对话中'), (OPTIONS_SCREEN, '3个选项')):
        assert read_embed_options(test_context, frames[key]) is None, (
            f'{key[0]}/{key[1]} 没有选项行,应交回 None')

    for screen_name, state in ((EMBED_OPTIONS_SCREEN, '像素世界-2个选项'),
                               (EMBED_OPTIONS_SCREEN, '多数派报告-选择')):
        assert is_target_screen(
            test_context, frames[(screen_name, state)], screen_name), (
            f'{screen_name}/{state} 应认出「{screen_name}」')
    assert is_target_screen(
        test_context, frames[(DIALOG_SCREEN, '对话中')], DIALOG_SCREEN), (
        '对话中 应认出「差分宇宙-事件对话」')
    for screen_name, state in _SIM_UNI_FRAMES:
        frame = frames[(screen_name, state)]
        for target in (EMBED_OPTIONS_SCREEN, DIALOG_SCREEN):
            assert not is_target_screen(test_context, frame, target), (
                f'模拟宇宙/{state} 不应认成「{target}」'
                f'(两幅画面靠「标题-差分宇宙」区分)')
