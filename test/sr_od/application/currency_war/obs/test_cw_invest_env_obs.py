"""货币战争 投资环境画面的读法测试(文件镜像 src cw_invest_env_obs.py)。

锁的设计约定:

- 卡名从「读区-环境名横带」读,按画面从左到右;期望写游戏里的真名,读得对不对用相似度判;
- 读到的卡名要归一成名单里的规范名:名单里的名字读错一个字照常归回原名;名单外的名字、
  两张卡对上同一个名字、读错的那张和名单里两个名字同分(「击破邀请」「追击邀请」只差一个字)
  都是归一失败,不猜;
- 刷新次数:整图识别漏掉末尾细长的数字时,对同一块区域先裁剪再识别补读一次
  (补读本身的用例在 ``test_cw_node_obs.py``)。

真帧上的文字识别每张图只跑一次(模块级缓存),几条断言共用。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from one_dragon.utils.str_utils import find_by_lcs
from sr_od.application.currency_war.obs.cw_invest_env_obs import (
    INVEST_ENV_SCREEN,
    InvestEnvFrameReading,
    read_invest_env_frame,
    standardize_invest_env_options,
)
from sr_od.application.currency_war.operations.cw_screen.cw_screen_invest_env_observer import (
    INVEST_ENV_EXTRAS_DOC,
    invest_env_extras_of,
)

if TYPE_CHECKING:
    from test.conftest import SrTestContext


_READINGS: dict[str, InvestEnvFrameReading] = {}


def _require_frame(test_context: SrTestContext, state: str) -> InvestEnvFrameReading:
    """加载一张投资环境存档图、认一遍;读数模块级缓存共用;缺图 skip。"""
    global _READINGS
    if state in _READINGS:
        return _READINGS[state]
    if not test_context.has_screen(INVEST_ENV_SCREEN, state):
        pytest.skip(f'存档截图缺失:screens/{INVEST_ENV_SCREEN}/{state}.webp')
    _READINGS[state] = read_invest_env_frame(
        test_context, test_context.load_screen(INVEST_ENV_SCREEN, state))
    return _READINGS[state]


def _names_match(truth: list[str], read: list[str]) -> bool:
    """读到的名字和游戏里的真名逐个对(按位置),每个都要像。"""
    return len(truth) == len(read) and all(
        find_by_lcs(t, r, percent=0.8) for t, r in zip(truth, read, strict=True))


def test_archive_frame_reads_names_and_extras_from_one_reading(
        test_context: SrTestContext) -> None:
    """归档帧(上赛季画面):三张卡名按画面从左到右读出来,给的是画面上的原名;这三张不在名单里,
    整帧归一失败(``options_canonical`` 为空)。刷新次数读出 1。给 agent 的结果由同一份读数拼出,
    键集和字段说明一致。"""
    reading = _require_frame(test_context, 'default')
    extras = invest_env_extras_of(reading)

    assert _names_match(['昼之半神概念股', '特邀专家：银狼', '列车同行概念股'],
                        [n for n, _ in reading.options])
    assert reading.options_canonical is None
    assert reading.refresh is not None and reading.refresh[0] == 1
    assert set(extras) == set(INVEST_ENV_EXTRAS_DOC)
    assert extras['envs'] == [{'slot': i, 'name': n}
                              for i, (n, _) in enumerate(reading.options, 1)]
    assert extras['refresh_left'] == 1


def test_current_season_frame_names_in_registry_and_thin_digit_refresh(
        test_context: SrTestContext) -> None:
    """本赛季的帧(「三卡-刷新数字细长」):三张卡名都在名单里,归一以后还是这三个名字。
    这张图上「剩余次数：1」末尾的数字又细又长,整图识别容易漏掉,要靠先裁剪再识别补读;
    最后读出的次数是 1。"""
    reading = _require_frame(test_context, '三卡-刷新数字细长')

    assert _names_match(['小小巨人邀请', '二手市场', '过剩经费'],
                        [n for n, _ in reading.options])
    assert [n for n, _ in reading.options_canonical] == ['小小巨人邀请', '二手市场', '过剩经费']
    assert reading.refresh is not None and reading.refresh[0] == 1


def test_standardize_guesses_nothing_between_near_names() -> None:
    """归一:名单里的名字原样通过;读错一个字归回原名;两张卡对上同一个名字、名单外的名字、
    和名单里两个名字同分的读数(「击口邀请」对「击破邀请」「追击邀请」同分)都是失败,不猜。"""
    listed = [('小小巨人邀请', 438), ('二手市场', 960), ('过剩经费', 1480)]
    assert standardize_invest_env_options(listed) == listed
    assert standardize_invest_env_options(
        [('小小巨人口邀请', 438), ('二手市场', 960)]) == [('小小巨人邀请', 438), ('二手市场', 960)]
    assert standardize_invest_env_options(
        [('小小巨人邀请', 438), ('小小巨人邀请', 960)]) is None
    assert standardize_invest_env_options([('不存在的环境名', 438)]) is None
    assert standardize_invest_env_options([('击口邀请', 438)]) is None
