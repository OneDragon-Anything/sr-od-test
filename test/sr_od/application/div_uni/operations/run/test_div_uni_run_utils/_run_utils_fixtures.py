"""test_div_uni_run_utils 目录各测试文件共用的 fixture 读取小工具。

fixture 是实机截图按识别区域的裁片(webp 无损,fixtures/div_uni/):
- door-far / door-near / no-door-sign:战斗站地图对局「区域-场景
  可寻」范围裁片;前两张门在画面里,第三张只有街对面的霓虹招牌;
- cards-4 / cards-3:选择下一站页「区域-站点卡带」范围裁片,分别是 4 张卡
  (未选)与 3 张卡(已选第 3 张);
- cards-grid-variant:选择站点卡页「区域-卡片网格」范围裁片(排法变体,
  只有两张完整卡排在靠下的行);
- door-billboard-ahead / door-pressed-center-no-prompt / door-right-side-prompt /
  door-event-asleep-prompt / door-pressed-event-wide:实机整帧截图,
  识别时按画面档「区域-场景可寻」现裁;
- door-awake-slant-walk / door-awake-slant-left-edge / door-awake-street-sign /
  door-awake-street-sign-runtime:醒着门的实机帧按「门板框∪找 Zz 范围」
  外扩裁的最小裁片(不带画面下沿),框在各测试的表里,裁片坐标;
- attack-box-low-white-cross:攻击框真准星的实机帧按框外扩裁的最小裁片,
  框在测试里,裁片坐标。
真值人工确认(离线核对:门在画面里的帧最大粉色块都落在门板上,招牌帧
最大粉色块是扁的霓虹招牌、面积在门槛之下;卡带白底列投影分段的张数与
点击位置人工核对落在卡内;新增帧的读数见各测试的注释)。

"""

from __future__ import annotations

from pathlib import Path

import pytest
from cv2.typing import MatLike
from test.conftest import SrTestContext

from one_dragon.utils import cv2_utils


def _fixtures_dir() -> Path:
    """从本测试文件向上找测试仓的 fixtures/div_uni 目录。"""
    p = Path(__file__).resolve().parent
    for _ in range(8):
        cand = p / 'fixtures' / 'div_uni'
        if cand.is_dir():
            return cand
        p = p.parent
    raise RuntimeError('未找到 fixtures/div_uni 目录')


def _load_fixture(name: str) -> MatLike:
    path = _fixtures_dir() / name
    if not path.exists():
        pytest.skip(f'fixture 缺失:fixtures/div_uni/{name}')
    return cv2_utils.read_image(str(path))


def _load_sample_screen(test_context: SrTestContext, screen_name: str, state: str) -> MatLike:
    if not test_context.has_screen(screen_name, state):
        pytest.skip(f'存档截图缺失:screens/{screen_name}/{state}.webp')
    return test_context.load_screen(screen_name, state)
